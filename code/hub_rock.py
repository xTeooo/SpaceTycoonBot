# Prestige loop. Teleport, then mine or unlock.
# Teleport to the hub, play hub_to_hubrock, mine, and spam the advanced upgrade rows.
# Menus wait 500ms. The 5ms / 15ms click pace is a mode setting.
import os
import sys
import time

CODE_DIR = os.path.dirname(os.path.abspath(__file__))
BOT_DIR = os.path.dirname(CODE_DIR)
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

import actions
import areas
import config
import debug_overlay
import geom
import notation
import vision
from logger import get_logger

log = get_logger()

MENU_MS = 500
PR_TRIES = 3        # prestige button clicks before the panel is closed as stale
PR_RECHECK = 1.0    # seconds to wait after a prestige click before looking at the panel

MENU_BOX = (763, 842, 788, 1003)
MENU_COLOR = (10, 27, 50)
MENU_CLOSE_SAMPLE = (1405, 146)
MENU_CLOSE_CLICK = (1485, 130)
MENU_TELEPORT = (565, 427)
MENU_PRESTIGE = (1353, 958)

TP_BOX = (494, 900, 567, 970)
TP_COLOR = (44, 43, 35)
TP_CLOSE_SAMPLE = (1230, 253)
TP_CLOSE_CLICK = (1316, 236)
TP_HUB = (960, 313)

PR_BOX = (722, 897, 932, 910)
PR_COLOR = (39, 19, 29)
PR_CLOSE_SAMPLE = (1394, 260)
PR_CLOSE_CLICK = (1477, 241)
PR_BTN_SAMPLE = (1211, 818)
PR_BTN_CLICK = (1342, 803)

ADV_BOX = (887, 883, 1049, 939)
ADV_COLOR = (1, 8, 32)
ADV_CLOSE_SAMPLE = (1553, 228)
ADV_CLOSE_CLICK = (1479, 207)

BASIC_BOX = (1135, 888, 1242, 929)
BASIC_COLOR = (0, 27, 99)
BASIC_CLOSE_SAMPLE = (1326, 203)
BASIC_ADV_CLICK = (971, 938)

STONE_BOX = (100, 604, 250, 661)
SHARD_BOX = (1757, 45, 1885, 80)
SHARD_GATE = (1599, 50, 1725, 97)
SHARD_GATE_COLOR = (150, 118, 52)

MACRO_PATH = os.path.join(BOT_DIR, "macros", "prestige_mode", "hub_to_hubrock.macro")
STRENGTH_MACRO = os.path.join(BOT_DIR, "macros", "prestige_mode", "manual_strength.macro")
_session_owned: set[str] = set()
_seen_locked: set[str] = set()
_blocked: set[str] = set()
_strikes: dict[str, int] = {}
_scanned = False
_already_there = None
_spawned_hub = False
_scan_horizon = 0.0


def _running() -> bool:
    import control
    return control.is_running()


def _status(text: str, **extra) -> None:
    import dashboard
    dashboard.update_state(status=text, **extra)
    log.info(f"[HUB] {text}")
    try:
        from overlay import set_overlay
        set_overlay(status="PRESTIGE", goal=text, stone=extra.get("stone", None), shards=extra.get("shards", None))
    except Exception:
        pass


def _settle() -> bool:
    import control
    return control.sleep(MENU_MS / 1000.0)


def _stop_hit():
    actions.left_up()


def _box_matches(box, color, tol=0.10):
    x1, y1, x2, y2 = geom.box(*box)
    got = vision.average_rgb(x1, y1, x2, y2)
    return vision.color_close(got, color, tol), got


def _yellow_at(pt) -> bool:
    x, y = geom.point(*pt)
    return vision.is_yellow(x, y, 0.10)


def _click(pt, hold_ms: int = 30):
    x, y = geom.point(*pt)
    log.info(f"[CLICK] ref={int(pt[0])},{int(pt[1])} screen={x},{y}")
    actions.click_at(x, y, hold_ms)


def _click_yellow(click_pt, sample_pt):
    cx, cy = geom.point(*click_pt)
    yellow = vision.is_yellow(cx, cy, 0.10)
    log.info(f"[CLICK] yellow-check ref={int(click_pt[0])},{int(click_pt[1])} screen={cx},{cy} yellow={yellow}")
    if yellow:
        actions.click_at(cx, cy)
        return
    sx, sy = geom.point(*sample_pt)
    log.info(f"[CLICK] yellow fallback ref={int(sample_pt[0])},{int(sample_pt[1])} screen={sx},{sy}")
    actions.click_at(sx, sy)


def _hud_covered(on: bool) -> None:
    """Menus hide the in-game image. Those seconds are not "kicked" misses."""
    try:
        import ingame_watch
        ingame_watch.set_menu(on)
    except Exception:
        pass


def open_main_menu() -> bool:
    _stop_hit()
    _hud_covered(True)
    key = str(getattr(config, "MONITOR_ITEM_BINDING", "2"))
    for attempt in (1, 2):
        log.info(f"[MENU] open monitor key={key} then right click (try {attempt}/2)")
        if not _settle():
            log.info("[MENU] stopped during settle before monitor key")
            _hud_covered(False)
            return False
        actions.tap_key(key)
        if not _settle():
            log.info("[MENU] stopped during settle after monitor key")
            _hud_covered(False)
            return False
        actions.right_click()
        if not _settle():
            log.info("[MENU] stopped during settle after right click")
            _hud_covered(False)
            return False
        if _wait_menu(MENU_BOX, MENU_COLOR, MENU_CLOSE_SAMPLE, label="monitor menu"):
            return True
        log.warning(f"[MENU] monitor menu not seen on try {attempt}/2")
    _hud_covered(False)
    return False


def _close_open_menu() -> None:
    """Close whatever menu is on top, then the one under it. One click is not enough."""
    try:
        for _ in range(3):
            if not _running():
                return
            if _yellow_at(areas.AREA_CLOSE_SAMPLE):
                log.info("[MENU] closing area panel")
                _click(areas.AREA_CLOSE_CLICK)
                _settle()
                continue
            if _yellow_at(TP_CLOSE_SAMPLE):
                log.info("[MENU] closing teleport list")
                _click(TP_CLOSE_CLICK)
                _settle()
                continue
            if _yellow_at(MENU_CLOSE_SAMPLE):
                log.info("[MENU] closing monitor menu")
                _click(MENU_CLOSE_CLICK)
                _settle()
                continue
            return
        log.warning("[MENU] menus still open after three closes")
    finally:
        _hud_covered(False)


def _rgb_at(pt):
    x, y = geom.point(*pt)
    return vision.pixel_rgb(x, y)


def _fmt_rgb(got) -> str:
    if not got:
        return "none"
    return "rgb(%d,%d,%d)" % tuple(int(c) for c in got)


def _probe_point(label: str, pt, want=None, tol: float = 0.10) -> tuple:
    x, y = geom.point(*pt)
    got = vision.pixel_rgb(x, y)
    match = ""
    if want is not None:
        ok = vision.color_close(got, want, tol)
        match = f" want={_fmt_rgb(want)} match={ok} tol={tol:.0%}"
    log.info(f"[PROBE] {label} ref={int(pt[0])},{int(pt[1])} screen={x},{y} {_fmt_rgb(got)}{match}")
    return x, y, got


