# Prestige areas, in the order the bot unlocks them.
# Which rooms are open comes from the teleport scan, not a checkbox.
# Farm is independent: an unchecked zone is not mined. The hub rock fills the gap.
import os

import notation

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MACRO_ROOT = os.path.join(BOT_DIR, "macros", "prestige_mode")

# Main teleport list. Centers measured off the live menu (1920x1080).
# Astra / Lumora / Frostfall / Cinderwaste step by 76. 696 is Cinderwaste, not Frostfall.
# The row color is sampled left of the label. A map you can enter is the lighter gray.
# A map that is not unlocked at all is the darker gray and says LOCKED.
ZONE_ROW_X = 880
ZONE_OPEN_GRAY = (164, 173, 189)
ZONE_LOCKED_GRAY = (100, 108, 123)
ZONES = (
    {
        "id": "astra",
        "label": "Astra",
        "menu": (956, 468),
        "color": (35, 54, 72),
    },
    {
        "id": "lumora",
        "label": "Lumora",
        "menu": (956, 544),
        "color": (82, 23, 21),
    },
    {
        "id": "frostfall",
        "label": "Frostfall",
        "menu": (956, 620),
        "color": (77, 113, 119),
    },
    {
        "id": "cinderwaste",
        "label": "Cinderwaste",
        "menu": (956, 696),
        "color": (179, 63, 1),
    },
    {
        "id": "voidsedge",
        "label": "Voids Edge",
        "menu": (956, 772),
        "color": None,
    },
    {
        "id": "unknown",
        "label": "?",
        "menu": (956, 848),
        "color": None,
    },
)

# Shared area submenu. The bottom strip color is what tells the zones apart.
AREA_BOX = (592, 854, 1326, 884)
AREA_CLOSE_SAMPLE = (1210, 271)
AREA_CLOSE_CLICK = (1290, 259)
AREA_CLICK = {1: (1134, 436), 2: (1134, 602), 3: (1134, 771)}

_ROOMS = (
    ("astra1", "astra", 1, "0", "astra2"),
    ("astra2", "astra", 2, "200k", "astra3"),
    ("astra3", "astra", 3, "200m", "lumora1"),
    ("lumora1", "lumora", 1, "200b", "lumora2"),
    ("lumora2", "lumora", 2, "75t", "lumora3"),
    ("lumora3", "lumora", 3, "100ab", "frostfall1"),
    ("frostfall1", "frostfall", 1, "160ad", "frostfall2"),
    ("frostfall2", "frostfall", 2, "300af", "frostfall3"),
    ("frostfall3", "frostfall", 3, "650ah", "cinderwaste1"),
    ("cinderwaste1", "cinderwaste", 1, "1.70al", "cinderwaste2"),
    ("cinderwaste2", "cinderwaste", 2, "5.50ao", "cinderwaste3"),
    ("cinderwaste3", "cinderwaste", 3, "25.0ar", "voidsedge1"),
    ("voidsedge1", "voidsedge", 1, "140av", None),
)

ZONE_IDS = tuple(z["id"] for z in ZONES)
_ZONE = {z["id"]: z for z in ZONES}


def _room(spec, nxt):
    rid, zone, n, cost, _dest = spec
    return {
        "id": rid,
        "zone": zone,
        "n": n,
        "label": f"{_ZONE[zone]['label']} {n}",
        "cost": notation.parse_st_number(cost) or 0,
        "cost_text": cost,
        "click": AREA_CLICK[n],
        "rock": f"{rid}_rock.macro",
        "unlock": f"{rid}_unlock_{nxt}.macro" if nxt else None,
    }


ROOMS = []
for i, spec in enumerate(_ROOMS):
    nxt = _ROOMS[i + 1][0] if i + 1 < len(_ROOMS) else None
    ROOMS.append(_room(spec, nxt))
_ROOM = {r["id"]: r for r in ROOMS}


def zone(zid: str) -> dict | None:
    return _ZONE.get(zid)


def room(rid: str) -> dict | None:
    return _ROOM.get(rid)


def macro_file(zone_id: str, name: str | None) -> str | None:
    if not name or zone_id not in _ZONE:
        return None
    path = os.path.join(MACRO_ROOT, zone_id, name)
    return path if os.path.isfile(path) else None


def rock_file(entry: dict) -> str | None:
    return macro_file(entry["zone"], entry.get("rock"))


def unlock_file(entry: dict) -> str | None:
    return macro_file(entry["zone"], entry.get("unlock"))


def parse_unlocked(raw) -> set[str]:
    picked = {p.strip() for p in str(raw or "").split(",") if p.strip() in _ZONE}
    if not picked:
        return set()
    furthest = max(ZONE_IDS.index(z) for z in picked)
    return set(ZONE_IDS[: furthest + 1])


def parse_farm(raw) -> set[str]:
    return {p.strip() for p in str(raw or "").split(",") if p.strip() in _ZONE}


