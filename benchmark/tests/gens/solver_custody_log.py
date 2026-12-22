"""Independent solver for `custody_log`, written from specs/families/custody_log.md only."""

from __future__ import annotations

SCAN_TYPES = {
    "ARRIVE": "at_station",
    "SORT": "at_station",
    "LOAD": "on_route",
    "OUT_FOR_DELIVERY": "on_route",
    "DELIVERED": "delivered",
    "RETURN": "returned",
    "HOLD": "held",
    "EXCEPTION": "exception",
}


def solve(world: dict) -> dict:
    tid = world["tracking_id"]
    own = [(pos, ev) for pos, ev in enumerate(world["events"]) if ev["tracking_id"] == tid]
    scans = {ev["id"]: (pos, dict(ev)) for pos, ev in own if ev["type"] in SCAN_TYPES}

    corrects = sorted(
        ((ev["ts"], pos, ev) for pos, ev in own if ev["type"] == "CORRECT"),
        key=lambda item: (item[0], item[1]),
    )
    for _, _, ev in corrects:
        if ev["target"] in scans:
            scans[ev["target"]][1][ev["field"]] = ev["value"]

    voided = {ev["target"] for _, ev in own if ev["type"] == "VOID"}
    remaining = [(scan["ts"], pos, scan) for sid, (pos, scan) in scans.items() if sid not in voided]
    remaining.sort(key=lambda item: (item[0], item[1]))

    latest = remaining[-1][2]
    status = SCAN_TYPES[latest["type"]]
    answers: dict = {"where": world["option_ids"][status]}
    if world["ask"]["delivered"]:
        answers["delivered"] = status == "delivered"
    if world["ask"]["visited"]:
        visited = {scan["location"] for _, _, scan in remaining}
        answers["visited"] = world["visited_station"] in visited
    return answers