def _probe_box(label: str, box, want, tol: float = 0.10):
    x1, y1, x2, y2 = geom.box(*box)
    got = vision.average_rgb(x1, y1, x2, y2)
    ok = vision.color_close(got, want, tol)
    log.info(
        f"[PROBE] {label} ref={tuple(int(v) for v in box)} "
        f"screen=({x1},{y1})-({x2},{y2}) avg={_fmt_rgb(got)} "
        f"want={_fmt_rgb(want)} match={ok} tol={tol:.0%}"
    )
    return ok, got


def _wait_menu(box, color, sample, timeout=2.5, label="menu") -> bool:
    # The menu animates in. Wait, then three reads. One flicker does not count.
    time.sleep(0.25)
    hits = 0
    last_ok, last_got = False, None
    close_yellow = False
    for i in range(3):
        if not _running():
            log.info(f"[PROBE] {label} aborted, bot stopped")
            return False
        last_ok, last_got = _box_matches(box, color)
        close_yellow = _yellow_at(sample)
        log.info(
            f"[PROBE] {label} read {i + 1}/3 avg={_fmt_rgb(last_got)} "
            f"match={last_ok} close_yellow={close_yellow}"
        )
        if last_ok and close_yellow:
            hits += 1
        if i < 2:
            time.sleep(0.25)
    if hits >= 2:
        log.info(f"[PROBE] {label} seen on {hits}/3 reads")
        return True
    sx, sy = geom.point(*sample)
    close_rgb = vision.pixel_rgb(sx, sy)
    x1, y1, x2, y2 = geom.box(*box)
    log.warning(
        f"[PROBE] {label} NOT seen on {hits}/3 reads "
        f"box screen=({x1},{y1})-({x2},{y2}) avg={_fmt_rgb(last_got)} want={_fmt_rgb(color)} match={last_ok} "
        f"close ref={int(sample[0])},{int(sample[1])} screen={sx},{sy} {_fmt_rgb(close_rgb)} yellow={close_yellow}"
    )
    return False


def _zone_row(zone: dict) -> str:
    """open if the map can be entered, locked if the whole map is the darker gray."""
    pt = (areas.ZONE_ROW_X, zone["menu"][1])
    _x, _y, got = _probe_point(f"{zone['label']} map row", pt)
    if vision.color_close(got, areas.ZONE_LOCKED_GRAY, 0.08):
        log.info(f"[AREA] {zone['label']} map row is the darker locked gray")
        return "locked"
    if vision.color_close(got, areas.ZONE_OPEN_GRAY, 0.08):
        log.info(f"[AREA] {zone['label']} map row is the lighter open gray")
    else:
        log.info(f"[AREA] {zone['label']} map row is neither stored gray, opening it anyway")
    return "open"


def _button_open(pt) -> bool:
    # The click sits on the TELEPORT label, which is black. The yellow fill is just above and below it.
    # Three reads after the panel has had time to paint. Two yellow reads means it is open.
    x, y = pt
    time.sleep(0.25)
    hits = 0
    for i in range(3):
        if not _running():
            return False
        above = _yellow_at((x, y - 18))
        below = _yellow_at((x, y + 18))
        center = _yellow_at((x, y))
        yellow = above or below or center
        log.info(f"[PROBE] button read {i + 1}/3 above={above} center={center} below={below}")
        if yellow:
            hits += 1
        if i < 2:
            time.sleep(0.25)
    log.info(f"[PROBE] button yellow {hits}/3")
    return hits >= 2


def _limit() -> int:
    return max(1, int(getattr(config, "ROUTE_REDO_LIMIT", 5) or 5))


def _forget_run() -> None:
    global _scanned, _already_there, _scan_horizon
    _session_owned.clear()
    _seen_locked.clear()
    _blocked.clear()
    _strikes.clear()
    _scanned = False
    _already_there = None
    _scan_horizon = 0.0


def _regress(rid: str, reason: str) -> None:
    """Give up on this room, and every later room, for the rest of the prestige."""
    idx = next((i for i, r in enumerate(areas.ROOMS) if r["id"] == rid), None)
    if idx is None:
        return
    names = []
    for entry in areas.ROOMS[idx:]:
        _session_owned.discard(entry["id"])
        _strikes.pop(entry["id"], None)
        _blocked.add(entry["id"])
        names.append(entry["label"])
    log.warning(f"[AREA] falling back from {', '.join(names)} — {reason}")
    _status(f"Falling back from {areas.ROOMS[idx]['label']}")


def _note_fail(key: str, reason: str) -> None:
    _strikes[key] = _strikes.get(key, 0) + 1
    n = _strikes[key]
    lim = _limit()
    log.warning(f"[AREA] {key} failed {n}/{lim} — {reason}")
    if n < lim:
        return
    _strikes.pop(key, None)
    if key in ("menu", "hub"):
        if bool(getattr(config, "FORCE_RESTART_ON_FAILURE", False)):
            _force_restart(reason)
        else:
            log.warning("[AREA] force restart is off, retrying from the hub")
        return
    _regress(key, reason)


def _force_restart(reason: str) -> None:
    _status("Force restart")
    _forget_run()
    try:
        from fr_flow import menu_join_flow
        ok = menu_join_flow(reason)
        log.info("[AREA] force restart %s" % ("back in game" if ok else "did not get back in"))
    except Exception as exc:
        log.warning(f"[AREA] force restart failed: {exc}")


def _note_ok(key: str) -> None:
    _strikes.pop(key, None)


def teleport_hub() -> bool:
    _status("Opening monitor menu")
    if not open_main_menu():
        return False
    if not _settle():
        return False
    _status("Teleport")
    _click(MENU_TELEPORT)
    if not _settle():
        return False
    if not _wait_menu(TP_BOX, TP_COLOR, TP_CLOSE_SAMPLE, label="teleport list"):
        log.warning("[HUB] teleport list missed, clicking Teleport again")
        _click(MENU_TELEPORT)
        if not _settle() or not _wait_menu(TP_BOX, TP_COLOR, TP_CLOSE_SAMPLE, label="teleport list retry"):
            log.warning("[HUB] teleport list not seen")
            _close_open_menu()
            return False
    if not _settle():
        return False
    _status("Hub")
    _click(TP_HUB)
    if not _settle():
        return False
    return True


