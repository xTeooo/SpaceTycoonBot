"""One key hold for the macro editor.

Arm, press the pick key, then hold one other key. The first key down
starts the timer. Releasing it ends the capture. That key is not
swallowed, so the game still walks. The pick key is swallowed.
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
        WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP,
        HOOKPROC, KBDLLHOOKSTRUCT, MSG,
        _GetMessageW, _PostThreadMessageW, WM_QUIT,
        _GetCurrentThreadId, _GetModuleHandleW,
        _SetWindowsHookExW, _CallNextHookEx, _UnhookWindowsHookEx,
        _TranslateMessage, _DispatchMessageW,
    )
except ImportError:
    from macro_engine.playback import (
        HC_ACTION, LLKHF_INJECTED,
        WH_KEYBOARD_LL,
        WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP,
        HOOKPROC, KBDLLHOOKSTRUCT, MSG,
        _GetMessageW, _PostThreadMessageW, WM_QUIT,
        _GetCurrentThreadId, _GetModuleHandleW,
        _SetWindowsHookExW, _CallNextHookEx, _UnhookWindowsHookEx,
        _TranslateMessage, _DispatchMessageW,
    )


class KeySeqPicker:
    def __init__(self):
        self._thread = None
        self._thread_id = None
        self._stopped = threading.Event()
        self._stopped.set()
        self._arm_vk = 0
        self._on_result = None
        self.phase = "idle"
        self._held_vk = 0
        self._t0 = 0.0

    @property
    def running(self) -> bool:
        return self._thread is not None and not self._stopped.is_set()

    def start(self, arm_vk: int, on_result) -> bool:
        arm_vk = int(arm_vk or 0)
        self.stop()
        if not arm_vk:
            return False
        self._arm_vk = arm_vk
        self._on_result = on_result
        self.phase = "wait"
        self._held_vk = 0
        self._stopped.clear()
        self._thread = threading.Thread(target=self._listener, daemon=True, name="key-seq-pick")
        self._thread.start()
        return True

    def stop(self, timeout: float = 1.0) -> None:
        if self._thread is None:
            self.phase = "idle"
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
        if self.phase != "done":
            self.phase = "idle"

    def _finish(self, vk: int) -> None:
        ms = int((time.perf_counter() - self._t0) * 1000)
        if ms < 1:
            ms = 1
        self.phase = "done"
        cb = self._on_result
        log.info("[KeySeq] %s held %sms", hex(int(vk)), ms)
        if cb:
            try:
                cb(int(vk), ms)
            except Exception as exc:
                log.error("[KeySeq] callback failed: %s", exc)
        tid = self._thread_id
        if tid:
            try:
                _PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass

    def _on_key(self, vk: int, is_down: bool, is_up: bool) -> bool:
        """Return True to swallow the event."""
        phase = self.phase
        if phase == "wait":
            if vk == self._arm_vk and is_down:
                self.phase = "arm_down"
                return True
            return False
        if phase == "arm_down":
            if vk == self._arm_vk and is_up:
                self.phase = "listen"
                return True
            if vk == self._arm_vk:
                return True
            return False
        if phase == "listen":
            if is_down and vk != self._arm_vk:
                self._held_vk = vk
                self._t0 = time.perf_counter()
                self.phase = "hold"
            return False
        if phase == "hold":
            if vk == self._held_vk and is_up:
                self._finish(vk)
            return False
        return False

    def _listener(self) -> None:
        keyboard_hook = None
        keyboard_cb = None
        try:
            self._thread_id = int(_GetCurrentThreadId())
            module_handle = _GetModuleHandleW(None)

            def keyboard_proc(n_code, w_param, l_param):
                if n_code == HC_ACTION and self.phase != "done":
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
                log.warning("[KeySeq] keyboard hook failed")
                self.phase = "idle"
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
            self._thread_id = None
            self._stopped.set()
