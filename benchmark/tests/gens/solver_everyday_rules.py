"""Independent solver for ``everyday_rules``, written from specs/families/everyday_rules.md only."""

from __future__ import annotations

from datetime import date, timedelta


def _minutes(t: str) -> int:
    hh, mm = t.split(":")
    return 60 * int(hh) + int(mm)


def _date(s: str) -> date:
    return date.fromisoformat(s)


def _is_holiday(world: dict) -> bool:
    return any(h["date"] == world["date"] for h in world.get("holidays", []))


def _parking(world: dict) -> dict:
    data = world["data"]
    today = world["date"]
    wd = _date(today).weekday()
    md = today[5:]
    a = _minutes(data["time"])
    b = a + data["stay_min"]
    for p in data["panels"]:
        season = p.get("season")
        if season is not None:
            lo, hi = season["from"], season["to"]
            in_season = (lo <= md <= hi) if lo <= hi else (md >= lo or md <= hi)
        else:
            in_season = True
        if wd not in p["days"] or not in_season:
            continue
        n = max(0, min(b, _minutes(p["end"])) - max(a, _minutes(p["start"])))
        if n <= 0:
            continue
        kind = p["kind"]
        if kind in ("no_parking", "no_stopping"):
            return {"park": False}
        if kind == "snow_removal" and data["snow_operation"]:
            return {"park": False}
        if kind == "permit_only" and data["permit_zone"] != p["zone"]:
            return {"park": False}
        if kind == "time_limit" and n > p["max_min"]:
            return {"park": False}
    return {"park": True}


def _transit(world: dict) -> dict:
    data = world["data"]
    if _is_holiday(world):
        day = "sunday"
    else:
        wd = _date(world["date"]).weekday()
        day = "weekday" if wd <= 4 else ("saturday" if wd == 5 else "sunday")
    runs = data["schedules"][day]
    deadline = _minutes(data["deadline"])
    ok = [r for r in runs if _minutes(r["depart"]) + r["travel_min"] <= deadline]
    best = max(ok, key=lambda r: _minutes(r["depart"]))["run"] if ok else None
    trip = next(oid for oid, run in data["options"].items() if run == best)
    q = _minutes(data["query_time"])
    late = any(_minutes(r["depart"]) >= q for r in runs)
    return {"trip": trip, "late": late}


def _store(world: dict) -> dict:
    data = world["data"]
    hol = _is_holiday(world)
    wd = _date(world["date"]).weekday()

    def is_open(s: dict, t: str) -> bool:
        h = s["holiday"] if hol else s["week"][wd]
        return h is not None and _minutes(h[0]) <= _minutes(t) < _minutes(h[1])

    open_ids = sorted(s["id"] for s in data["stores"] if is_open(s, data["time"]))
    ask = next(s for s in data["stores"] if s["id"] == data["ask_store"])
    return {
        "store": open_ids[0] if open_ids else data["none_id"],
        "open": is_open(ask, data["ask_time"]),
    }


def _usable(item: dict, d: date) -> bool:
    printed = _date(item["date"])
    if item["label"] == "expiry" and d > printed:
        return False
    if item["opened"] is not None:
        return (d - _date(item["opened"])).days <= item["open_days"]
    if item["label"] == "best_before":
        return d <= printed + timedelta(days=item["grace_days"])
    return True


def _food(world: dict) -> dict:
    data = world["data"]
    today = _date(world["date"])
    bad = sorted(i["id"] for i in data["items"] if not _usable(i, today))
    ask = next(i for i in data["items"] if i["id"] == data["ask_item"])
    return {
        "toss": bad[0] if bad else data["none_id"],
        "ok": _usable(ask, _date(data["ask_date"])),
    }


def _recipe(world: dict) -> dict:
    data = world["data"]
    base = data["base_servings"]

    def enough(ing: dict, s: int) -> bool:
        return ing["pantry"] * base >= ing["amount"] * s

    short = sorted(i["id"] for i in data["ingredients"] if not enough(i, data["target_servings"]))
    ask = next(i for i in data["ingredients"] if i["id"] == data["ask_ingredient"])
    return {
        "short": short[0] if short else data["none_id"],
        "enough": enough(ask, data["ask_servings"]),
    }


def solve(world: dict) -> dict:
    return {
        "parking": _parking,
        "transit": _transit,
        "store": _store,
        "food": _food,
        "recipe": _recipe,
    }[world["kind"]](world)
