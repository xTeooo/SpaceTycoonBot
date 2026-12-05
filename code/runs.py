# Prestige history. One point per successful prestige: how long it took, and the shards on the readout.
import json
import os
import sys
import threading
import time

_lock = threading.Lock()
_bot_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_path = os.path.join(_bot_dir, "data", "runs.json")
_runs = []
_next = 1
_loaded = False


def _load() -> None:
    global _runs, _next, _loaded
    if _loaded:
        return
    _loaded = True
    try:
        with open(_path, encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, list):
            _runs = [row for row in data if isinstance(row, dict)]
            _next = max((int(row.get("id") or 0) for row in _runs), default=0) + 1
    except Exception:
        _runs = []


def _save() -> None:
    os.makedirs(os.path.dirname(_path), exist_ok=True)
    tmp = _path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(_runs, handle)
    os.replace(tmp, _path)


def add(seconds: float, shards: float) -> dict:
    global _next
    row = {
        "id": _next,
        "seconds": round(float(seconds), 2),
        "shards": float(shards or 0),
        "at": int(time.time() * 1000),
        "kind": "full",
    }
    with _lock:
        _load()
        _next += 1
        _runs.append(row)
        _save()
    return row


def delete(run_id: int) -> bool:
    with _lock:
        _load()
        before = len(_runs)
        _runs[:] = [row for row in _runs if int(row.get("id") or 0) != int(run_id)]
        if len(_runs) == before:
            return False
        _save()
        return True


def all_runs() -> list:
    with _lock:
        _load()
        return list(_runs)
