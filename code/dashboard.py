# Space Tycoon Bot — dashboard. The window, the recorder's Blockly files, and the run graph.
import io
import math
import os
import sys
import threading
import time

if getattr(sys, "frozen", False):
    _meipass = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    _exe_dir = os.path.dirname(sys.executable)
    CODE_DIR = os.path.join(_meipass, "code") if os.path.isdir(os.path.join(_meipass, "code")) else _meipass
    BOT_DIR = _meipass if os.path.exists(os.path.join(_meipass, "web", "dashboard.html")) else _exe_dir
else:
    CODE_DIR = os.path.dirname(os.path.abspath(__file__))
    BOT_DIR = os.path.dirname(CODE_DIR)
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

from flask import Flask, jsonify, request, send_file
from logger import get_logger

log = get_logger()
SHELL = os.path.join(BOT_DIR, "web", "dashboard.html")
_BLOCKLY_DIR = os.path.join(CODE_DIR, "blockly")
_EDITOR_DIR = os.path.join(CODE_DIR, "editor")
app = Flask(__name__)

_lock = threading.Lock()
_state = {
    "running": False,
    "status": "Waiting for Start",
    "stone": "",
    "stone_value": None,
    "shards": "",
    "shards_value": None,
}


def get_state() -> dict:
    with _lock:
        data = dict(_state)
    try:
        import control
        data["running"] = control.is_running()
    except Exception:
        pass
    return data


def update_state(**kwargs) -> None:
    with _lock:
        _state.update(kwargs)


@app.route("/")
def home():
    return send_file(SHELL)


@app.errorhandler(Exception)
def _handle_exception(exc):
    from werkzeug.exceptions import HTTPException
    if isinstance(exc, HTTPException):
        return exc
    log.exception("[DASHBOARD] Unhandled Flask exception")
    return jsonify({"ok": False, "error": str(exc)}), 500


@app.get("/api/state")
def api_state():
    return jsonify(get_state())


@app.post("/api/start")
def api_start():
    import control
    control.start()
    return jsonify(get_state())


@app.post("/api/stop")
def api_stop():
    import control
    control.stop()
    return jsonify(get_state())


@app.get("/api/runs")
def api_runs():
    import runs
    return jsonify({"runs": runs.all_runs()})


@app.post("/api/runs/delete")
def api_runs_delete():
    import runs
    body = request.get_json(silent=True) or {}
    ok = runs.delete(int(body.get("id") or 0))
    return jsonify({"ok": ok, "runs": runs.all_runs()})


@app.get("/api/config")
def api_config():
    import config as cfg
    return jsonify(cfg._cfg)


@app.post("/api/config")
def api_config_save():
    import config as cfg
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"ok": False}), 400
    cfg.save_values(payload)
    for key, value in payload.items():
        if hasattr(cfg, key):
            setattr(cfg, key, value)
    log.info(f"[Config] Saved {len(payload)} key(s)")
    try:
        import control
        control.install_hotkeys()
    except Exception:
        pass
    return jsonify({"ok": True})


@app.get("/api/modules/state")
def api_modules_state():
    import modules_roller
    return jsonify(modules_roller.get_state())


@app.post("/api/modules/config")
def api_modules_config():
    import config as cfg
    import modules_roller
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Invalid payload"}), 400
    updates = {}
    if "slots" in payload:
        updates["MODULES_SLOTS"] = modules_roller.normalize_slots_config(payload.get("slots"))
    for src_key, cfg_key, lo, hi in (
        ("reroll_delay_ms", "MODULES_REROLL_DELAY_MS", 100, 3000),
        ("lock_delay_ms", "MODULES_LOCK_DELAY_MS", 100, 3000),
        ("stall_limit", "MODULES_STALL_LIMIT", 2, 50),
    ):
        if src_key in payload:
            try:
                val = int(payload[src_key])
            except Exception:
                continue
            updates[cfg_key] = max(lo, min(hi, val))
    if updates:
        cfg.save_values(updates)
        for k, v in updates.items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)
    return jsonify({"ok": True, "state": modules_roller.get_state()})


@app.post("/api/modules/start")
def api_modules_start():
    import modules_roller
    ok, msg = modules_roller.start_rolling()
    state = modules_roller.get_state()
    state["ok"] = ok
    state["message"] = msg
    return jsonify(state), (200 if ok else 400)


@app.post("/api/modules/stop")
def api_modules_stop():
    import modules_roller
    modules_roller.stop_rolling()
    state = modules_roller.get_state()
    state["ok"] = True
    return jsonify(state)


