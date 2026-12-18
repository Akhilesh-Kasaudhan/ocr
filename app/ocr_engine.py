import loguru

loguru.logger.info("Initializing OCR dependencies")

import cv2
import numpy as np

from dataclasses import dataclass, field

from paddleocr import PaddleOCR

GOOD_SCORE = 5  # a read scoring >= this (see parsers.score_*) is accepted without trying more rotations
_ROTATE = {
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}

_engine = None


def get_engine() -> PaddleOCR:
    global _engine
    if _engine is None:
        _engine = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    return _engine


def decode_image(data: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Unreadable image")
    h, w = img.shape[:2]
    scale = 1600 / max(h, w)
    if scale < 1:  # downscale huge phone photos
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return img


@dataclass
class OcrRead:
    lines: list = field(default_factory=list)
    conf: float = 0.0
    vertical_ratio: float = 0.0   # share of text boxes that are tall (= image is probably sideways)
    rotation: int = 0             # degrees (clockwise) applied to the image before this read
    score: int = 0                # how much this read looks like the expected document
    columns: int = 1              # 2 when a two-column page (e.g. UIDAI letter) was split


def _group_rows(boxes):
    """Text boxes -> lines of text, top to bottom, each line left to right."""
    boxes = sorted(boxes, key=lambda b: b["yc"])
    rows = []
    for b in boxes:
        if rows and abs(b["yc"] - sum(r["yc"] for r in rows[-1]) / len(rows[-1])) <= 0.6 * b["h"]:
            rows[-1].append(b)
        else:
            rows.append([b])
    return [" ".join(t["text"] for t in sorted(r, key=lambda t: t["x"])) for r in rows]


def _split_columns(boxes, width):
    """Detect a vertical gutter near the middle of the page and split the boxes into two columns.

    Without this, a two-column page (the UIDAI letter: letter + card on the left, information
    + address on the right) is read straight across, mixing both columns into the same lines."""
    real = [b for b in boxes if len(b["text"]) >= 3]
    n = len(real)
    if n < 12:
        return [boxes]
    xs = np.arange(0.38, 0.62, 0.005) * width
    cross = [sum(1 for b in real if b["x"] < x < b["x1"]) for x in xs]   # boxes crossing each candidate x
    lowest = min(cross)
    if lowest > max(1, 0.03 * n):
        return [boxes]
    hits = [i for i, c in enumerate(cross) if c == lowest]
    runs, start = [], hits[0]
    for prev, cur in zip(hits, hits[1:] + [None]):
        if cur != prev + 1:
            runs.append((start, prev))
            start = cur
    s, e = max(runs, key=lambda r: r[1] - r[0])
    if e - s < 1:                                   # gap narrower than ~1% of the page width
        return [boxes]
    gutter = xs[(s + e) // 2]
    left = [b for b in boxes if b["xc"] < gutter]
    right = [b for b in boxes if b["xc"] >= gutter]
    if min(len(left), len(right)) < 0.2 * len(boxes):   # text on one side only: not a 2-column page
        return [boxes]
    return [left, right]


def _read(img: np.ndarray) -> OcrRead:
    result = get_engine().ocr(img, cls=True)
    items = result[0] if result and result[0] else []

    boxes = []
    for box, (text, conf) in items:
        text = text.strip()
        if not text:
            continue
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        boxes.append({
            "text": text, "conf": float(conf), "x": min(xs), "x1": max(xs),
            "xc": (min(xs) + max(xs)) / 2, "yc": sum(ys) / len(ys),
            "h": max(min(w, h), 1.0),                       # text height = the short side of the box
            "vertical": h > 1.3 * w and len(text) >= 3,
        })

    vertical_ratio = sum(b["vertical"] for b in boxes) / len(boxes) if boxes else 0.0
    if vertical_ratio < 0.5:
        # upright photo: drop side text such as "Download Date" printed vertically on Aadhaar
        boxes = [b for b in boxes if not b["vertical"]]
        columns = _split_columns(boxes, img.shape[1])
    else:
        columns = [boxes]

    lines = [line for col in columns for line in _group_rows(col)]   # left column first, then right
    conf = sum(b["conf"] for b in boxes) / len(boxes) if boxes else 0.0
    return OcrRead(lines=lines, conf=round(conf, 3), vertical_ratio=vertical_ratio, columns=len(columns))


def read_best(img: np.ndarray, scorer) -> OcrRead:
    """OCR the image, rotating it by 90/180/270 if the first read looks sideways or wrong."""
    first = _read(img)
    first.score = scorer(first.lines)
    sideways = first.vertical_ratio >= 0.5
    if not sideways and first.score >= GOOD_SCORE:
        return first

    candidates = [first]
    # Sideways photo: ALWAYS compare 90 vs 270. Paddle reads upside-down lines fine too, so both
    # score well on keywords; only the reading-order bonus in the scorer tells them apart.
    for angle in ([90, 270] if sideways else [180, 90, 270]):
        r = _read(cv2.rotate(img, _ROTATE[angle]))
        r.rotation = angle
        r.score = scorer(r.lines)
        candidates.append(r)
        if not sideways and r.vertical_ratio < 0.5 and r.score >= GOOD_SCORE:
            break
    # prefer upright reads, then the best document match; on a tie keep the original orientation
    return max(candidates, key=lambda r: (r.vertical_ratio < 0.5, r.score, r.rotation == 0, r.conf))