def flags():
    """Farm comes from the dashboard. Unlocked does not. The teleport scan reads that."""
    import config
    farm_raw = config._cfg.get("ZONE_FARM", None)
    if farm_raw is None:
        farm_raw = "astra,lumora,frostfall,cinderwaste"
    return set(), parse_farm(farm_raw)


def owned_ids(session: set[str] | None = None) -> set[str]:
    """Rooms the scan saw open, plus anything unlocked this run. Astra 1 is always open."""
    owned = {"astra1"}
    for rid in session or ():
        if rid in _ROOM:
            owned.add(rid)
    return owned


def zone_entry_cost(zid: str) -> float | None:
    """What the first room of this zone costs to unlock. Astra is 0."""
    for room in ROOMS:
        if room["zone"] == zid:
            return float(room["cost"] or 0)
    return None


def decide(stone: float | None, session: set[str] | None = None, blocked: set[str] | None = None) -> dict:
    """Next thing to do.

    farm   — mine this room until goal (or until prestige, when goal is None)
    hub    — same, on the hub rock
    unlock — stone is already enough; play the previous room's unlock macro

    Checked zones are not skipped. The walk starts at the first checked zone.
    A later checked zone is entered only when that zone is already unlocked and
    current stone covers its unlock cost. Several can be passed when each next
    one is already open and paid for. A checked zone that fails either test is
    where the bot stops.

    An unchecked zone is not mined. It is only crossed when a later checked
    zone still has to be opened. The unlock always starts from the room
    directly before the locked one.
    """
    _unlocked, farm = flags()
    owned = owned_ids(session) - set(blocked or ())
    stone = float(stone or 0)
    blocked = set(blocked or ())
    chain = [r for r in ROOMS if r["zone"] in farm]
    if not farm or not chain:
        why = "no maps selected" if not farm else "no zones farmed"
        return {"kind": "hub", "goal": None, "why": why}

    def _farm(room, goal, why):
        if not rock_file(room):
            if goal is None:
                return {"kind": "hub", "goal": None, "why": f"{room['label']} has no macro"}
            return {"kind": "hub", "goal": goal, "why": why}
        return {"kind": "farm", "room": room, "goal": goal, "why": why}

    def _unlock(src, dest):
        return {
            "kind": "unlock",
            "room": src,
            "dest": dest,
            "goal": dest["cost"],
            "why": dest["cost_text"],
        }

    def _until(room):
        return {"kind": "hub", "goal": room["cost"], "why": f"until {room['label']} ({room['cost_text']})"}

    first = chain[0]
    first_i = ROOMS.index(first)
    # The first checked zone is not open yet. Do not jump to it. Open the
    # first locked room on the way, and only from the room directly before it.
    if first["id"] not in owned and first["cost"] > 0:
        gate = first
        for room in ROOMS[: first_i + 1]:
            if room["id"] in blocked:
                gate = room
                break
            if room["id"] not in owned and float(room["cost"] or 0) > 0:
                gate = room
                break
        if gate["id"] in blocked:
            return _until(gate)
        gi = ROOMS.index(gate)
        prev = ROOMS[gi - 1] if gi else None
        if (
            prev
            and prev["id"] in owned
            and stone >= float(gate["cost"] or 0)
            and unlock_file(prev)
        ):
            return _unlock(prev, gate)
        return _until(gate)

    # Walk forward from the first checked room. Move onto a room only when it
    # is already unlocked and stone covers its cost. Landing only changes on a
    # checked zone, so an enabled area is not skipped otherwise.
    landing = first
    stop_at = None
    for i in range(first_i, len(ROOMS) - 1):
        cur = ROOMS[i]
        nxt = ROOMS[i + 1]
        if nxt["id"] in blocked:
            stop_at = nxt
            break
        nxt_cost = float(nxt["cost"] or 0)
        opened = nxt["id"] in owned and stone >= nxt_cost
        if opened and nxt["zone"] in farm and nxt["zone"] != cur["zone"]:
            entry = zone_entry_cost(nxt["zone"])
            entry_room = next(r for r in ROOMS if r["zone"] == nxt["zone"])
            if entry is None or stone < entry or entry_room["id"] not in owned:
                opened = False
        if opened:
            if nxt["zone"] in farm:
                landing = nxt
            continue
        stop_at = nxt
        break

    later = [r for r in chain if ROOMS.index(r) > ROOMS.index(landing)]
    if stop_at is None or (not later and stop_at["zone"] not in farm):
        return _farm(landing, None, "best rock until shards")

    prev = ROOMS[ROOMS.index(stop_at) - 1]
    if (
        stop_at["id"] not in owned
        and stop_at["id"] not in blocked
        and prev["id"] in owned
        and stone >= float(stop_at["cost"] or 0)
        and unlock_file(prev)
    ):
        return _unlock(prev, stop_at)
    if not rock_file(landing):
        return {"kind": "hub", "goal": stop_at["cost"], "why": f"until {stop_at['label']} ({stop_at['cost_text']})"}
    return _farm(landing, stop_at["cost"], f"until {stop_at['label']} ({stop_at['cost_text']})")