def _zone_button(entry: dict, hop_to: dict | None = None) -> str:
    """Open this zone's menu and look at the room's teleport button. Does not travel.

    yellow — menu left open, button is yellow
    hopped — the room was locked, so the other button on the same panel was clicked
    locked — button is not yellow, menu closed
    menu   — the zone menu never came up
    """
    zone = areas.zone(entry["zone"])
    if not zone or not zone.get("color"):
        log.warning(f"[AREA] {entry['label']} has no menu color yet")
        return "menu"
    if not open_main_menu():
        return "menu"
    if not _settle():
        return "menu"
    _click(MENU_TELEPORT)
    if not _settle():
        return "menu"
    if not _wait_menu(TP_BOX, TP_COLOR, TP_CLOSE_SAMPLE, label="teleport list"):
        log.warning("[AREA] teleport list missed, clicking Teleport again")
        _click(MENU_TELEPORT)
        if not _settle() or not _wait_menu(TP_BOX, TP_COLOR, TP_CLOSE_SAMPLE, label="teleport list retry"):
            log.warning("[AREA] teleport list not seen")
            _close_open_menu()
            return "menu"
    if not _settle():
        return "menu"
    row = _zone_row(zone)
    if row == "locked":
        log.info(f"[AREA] {entry['label']} not clicked, {zone['label']} map is locked")
        _click(TP_CLOSE_CLICK)
        return "locked"
    log.info(f"[AREA] opening {zone['label']} for {entry['label']}")
    _click(zone["menu"])
    if not _settle():
        return "menu"
    if not _wait_menu(areas.AREA_BOX, zone["color"], areas.AREA_CLOSE_SAMPLE, label=f"{zone['label']} panel"):
        log.warning(f"[AREA] {zone['label']} panel missed, clicking the map again")
        _click(zone["menu"])
        if not _settle() or not _wait_menu(areas.AREA_BOX, zone["color"], areas.AREA_CLOSE_SAMPLE, label=f"{zone['label']} panel retry"):
            log.warning(f"[AREA] {zone['label']} panel not seen, expected bottom strip {_fmt_rgb(zone['color'])}")
            _close_open_menu()
            return "menu"
    x, y = entry["click"]
    _probe_point(f"{entry['label']} button above", (x, y - 18), (247, 255, 26))
    _probe_point(f"{entry['label']} button center", (x, y))
    _probe_point(f"{entry['label']} button below", (x, y + 18), (247, 255, 26))
    if not _button_open(entry["click"]):
        got = _rgb_at((x, y - 18))
        kind = "locked gray" if vision.color_close(got, areas.ZONE_LOCKED_GRAY, 0.08) else "not yellow"
        log.warning(f"[AREA] {entry['label']} area button is {kind}, room is not open")
        if hop_to and hop_to.get("zone") == entry["zone"] and _yellow_at((hop_to["click"][0], hop_to["click"][1] - 18)):
            global _already_there
            if _already_there == hop_to["id"]:
                log.info(f"[AREA] already in {hop_to['label']}, not teleporting there again")
                _close_open_menu()
                return "hopped"
            log.info(f"[AREA] {hop_to['label']} is on this same panel, clicking it instead of closing")
            _click(hop_to["click"])
            _hud_covered(False)
            _already_there = hop_to["id"]
            return "hopped"
        _click(areas.AREA_CLOSE_CLICK)
        return "locked"
    log.info(f"[AREA] {entry['label']} area button is yellow")
    return "yellow"


def teleport_room(entry: dict) -> str:
    """Travel. ok, locked, or menu. Only called when the next action starts in this room."""
    global _already_there
    if _already_there == entry["id"]:
        log.info(f"[AREA] {entry['label']} was already clicked, not opening the menu again")
        _already_there = None
        return "ok"
    _status(f"Teleport {entry['label']}")
    status = _zone_button(entry)
    log.info(f"[AREA] teleport {entry['label']} button={status}")
    if status != "yellow":
        return status
    if not _settle():
        return "menu"
    _click(entry["click"])
    _hud_covered(False)
    if not _settle():
        return "menu"
    log.info(f"[AREA] teleported to {entry['label']}")
    return "ok"


def _room_open(entry: dict) -> str:
    """Look only. open, locked, or menu.

    A yellow button is clicked. The next teleport to this room does not open the menu again.
    """
    global _already_there
    status = _zone_button(entry)
    log.info(f"[AREA] look at {entry['label']} button={status}")
    if status == "yellow":
        log.info(f"[AREA] {entry['label']} is yellow, teleporting from the open menu")
        _click(entry["click"])
        _hud_covered(False)
        _settle()
        _already_there = entry["id"]
        return "open"
    return status


def _scan_open_rooms(stone: float) -> bool:
    """Open the teleport list once. Read the rows before opening any map.

    The scan starts at the first checked zone. A later checked zone is opened
    only when current stone covers that zone's unlock. If its first room is
    still locked, the bot steps back. Earlier checked zones are not skipped
    unless that later zone is actually unlocked and the stone is already there.
    """
    global _already_there
    _unlocked, farm = areas.flags()
    if not farm:
        log.info("[AREA] no maps selected, hub rock only")
        return True
    log.info("[AREA] scanning open rooms in one menu")
    if not open_main_menu():
        return False
    if not _settle():
        return False
    _click(MENU_TELEPORT)
    if not _settle() or not _wait_menu(TP_BOX, TP_COLOR, TP_CLOSE_SAMPLE, label="teleport list"):
        log.warning("[AREA] scan missed the teleport list, clicking it again")
        _click(MENU_TELEPORT)
        if not _settle() or not _wait_menu(TP_BOX, TP_COLOR, TP_CLOSE_SAMPLE, label="teleport list retry"):
            log.warning("[AREA] scan could not open the teleport list")
            _close_open_menu()
            return False
    visible = []
    for zone in areas.ZONES:
        if not zone.get("color"):
            break
        if not _running():
            _close_open_menu()
            return False
        if _zone_row(zone) == "locked":
            log.info(f"[AREA] scan stops at {zone['label']}, that map is locked")
            break
        visible.append(zone)
    if not visible:
        log.warning("[AREA] scan saw no open map")
        _close_open_menu()
        return False
    pool = [zone for zone in visible if zone["id"] in farm] or list(visible)
    affordable = []
    for zone in pool:
        cost = areas.zone_entry_cost(zone["id"])
        if cost is None or stone >= cost:
            affordable.append(zone)
    order = affordable or pool[:1]

    def _back_to_list() -> bool:
        if _yellow_at(areas.AREA_CLOSE_SAMPLE):
            _click(areas.AREA_CLOSE_CLICK)
            if not _settle():
                return False
        on_list, _got = _box_matches(TP_BOX, TP_COLOR)
        if on_list and _yellow_at(TP_CLOSE_SAMPLE):
            return True
        if not open_main_menu():
            return False
        _click(MENU_TELEPORT)
        if not _settle() or not _wait_menu(TP_BOX, TP_COLOR, TP_CLOSE_SAMPLE, label="teleport list"):
            _close_open_menu()
            return False
        return True

    def _open_panel(zone) -> bool:
        log.info(f"[AREA] scan opening {zone['label']}")
        _click(zone["menu"])
        if not _settle() or not _wait_menu(areas.AREA_BOX, zone["color"], areas.AREA_CLOSE_SAMPLE, label=f"{zone['label']} panel"):
            log.warning(f"[AREA] scan could not open {zone['label']}")
            _close_open_menu()
            return False
        return True

    def _read_rooms(zone):
        found_rooms = [r for r in areas.ROOMS if r["zone"] == zone["id"]]
        opened = False
        for room in found_rooms:
            if not _running():
                return None
            if _button_open(room["click"]):
                if room is found_rooms[0]:
                    opened = True
                _session_owned.add(room["id"])
                _seen_locked.discard(room["id"])
                log.info(f"[AREA] scan {room['label']} is yellow")
            else:
                _seen_locked.add(room["id"])
                log.info(f"[AREA] scan {room['label']} is locked, later rooms stay locked")
                break
        return opened, found_rooms

    target = order[-1]
    earlier = [zone["label"] for zone in pool if areas.ZONES.index(zone) < areas.ZONES.index(target)]
    if earlier:
        log.info(
            f"[AREA] stone covers {', '.join(earlier)}, checking {target['label']} "
            "— earlier checked zones stay unless this one is already unlocked"
        )
    idx = len(order) - 1
    first_open = False
    rooms = []
    while idx >= 0:
        target = order[idx]
        if idx < len(order) - 1:
            log.info(f"[AREA] {target['label']} is still a checked zone, opening it")
            if not _back_to_list():
                return False
        if not _open_panel(target):
            return False
        read = _read_rooms(target)
        if read is None:
            _close_open_menu()
            return False
        first_open, rooms = read
        if first_open or idx == 0:
            break
        log.info(f"[AREA] {rooms[0]['label']} is locked, stepping back to the previous checked zone")
        _seen_locked.discard(rooms[0]["id"])
        idx -= 1
    if first_open and stone >= float(areas.zone_entry_cost(target["id"]) or 0):
        order_ids = [z["id"] for z in areas.ZONES]
        cut = order_ids.index(target["id"])
        for room in areas.ROOMS:
            if order_ids.index(room["zone"]) < cut:
                _session_owned.add(room["id"])
                _seen_locked.discard(room["id"])
        log.info(f"[AREA] earlier maps marked open because {rooms[0]['label']} is yellow")
    found = [r["label"] for r in areas.ROOMS if r["id"] in _session_owned]
    _unlocked, farm = areas.flags()
    if not farm:
        log.info("[AREA] maps are off, not clicking a room")
        _close_open_menu()
        return True
    step = areas.decide(stone, _session_owned, _blocked)
    travel = step.get("room") if step["kind"] in ("farm", "unlock") else None
    if travel and travel["id"] in _session_owned and travel["zone"] == target["id"]:
        log.info(f"[AREA] {travel['label']} is the next stop and it is already on screen, clicking it")
        _click(travel["click"])
        _hud_covered(False)
        _settle()
        _already_there = travel["id"]
        log.info(f"[AREA] scan done, open: {', '.join(found) or 'none'}")
        return True
    _close_open_menu()
    log.info(f"[AREA] scan done, open: {', '.join(found) or 'none'}")
    return True


