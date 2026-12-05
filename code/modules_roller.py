# Modules tab automation: EasyOCR reading + slot locking + rerolling.
import difflib
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import actions
import config
import geom
from logger import get_logger

log = get_logger()

# Alphabetical list of all 22 Space Tycoon modules observed in-game.
MODULE_NAMES = (
    "Alien Scavenger",
    "Breaker Training",
    "Celestial Barrage",
    "Colossal Impact",
    "Combat Training",
    "Egg Hunter",
    "Execution Protocol",
    "Feral Bond",
    "Frenzy Fang",
    "Harvest Amplifier",
    "Idle Studies",
    "Key Seeker",
    "Mining Scholar",
    "Overcharged Core",
    "Pack Leader",
    "Pet Mentor",
    "Pet Overdrive",
    "Preemptive Strike",
    "Quest Savant",
    "Stardust Magnet",
    "Thermal Shock",
    "Universal Learner",
)

# 1920x1080 reference geometry for the Modules modal.
# Each slot card is spaced horizontally by 510px.
_SLOT_STEP_X = 510
SLOTS_REF = tuple(
    {
        "slot": i + 1,
        "badge_box": (495 + i * _SLOT_STEP_X, 188, 690 + i * _SLOT_STEP_X, 222),
        "lock_click": (585 + i * _SLOT_STEP_X, 263),
        "quality_box": (235 + i * _SLOT_STEP_X, 242, 460 + i * _SLOT_STEP_X, 282),
        "name_box": (230 + i * _SLOT_STEP_X, 282, 695 + i * _SLOT_STEP_X, 345),
    }
    for i in range(3)
)
REROLL_BOX = (215, 975, 255, 1025)
REROLL_CLICK = (330, 1000)
CLOSE_BOX = (1515, 95, 1555, 128)

_DEFAULT_SLOTS = (
    {"module": "", "min_quality": 89},
    {"module": "", "min_quality": 89},
    {"module": "", "min_quality": 89},
)

_reader_lock = threading.Lock()
_reader = None
_name_cache_lock = threading.Lock()
_name_cache: dict[str, tuple[float, object]] = {}

_state_lock = threading.Lock()
_running = False
_stop_event = threading.Event()
_worker: threading.Thread | None = None
_status = "Idle"
_last_error = ""
_rolls = 0
_live_slots = [
    {"slot": 1, "lock_state": None, "module": None, "quality": None, "raw_name": "", "raw_quality": "", "matched": False},
    {"slot": 2, "lock_state": None, "module": None, "quality": None, "raw_name": "", "raw_quality": "", "matched": False},
    {"slot": 3, "lock_state": None, "module": None, "quality": None, "raw_name": "", "raw_quality": "", "matched": False},
]


def get_reader():
    """Lazy-init singleton EasyOCR recognizer-only reader on CPU (no CRAFT detector)."""
    global _reader
    with _reader_lock:
        if _reader is None:
            import easyocr
            log.info("[MODULES] Loading EasyOCR reader...")
            _reader = easyocr.Reader(["en"], gpu=False, detector=False, quantize=False, verbose=False)
            log.info("[MODULES] EasyOCR reader ready")
        return _reader


def normalize_slots_config(raw) -> list[dict]:
    """Return exactly 3 normalized slot target dicts."""
    out = []
    items = raw if isinstance(raw, (list, tuple)) else []
    valid = set(MODULE_NAMES)
    for i in range(3):
        item = items[i] if i < len(items) and isinstance(items[i], dict) else {}
        mod = str(item.get("module") or "").strip()
        if mod not in ("", "__any__") and mod not in valid:
            matched, ratio = match_module(mod, min_ratio=0.75)
            mod = matched if matched and ratio >= 0.75 else ""
        try:
            q = int(item.get("min_quality", 89))
        except Exception:
            q = 89
        q = max(1, min(99, q))
        out.append({"module": mod, "min_quality": q})
    return out


def get_slots_config() -> list[dict]:
    raw = config._cfg.get("MODULES_SLOTS")
    return normalize_slots_config(raw)


def _int_cfg(key: str, default: int, lo: int, hi: int) -> int:
    try:
        val = int(config._cfg.get(key, default))
    except Exception:
        val = default
    return max(lo, min(hi, val))


def _prep_quality(rgb):
    """Maximize across RGB channels so dark-blue 60%, purple 61-80%, and gold 81-100% are all bright."""
    import cv2
    import numpy as np
    ch = np.max(rgb, axis=2)
    return cv2.resize(ch, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)


