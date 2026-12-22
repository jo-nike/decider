"""Independent solver for the `cutoff` family, written from specs/families/cutoff.md only."""

from __future__ import annotations

from datetime import datetime


def _utc_min(t: str, off: int) -> int:
    """Local wall time `YYYY-MM-DDTHH:MM` at offset `off` (minutes east) -> UTC minutes."""
    local = datetime.strptime(t, "%Y-%m-%dT%H:%M")
    return (local.toordinal() * 1440 + local.hour * 60 + local.minute) - off


def _band(margin: int) -> int:
    if margin <= -31:
        return 0
    if margin <= 0:
        return 1
    if margin <= 30:
        return 2
    if margin <= 90:
        return 3
    return 4


def solve(world: dict) -> dict:
    arrival = world["arrival"]
    arrive = _utc_min(arrival["time"], arrival["utc_offset_min"]) + arrival["delay_min"]
    ready = arrive + world["buffer_min"]

    sorts = world["sorts"]
    starts = [_utc_min(s["start"], s["utc_offset_min"]) for s in sorts]
    ends = [_utc_min(s["end"], s["utc_offset_min"]) for s in sorts]

    cutoff = starts[0] if world["asked"] == "inbound" else ends[0]
    margin = ready - cutoff

    out: dict = {"miss": margin > 0}

    ask = world["ask"]
    if ask["outcome"]:
        ids = world["option_ids"]
        if ready <= starts[0]:
            out["outcome"] = ids["makes_sort"]
        elif len(starts) > 1 and ready <= starts[1]:
            out["outcome"] = ids["next_sort"]
        else:
            out["outcome"] = ids["misses_day"]
    if ask["band"]:
        out["band"] = _band(margin)
    return out
