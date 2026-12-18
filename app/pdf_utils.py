import cv2
import numpy as np
import pymupdf  # PyMuPDF (pure wheels, no poppler needed)


class PdfPasswordRequired(ValueError):
    pass


class PdfWrongPassword(ValueError):
    pass


def open_pdf(data: bytes, password: str | None = None) -> "pymupdf.Document":
    """Open (and unlock if needed) a PDF. The caller must call .close()."""
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise ValueError("Unreadable PDF")
    try:
        if doc.needs_pass:
            if not password:
                raise PdfPasswordRequired("PDF is password protected")
            if not doc.authenticate(password):
                raise PdfWrongPassword("Incorrect PDF password")
        if doc.page_count == 0:
            raise ValueError("PDF has no pages")
    except Exception:
        doc.close()
        raise
    return doc


def pdf_text_pages(doc, max_pages: int = 4) -> list[list[str]]:
    """Embedded text of each page as lines. Empty list for pages without a text layer (scans).
    Content-stream order is kept on purpose: sorting by position would interleave the two
    columns of the UIDAI letter."""
    pages = []
    for i in range(min(doc.page_count, max_pages)):
        text = doc[i].get_text("text")
        pages.append([l.strip() for l in text.splitlines() if l.strip()])
    return pages


def pdf_images(doc, max_pages: int = 4, max_side: int = 2200, dpi: int = 200):
    """Render pages to BGR images (used for scanned PDFs)."""
    images = []
    for i in range(min(doc.page_count, max_pages)):
        page = doc[i]
        longest = max(page.rect.width, page.rect.height) or 1
        zoom = min(dpi / 72, max_side / longest)              # caps pixel size of oversized pages
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False)
        arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
        images.append(cv2.cvtColor(arr, cv2.COLOR_RGB2BGR))
    return images