def _prep_name(rgb):
    """Isolate crisp white bold module title text from dark card background."""
    import cv2
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    _, bw = cv2.threshold(gray, 160, 255, cv2.THRESH_BINARY)
    return bw


def _name_thumb(bw):
    """Normalized tight-bbox thumbnail + aspect ratio for fast repeat-roll lookup."""
    import cv2
    import numpy as np
    pts = cv2.findNonZero(bw)
    if pts is None:
        return None, 0.0
    x, y, w, h = cv2.boundingRect(pts)
    if w < 10 or h < 6:
        return None, 0.0
    tight = bw[y:y + h, x:x + w]
    thumb = cv2.resize(tight, (120, 16), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    return thumb, w / float(h)


def _lookup_name_cache(bw) -> tuple[str | None, float]:
    import numpy as np
    thumb, ar = _name_thumb(bw)
    if thumb is None:
        return None, 999.0
    with _name_cache_lock:
        items = list(_name_cache.items())
    best_mod, best_diff = None, 999.0
    for mod, (ref_ar, ref_thumb) in items:
        if abs(ar - ref_ar) > 0.35:
            continue
        diff = float(np.mean(np.abs(thumb - ref_thumb)))
        if diff < best_diff:
            best_diff = diff
            best_mod = mod
    return best_mod, best_diff


def _store_name_cache(mod: str, bw) -> None:
    thumb, ar = _name_thumb(bw)
    if thumb is None:
        return
    with _name_cache_lock:
        _name_cache[mod] = (ar, thumb)


def parse_quality(text: str) -> int | None:
    """Parse Quality: XX% in range 60..100, handling '%' misread as trailing 0/9."""
    if not text:
        return None
    s = str(text).replace(" ", "")
    if ":" in s:
        s = s.split(":", 1)[1]
    m = re.search(r"(\d+)%", s)
    if m:
        val = int(m.group(1))
        if 60 <= val <= 100:
            return val
    m = re.search(r"(\d+)", s)
    if not m:
        return None
    digits = m.group(1)
    val = int(digits)
    if 60 <= val <= 100:
        return val
    if digits.startswith("100") and len(digits) == 4:
        return 100
    if len(digits) >= 3:
        v2 = int(digits[:2])
        if 60 <= v2 <= 99:
            return v2
    return None


def match_module(text: str, min_ratio: float = 0.78) -> tuple[str | None, float]:
    """Fuzzy-match EasyOCR title output against the canonical 22 module names."""
    cleaned = re.sub(r"[^a-zA-Z ]", "", str(text or "")).strip().lower()
    if not cleaned:
        return None, 0.0
    best_name = None
    best_ratio = 0.0
    for name in MODULE_NAMES:
        ratio = difflib.SequenceMatcher(None, cleaned, name.lower()).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_name = name
    if best_ratio < min_ratio:
        return None, best_ratio
    return best_name, best_ratio


def _active_indices(targets: list[dict]) -> list[int]:
    """Indices of slots that have a target module configured."""
    return [i for i, t in enumerate(targets) if t.get("module")]


def _read_all_slots_parallel(
    reader,
    frame,
    targets: list[dict],
    use_cache: bool = False,
) -> list[dict]:
    """Read all 3 slots in parallel via ThreadPoolExecutor.

    Each slot's OCR (EasyOCR recognize) is independent and torch releases the
    GIL during inference, so 2 workers give ~20% speedup over sequential.
    x3/x6 degrade due to CPU contention on this 8-core box (bench-verified).
    """
    max_workers = config.MODULES_OCR_WORKERS
    active = set(_active_indices(targets))
    results: list[dict | None] = [None] * 3

    def read_one(idx: int) -> tuple[int, dict]:
        lock_st = slot_lock_state(idx, frame)
        is_target = idx in active
        target = targets[idx] if is_target else None

        with _state_lock:
            cached = dict(_live_slots[idx])

        if not is_target and not use_cache:
            r = {
                "slot": idx + 1,
                "lock_state": lock_st,
                "module": None,
                "match_ratio": 0.0,
                "raw_name": "Skipped",
                "quality": None,
                "raw_quality": "",
            }
        elif not use_cache and lock_st == "locked" and cached.get("module"):
            r = dict(cached)
            r["lock_state"] = "locked"
        else:
            r = read_slot(
                idx,
                frame=frame,
                reader=reader,
                target=target,
                use_cache=use_cache,
            )
        r["matched"] = _slot_matches_target(r, target) if is_target else False
        return idx, r

    if max_workers <= 1:
        for idx in range(3):
            _, r = read_one(idx)
            results[idx] = r
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for idx, r in pool.map(lambda i: read_one(i), range(3)):
                results[idx] = r

    return [r for r in results if r is not None]


def _grab_ref_frame():
    """Capture the Fortnite client area (or primary monitor) scaled to 1920x1080 RGB."""
    import cv2
    import vision
    ox, oy, w, h = geom.frame()
    rgb = vision._mss_grab(ox, oy, ox + w, oy + h)
    if w != 1920 or h != 1080:
        rgb = cv2.resize(rgb, (1920, 1080), interpolation=cv2.INTER_LINEAR)
    return rgb


def _crop(frame, box):
    x1, y1, x2, y2 = box
    return frame[y1:y2, x1:x2]


def _avg_rgb(frame, box) -> tuple[int, int, int]:
    sub = _crop(frame, box)
    mean = sub.mean(axis=(0, 1))
    return int(mean[0]), int(mean[1]), int(mean[2])


def is_modules_open(frame=None) -> bool:
    """Check if the Modules modal is visible via yellow REROLL and CLOSE margins."""
    if frame is None:
        frame = _grab_ref_frame()
    rr = _avg_rgb(frame, REROLL_BOX)
    cl = _avg_rgb(frame, CLOSE_BOX)
    reroll_yellow = rr[0] >= 200 and rr[1] >= 200 and rr[2] <= 80
    close_yellow = cl[0] >= 185 and cl[1] >= 185 and cl[2] <= 80
    return reroll_yellow and close_yellow


def slot_lock_state(slot_idx: int, frame=None) -> str | None:
    """Return 'locked', 'unlocked', or None based on the slot's top-right status badge."""
    if frame is None:
        frame = _grab_ref_frame()
    r, g, b = _avg_rgb(frame, SLOTS_REF[slot_idx]["badge_box"])
    if r >= g + 40 and r >= b + 45:
        return "locked"
    if g >= r + 30 and g >= b + 45:
        return "unlocked"
    return None


def _slot_fingerprint(frame, unlocked_indices: list[int]):
    """Small grayscale array across unlocked slots' quality+name area to detect reroll changes."""
    import cv2
    import numpy as np
    if not unlocked_indices:
        return None
    parts = []
    for idx in unlocked_indices:
        ref = SLOTS_REF[idx]
        x1 = ref["name_box"][0]
        y1 = ref["quality_box"][1]
        x2 = ref["name_box"][2]
        y2 = ref["name_box"][3]
        gray = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY)
        parts.append(cv2.resize(gray, (96, 24), interpolation=cv2.INTER_AREA))
    return np.hstack(parts)


