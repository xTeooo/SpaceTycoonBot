# Clicks and keys. Same SendInput path the recorder plays macros with.
import time

_VK = {
    "F2": 0x71, "F4": 0x73, "F5": 0x74, "F6": 0x75, "F8": 0x77, "F9": 0x78,
    "1": 0x31, "2": 0x32, "I": 0x49, "F": 0x46, "W": 0x57, "A": 0x41,
    "S": 0x53, "D": 0x44, "SPACE": 0x20, "SHIFT": 0xA0, "CTRL": 0xA2, "L": 0x4C,
}


def vk_of(name: str) -> int:
    key = (name or "2").strip().upper().replace("-", "")
    if key in _VK:
        return _VK[key]
    if len(key) == 1 and "A" <= key <= "Z":
        return ord(key)
    if len(key) == 1 and key.isdigit():
        return ord(key)
    return 0x32


def _io():
    from macro_engine import playback as pb
    return pb


def move(x: int, y: int) -> None:
    try:
        _io()._mouse_move_abs(int(x), int(y))
    except Exception:
        pass


def left_down() -> None:
    try:
        pb = _io()
        pb._send_input(pb._make_mouse(pb.MOUSEEVENTF_LEFTDOWN))
    except Exception:
        pass


def left_up() -> None:
    try:
        pb = _io()
        pb._send_input(pb._make_mouse(pb.MOUSEEVENTF_LEFTUP))
    except Exception:
        pass


def right_click() -> None:
    try:
        pb = _io()
        pb._send_input(pb._make_mouse(pb.MOUSEEVENTF_RIGHTDOWN))
        time.sleep(0.03)
        pb._send_input(pb._make_mouse(pb.MOUSEEVENTF_RIGHTUP))
    except Exception:
        pass


def left_click(hold_ms: int = 30) -> None:
    left_down()
    time.sleep(max(0.015, hold_ms / 1000.0))
    left_up()


def tap_key(name: str) -> None:
    try:
        pb = _io()
        vk = vk_of(name)
        pb._send_input(pb._make_key(vk, False))
        time.sleep(0.03)
        pb._send_input(pb._make_key(vk, True))
    except Exception:
        pass


def click_at(x: int, y: int, hold_ms: int = 30) -> None:
    move(x, y)
    time.sleep(0.05)
    left_click(hold_ms)


def pace(seconds: float) -> None:
    """Short waits the same way the macro player does.

    time.sleep(5ms) on a background process gets quantized, and Fortnite
    then holds the clicks and applies the whole queue in one burst.
    """
    seconds = float(seconds or 0)
    if seconds <= 0:
        return
    deadline = time.perf_counter() + seconds
    if seconds > 0.02:
        time.sleep(max(0.0, seconds - 0.002))
    while time.perf_counter() < deadline:
        time.sleep(0)


_boosted = False


def _boost():
    global _boosted
    if _boosted:
        return
    try:
        from macro_engine.macro_runner import _boost_playback_timing
        _boost_playback_timing()
        _boosted = True
    except Exception:
        pass


def click_fast(x: int, y: int, hold_ms: int = 15) -> None:
    """Same down / hold / up the recorder plays. Menu clicks keep the 50ms settle."""
    _boost()
    move(int(x), int(y))
    hold = max(0.001, int(hold_ms) / 1000.0)
    try:
        from macro_engine.macro_runner import (
            MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, _send_mouse_event,
        )
        _send_mouse_event(MOUSEEVENTF_LEFTDOWN)
        pace(hold)
        _send_mouse_event(MOUSEEVENTF_LEFTUP)
    except Exception:
        left_down()
        pace(hold)
        left_up()