@app.post("/api/modules/scan")
def api_modules_scan():
    import modules_roller
    res = modules_roller.scan_once()
    res["state"] = modules_roller.get_state()
    return jsonify(res)


def _safe_join(root, *parts):
    base = os.path.normpath(root)
    path = os.path.normpath(os.path.join(base, *parts))
    if path != base and not path.startswith(base + os.sep):
        return None
    return path


def _pick_key_name() -> str:
    try:
        import config as cfg
        return str(getattr(cfg, "PICK_KEY", None) or cfg._cfg.get("PICK_KEY", "F2") or "F2").strip().upper() or "F2"
    except Exception:
        return "F2"


@app.route("/editor/<path:filename>")
def editor_assets(filename):
    path = _safe_join(_EDITOR_DIR, filename)
    if not path or not os.path.isfile(path):
        return jsonify({"ok": False, "error": "Not found"}), 404
    if os.path.basename(path).lower() == "macro-editor.html":
        html = open(path, encoding="utf-8", errors="replace").read()
        tag = "<script>window.BOT_PICK_KEY = %s;</script>" % __import__("json").dumps(_pick_key_name())
        html = html.replace("</head>", tag + "</head>", 1)
        return send_file(io.BytesIO(html.encode("utf-8")), mimetype="text/html", max_age=0)
    return send_file(path)


@app.route("/blockly/lib/<path:filename>")
def blockly_lib(filename):
    path = _safe_join(_BLOCKLY_DIR, "lib", filename)
    if not path or not os.path.isfile(path):
        return jsonify({"ok": False, "error": "Not found"}), 404
    return send_file(path)


@app.route("/blockly/media/<path:filename>")
def blockly_media(filename):
    path = _safe_join(_BLOCKLY_DIR, "lib", "media", filename)
    if not path or not os.path.isfile(path):
        return jsonify({"ok": False, "error": "Not found"}), 404
    return send_file(path)


@app.route("/blockly/blocks_data")
def blockly_blocks_data():
    blocks_dir = os.path.join(_BLOCKLY_DIR, "blocks")
    result = []
    if os.path.isdir(blocks_dir):
        for category in sorted(os.listdir(blocks_dir)):
            cat_path = os.path.join(blocks_dir, category)
            if not os.path.isdir(cat_path):
                continue
            for fname in sorted(os.listdir(cat_path)):
                if not fname.endswith(".block.js"):
                    continue
                try:
                    with open(os.path.join(cat_path, fname), encoding="utf-8") as handle:
                        result.append({"name": fname, "code": handle.read(), "category": category})
                except Exception:
                    pass
    return jsonify({"blocks": result})


