# Point pytesseract at a bundled tesseract.exe when one is next to the bot.
import os
import sys


def ensure_tesseract() -> str:
    try:
        import pytesseract
    except Exception:
        return ""
    current = getattr(pytesseract.pytesseract, "tesseract_cmd", "") or ""
    if current and current != "tesseract" and os.path.isfile(current):
        return current
    here = os.path.dirname(os.path.abspath(__file__))
    roots = [here, os.path.dirname(here), os.getcwd()]
    if getattr(sys, "frozen", False):
        roots.append(os.path.dirname(sys.executable))
    for base in roots:
        for name in ("tesseract.exe", os.path.join("tesseract-ocr", "tesseract.exe")):
            path = os.path.join(base, name)
            if os.path.isfile(path):
                pytesseract.pytesseract.tesseract_cmd = path
                tessdata = os.path.join(os.path.dirname(path), "tessdata")
                if os.path.isdir(tessdata):
                    os.environ["TESSDATA_PREFIX"] = tessdata
                return path
    return ""
