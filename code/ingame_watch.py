# Once a second, while the bot is in the world: is the in-game image still there?
# Menus cover the HUD, so the check waits those out and does not share a grab with OCR.
import os
import threading
import time

_lock = threading.Lock()
_menu = False
_fr = False
_logged_missing = False
_logged_nobox = False


def set_menu(on: bool) -> None:
    """True while a menu covers the HUD. Those seconds are not misses."""
    global _menu
    with _lock:
        _menu = bool(on)


def menu_open() -> bool:
    with _lock:
        return _menu or _fr


def _set_fr(on: bool) -> None:
    global _fr
    with _lock:
        _fr = on


def _screen():
    try:
        import ctypes
        user = ctypes.windll.user32
        return int(user.GetSystemMetrics(0) or 1920), int(user.GetSystemMetrics(1) or 1080)
    except Exception:
        return 1920, 1080


def _image_path() -> str:
    import config
    raw = str(getattr(config, "GAME_DETECT_IMAGE", "") or config._cfg.get("GAME_DETECT_IMAGE", "") or "").strip()
    if not raw:
        return ""
    if os.path.isabs(raw):
        return raw
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.normpath(os.path.join(root, raw.replace("/", os.sep)))


def seen() -> bool | None:
    """True / False, or None when there is nothing to check yet."""
    global _logged_missing, _logged_nobox
    from logger import get_logger
    path = _image_path()
    if not path or not os.path.isfile(path):
        if not _logged_missing:
            _logged_missing = True
            get_logger().info("[IN_GAME] no in-game image yet — check is off until one is picked")
        return None
    _logged_missing = False
    try:
        from macro_engine.image_meta import read_meta
        meta = read_meta(path) or {}
        box = meta.get("box")
        if not box or len(box) != 4:
            if not _logged_nobox:
                _logged_nobox = True
                get_logger().info("[IN_GAME] image has no pick box, not checking")
            return None
        _logged_nobox = False
        screen = meta.get("screen") or [1920, 1080]
        mw = float(screen[0] or 1920)
        mh = float(screen[1] or 1080)
        sw, sh = _screen()
        sx, sy = sw / mw, sh / mh
        x1, y1, x2, y2 = (int(round(float(v))) for v in box)
        x1, x2 = int(round(x1 * sx)), int(round(x2 * sx))
        y1, y2 = int(round(y1 * sy)), int(round(y2 * sy))
        import vision
        live = vision._mss_grab(x1, y1, x2, y2)
    except Exception as exc:
        get_logger().info(f"[IN_GAME] read failed: {exc}")
        return None
    try:
        from PIL import Image
        import numpy as np
        with Image.open(path) as im:
            tpl = np.array(im.convert("RGB"))
        if tpl.shape[1] != live.shape[1] or tpl.shape[0] != live.shape[0]:
            im = Image.fromarray(tpl).resize((live.shape[1], live.shape[0]))
            tpl = np.array(im)
        diff = float(np.mean(np.abs(live.astype("float32") - tpl.astype("float32")))) / 255.0 * 100.0
    except Exception as exc:
        get_logger().info(f"[IN_GAME] compare failed: {exc}")
        return None
    import config
    tol = float(getattr(config, "GAME_DETECT_DIFF", 5) or 5)
    ok = diff <= tol
    if not ok:
        get_logger().info(f"[IN_GAME] diff={diff:.1f}% tol={tol:.1f}% box=({x1},{y1},{x2},{y2})")
    return ok


def _kick(reason: str) -> None:
    """Not in the match. Stop. Force restart is not used."""
    from logger import get_logger
    import control
    get_logger().warning(f"[IN_GAME] missing 3 times — stopping ({reason})")
    control.stop()


def loop() -> None:
    from logger import get_logger
    import control
    log = get_logger()
    log.info("[IN_GAME] watcher every 1s, 3 misses then stop")
    misses = 0
    while True:
        time.sleep(1.0)
        if not control.is_running() or menu_open():
            misses = 0
            continue
        ok = seen()
        if ok is None:
            misses = 0
            continue
        if ok:
            if misses:
                log.info("[IN_GAME] image back")
            misses = 0
            continue
        misses += 1
        log.info(f"[IN_GAME] not seen {misses}/3")
        if misses >= 3:
            misses = 0
            _kick("in-game image not seen")