@app.route("/blockly/screen_info")
def blockly_screen_info():
    w, h = 1920, 1080
    try:
        import ctypes
        w = int(ctypes.windll.user32.GetSystemMetrics(0))
        h = int(ctypes.windll.user32.GetSystemMetrics(1))
    except Exception:
        pass
    g = math.gcd(int(w), int(h)) or 1
    return jsonify({"ok": True, "width": int(w), "height": int(h), "ratio_w": int(w) // g, "ratio_h": int(h) // g})


@app.route("/blockly/resource_meta")
def blockly_resource_meta():
    return jsonify({"ok": False})


_PICKER_LOCK = threading.Lock()
_PICKER = {"state": "idle", "mode": None, "error": None, "f2_armed": False, "armed_key": "f2", "shot_path": None, "screen": None, "armed_at": 0.0}


def _picker_reset(state="idle"):
    _PICKER.update({"state": state, "mode": None, "error": None, "shot_path": None, "screen": None, "armed_at": 0.0})


def _picker_disarm():
    if not _PICKER.get("f2_armed"):
        return
    try:
        import keyboard
        keyboard.unhook_key(_PICKER.get("armed_key") or "f2")
    except Exception:
        pass
    _PICKER["f2_armed"] = False


def _picker_launch(mode):
    with _PICKER_LOCK:
        if _PICKER["state"] != "armed":
            return
        _PICKER["state"] = "capturing"
        _picker_disarm()
    try:
        time.sleep(0.15)
        import mss
        from PIL import Image
        import tempfile
        with mss.mss() as sct:
            mon = sct.monitors[1]
            shot = sct.grab(mon)
            image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        shot_path = os.path.join(tempfile.gettempdir(), "st_picker_shot.png")
        image.save(shot_path)
        with _PICKER_LOCK:
            _PICKER.update({"state": "captured", "shot_path": shot_path, "screen": [image.size[0], image.size[1]]})
    except Exception as exc:
        with _PICKER_LOCK:
            _picker_reset("error")
            _PICKER["error"] = str(exc)


@app.route("/blockly/picker/prepare", methods=["POST"])
def blockly_picker_prepare():
    body = request.get_json(silent=True) or {}
    mode = "box" if str(body.get("mode") or "").lower() == "box" else "point"
    with _PICKER_LOCK:
        _picker_disarm()
        _picker_reset("armed")
        _PICKER["mode"] = mode
        try:
            import keyboard
            key = _pick_key_name().lower()
            keyboard.on_press_key(key, lambda _e: _picker_launch(mode))
            _PICKER["f2_armed"] = True
            _PICKER["armed_key"] = key
            _PICKER["armed_at"] = time.time()
        except Exception as exc:
            _picker_reset("error")
            _PICKER["error"] = f"{_pick_key_name()} hotkey unavailable: {exc}"
        ok = _PICKER["state"] == "armed"
        state = _PICKER["state"]
        error = _PICKER["error"]
    return jsonify({"ok": ok, "state": state, "error": error, "key": _pick_key_name()})


@app.route("/blockly/picker/status")
def blockly_picker_status():
    with _PICKER_LOCK:
        if _PICKER["state"] == "armed" and _PICKER.get("armed_at") and time.time() - _PICKER["armed_at"] > 600:
            _picker_disarm()
            _picker_reset("idle")
        return jsonify({
            "state": _PICKER["state"], "mode": _PICKER["mode"], "error": _PICKER["error"],
            "screen": _PICKER["screen"], "has_shot": bool(_PICKER["shot_path"]), "key": _pick_key_name(),
        })


@app.route("/blockly/picker/shot")
def blockly_picker_shot():
    with _PICKER_LOCK:
        shot = _PICKER.get("shot_path")
    if not shot or not os.path.exists(shot):
        return jsonify({"ok": False, "error": "no screenshot"}), 404
    return send_file(shot, mimetype="image/png", max_age=0)


@app.route("/blockly/picker/crop_to_file", methods=["POST"])
def blockly_picker_crop_to_file():
    body = request.get_json(silent=True) or {}
    box = body.get("box") or []
    dest_dir = str(body.get("dir") or "").strip()
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return jsonify({"ok": False, "error": "box required"}), 400
    if not dest_dir or not os.path.isabs(dest_dir):
        return jsonify({"ok": False, "error": "absolute dir required"}), 400
    with _PICKER_LOCK:
        shot = _PICKER.get("shot_path") or ""
        screen = _PICKER.get("screen") or []
    if not shot or not os.path.isfile(shot):
        return jsonify({"ok": False, "error": "no screenshot"}), 400
    try:
        from PIL import Image
        x1, y1, x2, y2 = (int(round(float(v))) for v in box)
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1
        os.makedirs(dest_dir, exist_ok=True)
        with Image.open(shot) as image:
            image = image.convert("RGB")
            width, height = image.size
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(width, x2 or width), min(height, y2 or height)
            crop = image.crop((x1, y1, max(x1 + 1, x2), max(y1 + 1, y2)))
        sw = int(screen[0]) if screen else width
        sh = int(screen[1]) if len(screen) > 1 else height
        fname = "%dx%d_f2_%s.png" % (sw, sh, time.strftime("%H%M%S"))
        dest = os.path.join(dest_dir, fname)
        crop.save(dest)
        try:
            from macro_engine.image_meta import write_meta
            meta = write_meta(dest, (x1, y1, x2, y2), (sw, sh))
        except Exception:
            meta = None
        return jsonify({"ok": True, "path": "images/" + fname, "meta": meta})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/blockly/picker/cancel", methods=["POST"])
def blockly_picker_cancel():
    with _PICKER_LOCK:
        _picker_disarm()
        _picker_reset("idle")
    return jsonify({"ok": True})


_IMAGE_SLUG = {
    "GAME_DETECT_IMAGE": "inGame",
    "FORCE_MENU_LOGO_IMAGE": "menuLogo",
    "FORCE_GAME_LOGO_IMAGE": "gameLogo",
}


def _image_file(rel: str):
    rel = str(rel or "").replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/"):
        return None
    path = _safe_join(BOT_DIR, *rel.split("/"))
    if not path or not os.path.isfile(path):
        return None
    return path


@app.get("/api/image")
def api_image():
    path = _image_file(request.args.get("path", ""))
    if not path:
        return jsonify({"ok": False}), 404
    return send_file(path, mimetype="image/png", max_age=0)


@app.post("/api/image/crop")
def api_image_crop():
    body = request.get_json(silent=True) or {}
    key = str(body.get("key") or "")
    slug = _IMAGE_SLUG.get(key)
    box = body.get("box") or []
    if not slug or not isinstance(box, (list, tuple)) or len(box) != 4:
        return jsonify({"ok": False, "error": "key and box required"}), 400
    with _PICKER_LOCK:
        shot = _PICKER.get("shot_path") or ""
        screen = _PICKER.get("screen") or []
    if not shot or not os.path.isfile(shot):
        return jsonify({"ok": False, "error": "no screenshot"}), 400
    try:
        from PIL import Image
        from macro_engine.image_meta import write_meta
        x1, y1, x2, y2 = (int(round(float(v))) for v in box)
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1
        with Image.open(shot) as image:
            image = image.convert("RGB")
            width, height = image.size
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(width, max(x1 + 1, x2)), min(height, max(y1 + 1, y2))
            crop = image.crop((x1, y1, x2, y2))
        sw = int(screen[0]) if screen else width
        sh = int(screen[1]) if len(screen) > 1 else height
        folder = os.path.join(BOT_DIR, "images")
        os.makedirs(folder, exist_ok=True)
        fname = "%dx%d_%s.png" % (sw, sh, slug)
        dest = os.path.join(folder, fname)
        crop.save(dest)
        write_meta(dest, (x1, y1, x2, y2), (sw, sh))
        rel = "images/" + fname
        return jsonify({"ok": True, "path": rel})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/blockly/<path:filename>")
def blockly_file(filename):
    path = _safe_join(_BLOCKLY_DIR, filename)
    if not path or not os.path.isfile(path):
        return jsonify({"ok": False, "error": "Not found"}), 404
    return send_file(path)


def serve():
    try:
        from macro_engine.app import attach_macro_engine
        attach_macro_engine(app)
        log.info("[DASHBOARD] Macro Engine attached at /me")
    except Exception as e:
        log.warning(f"[DASHBOARD] Macro Engine attach failed: {e}")
    log.info("[DASHBOARD] window opening")
    app.run(host="127.0.0.1", port=7373, debug=False, use_reloader=False, threaded=True)


def _minimize_console():
    try:
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 6)
    except Exception:
        pass


def _watch_parent_pid(parent_pid: int) -> None:
    if parent_pid <= 0 or os.name != "nt":
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        while True:
            handle = k32.OpenProcess(0x00100000, False, parent_pid)
            if not handle:
                break
            try:
                alive = k32.WaitForSingleObject(handle, 0) == 0x00000102
            finally:
                k32.CloseHandle(handle)
            if not alive:
                break
            time.sleep(0.5)
    except Exception:
        return
    os._exit(0)


def run_webview_window(parent_pid: int = 0) -> int:
    if parent_pid > 0:
        threading.Thread(target=_watch_parent_pid, args=(parent_pid,), daemon=True).start()
    try:
        import webview
        webview.create_window(
            "Space Tycoon Bot",
            "http://127.0.0.1:7373",
            width=1280,
            height=820,
            resizable=True,
            min_size=(980, 640),
        )
        webview.start()
        return 0
    except Exception as exc:
        log.warning(f"[DASHBOARD] webview window failed: {exc}")
        return 1


def _open_window():
    import subprocess
    for _ in range(40):
        try:
            import urllib.request
            urllib.request.urlopen("http://127.0.0.1:7373/", timeout=0.4).read(64)
            break
        except Exception:
            time.sleep(0.15)
    script = (
        "import webview;"
        "webview.create_window('Space Tycoon Bot','http://127.0.0.1:7373',"
        "width=1280,height=820,resizable=True,min_size=(980,640));"
        "webview.start()"
    )
    try:
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--dashboard-webview", "--parent-pid", str(os.getpid())]
        else:
            cmd = [sys.executable, "-c", script]
        proc = subprocess.Popen(cmd)
    except Exception as exc:
        log.warning(f"[DASHBOARD] window failed: {exc}")
        import webbrowser
        webbrowser.open("http://127.0.0.1:7373")
        return
    code = proc.wait()
    if code != 0:
        log.warning("[DASHBOARD] pywebview missing — opening the browser instead")
        import webbrowser
        webbrowser.open("http://127.0.0.1:7373")
        return
    log.info("[DASHBOARD] window closed")
    os._exit(0)


def start_background() -> None:
    _minimize_console()
    import control
    control.install_hotkeys()
    threading.Thread(target=serve, daemon=True, name="st-dashboard").start()
    threading.Thread(target=_open_window, daemon=True, name="st-window").start()