def _needs_scan(stone: float) -> bool:
    """Look again when stone can now pay for a checked room we have not seen open."""
    if not _scanned:
        return True
    _unlocked, farm = areas.flags()
    if not farm:
        return False
    owned = set(_session_owned)
    owned.add("astra1")
    last = 0
    for i, room in enumerate(areas.ROOMS):
        if room["id"] in owned:
            last = i
    for room in areas.ROOMS[last + 1:]:
        cost = float(room["cost"] or 0)
        if cost > stone:
            return False
        if room["zone"] in farm and room["id"] not in owned and cost > _scan_horizon:
            return True
    return False


def _play(path: str, label: str) -> bool:
    _status(label)
    log.info(f"[MACRO] start {label} file={path}")
    if not os.path.isfile(path):
        log.warning(f"[MACRO] missing file {path}")
        return False
    try:
        from macro_engine.playback import MacroEngine
    except Exception as exc:
        log.warning(f"[MACRO] engine import failed: {exc}")
        return False
    import control
    engine = MacroEngine(os.path.join(BOT_DIR, "macros"))
    control.track_engine(engine)
    try:
        if not engine.play_path_once(path, label, 1):
            log.warning(f"[MACRO] {label} refused to start")
            return False
        while engine.is_running():
            if not _running():
                log.info(f"[MACRO] {label} stopped because the bot stopped")
                engine.stop()
                return False
            time.sleep(0.05)
        if not _running():
            log.info(f"[MACRO] {label} ended after the bot stopped")
            return False
        log.info(f"[MACRO] finished {label}")
        return True
    finally:
        control.clear_engine(engine)


def _read_region(box) -> tuple[str, float | None]:
    x1, y1, x2, y2 = geom.box(*box)
    raw = vision.read_text(x1, y1, x2, y2)
    return raw, notation.parse_st_number(raw)


def _same_scale(a: float, b: float, factor: float = 4) -> bool:
    if a <= 0 or b <= 0:
        return False
    hi, lo = (a, b) if a >= b else (b, a)
    return hi / lo <= factor


