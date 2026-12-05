# Screen grabs, average color, and one-line OCR. Coords are already in screen pixels.
import os
import re
import threading


YELLOW = (247, 255, 26)  # #F7FF1A
_GRAB = threading.Lock()


def _mss_grab(x1, y1, x2, y2):
    import mss
    import numpy as np
    left, top = int(min(x1, x2)), int(min(y1, y2))
    width, height = max(1, int(abs(x2 - x1))), max(1, int(abs(y2 - y1)))
    # One grab at a time. The in-game watcher and OCR must not hit the screen together.
    with _GRAB:
        with mss.mss() as sct:
            shot = sct.grab({"left": left, "top": top, "width": width, "height": height})
            arr = np.array(shot)[:, :, :3]  # BGRA -> BGR
            return arr[:, :, ::-1]  # RGB


def average_rgb(x1, y1, x2, y2) -> tuple[int, int, int] | None:
    try:
        arr = _mss_grab(x1, y1, x2, y2)
    except Exception:
        return None
    if arr.size == 0:
        return None
    mean = arr.mean(axis=(0, 1))
    return int(mean[0]), int(mean[1]), int(mean[2])


def pixel_rgb(x, y) -> tuple[int, int, int] | None:
    return average_rgb(x, y, x + 1, y + 1)


def color_close(got, want, tol: float = 0.10) -> bool:
    if not got or not want:
        return False
    return all(abs(int(a) - int(b)) / 255.0 <= tol for a, b in zip(got, want))


def is_yellow(x, y, tol: float = 0.10) -> bool:
    return color_close(pixel_rgb(x, y), YELLOW, tol)


def read_text(x1, y1, x2, y2) -> str:
    try:
        rgb = _mss_grab(x1, y1, x2, y2)
    except Exception:
        return ""
    glyphs = _read_glyphs(rgb)
    if glyphs:
        return glyphs
    return _tesseract_rgb(rgb)


def read_tesseract(x1, y1, x2, y2) -> str:
    """Second opinion. The glyph reader turns a 4 into an 8 often enough to fake a cost."""
    try:
        rgb = _mss_grab(x1, y1, x2, y2)
    except Exception:
        return ""
    return _tesseract_rgb(rgb)


