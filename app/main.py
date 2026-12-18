import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from .ocr_engine import decode_image, get_engine, read_best
from .parsers import (merge_aadhaar, merge_pan, normalise_order, parse_aadhaar, parse_pan,
                      score_aadhaar, score_pan)
from .pdf_utils import PdfPasswordRequired, PdfWrongPassword, open_pdf, pdf_images, pdf_text_pages

# Local runs read .env from the repo root; in Docker the variable comes from docker-compose
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

API_KEY = os.getenv("OCR_API_KEY")
if not API_KEY:
    raise RuntimeError("OCR_API_KEY is missing (set it in .env or the environment)")

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = int(os.getenv("MAX_PDF_PAGES", "4"))
ALLOWED_IMAGES = {"image/jpeg", "image/png", "image/webp"}
ALLOWED = ALLOWED_IMAGES | {"application/pdf"}

app = FastAPI(title="Paypaisa OCR Service")


@app.on_event("startup")
def warm_up():
    get_engine()  # load models once


@app.get("/health")
def health():
    return {"ok": True}


def _get(d, path):
    for key in path.split("."):
        d = d.get(key) if isinstance(d, dict) else None
    return d


def _required(doc_type, data):
    if doc_type == "pan":
        return ["pan_number", "name", "dob"]
    side = data.get("side")
    if side == "both":
        return ["aadhaar_number", "name", "dob", "address.state", "address.pincode"]
    if side == "back":
        return ["aadhaar_number", "address.state", "address.pincode"]
    if side == "front":
        return ["aadhaar_number", "name", "dob"]
    return ["aadhaar_number"]


MIN_PAGE_SCORE = 3   # a page (text layer or OCR read) must look like the requested document to be used


def _is_complete(doc_type, data):
    if not all(_get(data, k) for k in _required(doc_type, data)):
        return False
    return doc_type == "pan" or bool(data["aadhaar_checksum_valid"])


def _process(doc_type: str, raw: bytes, password: str | None):
    is_pdf = raw[:5] == b"%PDF-"
    scorer = score_pan if doc_type == "pan" else score_aadhaar
    parse = parse_pan if doc_type == "pan" else parse_aadhaar
    merge = merge_pan if doc_type == "pan" else merge_aadhaar

    pages, parsed_pages, all_lines = [], [], []
    images, total_pages, method = [], 1, "ocr"

    if is_pdf:
        doc = open_pdf(raw, password)
        try:
            total_pages = doc.page_count
            # 1) Digital PDFs (e-Aadhaar, e-PAN) carry their text: read it directly, no OCR errors.
            text_pages = pdf_text_pages(doc, MAX_PDF_PAGES)
            used = 0
            for i, lines in enumerate(text_pages, start=1):
                if lines and scorer(lines) >= MIN_PAGE_SCORE:
                    lines = normalise_order(doc_type, lines)
                    parsed_pages.append(parse(lines))
                    all_lines += lines
                    pages.append({"page": i, "method": "text_layer", "rotation": 0, "confidence": 1.0, "used": True})
                    used += 1
            if used:
                method = "text_layer"
                if used == len(text_pages) and _is_complete(doc_type, merge(parsed_pages)):
                    images = []                                  # complete: OCR not needed
                else:
                    method = "text_layer+ocr"                    # scans or gaps: top up with OCR
                    images = pdf_images(doc, MAX_PDF_PAGES)
            else:
                images = pdf_images(doc, MAX_PDF_PAGES)
        finally:
            doc.close()
    else:
        images = [decode_image(raw)]

    # 2) OCR for images and scanned PDF pages
    reads = []
    for i, img in enumerate(images, start=1):
        best = read_best(img, scorer)
        lines = normalise_order(doc_type, best.lines)
        reads.append({"page": i, "best": best, "lines": lines, "parsed": parse(lines)})
        if doc_type == "pan" and best.score >= MIN_PAGE_SCORE:      # a PAN card is a single page
            if all(_get(reads[-1]["parsed"], k) for k in _required("pan", reads[-1]["parsed"])):
                break

    # A scan can hold several documents (PAN + Aadhaar in one PDF): ignore pages that do not look
    # like the requested one, as long as at least one page does.
    relevant = [r for r in reads if r["best"].score >= MIN_PAGE_SCORE]
    used = relevant if relevant else reads
    ocr_confs = []
    for r in reads:
        is_used = r in used
        pages.append({"page": r["page"], "method": "ocr", "rotation": r["best"].rotation,
                      "columns": r["best"].columns, "confidence": r["best"].conf, "used": is_used})
        if is_used:
            parsed_pages.append(r["parsed"])                     # text-layer results stay first in the merge
            all_lines += r["lines"]
            ocr_confs.append(r["best"].conf)

    data = merge(parsed_pages)
    if method == "text_layer":
        conf = 1.0
    else:
        confs = [c for c in ocr_confs if c > 0]
        conf = round(sum(confs) / len(confs), 3) if confs else 0.0

    missing = [k for k in _required(doc_type, data) if not _get(data, k)]
    needs_review = conf < 0.80 or bool(missing)
    if doc_type == "aadhaar" and not data["aadhaar_checksum_valid"]:
        needs_review = True

    return {
        "doc_type": doc_type,
        "source": "pdf" if is_pdf else "image",
        "method": method,                                       # text_layer | ocr | text_layer+ocr
        "pages_total": total_pages,
        "pages_processed": len(pages),
        "confidence": conf,
        "needs_review": needs_review,
        "missing_fields": missing,
        "rotation": next((p["rotation"] for p in pages if p["method"] == "ocr" and p.get("used")), 0),
        "pages": pages,
        "data": data,
        "raw_lines": all_lines,
    }


@app.post("/ocr/{doc_type}")
async def ocr(
    doc_type: str,
    file: UploadFile = File(...),
    password: str | None = Form(None),      # only for password-protected PDFs (e.g. e-Aadhaar)
    x_api_key: str = Header(None),
):
    if not x_api_key or not secrets.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="Unauthorized")
    if doc_type not in ("pan", "aadhaar"):
        raise HTTPException(status_code=400, detail="doc_type must be 'pan' or 'aadhaar'")
    if file.content_type not in ALLOWED:
        raise HTTPException(status_code=415, detail="Upload a JPG, PNG, WEBP or PDF file")

    data = await file.read()
    limit = MAX_PDF_BYTES if data[:5] == b"%PDF-" else MAX_IMAGE_BYTES
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"File exceeds {limit // (1024 * 1024)} MB")

    try:
        return await run_in_threadpool(_process, doc_type, data, password)
    except PdfPasswordRequired:
        raise HTTPException(status_code=422, detail={
            "code": "PDF_PASSWORD_REQUIRED", "message": "This PDF is password protected. Enter its password."})
    except PdfWrongPassword:
        raise HTTPException(status_code=422, detail={
            "code": "PDF_PASSWORD_INVALID", "message": "Incorrect PDF password."})
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    finally:
        await file.close()