def _fingerprints_same(a, b) -> bool:
    import numpy as np
    if a is None or b is None or a.shape != b.shape:
        return False
    diff = float(np.mean(np.abs(a.astype("float32") - b.astype("float32"))))
    return diff < 1.5


def read_slot(
    slot_idx: int,
    frame=None,
    reader=None,
    target: dict | None = None,
    use_cache: bool = False,
) -> dict:
    """Read lock state, module name, and (when needed) quality% for a single slot (0..2).

    When `target` is given:
    - If `use_cache` hits a different module with high confidence, skips both Name & Quality OCR.
    - If EasyOCR reads a module that doesn't match `target`, skips Quality OCR.
    - Whenever a module matches `target` (or `target == '__any__'`), EasyOCR reads both Name & Quality.
    """
    if frame is None:
        frame = _grab_ref_frame()
    if reader is None:
        reader = get_reader()
    ref = SLOTS_REF[slot_idx]
    lock_state = slot_lock_state(slot_idx, frame)
    n_img = _prep_name(_crop(frame, ref["name_box"]))
    want_mod = (target.get("module") or "") if target else ""

    module = None
    ratio = 0.0
    n_raw = ""
    if use_cache and want_mod and want_mod != "__any__":
        cached_mod, diff = _lookup_name_cache(n_img)
        if cached_mod is not None and diff <= 0.10 and cached_mod != want_mod:
            module = cached_mod
            ratio = 1.0 - diff
            n_raw = cached_mod

    if module is None:
        n_raw = " ".join(reader.recognize(n_img, detail=0)).strip()
        module, ratio = match_module(n_raw)
        if module and ratio >= 0.88:
            _store_name_cache(module, n_img)

    need_quality = True
    if target is not None:
        need_quality = bool(want_mod == "__any__" or (want_mod and module == want_mod))

    if need_quality:
        q_img = _prep_quality(_crop(frame, ref["quality_box"]))
        q_raw = "".join(reader.recognize(q_img, detail=0)).strip()
        quality = parse_quality(q_raw)
    else:
        q_raw = ""
        quality = None

    return {
        "slot": slot_idx + 1,
        "lock_state": lock_state,
        "module": module,
        "match_ratio": round(ratio, 3),
        "raw_name": n_raw,
        "quality": quality,
        "raw_quality": q_raw,
    }