def _tesseract_rgb(rgb) -> str:
    try:
        import cv2
        import pytesseract
        from screen_setup import ensure_tesseract
        ensure_tesseract()
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        gray = cv2.resize(gray, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        raw = pytesseract.image_to_string(
            bw,
            config="--psm 7 -c tessedit_char_whitelist=0123456789.+-ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
        )
        return re.sub(r"\s+", "", raw or "")
    except Exception:
        return ""


# White HUD glyphs. Tesseract drops a capital T, so the counters are read from the
# game font directly. Templates are 12x16, taken from a 1920x1080 frame.
_GLYPH_W, _GLYPH_H = 12, 16
_GLYPHS = {
"0": ["0f03fc7fe7fe70ef0ff0ff0ff0ff0ff0e70e7fe7fe3fc0f0", "0f03fc7fe7fe70ef0ff0ff0ff0ff0ff0e70e7fe7fe3fc0f0", "0f03fc7fe7fe79e79f79ff9ff9ff9f79f79e7fe3fe1fc0e0", "0700fc3fe3fe79f78ff07f07f07f07f0778f78f7de3fe1fc"],
"1": ["07f3fffffffffff77f07f07f07f07f07f07f07f07f07f07f", "07f1fffffffffff7ff07f07f07f07f07f07f07f07f07f03c", "01c1ff3ff7ff7ff7ff1ff0ff07f0ff0ff0ff0ff0ff0ff07e", "fffe7f07f07f07f07f07f07f07f07f07f07f07f07f07f07f", "01f0fffff7ff7ff27f07f07f07f07f07f07f07f07f07f07f"],
"2": ["0f07fefffffff1ff1f31f01f01f03e0fc7e0f00f00ffffff", "0f07fefffffff9ff1f71f01f01f03e0fc7e0f00f00ffffff"],
"3": ["0201f87fe7ff7fffdf0ff0ff0ff0fffdffff7ff7ff3fe0f0", "0f03fc7fe78e78e00e01e0f80fc01e10ff0ff0f7fe3fe0f8"],
"4": ["07e0fe1fe1de39e79e71ee1efffffffff01e01e000000004", "0700fe0fe0fe1de3de3de39e71e71ef1ffffffffff01e01e"],
"5": ["0067fe7fe7fef00f10f7cffef9e00f00f10ff9e7fe7fe1f0", "0067fe7fe7fef00f10f7cffef9e00f00f10ff9e7fe7fe1f0", "f00f3cffeffeffff0f00f00f00f00ff0ff1ffff7fe7fe3f8", "002ffeffee00e00e00efcffef1e00f00fe0ee0effe7fc1f0"],
"6": ["0783fe7fe79e780f00f18f7effff8ff8f78f79f7fe3fe0f8"],
"7": ["0077fe7feffe01e03e03c0780f00f00f00f00f00f00f00f0", "0027fe7feffe01e03e03c0780f00f00f00f00f00f00f00f0", "07f0fe1fc1fc3f83f87f07f07f0ff0fe0fe0fe0fe0fe0"],
"8": ["1f07fe7fe71ef0e70e71e3f83fcf1ef0ef0ff1effe7fe1f0", "1f83fe7fe7ff79f79f7fe3fc3fe7ff79ff9f7ff7ff3fe0f8", "1f87fc7bef0ef0e70e79e3fc7fe71ef0ef0ff0efbe7fe3f8"],
"9": ["0601f87fcffcffefbefbffbf7ff3fffbefbeffc7fc7f81c0", "0f03fc7fcf9ff0ff0ff0ff8f7ff3ef00f70ff0ffff3fc3fc", "0f03fc3fcf9ef0ff0ff0ff0f7ff3ef00f30ff0f7ff3fc3fc", "0f03fc3fcf9ef0ff0ff0ff0f7ff3ef00f30ff0f79e3fc3fc", "0f03fc3fcf9ef0ff0ff0ff0f3ff3ef00f30ff0f79e3fc3fc"],
"B": ["ff8ffcffefbff9ffbfffeffcffeffff9ff9ffffffeffcff0", "3e0ffcffeffef9ef9effeffcffcffef9ff9fffeffeffc7f0"],
"K": ["01fe1ee1ee3ce78e78e70ef0ff8ff8ff8fbcf3ce1ee1e01f"],
"T": ["ffffffffffff0f00f00f00f00f00f00f00f00f00f00f00f0", "ffcffcffcffcffcffcffcffcffcffcffcffcffffffffffff", "ffffffffffff0f00f00f00f00f00f00f00f00f00f00f00f0"],
# Suffix letters from the live HUD (Roboto Black, hard shadow). A dropped
# letter used to turn 2.57ag into 2.57, which is a different number.
"a": ["0f81fe3ff7fff8f00f01f1ff3ff7cff8ff0ff8ffffff77f7", "0f81fe3ff7dff8f00f00f0ff3ff7cff8ff0ff8ffdfff77f7", "0f81fe3ff7df78f00f00f0ff3ff7cff8ff0ff0ffdfff77f7", "0f01fe3ff7df78f00f00f0ff3ff7cff8ff0ff0ff9f7f77f7"],
# Rounder than the digit 0. Without this, "ao" is read as "a0".
"o": ["0701fc3fe7fe78ff8ff8ff8ff8ff8ff8f78f78f7fe3fe1fc", "0f81fc3fe7fff8ff8ff0ff0ff07f0ff0ff8ff8f7ff3fe1fc"],
"d": ["00f00f00f00f1cf3ff7ff78ff8ff8ff8ff8ff8f78f3f71f7", "0070070070071c71f77ff7cff87f87f87f87f877cf3ff1f7", "0070070070070c71f77ff7cff87f87f87f87f877cf3ff1f7", "0070070070070c71e77df7cff87f87f87f877877cf3ff1f7"],
"g": ["00400700f1fc78f78f78f78f1fe1803fc3fe1ff78ff8f7fe", "0040060071fc78f78f78f78f1fc1803f83fe1ff78ff8f7fe", "0060070fe3fe78f78f78f3de0fc1803f83ff1ff78ff8f7fc", "0060070fc3fe78f78f78f3de0f80803f81ff1ff78ff8f7fc"],
"m": ["ee6ee6fefffffffe73e73e73e73e73e73e73e73e73e73e73", "ec6eeeffffffe73e73e73e73e73e73e73e73e73e73e73e73"],
"M": ["f07f07f07f0ff8ff8ff8be8bedbedbefbef3e73e73e73e73", "f07f07f07f8ff8ff8ff8fedbedbedbedbe73e73e73e73e73"],
}


def _glyph_bits(mask, x1, x2, y1, y2):
    width = max(1, x2 - x1 + 1)
    height = max(1, y2 - y1 + 1)
    # Nearest-neighbor onto 12x16 without an image library.
    bits = []
    for gy in range(_GLYPH_H):
        sy = y1 + min(height - 1, gy * height // _GLYPH_H)
        row = mask[sy]
        for gx in range(_GLYPH_W):
            sx = x1 + min(width - 1, gx * width // _GLYPH_W)
            bits.append(1 if row[sx] else 0)
    return bits


def _glyph_score(bits, packed: str) -> float:
    value = int(packed, 16)
    same = 0
    total = _GLYPH_W * _GLYPH_H
    for i in range(total):
        bit = (value >> (total - 1 - i)) & 1
        if bit == bits[i]:
            same += 1
    return same / total


def _read_glyphs(rgb) -> str:
    try:
        height, width = len(rgb), len(rgb[0])
    except Exception:
        return ""
    if height < 8 or width < 8:
        return ""
    mask = []
    for y in range(height):
        row = rgb[y]
        mask.append([1 if int(min(px[0], px[1], px[2])) >= 185 else 0 for px in row])
    cols = [sum(mask[y][x] for y in range(height)) for x in range(width)]
    spans = []
    start = None
    for x, count in enumerate(cols + [0]):
        if count and start is None:
            start = x
        elif not count and start is not None:
            ys = [y for y in range(height) for xx in range(start, x) if mask[y][xx]]
            if len(ys) >= 8:
                spans.append((start, x - 1, min(ys), max(ys)))
            start = None
    if not spans:
        return ""
    heights = sorted((bot - top + 1) for _, _, top, bot in spans if bot - top + 1 > 8)
    line = heights[len(heights) // 2] if heights else 16
    chars = []
    for x1, x2, y1, y2 in spans:
        bw, bh = x2 - x1 + 1, y2 - y1 + 1
        if bh <= line * 0.55 and bw <= max(8, line * 0.55):
            chars.append(".")
            continue
        bits = _glyph_bits(mask, x1, x2, y1, y2)
        scored = []
        for ch, packed in _GLYPHS.items():
            score = max(_glyph_score(bits, item) for item in packed)
            scored.append((score, ch))
        scored.sort(reverse=True)
        best_score, best = scored[0]
        rival = next((score for score, ch in scored if ch in "48" and ch != best), 0.0)
        if best in "48" and rival and best_score - rival < 0.08:
            return ""
        o_score = next((score for score, ch in scored if ch == "o"), 0.0)
        z_score = next((score for score, ch in scored if ch == "0"), 0.0)
        # Same family. The higher template wins, so a real 0 stays 0 and ao stays ao.
        if max(o_score, z_score) >= 0.90 and abs(o_score - z_score) >= 0.03:
            if o_score > z_score and (best in "0o" or o_score >= best_score - 0.02):
                chars.append("o")
                continue
            if z_score > o_score and best in "0o":
                chars.append("0")
                continue
        digits = [item for item in scored if item[1].isdigit()]
        letters = [item for item in scored if item[1].isalpha()]
        digit_score, digit = digits[0] if digits else (0.0, "")
        letter_score, letter = letters[0] if letters else (0.0, "")
        # A suffix letter has to beat every digit by a clear gap. Otherwise
        # "g" was being called a 3 and the ore value collapsed.
        if letter_score >= 0.90 and letter_score >= digit_score + 0.08:
            chars.append(letter)
            continue
        if digit_score >= 0.82:
            chars.append(digit)
            continue
        return ""
    return "".join(chars)

# EasyOCR-based stone reader — replaces Tesseract for reading stone values.
# Kamienie są czytane z regionu STONE_BOX = (100, 604, 250, 661) o rozmiarze 57×150 px.
# EasyOCR radzi sobie z różnymi czcionkami lepiej niż sztywne szablony Tesseracta,
# a detector=True sam wyszukuje tekst w cropsie (ważne przy małych, brudnych cropsach).
_easyocr_reader: object | None = None


def _get_easyocr_reader() -> object:
    """Lazy-init singleton EasyOCR reader na CPU (detector=True, bez CRAFT)."""
    global _easyocr_reader
    if _easyocr_reader is None:
        import easyocr

        _easyocr_reader = easyocr.Reader(
            ["en"], gpu=False, detector=True, quantize=False, verbose=False
        )
    return _easyocr_reader


def read_stone_easyocr(x1: int, y1: int, x2: int, y2: int) -> str:
    """Czyta wartość kamienia za pomocą EasyOCR zamiast Tesseracta.

    Args:
        x1, y1, x2, y2: Współrzędne boxu w pixelach ekranu (absolutne).

    Returns:
        Oczyszczony tekst zawierający cyfry, kropki i znaki +-/.
        Zwraca pusty string, gdy czytanie nie powiedzie się.
    """
    try:
        from vision import _mss_grab
        import cv2

        # Pobierz klatkę z ekranu
        rgb = _mss_grab(x1, y1, x2, y2)
        if rgb is None or rgb.size == 0:
            return ""

        # EasyOCR lubi format BGR (OpenCV)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

        # Zwiększ rozdzielczość – kamienie mają tylko 57 px wysokości,
        # powiększenie 3x znacznie poprawia dokładność CRNN.
        h, w = bgr.shape[:2]
        bgr_resized = cv2.resize(bgr, (w * 3, h * 3), interpolation=cv2.INTER_CUBIC)

        # Pobierz readera (singleton)
        reader = _get_easyocr_reader()

        # Odczytaj tekst – detail=0 zwraca tylko tekst bez bbox/confidence
        result = reader.readtext(bgr_resized, detail=0)

        # Normalizacja wyniku do listy tekstów.
        if isinstance(result, str):
            texts = [result]
        elif isinstance(result, list) and result and isinstance(result[0], str):
            texts = result
        else:
            # niektóre wersje zwracają listę krotek (bbox, text, conf)
            texts = [t[1] if isinstance(t, (list, tuple)) else str(t) for t in result]

        # Filtruj wyniki: zostawiamy te zawierające cyfry, kropki, znaki +-.
        # Kamienie wyglądają np. "2.57K", "12.3", "+5.2" itp.
        numeric_whitelist = set("0123456789.+- ")
        best = ""
        best_len = -1
        for txt in texts:
            cleaned = "".join(ch for ch in txt if ch in numeric_whitelist)
            # Musi zawierać przynajmniej jedną cyfrę
            if any(c.isdigit() for c in cleaned) and len(cleaned) > best_len:
                best = cleaned
                best_len = len(cleaned)

        # Ostatnia ochrona: jeśli nic nie znaleziono, zwróć najdłuższy tekst
        if not best and texts:
            best = max(texts, key=len)

        return best.strip() if best else ""
    except Exception:
        return ""
# EasyOCR-based shard reader — replaces Tesseract for reading shard values.
# SHARD_BOX = (1757, 45, 1885, 90) o rozmiarze 128×45 px na górze ekranu.
# EasyOCR radzi sobie z różnymi czcionkami lepiej niż sztywne szablony Tesseracta,
# a detector=True sam wyszukuje tekst w cropsie (ważne przy małych, brudnych cropsach).
_easyocr_shard_reader: object | None = None


def _get_easyocr_shard_reader() -> object:
    """Lazy-init singleton EasyOCR reader na CPU (detector=True, bez CRAFT)."""
    global _easyocr_shard_reader
    if _easyocr_shard_reader is None:
        import easyocr

        _easyocr_shard_reader = easyocr.Reader(
            ["en"], gpu=False, detector=True, quantize=False, verbose=False
        )
    return _easyocr_reader


def read_shards_easyocr(x1: int, y1: int, x2: int, y2: int) -> str:
    """Czyta wartość shardów za pomocą EasyOCR zamiast Tesseracta.

    Args:
        x1, y1, x2, y2: Współrzędne boxu w pixelach ekranu (absolutne).

    Returns:
        Oczyszczony tekst zawierający cyfry.
        Zwraca pusty string, gdy czytanie nie powiedzie się.
    """
    try:
        from vision import _mss_grab
        import cv2

        # Pobierz klatkę z ekranu
        rgb = _mss_grab(x1, y1, x2, y2)
        if rgb is None or rgb.size == 0:
            return ""

        # EasyOCR lubi format BGR (OpenCV)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

        # Zwiększ rozdzielczość – shardy mają tylko 45 px wysokości,
        # powiększenie 3x znacznie poprawia dokładność CRNN.
        h, w = bgr.shape[:2]
        bgr_resized = cv2.resize(bgr, (w * 3, h * 3), interpolation=cv2.INTER_CUBIC)

        # Pobierz readera (singleton)
        reader = _get_easyocr_shard_reader()

        # Odczytaj tekst – detail=0 zwraca tylko tekst bez bbox/confidence
        result = reader.readtext(bgr_resized, detail=0)

        # Normalizacja wyniku do listy tekstów.
        if isinstance(result, str):
            texts = [result]
        elif isinstance(result, list) and result and isinstance(result[0], str):
            texts = result
        else:
            # niektóre wersje zwracają listę krotek (bbox, text, conf)
            texts = [t[1] if isinstance(t, (list, tuple)) else str(t) for t in result]

        # Filtruj wyniki: zostawiamy te zawierające cyfry.
        # Shardy to liczby (np. 4000, 5.5K itp.).
        numeric_whitelist = set("0123456789. ")
        best = ""
        best_len = -1
        for txt in texts:
            cleaned = "".join(ch for ch in txt if ch in numeric_whitelist)
            # Musi zawierać przynajmniej jedną cyfrę
            if any(c.isdigit() for c in cleaned) and len(cleaned) > best_len:
                best = cleaned
                best_len = len(cleaned)

        # Ostatnia ochrona: jeśli nic nie znaleziono, zwróć najdłuższy tekst
        if not best and texts:
            best = max(texts, key=len)

        return best.strip() if best else ""
    except Exception:
        return ""
