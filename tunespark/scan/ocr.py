"""Read text (with positions) from a picture. RapidOCR first, Tesseract as backup."""
from __future__ import annotations

import os
import shutil

import numpy as np

_engine = None


class OcrUnavailable(RuntimeError):
    pass


def available() -> str | None:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return "rapidocr"
    except Exception:
        pass
    if shutil.which("tesseract"):
        try:
            import pytesseract  # noqa: F401
            return "tesseract"
        except Exception:
            return None
    return None


def _prep(path: str, max_side: int = 3000):
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    w, h = img.size
    s = 1.0
    if max(w, h) > max_side:
        s = max_side / max(w, h)
        img = img.resize((int(w * s), int(h * s)), Image.LANCZOS)
    elif w < 2000:                               # small pictures: single-letter chords vanish unless enlarged
        s = 2000 / w
        img = img.resize((int(w * s), int(h * s)), Image.LANCZOS)
    return img, s


def ocr_image(path: str, deskew: bool = True) -> list[tuple[str, float, float, float, float]]:
    """-> [(text, x0, y0, x1, y1)] in the picture's own pixel coordinates (after our resize)."""
    kind = available()
    if kind is None:
        raise OcrUnavailable("Reading text from pictures needs 'rapidocr-onnxruntime' (pip install rapidocr-onnxruntime) "
                             "or Tesseract. You can also paste the chords as text.")
    img, _s = _prep(path)
    if deskew:
        img = _deskew(img)
    if kind == "rapidocr":
        global _engine
        if _engine is None:
            from rapidocr_onnxruntime import RapidOCR
            _engine = RapidOCR()
        res, _ = _engine(np.array(img)[:, :, ::-1], box_thresh=0.3, unclip_ratio=2.0, text_score=0.3)
        out = []
        for box, text, conf in (res or []):
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            if float(conf) < 0.3 or not str(text).strip():
                continue
            out.append((str(text), min(xs), min(ys), max(xs), max(ys)))
        return out
    import pytesseract
    d = pytesseract.image_to_data(img, config="--psm 6", output_type=pytesseract.Output.DICT)
    out = []
    for i, t in enumerate(d["text"]):
        if t.strip() and float(d["conf"][i]) > 20:
            x, y, w, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
            out.append((t, x, y, x + w, y + h))
    return out


def _deskew(img):
    """Straighten a slightly tilted photo/scan using the dominant text-line angle."""
    try:
        import cv2
        g = np.array(img.convert("L"))
        g = cv2.GaussianBlur(g, (3, 3), 0)
        _, bw = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        h, w = bw.shape
        lines = cv2.HoughLinesP(cv2.dilate(bw, np.ones((1, 25), np.uint8)), 1, np.pi / 720, 150,
                                minLineLength=w // 5, maxLineGap=20)
        if lines is None:
            return img
        ang = []
        for l in lines[:, 0]:
            a = np.degrees(np.arctan2(l[3] - l[1], l[2] - l[0]))
            if abs(a) < 8:
                ang.append(a)
        if len(ang) < 5:
            return img
        a = float(np.median(ang))
        if abs(a) < 0.25:
            return img
        return img.rotate(a, resample=2, expand=True, fillcolor=(255, 255, 255))
    except Exception:
        return img


def pdf_to_images(path: str, workdir: str, dpi: int = 200, max_pages: int = 8) -> list[str]:
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(path)
    out = []
    for i in range(min(len(pdf), max_pages)):
        f = os.path.join(workdir, f"p{i + 1}.png")
        pdf[i].render(scale=dpi / 72).to_pil().convert("RGB").save(f)
        out.append(f)
    return out
