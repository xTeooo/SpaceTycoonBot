"""In-game route stamp for the macro editor.

While armed, three keys are swallowed so the game never sees them:

  hold 1  — scaled mouse look, saved on release
  tap 2   — the next W hold is saved (down, delay, up)
  tap 3   — drop the hit snippet and start the next segment

W itself is not swallowed. 1 and 2 can be used as many times as needed
before 3.
"""
import ctypes
import logging
import threading
import time

log = logging.getLogger(__name__)

try:
    from .playback import (
        HC_ACTION, LLKHF_INJECTED,
        WH_KEYBOARD_LL,
        WM_INPUT, WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP,
        RIDEV_INPUTSINK, HID_USAGE_PAGE_GENERIC, HID_USAGE_GENERIC_MOUSE,
        RAWINPUTDEVICE, WNDCLASSW, WNDPROC, HOOKPROC, KBDLLHOOKSTRUCT, MSG,
        _GetMessageW, _PostThreadMessageW, WM_QUIT,
        _GetCurrentThreadId, _GetModuleHandleW,
        _SetWindowsHookExW, _CallNextHookEx, _UnhookWindowsHookEx,
        _RegisterClassW, _CreateWindowExW, _DefWindowProcW, _DestroyWindow,
        _RegisterRawInputDevices, _raw_mouse_delta,
        _TranslateMessage, _DispatchMessageW,
    )
    from .smooth_move import _raw_input_is_injected
except ImportError:
    from macro_engine.playback import (
        HC_ACTION, LLKHF_INJECTED,
        WH_KEYBOARD_LL,
        WM_INPUT, WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP,
        RIDEV_INPUTSINK, HID_USAGE_PAGE_GENERIC, HID_USAGE_GENERIC_MOUSE,
        RAWINPUTDEVICE, WNDCLASSW, WNDPROC, HOOKPROC, KBDLLHOOKSTRUCT, MSG,
        _GetMessageW, _PostThreadMessageW, WM_QUIT,
        _GetCurrentThreadId, _GetModuleHandleW,
        _SetWindowsHookExW, _CallNextHookEx, _UnhookWindowsHookEx,
        _RegisterClassW, _CreateWindowExW, _DefWindowProcW, _DestroyWindow,
        _RegisterRawInputDevices, _raw_mouse_delta,
        _TranslateMessage, _DispatchMessageW,
    )
    from macro_engine.smooth_move import _raw_input_is_injected

VK_1 = 0x31
VK_2 = 0x32
VK_3 = 0x33
VK_V = 0x56
VK_W = 0x57