def _slot_matches_target(slot_read: dict, target: dict) -> bool:
    want_mod = target.get("module") or ""
    if not want_mod:
        return False
    if want_mod != "__any__" and slot_read.get("module") != want_mod:
        return False
    q = slot_read.get("quality")
    if q is None:
        return False
    return q >= int(target.get("min_quality", 89))


def scan_once() -> dict:
    """Inspect the current screen without clicking anything."""
    frame = _grab_ref_frame()
    open_ok = is_modules_open(frame)
    if not open_ok:
        return {"ok": False, "error": "Modules window not detected on screen", "slots": []}
    reader = get_reader()
    targets = get_slots_config()
    reads = _read_all_slots_parallel(reader, frame, targets, use_cache=False)
    with _state_lock:
        _live_slots[:] = reads
    return {"ok": True, "slots": reads}


def _set_status(text: str, error: str = "") -> None:
    global _status, _last_error
    with _state_lock:
        _status = text
        if error is not None:
            _last_error = error
    try:
        from overlay import set_overlay
        set_overlay(status="MODULES", goal=text, stone="", shards="")
    except Exception:
        pass


def _poll_f9() -> bool:
    try:
        import control
        control._poll_stop_key()
    except Exception:
        pass
    return _stop_event.is_set()


def _sleep(seconds: float) -> bool:
    end = time.perf_counter() + max(0.0, float(seconds))
    while time.perf_counter() < end:
        if _poll_f9():
            return False
        time.sleep(min(0.04, max(0.0, end - time.perf_counter())))
    return not _poll_f9()


def _lock_slot_and_confirm(slot_idx: int, lock_delay_s: float) -> bool:
    """Click LOCK on slot_idx and confirm the badge becomes 'locked' before any reroll."""
    pt = geom.point(*SLOTS_REF[slot_idx]["lock_click"])
    for attempt in (1, 2):
        if _stop_event.is_set():
            return False
        log.info(f"[MODULES] Locking slot {slot_idx + 1} (attempt {attempt}/2) at {pt}")
        actions.click_at(pt[0], pt[1], hold_ms=35)
        deadline = time.perf_counter() + max(0.8, lock_delay_s + 0.7)
        while time.perf_counter() < deadline:
            if _stop_event.is_set():
                return False
            time.sleep(0.12)
            state = slot_lock_state(slot_idx)
            if state == "locked":
                log.info(f"[MODULES] Slot {slot_idx + 1} confirmed LOCKED")
                return True
    log.warning(f"[MODULES] Failed to confirm LOCKED state on slot {slot_idx + 1}")
    return False


def _hud_menu(on: bool) -> None:
    try:
        import ingame_watch
        ingame_watch.set_menu(on)
    except Exception:
        pass


