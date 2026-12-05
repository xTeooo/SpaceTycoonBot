# Space Tycoon ore / shard text. Not MT2's Qi scale.
# Chart: K e3, M e6, B e9, T e12, then aa e15, ab e18 ... one step of e3 per suffix.
import re

_SINGLE = {"k": 3, "m": 6, "b": 9, "t": 12}
# The ore font's "o" is read as a digit. Only a suffix that already has a letter
# is rewritten, so a real 0 in the number stays a 0.
_TOKEN = re.compile(r"([+-]?\d+(?:[.,]\d+)?)([a-z0]{1,2})?", re.I)


def _clean_suffix(suffix: str) -> str:
    s = (suffix or "").strip().lower()
    if any(ch.isalpha() for ch in s):
        s = s.replace("0", "o")
    return s


def suffix_exp(suffix: str) -> int | None:
    s = _clean_suffix(suffix)
    if not s:
        return 0
    if len(s) == 1:
        return _SINGLE.get(s)
    if len(s) == 2 and s[0].isalpha() and s[1].isalpha():
        index = (ord(s[0]) - ord("a")) * 26 + (ord(s[1]) - ord("a"))
        if index < 0:
            return None
        return 15 + index * 3
    return None


def parse_goal(text: str) -> float | None:
    """A whole shard target: 4000, 1.02B, 252.02T, 5.05e150, or an ore suffix."""
    if text is None:
        return None
    raw = str(text).strip().replace(",", "").replace(" ", "")
    if not raw:
        return None
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?[eE][+-]?\d+", raw):
        try:
            value = float(raw)
        except Exception:
            return None
        if value < 0 or value != value or value == float("inf"):
            return None
        return value
    match = re.fullmatch(r"([+-]?\d+(?:[.,]\d+)?)([a-zA-Z]{0,2})", raw)
    if not match:
        return None
    exp = suffix_exp(match.group(2))
    if exp is None:
        return None
    try:
        value = float(match.group(1).replace(",", ".")) * (10 ** exp)
    except Exception:
        return None
    if value < 0 or value != value or value == float("inf"):
        return None
    return value


def parse_st_number(text: str) -> float | None:
    """First ore-style number in an OCR string. '381af' -> 381e30, '18.0K' -> 18000."""
    if not text:
        return None
    cleaned = text.replace(",", "")
    for match in _TOKEN.finditer(cleaned):
        raw_n, suffix = match.group(1), match.group(2) or ""
        # A lone letter glued to nothing useful is skipped by the regex.
        exp = suffix_exp(suffix)
        if exp is None:
            continue
        try:
            return float(raw_n) * (10 ** exp)
        except Exception:
            continue
    return None
