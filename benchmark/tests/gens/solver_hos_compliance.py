"""Independent solver for the `hos_compliance` family, written from specs/families/hos_compliance.md only."""

from __future__ import annotations

from datetime import datetime

ORDER = ("drive", "window", "break", "cycle")


def _minute(t: str) -> int:
    d = datetime.strptime(t, "%Y-%m-%dT%H:%M")
    return d.toordinal() * 1440 + d.hour * 60 + d.minute


class _Walk:
    def __init__(self, rules: dict, prior: int) -> None:
        self.r = rules
        self.cycle = prior
        self.open = False
        self.shift_start = 0
        self.drive = 0
        self.since = 0
        self.rest = 0

    def step(self, m: int, status: str) -> list[str]:
        r = self.r
        if status in ("off", "sleeper"):
            self.rest += 1
            if self.rest >= r["break_min"]:
                self.since = 0
            if self.rest >= r["reset_min"]:
                self.open = False
                self.drive = 0
                self.since = 0
            return []
        self.rest = 0
        if not self.open:
            self.open = True
            self.shift_start = m
        if status == "on_duty":
            self.cycle += 1
            return []
        broken = []
        if self.drive >= r["max_drive_min"]:
            broken.append("drive")
        if m - self.shift_start >= r["window_min"]:
            broken.append("window")
        if self.since >= r["break_after_min"]:
            broken.append("break")
        if self.cycle >= r["cycle_cap_min"]:
            broken.append("cycle")
        self.drive += 1
        self.since += 1
        self.cycle += 1
        return broken


def solve(world: dict) -> dict:
    rules = world["rules"]
    walk = _Walk(rules, sum(d["on_duty_min"] for d in world["prior_days"]))
    entries = world["entries"]
    now = _minute(world["now"])
    starts = [_minute(e["start"]) for e in entries] + [now]
    first: dict[str, int] = {}
    for i, entry in enumerate(entries):
        for m in range(starts[i], starts[i + 1]):
            for rule in walk.step(m, entry["status"]):
                first.setdefault(rule, m)

    leg_ok = True
    for m in range(now, now + world["leg_min"]):
        if walk.step(m, "driving"):
            leg_ok = False

    out: dict = {}
    ask = world["ask"]
    if ask.get("audit"):
        out["audit"] = not first
    if ask.get("rule"):
        winner = "none"
        if first:
            winner = min(first, key=lambda k: (first[k], ORDER.index(k)))
        out["rule"] = world["option_ids"][winner]
    if ask.get("leg"):
        out["leg"] = leg_ok
    return out
