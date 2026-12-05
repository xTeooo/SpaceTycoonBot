# Space Tycoon Bot — settings. User values live in data/config.json.
import json
import os
import sys
from datetime import datetime

def _enable_dpi_awareness():
    if os.name != "nt":
        return
    try:
        import ctypes
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            return
        except Exception:
            pass
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            return
        except Exception:
            pass
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    except Exception:
        pass

_enable_dpi_awareness()

if getattr(sys, "frozen", False):
    CODE_DIR = os.path.dirname(sys.executable)
    BOT_DIR = CODE_DIR
else:
    CODE_DIR = os.path.dirname(os.path.abspath(__file__))
    BOT_DIR = os.path.dirname(CODE_DIR)

DATA_DIR = os.path.join(BOT_DIR, "data")
LOGS_DIR = os.path.join(BOT_DIR, "logs")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(LOGS_DIR, exist_ok=True)
_CONFIG_FILE = os.path.join(DATA_DIR, "config.json")
_LOGS_DATE = datetime.now().strftime("%Y-%m-%d")
LOGS_FILE = os.path.join(LOGS_DIR, f"logs-{_LOGS_DATE}.txt")

def _load() -> dict:
    try:
        with open(_CONFIG_FILE, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as e:
        raise RuntimeError(f"config.json is invalid JSON: {e}")

_cfg = _load()

def _t(key, cast, default):
    v = _cfg.get(key, default)
    try:
        return cast(v)
    except Exception:
        return default

BOT_MODE = "prestige"
LOG_LEVEL_CONSOLE = str(_cfg.get("LOG_LEVEL_CONSOLE", "INFO"))
LOG_LEVEL_FILE = str(_cfg.get("LOG_LEVEL_FILE", "INFO"))

USER_SENS_H = _t("USER_SENS_H", float, 17.0)
USER_SENS_V = _t("USER_SENS_V", float, 17.0)
DISABLE_OVERLAYS = bool(_cfg.get("DISABLE_OVERLAYS", False))
IN_GAME_CHECK_TYPE = str(_cfg.get("IN_GAME_CHECK_TYPE", "image") or "image").strip().lower()
if IN_GAME_CHECK_TYPE not in ("image", "pixel"):
    IN_GAME_CHECK_TYPE = "image"
GAME_DETECT_IMAGE = str(_cfg.get("GAME_DETECT_IMAGE", "images/1920x1080_inGame.png"))
GAME_DETECT_DIFF = _t("GAME_DETECT_DIFF", float, 5.0)
IN_GAME_CHECK_TOL = _t("IN_GAME_CHECK_TOL", float, 10.0)

ROUTE_REDO_LIMIT = _t("ROUTE_REDO_LIMIT", int, 5)
UI_CLICK_SETTLE = _t("UI_CLICK_SETTLE", int, 250)
UI_BTN_SETTLE = _t("UI_BTN_SETTLE", int, 250)
MS_CLICK_GAP_MS = _t("MS_CLICK_GAP_MS", int, 5)
MS_CLICK_HOLD_MS = _t("MS_CLICK_HOLD_MS", int, 15)
MS_REPEAT = _t("MS_REPEAT", int, 15)


def shard_goal() -> float:
    """Prestige target. Accepts a plain number or the text the dashboard saved."""
    import notation
    text = _cfg.get("PRESTIGE_SHARD_TEXT", None)
    if text not in (None, ""):
        parsed = notation.parse_goal(str(text))
        if parsed is not None:
            return parsed
    raw = _cfg.get("PRESTIGE_SHARD_THRESHOLD", 4000)
    parsed = notation.parse_goal(str(raw))
    if parsed is not None:
        return parsed
    try:
        return float(raw)
    except Exception:
        return 4000.0


PRESTIGE_SHARD_THRESHOLD = shard_goal()
PRESTIGE_SHARD_TEXT = str(_cfg.get("PRESTIGE_SHARD_TEXT", "") or PRESTIGE_SHARD_THRESHOLD)
HIT_BEFORE_UPGRADE_SECONDS = _t("HIT_BEFORE_UPGRADE_SECONDS", int, 60)
DEBUG_OVERLAY = bool(_cfg.get("DEBUG_OVERLAY", True))
MONITOR_ITEM_BINDING = str(_cfg.get("MONITOR_ITEM_BINDING", "2"))
PICKAXE_EQUIP_BINDING = str(_cfg.get("PICKAXE_EQUIP_BINDING", "F"))

FORCE_RESTART_ON_FAILURE = bool(_cfg.get("FORCE_RESTART_ON_FAILURE", False))
FOOD_ENABLED = bool(_cfg.get("FOOD_ENABLED", True))
MANUAL_STRENGTH = bool(_cfg.get("MANUAL_STRENGTH", True))
FOOD_KEY = str(_cfg.get("FOOD_KEY", "I") or "I")
RUN_MODE = str(_cfg.get("RUN_MODE", "base_meteor"))
ZONE_UNLOCKED = str(_cfg.get("ZONE_UNLOCKED", "") or "")
ZONE_FARM = str(_cfg.get("ZONE_FARM", "astra,lumora,frostfall,cinderwaste"))

FORCE_NOTINGAME_WAIT = _t("FORCE_NOTINGAME_WAIT", int, 120)
FORCE_MENU_TIMEOUT = _t("FORCE_MENU_TIMEOUT", int, 60)
STONE_ICON_MISSING_WAIT = _t("STONE_ICON_MISSING_WAIT", int, 3)
MENU_RESUME_JOIN_WAIT = _t("MENU_RESUME_JOIN_WAIT", int, 120)
FORCE_PLAY_SETTLE = _t("FORCE_PLAY_SETTLE", float, 5.0)
FORCE_MENU_LOGO_IMAGE = str(_cfg.get("FORCE_MENU_LOGO_IMAGE", "menu_logo.png"))
FORCE_GAME_LOGO_IMAGE = str(_cfg.get("FORCE_GAME_LOGO_IMAGE", "game_logo.png"))
FORCE_MAP_CODE = str(_cfg.get("FORCE_MAP_CODE", ""))
FORCE_MAP_SEARCH_TIMEOUT = _t("FORCE_MAP_SEARCH_TIMEOUT", int, 30)
FORCE_MAP_SEARCH_ATTEMPTS = _t("FORCE_MAP_SEARCH_ATTEMPTS", int, 3)
FORCE_SELECT_TIMEOUT = _t("FORCE_SELECT_TIMEOUT", int, 30)
FORCE_TITLE_TIMEOUT = _t("FORCE_TITLE_TIMEOUT", int, 30)
FORCE_OCR_PLAY_ALIASES = str(_cfg.get("FORCE_OCR_PLAY_ALIASES", "play"))
FORCE_OCR_TITLE_ALIASES = str(_cfg.get("FORCE_OCR_TITLE_ALIASES", "space tycoon"))
FORCE_OCR_SEARCH_ALIASES = str(_cfg.get("FORCE_OCR_SEARCH_ALIASES", "search discover,search,discover"))
FORCE_OCR_SELECT_ALIASES = str(_cfg.get("FORCE_OCR_SELECT_ALIASES", "select"))
SAVE_DEBUG_CROPS = bool(_cfg.get("SAVE_DEBUG_CROPS", False))

BOT_START_BINDING = str(_cfg.get("BOT_START_BINDING", "F8"))
BOT_STOP_BINDING = str(_cfg.get("BOT_STOP_BINDING", "F9"))

MODULES_SLOTS = _cfg.get("MODULES_SLOTS", [
    {"module": "", "min_quality": 89},
    {"module": "", "min_quality": 89},
    {"module": "", "min_quality": 89},
])
MODULES_REROLL_DELAY_MS = _t("MODULES_REROLL_DELAY_MS", int, 400)
MODULES_LOCK_DELAY_MS = _t("MODULES_LOCK_DELAY_MS", int, 350)
MODULES_STALL_LIMIT = _t("MODULES_STALL_LIMIT", int, 6)
MODULES_OCR_WORKERS = _t("MODULES_OCR_WORKERS", int, 2)

def save_values(updates: dict) -> None:
    data = dict(_cfg)
    data.update(updates)
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = _CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, _CONFIG_FILE)
    _cfg.clear()
    _cfg.update(data)
    for key, value in updates.items():
        if key in globals():
            globals()[key] = value


MODULES_OCR_WORKERS = 2  # parallel EasyOCR reads per slot batch; 2 gives ~20% speedup on 8-core CPU
