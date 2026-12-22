"""Independent solver for the `carrier_pick` family, written from specs/families/carrier_pick.md only."""

from __future__ import annotations


def solve(world: dict) -> dict:
    shipment = world["shipment"]
    needs = shipment["needs"]
    out: dict = {}
    qualifying = []
    for carrier in world["carriers"]:
        total = carrier["base"] + carrier["fuel"]
        ok = (
            total <= shipment["budget"]
            and carrier["transit_days"] <= shipment["deadline_days"]
            and all(carrier["caps"][k] == "yes" for k, needed in needs.items() if needed)
        )
        out[f"ok_{carrier['id']}"] = ok
        if ok:
            qualifying.append((total, carrier["transit_days"], carrier["id"]))
    out["best"] = min(qualifying)[2] if qualifying else "none"
    return out
