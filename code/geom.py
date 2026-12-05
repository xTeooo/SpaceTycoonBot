# 1920x1080 authoring frame -> the Fortnite window (or the primary screen).
import ctypes


def _window_frame():
    if not hasattr(ctypes, "windll"):
        return None
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _enum(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value or ""
        if "fortnite" in title.lower():
            found.append(hwnd)
        return True

    try:
        user32.EnumWindows(_enum, 0)
    except Exception:
        return None
    if not found:
        return None
    hwnd = found[0]
    rect = ctypes.wintypes.RECT()
    if hasattr(user32, "GetClientRect") and user32.GetClientRect(hwnd, ctypes.byref(rect)):
        pt = ctypes.wintypes.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(pt))
        w = int(rect.right - rect.left)
        h = int(rect.bottom - rect.top)
        if w > 200 and h > 200:
            return int(pt.x), int(pt.y), w, h
    return None


def frame() -> tuple[int, int, int, int]:
    boxed = _window_frame()
    if boxed:
        return boxed
    if hasattr(ctypes, "windll"):
        user32 = ctypes.windll.user32
        w = int(user32.GetSystemMetrics(0) or 1920)
        h = int(user32.GetSystemMetrics(1) or 1080)
        return 0, 0, w, h
    return 0, 0, 1920, 1080


def point(x: float, y: float) -> tuple[int, int]:
    ox, oy, w, h = frame()
    return ox + int(round(x * w / 1920)), oy + int(round(y * h / 1080))


def box(x1: float, y1: float, x2: float, y2: float) -> tuple[int, int, int, int]:
    ax, ay = point(x1, y1)
    bx, by = point(x2, y2)
    return ax, ay, bx, by