class RouteStamp:
    def __init__(self):
        self._thread = None
        self._thread_id = None
        self._stopped = threading.Event()
        self._stopped.set()
        self._on_event = None
        self._on_phase = None
        self.phase = "off"
        self._tracking = False
        self._dx = 0.0
        self._dy = 0.0
        self._t0 = 0.0
        self._steps = []
        self._held = set()
        self._on_live = None
        self._live_at = 0.0

    @property
    def running(self) -> bool:
        return self._thread is not None and not self._stopped.is_set()

    def start(self, on_event, on_phase, on_live=None) -> bool:
        self.stop()
        self._on_event = on_event
        self._on_phase = on_phase
        self._on_live = on_live
        self.phase = "idle"
        self._tracking = False
        self._steps = []
        self._held = set()
        self._dx = 0.0
        self._dy = 0.0
        self._live_at = 0.0
        self._stopped.clear()
        self._thread = threading.Thread(target=self._listener, daemon=True, name="route-stamp")
        self._thread.start()
        return True

    def stop(self, timeout: float = 1.0) -> None:
        if self._thread is None:
            self.phase = "off"
            return
        tid = self._thread_id
        if tid:
            try:
                _PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        self._stopped.wait(timeout=timeout)
        self._thread = None
        self._thread_id = None
        self._tracking = False
        self.phase = "off"

    def _phase(self, phase: str) -> None:
        self.phase = phase
        cb = self._on_phase
        if cb:
            try:
                cb(phase)
            except Exception as exc:
                log.error("[Route] phase callback failed: %s", exc)
        self._touch(True)

    def _emit(self, ev: dict) -> None:
        cb = self._on_event
        if not cb:
            return
        try:
            cb(dict(ev))
        except Exception as exc:
            log.error("[Route] event callback failed: %s", exc)

    def _finish_aim(self) -> None:
        self._tracking = False
        x = int(round(self._dx))
        y = int(round(self._dy))
        self._dx = 0.0
        self._dy = 0.0
        self._phase("idle")
        log.info("[Route] aim (%s, %s)", x, y)
        self._emit({"op": "aim", "x": x, "y": y})

    def _mark(self, vk: int, down: bool) -> None:
        now = time.perf_counter()
        ms = int((now - self._t0) * 1000)
        if ms < 0:
            ms = 0
        self._t0 = now
        self._steps.append({"vk": int(vk), "down": bool(down), "ms": ms})
        self._touch(True)

    def _touch(self, force: bool = False) -> None:
        now = time.perf_counter()
        if not force and (now - self._live_at) < 0.08:
            return
        self._live_at = now
        cb = self._on_live
        if not cb:
            return
        tail = 0
        if self.phase == "seq" and self._steps:
            tail = int((now - self._t0) * 1000)
            if tail < 0:
                tail = 0
        try:
            cb({
                "phase": self.phase,
                "x": int(round(self._dx)),
                "y": int(round(self._dy)),
                "steps": [dict(s) for s in self._steps],
                "tail": tail,
            })
        except Exception as exc:
            log.error("[Route] live callback failed: %s", exc)

    def _finish_seq(self) -> None:
        if self._steps:
            tail = int((time.perf_counter() - self._t0) * 1000)
            if tail >= 40 and not self._held:
                self._steps.append({"vk": 0, "down": False, "ms": tail})
                self._t0 = time.perf_counter()
        for vk in list(self._held):
            self._mark(vk, False)
        steps = []
        saw = False
        for step in self._steps:
            item = dict(step)
            if not saw and item.get("vk"):
                item["ms"] = 0
                saw = True
            steps.append(item)
        self._steps = []
        self._held = set()
        self._phase("idle")
        if not saw:
            return
        log.info("[Route] sequence %s steps", len(steps))
        self._emit({"op": "seq", "steps": steps})

    def _on_key(self, vk: int, is_down: bool, is_up: bool) -> bool:
        if vk == VK_1:
            if is_down and self.phase != "aim":
                if self.phase == "seq":
                    self._finish_seq()
                self._dx = 0.0
                self._dy = 0.0
                self._tracking = True
                self._phase("aim")
            elif is_up and self.phase == "aim":
                self._finish_aim()
            return True
        if vk == VK_2:
            if is_down and self.phase != "seq":
                if self.phase == "aim":
                    self._tracking = False
                    self._dx = 0.0
                    self._dy = 0.0
                self._steps = []
                self._held = set()
                self._t0 = time.perf_counter()
                self._phase("seq")
            elif is_up and self.phase == "seq":
                self._finish_seq()
            return True
        if vk == VK_3:
            if is_down:
                if self.phase == "seq":
                    self._finish_seq()
                elif self.phase == "aim":
                    self._tracking = False
                    self._dx = 0.0
                    self._dy = 0.0
                self._phase("idle")
                log.info("[Route] hit")
                self._emit({"op": "hit"})
            return True
        if vk == VK_V:
            if is_down:
                if self.phase == "seq":
                    self._finish_seq()
                elif self.phase == "aim":
                    self._finish_aim()
                self._phase("idle")
                log.info("[Route] center rock")
                self._emit({"op": "center", "target": "rock"})
            return True
        if self.phase == "seq" and vk not in (VK_1, VK_2, VK_3, VK_V):
            if is_down and vk not in self._held:
                self._held.add(vk)
                self._mark(vk, True)
            elif is_up and vk in self._held:
                self._held.discard(vk)
                self._mark(vk, False)
            return False
        return False

    def _feed(self, dx: float, dy: float) -> None:
        if self._tracking:
            self._dx += dx
            self._dy += dy
            self._touch()

    def _listener(self) -> None:
        keyboard_hook = None
        keyboard_cb = None
        raw_hwnd = None
        raw_cb = None
        raw_class_name = None
        try:
            self._thread_id = int(_GetCurrentThreadId())
            module_handle = _GetModuleHandleW(None)

            def raw_wnd_proc(hwnd, msg, w_param, l_param):
                if msg == WM_INPUT and self._tracking:
                    if not _raw_input_is_injected(l_param):
                        try:
                            dx, dy = _raw_mouse_delta(l_param)
                        except Exception:
                            dx, dy = 0, 0
                        if dx or dy:
                            self._feed(dx, dy)
                    return 0
                return _DefWindowProcW(hwnd, msg, w_param, l_param)

            class_name = f"RouteStampRaw_{self._thread_id}_{id(self)}"
            raw_cb = WNDPROC(raw_wnd_proc)
            wnd_class = WNDCLASSW()
            wnd_class.lpfnWndProc = raw_cb
            wnd_class.hInstance = module_handle
            wnd_class.lpszClassName = class_name
            if _RegisterClassW(ctypes.byref(wnd_class)):
                raw_class_name = class_name
                raw_hwnd = _CreateWindowExW(
                    0, class_name, class_name, 0,
                    0, 0, 0, 0, None, None, module_handle, None,
                )
                if raw_hwnd:
                    rid = RAWINPUTDEVICE(
                        HID_USAGE_PAGE_GENERIC,
                        HID_USAGE_GENERIC_MOUSE,
                        RIDEV_INPUTSINK,
                        raw_hwnd,
                    )
                    _RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(RAWINPUTDEVICE))

            def keyboard_proc(n_code, w_param, l_param):
                if n_code == HC_ACTION and self.phase != "off":
                    info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    if not bool(info.flags & LLKHF_INJECTED):
                        vk = int(info.vkCode)
                        is_down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                        is_up = w_param in (WM_KEYUP, WM_SYSKEYUP)
                        try:
                            swallow = self._on_key(vk, is_down, is_up)
                        except Exception:
                            swallow = False
                        if swallow:
                            return 1
                return _CallNextHookEx(None, n_code, w_param, l_param)

            keyboard_cb = HOOKPROC(keyboard_proc)
            keyboard_hook = _SetWindowsHookExW(WH_KEYBOARD_LL, keyboard_cb, module_handle, 0)
            if not keyboard_hook:
                log.warning("[Route] keyboard hook failed")
                self.phase = "off"
                return
            msg = MSG()
            while True:
                ret = _GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret in (0, -1):
                    break
                _TranslateMessage(ctypes.byref(msg))
                _DispatchMessageW(ctypes.byref(msg))
        finally:
            if keyboard_hook:
                try:
                    _UnhookWindowsHookEx(keyboard_hook)
                except Exception:
                    pass
            if raw_hwnd:
                try:
                    _DestroyWindow(raw_hwnd)
                except Exception:
                    pass
            if raw_class_name:
                try:
                    ctypes.windll.user32.UnregisterClassW(raw_class_name, module_handle)
                except Exception:
                    pass
            self._thread_id = None
            self._tracking = False
            self._stopped.set()