def _confirm_stone(n: int = 3, gap: float = 0.25):
    """Three stone reads. A value counts only when two of them agree.

    One wild suffix (1.7T then 81T) is thrown out. Returns (value, raws) or (None, raws).
    """
    raws = []
    vals = []
    for i in range(n):
        if not _running():
            return None, raws
        if i:
            time.sleep(gap)
        raw, val = _read_region(STONE_BOX)
        raws.append(raw or "")
        vals.append(val)
        log.info(f"[OCR] confirm {i + 1}/{n} '{raw}' -> {val}")
    good = [v for v in vals if v is not None and v > 0]
    if len(good) < 2:
        log.warning(f"[OCR] confirm failed, parsed {good} from {raws}")
        return None, raws
    ordered = sorted(good)
    mid = ordered[len(ordered) // 2]
    close = [v for v in ordered if _same_scale(v, mid)]
    if len(close) < 2:
        log.warning(f"[OCR] confirm disagreed {good}")
        return None, raws
    agreed = close[len(close) // 2]
    x1, y1, x2, y2 = geom.box(*STONE_BOX)
    tess_raw = vision.read_stone_easyocr(x1, y1, x2, y2)
    tess_val = notation.parse_st_number(tess_raw)
    log.info(f"[OCR] tesseract '{tess_raw}' -> {tess_val}")
    glyph_has_letter = any(any(ch.isalpha() for ch in (raw or "")) for raw in raws)
    tess_has_letter = any(ch.isalpha() for ch in (tess_raw or ""))
    if (
        tess_val
        and tess_has_letter
        and not glyph_has_letter
        and tess_val > agreed * 50
    ):
        log.warning(
            f"[OCR] glyph read had no suffix, tesseract '{tess_raw}' -> {tess_val:.6g}, using that"
        )
        agreed = tess_val
    elif tess_val and tess_val < agreed and _same_scale(tess_val, agreed):
        log.warning(f"[OCR] glyph {agreed:.6g} vs tesseract {tess_val:.6g}, using the smaller")
        agreed = tess_val
    log.info(f"[OCR] confirm agreed {agreed:.6g} from {close}")
    return agreed, raws


def _play_lines(lines: list[str], label: str) -> bool:
    """Run clicks through the macro player. The hand-rolled click loop moves
    the cursor across the buttons and Fortnite drops the clicks."""
    import tempfile
    path = os.path.join(tempfile.gettempdir(), "st_manual_strength.macro")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    return _play(path, label)


def _spam_upgrades() -> bool:
    """The recorded upgrade macro. Do not rebuild the clicks here.
    A generated list pre-scales the points and the game slingshots them."""
    _status("Manual strength")
    log.info(f"[MS] playing recorded upgrade macro {STRENGTH_MACRO}")
    ok = _play(STRENGTH_MACRO, "Manual strength")
    if not ok:
        log.warning("[MS] upgrade playback did not finish")
    return ok


def _upgrade_menu_open() -> bool:
    adv_ok, _ = _box_matches(ADV_BOX, ADV_COLOR)
    if adv_ok and _yellow_at(ADV_CLOSE_SAMPLE):
        return True
    basic_ok, _ = _box_matches(BASIC_BOX, BASIC_COLOR)
    if basic_ok and _yellow_at(BASIC_CLOSE_SAMPLE):
        return True
    return False


def _close_strength() -> bool:
    """Move, wait, then click. F is not sent until this window is actually gone."""
    for attempt in range(1, 4):
        if not _running():
            return False
        if not _upgrade_menu_open():
            log.info("[MS] strength window is closed")
            return True
        cx, cy = geom.point(*ADV_CLOSE_CLICK)
        log.info(f"[MS] close attempt {attempt}/3 at {cx},{cy}")
        ok = _play_lines([
            f"MOUSE_MOVE_ABS:{cx},{cy}",
            "DELAY:250",
            "MOUSE_LEFT_DOWN",
            "DELAY:25",
            "MOUSE_LEFT_UP",
            "DELAY:400",
        ], "Close strength")
        if not ok:
            return False
        if not _upgrade_menu_open():
            log.info("[MS] strength window closed")
            return True
        log.warning("[MS] close click did not land, window still open")
    if _upgrade_menu_open():
        log.warning("[MS] menu still open after 3 closes — not pressing pickaxe")
        return False
    return True


def _pickaxe_key() -> str:
    return str(getattr(config, "PICKAXE_EQUIP_BINDING", None) or config._cfg.get("PICKAXE_EQUIP_BINDING", "F") or "F")


def _press_pickaxe() -> bool:
    """Same key path as a macro. A raw tap right after the close gets eaten."""
    key = _pickaxe_key()
    vk = actions.vk_of(key)
    log.info(f"[MS] pressing pickaxe {key}")
    return _play_lines([
        "DELAY:500",
        f"KEY_PRESS:{vk:02X}",
        "DELAY:250",
    ], f"Pickaxe {key}")


def _equip_pickaxe() -> bool:
    for attempt in range(1, 4):
        if not _running():
            return False
        if _upgrade_menu_open():
            log.warning(f"[MS] upgrade menu open, closing before pickaxe (try {attempt}/3)")
            _stop_hit()
            if not _close_strength():
                return False
        if not _press_pickaxe():
            return False
        if not _upgrade_menu_open():
            log.info("[MS] pickaxe pressed, upgrade menu is closed")
            return True
        log.warning(f"[MS] upgrade menu still open after pickaxe try {attempt}/3")
    return False


def _begin_hit() -> bool:
    """Left click on the monitor item opens the upgrade menu. Don't mine into it."""
    import control
    for attempt in range(1, 4):
        if not _running():
            return False
        if not _equip_pickaxe():
            return False
        log.info(f"[HUB] mine click {attempt}/3, checking the upgrade menu stays shut")
        actions.left_down()
        if not control.sleep(0.4):
            _stop_hit()
            return False
        if not _upgrade_menu_open():
            log.info("[HUB] mining, upgrade menu stayed closed")
            return True
        log.warning("[HUB] left click opened the upgrade menu — pickaxe did not land")
        _stop_hit()
    log.warning("[HUB] still opening the upgrade menu, not mining")
    _stop_hit()
    return False


def open_manual_strength() -> bool:
    """Monitor key, then left click. Basic window gets one click on Advanced."""
    _stop_hit()
    _status("Opening manual strength")
    if not _settle():
        return False
    actions.tap_key(str(getattr(config, "MONITOR_ITEM_BINDING", "2")))
    if not _settle():
        return False
    actions.left_click()
    if not _settle():
        return False
    switched = False
    end = time.perf_counter() + 2.5
    while time.perf_counter() < end and _running():
        adv_ok, _ = _box_matches(ADV_BOX, ADV_COLOR)
        basic_ok, _ = _box_matches(BASIC_BOX, BASIC_COLOR)
        adv_close = _yellow_at(ADV_CLOSE_SAMPLE)
        basic_close = _yellow_at(BASIC_CLOSE_SAMPLE)
        if basic_ok and basic_close and not (adv_ok and adv_close):
            if not switched:
                log.info("[MS] basic window, clicking Advanced")
                _status("Switching to advanced")
                if not _settle():
                    return False
                _click(BASIC_ADV_CLICK)
                switched = True
                if not _settle():
                    return False
            else:
                time.sleep(0.1)
            continue
        if adv_ok and adv_close:
            log.info("[MS] advanced window confirmed")
            if not _spam_upgrades():
                return False
            if not _running():
                return False
            if not _close_strength():
                return False
            if not _equip_pickaxe():
                return False
            return True
        time.sleep(0.1)
    log.warning("[HUB] advanced upgrade window not confirmed")
    _probe_box("advanced window", ADV_BOX, ADV_COLOR)
    _probe_box("basic window", BASIC_BOX, BASIC_COLOR)
    _probe_point("advanced close", ADV_CLOSE_SAMPLE, (247, 255, 26))
    _probe_point("basic close", BASIC_CLOSE_SAMPLE, (247, 255, 26))
    return False


def _changed(prev, cur) -> bool:
    if prev is None or cur is None:
        return False
    return cur != prev


def _overlay(state, stone_raw, stone, shard_raw, shards):
    try:
        from overlay import set_overlay
        set_overlay(
            status="PRESTIGE",
            goal=state,
            stone=stone_raw or "—",
            shards=shard_raw or "—",
        )
    except Exception:
        pass
    if not bool(getattr(config, "DEBUG_OVERLAY", True)) or bool(getattr(config, "DISABLE_OVERLAYS", False)):
        debug_overlay.hide()
        return
    lines = [
        "ST Bot  ·  Prestige",
        state,
        f"stone  {stone_raw or '—'}  ({stone if stone is not None else '—'})",
        f"shards {shard_raw or '—'}  ({shards if shards is not None else '—'})",
        f"threshold {config.shard_goal():g}",
        f"upgrade every {getattr(config, 'HIT_BEFORE_UPGRADE_SECONDS', 60)}s",
        "upgrade clicks: manual_strength.macro",
    ]
    debug_overlay.set_lines(lines)


def _prestige_panel_open() -> bool:
    """Is the prestige panel still painted? Two reads, so one flicker does not count."""
    for i in range(2):
        if not _running():
            return False
        ok, got = _box_matches(PR_BOX, PR_COLOR)
        close_yellow = _yellow_at(PR_CLOSE_SAMPLE)
        log.info(
            f"[PRESTIGE] panel read {i + 1}/2 avg={_fmt_rgb(got)} "
            f"match={ok} close_yellow={close_yellow}"
        )
        if not (ok and close_yellow):
            return False
        if i == 0:
            time.sleep(0.15)
    return True


def _prestige_click() -> str:
    """Click the prestige button, wait a second, look at the panel. Up to PR_TRIES clicks.
    Returns "prestiged" when the panel is gone, "stuck" when it is still up, "stop" on F9."""
    import control
    for attempt in range(1, PR_TRIES + 1):
        if not _running():
            return "stop"
        log.info(f"[PRESTIGE] click {attempt}/{PR_TRIES}")
        _click_yellow(PR_BTN_CLICK, PR_BTN_SAMPLE)
        if not control.sleep(PR_RECHECK):
            return "stop"
        if not _prestige_panel_open():
            log.info(f"[PRESTIGE] panel closed after click {attempt}/{PR_TRIES}")
            return "prestiged"
        log.warning(f"[PRESTIGE] panel still open after click {attempt}/{PR_TRIES}")
    return "stuck"


def _close_prestige_panel() -> None:
    """Close the prestige panel, then the monitor menu under it. One click is not enough."""
    try:
        for _ in range(4):
            if not _running():
                return
            if _yellow_at(PR_CLOSE_SAMPLE):
                log.info("[PRESTIGE] closing the prestige panel")
                _click(PR_CLOSE_CLICK)
                _settle()
                continue
            if _yellow_at(MENU_CLOSE_SAMPLE):
                log.info("[PRESTIGE] closing the monitor menu")
                _click(MENU_CLOSE_CLICK)
                _settle()
                continue
            log.info("[PRESTIGE] menus are closed")
            return
        log.warning("[PRESTIGE] menus still open after four closes")
    finally:
        _hud_covered(False)


def _prestige_landed(need: float) -> bool:
    """After the panel is closed: shards back under the goal means the prestige went through."""
    import control
    if not control.sleep(0.5):
        return False
    for i in range(3):
        if not _running():
            return False
        raw, value, gate, _rgb = _read_shards()
        log.info(f"[PRESTIGE] landed check {i + 1}/3 gate={gate} shards='{raw}' -> {value}")
        if gate and value is not None:
            return value < need
        if i < 2 and not control.sleep(0.4):
            return False
    log.warning("[PRESTIGE] shard plate unreadable after the close, treating it as not prestiged")
    return False


def do_prestige(shards: float) -> bool:
    _status(f"Prestige at {shards:g} shards")
    _stop_hit()
    if not open_main_menu():
        return False
    if not _settle():
        return False
    _click(MENU_PRESTIGE)
    if not _settle():
        return False
    if not _wait_menu(PR_BOX, PR_COLOR, PR_CLOSE_SAMPLE, label="prestige menu"):
        log.warning("[HUB] prestige menu not seen")
        return False
    _probe_point("prestige button", PR_BTN_SAMPLE, (247, 255, 26))
    if not _yellow_at(PR_BTN_SAMPLE):
        log.warning("[HUB] prestige button is not yellow, closing")
        _click_yellow(PR_CLOSE_CLICK, PR_CLOSE_SAMPLE)
        return False
    if not _settle():
        return False
    outcome = _prestige_click()
    if outcome == "stop":
        _hud_covered(False)
        return False
    if outcome == "stuck":
        # The button misses sometimes and the panel just sits there. Close it so the
        # loop is never left staring at a menu, then read the shards to see if it landed.
        log.warning(f"[PRESTIGE] panel still open after {PR_TRIES} clicks, closing it")
        _close_prestige_panel()
        if not _prestige_landed(config.shard_goal()):
            log.warning("[PRESTIGE] not prestiged, the loop mines and tries again")
            return False
        log.info("[PRESTIGE] the panel was stale, the prestige did go through")
    import control
    _forget_run()
    control.finish_prestige(float(shards or 0))
    global _spawned_hub
    _spawned_hub = True
    _status(f"Prestiged  {shards:g} shards")
    control.sleep(2.0)
    _hud_covered(False)
    return True


def _get_easyocr_shard_reader() -> object:
    """Lazy-init singleton EasyOCR reader na CPU (detector=True, bez CRAFT)."""
    global _easyocr_shard_reader
    if _easyocr_shard_reader is None:
        import easyocr

        _easyocr_shard_reader = easyocr.Reader(
            ["en"], gpu=False, detector=True, quantize=False, verbose=False
        )
    return _easyocr_shard_reader


def read_shards_easyocr(x1: int, y1: int, x2: int, y2: int) -> str:
    """Czyta wartość shardów za pomocą EasyOCR zamiast Tesseracta.

    Args:
        x1, y1, x2, y2: Współrzędne boxu w pixelach ekranu (absolutne).

    Returns:
        Oczyszczony tekst zawierający cyfry.
        Zwraca pusty string, gdy czytanie nie powiedzie się.
    """
    try:
        from vision import _mss_grab
        import cv2

        # Pobierz klatkę z ekranu
        rgb = _mss_grab(x1, y1, x2, y2)
        if rgb is None or rgb.size == 0:
            return ""

        # EasyOCR lubi format BGR (OpenCV)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

        # Zwiększ rozdzielczość – shardy mają tylko 45 px wysokości,
        # powiększenie 3x znacznie poprawia dokładność CRNN.
        h, w = bgr.shape[:2]
        bgr_resized = cv2.resize(bgr, (w * 3, h * 3), interpolation=cv2.INTER_CUBIC)

        # Pobierz readera (singleton)
        reader = _get_easyocr_shard_reader()

        # Odczytaj tekst – detail=0 zwraca tylko tekst bez bbox/confidence
        result = reader.readtext(bgr_resized, detail=0)

        # Normalizacja wyniku do listy tekstów.
        if isinstance(result, str):
            texts = [result]
        elif isinstance(result, list) and result and isinstance(result[0], str):
            texts = result
        else:
            # niektóre wersje zwracają listę krotek (bbox, text, conf)
            texts = [t[1] if isinstance(t, (list, tuple)) else str(t) for t in result]

        # Filtruj wyniki: zostawiamy te zawierające cyfry.
        # Shardy to liczby (np. 4000, 5.5K itp.).
        numeric_whitelist = set("0123456789. ")
        best = ""
        best_len = -1
        for txt in texts:
            cleaned = "".join(ch for ch in txt if ch in numeric_whitelist)
            # Musi zawierać przynajmniej jedną cyfrę
            if any(c.isdigit() for c in cleaned) and len(cleaned) > best_len:
                best = cleaned
                best_len = len(cleaned)

        # Ostatnia ochrona: jeśli nic nie znaleziono, zwróć najdłuższy tekst
        if not best and texts:
            best = max(texts, key=len)

        return best.strip() if best else ""
    except Exception:
        return ""


def _read_shards():
    ok, got = _box_matches(SHARD_GATE, SHARD_GATE_COLOR, 0.05)
    if not ok:
        return "", None, False, got
    # Najpierw próba EasyOCR
    easy_raw = read_shards_easyocr(SHARD_BOX[0], SHARD_BOX[1], SHARD_BOX[2], SHARD_BOX[3])
    if easy_raw and any(c.isdigit() for c in easy_raw):
        return easy_raw, int(easy_raw) if easy_raw.isdigit() else float(easy_raw), True, got
    # Fallback do starego czytnika (vision.read_text)
    raw, value = _read_region(SHARD_BOX)
    return raw, value, True, got


def _stone_burst(n: int = 4, gap: float = 0.2):
    """Several stone reads. None if the bot stopped. Empty if OCR missed them all."""
    samples = []
    raws = []
    for i in range(n):
        if not _running():
            return None
        raw, val = _read_region(STONE_BOX)
        raws.append(raw or "")
        if val is not None:
            samples.append(val)
        if i + 1 < n:
            time.sleep(gap)
    log.info(f"[OCR] burst x{n} raw={raws} parsed={samples}")
    return samples


def _mine_until_upgrade_or_prestige(goal: float | None = None, stay: bool = False) -> str:
    _hud_covered(False)
    # One left-down is not a hold. The game drops it, so the button is sent again
    # every tick until we mean to let go. The first click is checked: if the
    # monitor item is still out, that click opens the upgrade menu.
    if not _begin_hit():
        return "stall"
    if not bool(getattr(config, "MANUAL_STRENGTH", True)):
        log.info("[HUB] manual strength is off — just hitting, no upgrade menu")
    log.info("[HUB] holding left mouse")
    started = time.perf_counter()
    last_hold = started
    last_food = started + 0.5
    food_logged = False
    gate_warned = False
    grew = False
    last_sense = started
    phase = 0
    pending = []
    anchor = None
    no_gain_since = started
    stone_raw, shard_raw = "", ""
    stone = shards = None
    need = config.shard_goal()
    every = max(5, int(getattr(config, "HIT_BEFORE_UPGRADE_SECONDS", 60) or 60))
    while _running():
        now = time.perf_counter()
        if now - last_hold >= 0.25:
            actions.left_down()
            last_hold = now
        if bool(getattr(config, "FOOD_ENABLED", True)) and now - last_food >= 1.0:
            last_food = now
            key = str(getattr(config, "FOOD_KEY", "I") or "I")
            if not food_logged:
                log.info(f"[HUB] food {key} every 1s")
                food_logged = True
            actions.tap_key(key)
        # One screen check per second. Stone, shards, then the upgrade menu.
        # They used to fire on the same tick, and that burst is what stalls the game.
        if now - last_sense >= 1.0:
            last_sense = now
            import dashboard
            goal_txt = "none" if goal is None else f"{goal:.3g}"
            if phase == 0:
                stone_raw, stone = _read_region(STONE_BOX)
                log.info(f"[OCR] stone='{stone_raw}' -> {stone} goal={goal_txt}")
                dashboard.update_state(stone=stone_raw, stone_value=stone)
                if stone is not None:
                    pending.append(stone)
                    if anchor is None:
                        anchor = stone
                        no_gain_since = now
                        log.info(f"[OCR] stone anchor {anchor}")
                if goal is not None and stone is not None and stone >= goal:
                    log.info(f"[OCR] stone {stone} looks past {goal}, confirming before unlock")
                    confirmed, _raws = _confirm_stone()
                    if confirmed is not None and confirmed >= goal:
                        _stop_hit()
                        log.info(f"[OCR] confirmed stone {confirmed:.6g} reached goal {goal}")
                        _status("Stone reached")
                        return "unlock"
                    log.info(f"[OCR] goal spike ignored, confirm={confirmed} goal={goal}")
            elif phase == 1:
                shard_raw, shards, gate, gate_rgb = _read_shards()
                if gate:
                    log.info(f"[OCR] shards='{shard_raw}' -> {shards} need={need:g} gate={_fmt_rgb(gate_rgb)}")
                    dashboard.update_state(shards=shard_raw, shards_value=shards)
                else:
                    log.info(
                        f"[OCR] shard plate miss avg={_fmt_rgb(gate_rgb)} "
                        f"want={_fmt_rgb(SHARD_GATE_COLOR)} tol=5%"
                    )
                    if not gate_warned:
                        gate_warned = True
                        log.info("[OCR] shard plate missed, prestige will not fire off a bad read")
                if gate and shards is not None and shards >= need:
                    _stop_hit()
                    return "prestige"
            else:
                if _upgrade_menu_open():
                    log.warning("[HUB] upgrade menu opened while mining, closing and pressing pickaxe")
                    _stop_hit()
                    if not _equip_pickaxe():
                        return "stall"
                    actions.left_down()
                    last_hold = time.perf_counter()
                else:
                    log.info("[OCR] upgrade menu closed")
            _overlay("hitting", stone_raw, stone, shard_raw, shards)
            phase = (phase + 1) % 3
            moved = [v for v in pending if anchor is None or _changed(anchor, v)]
            if len(moved) >= 2:
                anchor = max(pending)
                pending = []
                grew = True
                no_gain_since = now
                log.info(f"[OCR] stone grew on {len(moved)} reads, anchor now {anchor}")
            elif now - no_gain_since >= 30:
                _stop_hit()
                where = "hub rock" if stay else "rock"
                if pending:
                    detail = f"flat at {anchor} on {len(pending)} reads"
                else:
                    detail = "no stone read"
                log.warning(
                    f"[OCR] no stone gain for 10s ({detail}) "
                    f"while hitting the {where} — teleport and reroute"
                )
                _status("No stone gain, rerouting")
                return "stall"
        if grew and now - started >= every and bool(getattr(config, "MANUAL_STRENGTH", True)):
            _stop_hit()
            return "upgrade"
        time.sleep(0.05)
    _stop_hit()
    return "stop"


def _arrive(step: dict) -> bool:
    global _spawned_hub
    if step["kind"] == "hub":
        if _spawned_hub:
            log.info("[HUB] already at the hub after prestige, skipping the teleport")
            _spawned_hub = False
        elif not teleport_hub():
            _note_fail("hub", "teleport to hub failed")
            return False
        if not _play(MACRO_PATH, "Walking to hub rock"):
            _note_fail("hub", "hub rock walk failed")
            return False
        _note_ok("hub")
        return True
    _spawned_hub = False
    entry = step["room"]
    log.info(f"[AREA] rock {entry['label']} — teleport, then the walk")
    status = teleport_room(entry)
    if status != "ok":
        _note_fail("menu" if status == "menu" else entry["id"], f"teleport {entry['label']} {status}")
        return False
    path = areas.rock_file(entry)
    if not path:
        log.warning(f"[AREA] no rock macro for {entry['label']}")
        _note_fail(entry["id"], "no rock macro")
        return False
    if not _play(path, f"Walking to {entry['label']}"):
        _note_fail(entry["id"], f"walk to {entry['label']} failed")
        return False
    _note_ok(entry["id"])
    return True


def _do_unlock(step: dict) -> bool:
    src = step["room"]
    dest = step["dest"]
    # Looking does not travel. The rock walk teleports on its own turn.
    pre = "locked" if dest["id"] in _seen_locked else _zone_button(dest, hop_to=src)
    if pre == "hopped":
        log.info(f"[AREA] {dest['label']} is locked, already clicked {src['label']} on that panel")
        pre = "locked"
    elif pre == "yellow":
        log.info(f"[AREA] {dest['label']} is yellow, teleporting from the open menu")
        _click(dest["click"])
        _hud_covered(False)
        _settle()
        global _already_there
        _already_there = dest["id"]
        _session_owned.add(dest["id"])
        _seen_locked.discard(dest["id"])
        _blocked.discard(dest["id"])
        _note_ok(dest["id"])
        return True
    if dest["id"] in _seen_locked and pre == "locked":
        log.info(f"[AREA] {dest['label']} was locked on the scan, not opening the menu again")
    if pre == "open":
        _session_owned.add(dest["id"])
        _seen_locked.discard(dest["id"])
        _blocked.discard(dest["id"])
        _note_ok(dest["id"])
        log.info(f"[AREA] {dest['label']} already open")
        return True
    if pre == "menu":
        _note_fail("menu", f"could not open {dest['label']} before unlock")
        return False
    path = areas.unlock_file(src)
    if not path:
        log.warning(f"[AREA] no unlock macro on {src['label']}")
        _regress(dest["id"], "no unlock macro")
        return False
    log.info(f"[AREA] unlock {dest['label']} — teleport to {src['label']}, then the macro")
    _status(f"Unlock {dest['label']}")
    src_status = teleport_room(src)
    if src_status != "ok":
        _note_fail("menu" if src_status == "menu" else src["id"], f"could not reach {src['label']} to unlock ({src_status})")
        return False
    if not _play(path, f"Unlock {dest['label']}"):
        _note_fail(dest["id"], f"unlock macro for {dest['label']} did not finish")
        return False
    proved = _room_open(dest)
    if proved != "open":
        stone, _raws = _confirm_stone()
        cost = float(dest["cost"] or 0)
        if stone is None or stone < cost:
            log.warning(
                f"[AREA] {dest['label']} has no teleport button and stone "
                f"{stone if stone is not None else 'unreadable'} < {dest['cost_text']} — grinding"
            )
            return False
        log.warning(
            f"[AREA] {dest['label']} has no teleport button but stone {stone:.6g} "
            f">= {dest['cost_text']} — retrying the unlock"
        )
        _note_fail(dest["id"], f"{dest['label']} still locked after the unlock macro")
        return False
    _session_owned.add(dest["id"])
    _seen_locked.discard(dest["id"])
    _blocked.discard(dest["id"])
    _note_ok(dest["id"])
    _note_ok(src["id"])
    log.info(f"[AREA] opened {dest['label']}")
    return True


def _step_key(step: dict) -> str:
    if step["kind"] == "hub":
        return "hub"
    room = step.get("room")
    return room["id"] if room else ""


def run_forever() -> None:
    global _scanned, _already_there, _spawned_hub, _scan_horizon
    log.info("[HUB] Prestige loop waiting for Start")
    place = None
    strength_done = False
    while True:
        if not _running():
            place = None
            strength_done = False
            _spawned_hub = False
            _scanned = False
            _scan_horizon = 0.0
            _already_there = None
            _seen_locked.clear()
            try:
                from overlay import set_overlay
                set_overlay(status="WAITING", goal="Press Start")
            except Exception:
                pass
            if bool(getattr(config, "DEBUG_OVERLAY", True)) and not bool(getattr(config, "DISABLE_OVERLAYS", False)):
                debug_overlay.set_lines(["waiting for Start", "F8 start   F9 stop"])
            else:
                debug_overlay.hide()
            time.sleep(0.2)
            continue
        try:
            import ingame_watch
            if not ingame_watch.menu_open():
                hud = ingame_watch.seen()
                if hud is False:
                    log.info("[IN_GAME] not on screen, not clicking")
                    import control
                    control.sleep(0.4)
                    continue
            stone, raws = _confirm_stone()
            if stone is None:
                stone = 0
            _unlocked, farm = areas.flags()
            if not farm:
                if not _scanned:
                    log.info("[AREA] every map is off — hub rock only, teleport menu stays closed")
                _scanned = True
            elif _needs_scan(stone):
                if _scan_open_rooms(stone):
                    _scanned = True
                    _scan_horizon = float(stone or 0)
                else:
                    log.warning("[AREA] room scan failed, planning from Astra 1")
                    _scanned = True
                    _scan_horizon = float(stone or 0)
            step = areas.decide(stone, _session_owned, _blocked)
            owned = ",".join(sorted(_session_owned)) or "-"
            blocked = ",".join(sorted(_blocked)) or "-"
            if step["kind"] == "unlock":
                what = f"unlock {step['dest']['label']} from {step['room']['label']} ({step.get('why')})"
            elif step["kind"] == "farm":
                what = f"farm {step['room']['label']} goal={step.get('goal')} ({step.get('why')})"
            else:
                what = f"hub goal={step.get('goal')} ({step.get('why')})"
            log.info(
                f"[PLAN] stone={stone:.6g} reads={raws} farm={','.join(sorted(farm)) or '-'} "
                f"owned={owned} blocked={blocked} -> {what}"
            )
            if step["kind"] == "unlock":
                place = None
                strength_done = False
                if not _do_unlock(step):
                    import control
                    control.sleep(1.0)
                continue
            key = _step_key(step)
            if place != key:
                why = step.get("why") or ""
                where = "hub rock" if step["kind"] == "hub" else step["room"]["label"]
                _status(f"{where} — {why}" if why else where)
                if not _arrive(step):
                    import control
                    control.sleep(1.0)
                    place = None
                    strength_done = False
                    continue
                place = key
                strength_done = False
            # The first buy is part of arriving. Stone drops when it lands, so
            # flat and unlock are only trusted on the reads after that buy.
            if (
                step["kind"] != "hub"
                and bool(getattr(config, "MANUAL_STRENGTH", True))
                and not strength_done
            ):
                log.info("[MS] first upgrade after arriving, before flat or unlock")
                _hud_covered(True)
                try:
                    bought = open_manual_strength()
                finally:
                    _hud_covered(False)
                if not _running():
                    place = None
                    strength_done = False
                    continue
                if not bought:
                    import control
                    control.sleep(1.0)
                    continue
                strength_done = True
            outcome = _mine_until_upgrade_or_prestige(step.get("goal"), stay=step["kind"] == "hub")
            if outcome == "stop":
                place = None
                strength_done = False
                continue
            if outcome == "prestige":
                import dashboard
                shards = dashboard.get_state().get("shards_value") or 0
                do_prestige(float(shards or 0))
                place = None
                strength_done = False
                continue
            if outcome == "stall":
                _note_fail(key, "no stone gain for 10s")
                place = None
                strength_done = False
                continue
            if outcome == "unlock":
                _note_ok(key)
                continue
            _note_ok(key)
            _hud_covered(True)
            try:
                open_manual_strength()
            finally:
                _hud_covered(False)
        except Exception as exc:
            import traceback
            log.warning(f"[HUB] cycle failed: {exc}")
            log.warning(traceback.format_exc().rstrip())
            _stop_hit()
            _hud_covered(False)
            place = None
            import control
            control.sleep(1.0)
