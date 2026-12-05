# Start / stop. F9 has to cut the bot off during a macro, a menu, or a held click.
import threading
import time

_lock = threading.Lock()
_running = False
_clock = None
_engine = None
_hooks = []


def is_running() -> bool:
    _poll_stop_key()
    with _lock:
        return _running


def _stop_vk() -> int:
    name = _binding("BOT_STOP_BINDING", "F9")
    if len(name) >= 2 and name[0] == "F" and name[1:].isdigit():
        n = int(name[1:])
        if 1 <= n <= 24:
            return 0x70 + n - 1
    return 0x78


_stop_held = False


def _poll_stop_key() -> None:
    """F9 still cuts the bot off if the keyboard hook has died."""
    global _stop_held
    try:
        import ctypes
        down = bool(ctypes.windll.user32.GetAsyncKeyState(_stop_vk()) & 0x8000)
    except Exception:
        return
    if down and not _stop_held:
        _stop_held = True
        with _lock:
            running = _running
        if not running:
            try:
                import modules_roller
                running = modules_roller.is_rolling()
            except Exception:
                pass
        if running:
            stop()
    elif not down:
        _stop_held = False


def begin_clock() -> None:
    global _clock
    with _lock:
        if _running and _clock is None:
            _clock = time.perf_counter()


def finish_prestige(shards: float) -> dict | None:
    """Close the clock and start the next one. Nothing is saved if F9 already fired."""
    global _clock
    with _lock:
        if not _running or _clock is None:
            return None
        seconds = max(0.0, time.perf_counter() - _clock)
        _clock = time.perf_counter()
    import runs
    return runs.add(seconds, float(shards or 0))


def track_engine(engine) -> None:
    global _engine
    with _lock:
        _engine = engine


def clear_engine(engine) -> None:
    global _engine
    with _lock:
        if _engine is engine:
            _engine = None


def sleep(seconds: float) -> bool:
    """Wait, but wake up as soon as Stop is pressed. False means stop."""
    end = time.perf_counter() + max(0.0, seconds)
    while time.perf_counter() < end:
        if not is_running():
            return False
        time.sleep(min(0.05, end - time.perf_counter()))
    return is_running()


def _release_inputs() -> None:
    try:
        import actions
        actions.left_up()
    except Exception:
        pass
    try:
        from macro_engine.playback import _release_all_keys
        _release_all_keys()
    except Exception:
        pass


def start() -> None:
    global _running, _clock
    try:
        import modules_roller
        if modules_roller.is_rolling():
            modules_roller.stop_rolling()
    except Exception:
        pass
    with _lock:
        _running = True
        _clock = time.perf_counter()
    import dashboard
    dashboard.update_state(running=True, status="Running")
    from logger import get_logger
    get_logger().info("[ST] Start")


def stop() -> None:
    """Immediate. Releases the mouse and keys before the loop notices."""
    global _running, _clock, _engine
    with _lock:
        was = _running
        _running = False
        _clock = None
        engine = _engine
    if engine is not None:
        try:
            engine.stop()
        except Exception:
            pass
    _release_inputs()
    try:
        import modules_roller
        if modules_roller.is_rolling():
            modules_roller.stop_rolling()
    except Exception:
        pass
    if not was:
        return
    import dashboard
    dashboard.update_state(running=False, status="Stopped")
    from logger import get_logger
    get_logger().info("[ST] Stop")


def _binding(name: str, default: str) -> str:
    import config
    value = str(getattr(config, name, "") or config._cfg.get(name, default) or default)
    return value.strip().upper() or default


def install_hotkeys() -> None:
    global _hooks
    try:
        import keyboard
    except Exception as exc:
        from logger import get_logger
        get_logger().warning(f"[ST] hotkeys unavailable: {exc}")
        return
    for hook in _hooks:
        try:
            keyboard.remove_hotkey(hook)
        except Exception:
            pass
    _hooks = []
    start_key = _binding("BOT_START_BINDING", "F8")
    stop_key = _binding("BOT_STOP_BINDING", "F9")
    try:
        _hooks.append(keyboard.add_hotkey(start_key, start, suppress=False))
        _hooks.append(keyboard.add_hotkey(stop_key, stop, suppress=False))
    except Exception as exc:
        from logger import get_logger
        get_logger().warning(f"[ST] could not bind {start_key}/{stop_key}: {exc}")
        return
    from logger import get_logger
    get_logger().info(f"[ST] {start_key} start  {stop_key} stop")