def _roll_loop() -> None:
    global _running, _rolls
    _hud_menu(True)
    try:
        _set_status("Loading EasyOCR...", "")
        reader = get_reader()
        prev_fp = None
        stall_hits = 0
        first_pass = True

        while not _poll_f9():
            targets = get_slots_config()
            active_indices = [i for i, t in enumerate(targets) if t.get("module")]
            if not active_indices:
                _set_status("No target modules selected", "Select at least one target module")
                break

            frame = _grab_ref_frame()
            if not is_modules_open(frame):
                _set_status("Stopped: Modules window not open", "Open the Modules window in-game first")
                break

            reroll_delay_s = _int_cfg("MODULES_REROLL_DELAY_MS", 400, 100, 3000) / 1000.0
            lock_delay_s = _int_cfg("MODULES_LOCK_DELAY_MS", 350, 100, 3000) / 1000.0
            stall_limit = _int_cfg("MODULES_STALL_LIMIT", 6, 2, 50)

            reads = _read_all_slots_parallel(reader, frame, targets, use_cache=not first_pass)
            need_roll = [idx for idx in active_indices if reads[idx]["lock_state"] != "locked"]
            first_pass = False

            with _state_lock:
                _live_slots[:] = reads

            summary = " | ".join(
                f"S{r['slot']}:{'L' if r['lock_state']=='locked' else 'U'} {r['module'] or r['raw_name'] or '?'} ({r['quality'] if r['quality'] is not None else '?'}%)"
                for r in reads
            )
            log.info(f"[MODULES] {summary}")

            # Lock any unlocked target slot that met its target & min_quality.
            locked_now = False
            lock_failed = False
            for idx in list(need_roll):
                r = reads[idx]
                if r["matched"]:
                    _set_status(f"Locking Slot {idx + 1}: {r['module']} ({r['quality']}%)")
                    if not _lock_slot_and_confirm(idx, lock_delay_s):
                        lock_failed = True
                        break
                    reads[idx]["lock_state"] = "locked"
                    locked_now = True
                    need_roll.remove(idx)

            if lock_failed:
                _set_status("Stopped: could not verify slot lock", "Could not confirm LOCK button click")
                break

            if locked_now:
                with _state_lock:
                    _live_slots[:] = reads
                prev_fp = None
                stall_hits = 0

            if not need_roll:
                _set_status("Done! All target slots locked")
                log.info("[MODULES] Finished — all selected slots matched and locked")
                break

            cur_fp = _slot_fingerprint(frame, need_roll)
            if prev_fp is not None and _fingerprints_same(prev_fp, cur_fp):
                stall_hits += 1
                log.info(f"[MODULES] Unlocked slots unchanged ({stall_hits}/{stall_limit})")
                if stall_hits >= stall_limit:
                    _set_status("Stopped: no change after rerolls", "Out of currency or Reroll blocked")
                    break
            else:
                stall_hits = 0
            prev_fp = cur_fp

            if _stop_event.is_set():
                break

            pt = geom.point(*REROLL_CLICK)
            actions.click_at(pt[0], pt[1], hold_ms=30)
            with _state_lock:
                _rolls += 1
                cur_rolls = _rolls
            _set_status(f"Rolling... (#{cur_rolls})")
            if not _sleep(reroll_delay_s):
                break
    except Exception as exc:
        log.warning(f"[MODULES] Loop error: {exc}")
        _set_status(f"Error: {exc}", str(exc))
    finally:
        with _state_lock:
            _running = False
        _hud_menu(False)


def start_rolling() -> tuple[bool, str]:
    global _running, _worker, _rolls
    targets = get_slots_config()
    if not any(t.get("module") for t in targets):
        _set_status("Select at least one target module", "Select at least one target module")
        return False, "Select at least one target module"

    # Never fight the Prestige loop over the mouse.
    try:
        import control
        if control.is_running():
            control.stop()
    except Exception:
        pass

    with _state_lock:
        if _running and _worker and _worker.is_alive():
            return True, "Already running"
        _stop_event.clear()
        _running = True
        _rolls = 0
        _worker = threading.Thread(target=_roll_loop, daemon=True, name="st-modules")
        _worker.start()
    _set_status("Starting...", "")
    log.info("[MODULES] Start rolling")
    return True, "Started"


def stop_rolling() -> None:
    global _running
    _stop_event.set()
    with _state_lock:
        was = _running
        _running = False
    if was:
        _set_status("Stopped", "")
        log.info("[MODULES] Stop rolling")


def is_rolling() -> bool:
    with _state_lock:
        return bool(_running)


def get_state() -> dict:
    with _state_lock:
        return {
            "running": bool(_running),
            "status": _status,
            "last_error": _last_error,
            "rolls": int(_rolls),
            "catalog": list(MODULE_NAMES),
            "slots_config": get_slots_config(),
            "live_slots": [dict(s) for s in _live_slots],
            "reroll_delay_ms": _int_cfg("MODULES_REROLL_DELAY_MS", 400, 100, 3000),
            "lock_delay_ms": _int_cfg("MODULES_LOCK_DELAY_MS", 350, 100, 3000),
            "stall_limit": _int_cfg("MODULES_STALL_LIMIT", 6, 2, 50),
        }
