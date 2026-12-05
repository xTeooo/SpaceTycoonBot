# Top-left HUD. One tkinter window, on the main thread, above the game.
# Disable overlays hides it. Debug overlay is the second panel under it.
import threading
import tkinter as tk

_lock = threading.Lock()
_state = {
    "status": "WAITING",
    "goal": "Press Start",
    "stone": "",
    "shards": "",
    "debug": ["waiting for Start"],
    "recorder_active": False,
    "recorder_header": "",
    "recorder_goal": "",
    "recorder_hint": "",
    "stamp": False,
}
_ready = threading.Event()


def set_overlay(goal=None, stone=None, shards=None, status=None, **_ignored):
    with _lock:
        if status is not None:
            _state["status"] = str(status)
        if goal is not None:
            _state["goal"] = str(goal)
        if stone is not None:
            _state["stone"] = "" if stone is None else str(stone)
        if shards is not None:
            _state["shards"] = "" if shards is None else str(shards)


def set_debug_lines(lines):
    with _lock:
        _state["debug"] = [str(x) for x in (lines or []) if str(x).strip()][:16]


def set_recorder_overlay(active=None, header=None, goal=None, hint=None):
    with _lock:
        if active is not None:
            _state["recorder_active"] = bool(active)
        if header is not None:
            _state["recorder_header"] = str(header or "")
        if goal is not None:
            _state["recorder_goal"] = str(goal or "")
        if hint is not None:
            _state["recorder_hint"] = str(hint or "")


def set_stamp_overlay(active, goal="", hint="", body=""):
    with _lock:
        _state["stamp"] = bool(active)
    if active:
        set_recorder_overlay(active=True, header="ROUTE", goal=str(goal or ""), hint=str(hint or body or ""))
    else:
        set_recorder_overlay(active=False, header="", goal="", hint="")


def stamp_overlay_held():
    with _lock:
        return bool(_state["stamp"])


def notify_macro_end(name: str = ""):
    return None


def _flag(name: str, default: bool) -> bool:
    try:
        import config
        value = getattr(config, name, default)
    except Exception:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _hwnd(window):
    import ctypes
    return ctypes.windll.user32, int(window.frame(), 16)


def _apply_clickthrough(window):
    """Stay above the game, but never take the mouse or the focus.
    Manual strength clicks the upgrade window. A normal topmost window eats those clicks."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, hwnd = _hwnd(window)
        # layered + click-through + tool window + no activate
        need = 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000
        style = user32.GetWindowLongW(hwnd, -20)
        if (style & need) == need:
            return
        user32.SetWindowLongW(hwnd, -20, style | need)
        # NOACTIVATE, no move, no size. Do not use SWP_SHOWWINDOW — that focuses the window.
        user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010 | 0x0020)
        user32.SetLayeredWindowAttributes(hwnd, 0, 230, 0x00000002)
        user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
    except Exception:
        pass


class _Hud:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("ST overlay")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#070b16")
        self.root.geometry("320x150+16+16")
        self.status = tk.Label(
            self.root, text="", justify="left", anchor="nw", bg="#070b16", fg="#e7ecf7",
            font=("Consolas", 12), padx=12, pady=10,
        )
        self.status.pack(fill="both", expand=True)
        self.debug = tk.Toplevel(self.root)
        self.debug.title("ST debug")
        self.debug.overrideredirect(True)
        self.debug.attributes("-topmost", True)
        self.debug.configure(bg="#10182a")
        self.debug.geometry("360x220+16+176")
        self.debug_label = tk.Label(
            self.debug, text="", justify="left", anchor="nw", bg="#10182a", fg="#d5e4ff",
            font=("Consolas", 10), padx=12, pady=8,
        )
        self.debug_label.pack(fill="both", expand=True)
        self._root_shown = False
        self._debug_shown = False
        self._logged = None
        self.root.withdraw()
        self.debug.withdraw()
        self.root.after(200, self._tick)

    def _hide(self, window, shown_attr):
        if not getattr(self, shown_attr):
            return
        setattr(self, shown_attr, False)
        try:
            window.withdraw()
        except Exception:
            pass

    def _show(self, window, shown_attr):
        if getattr(self, shown_attr):
            return
        setattr(self, shown_attr, True)
        try:
            window.deiconify()
        except Exception:
            pass
        _apply_clickthrough(window)
        window.after(50, lambda w=window: _apply_clickthrough(w))

    def _tick(self):
        disabled = _flag("DISABLE_OVERLAYS", False)
        debug_on = _flag("DEBUG_OVERLAY", True) and not disabled
        mode = "off" if disabled else ("status+debug" if debug_on else "status")
        if mode != self._logged:
            self._logged = mode
            try:
                from logger import get_logger
                if disabled:
                    get_logger().info("[OVERLAY] both overlays hidden")
                else:
                    get_logger().info("[OVERLAY] status on  debug %s", "on" if debug_on else "off")
            except Exception:
                pass
        if disabled:
            self._hide(self.root, "_root_shown")
            self._hide(self.debug, "_debug_shown")
            self.root.after(200, self._tick)
            return
        self._show(self.root, "_root_shown")
        with _lock:
            snap = dict(_state)
            lines = list(_state["debug"])
        if snap["recorder_active"]:
            text = "\n".join([
                snap["recorder_header"] or "RECORDER",
                snap["recorder_goal"] or "",
                snap["recorder_hint"] or "",
            ]).strip()
        else:
            rows = [str(snap["status"] or "WAITING"), str(snap["goal"] or "")]
            if snap["stone"]:
                rows.append("stone   " + snap["stone"])
            if snap["shards"]:
                rows.append("shards  " + snap["shards"])
            text = "\n".join(rows)
        self.status.configure(text=text)
        _apply_clickthrough(self.root)
        if debug_on and lines:
            self.debug_label.configure(text="DEBUG\n" + "\n".join(lines))
            self._show(self.debug, "_debug_shown")
            _apply_clickthrough(self.debug)
        else:
            self._hide(self.debug, "_debug_shown")
        self.root.after(200, self._tick)

    def run(self):
        self.root.mainloop()


def run_overlay_mainloop():
    from logger import get_logger
    log = get_logger()
    if _flag("DISABLE_OVERLAYS", False):
        log.info("[OVERLAY] disabled in config — window stays hidden until you turn it back on")
    else:
        log.info("[OVERLAY] status on  debug %s  (click-through, no focus)", "on" if _flag("DEBUG_OVERLAY", True) else "off")
    try:
        hud = _Hud()
        _ready.set()
        hud.run()
    except Exception as exc:
        log.warning(f"[OVERLAY] failed: {exc}")
        _ready.set()
