"""Independent solver for the `cron_match` family, written from specs/families/cron_match.md only."""

from __future__ import annotations

from datetime import date, datetime, timedelta

_RANGES = {
    "minute": (0, 59),
    "hour": (0, 23),
    "dom": (1, 31),
    "month": (1, 12),
    "dow": (0, 6),
}
_FMT = "%Y-%m-%d %H:%M"


def _field_set(text: str, lo: int, hi: int) -> set[int]:
    values: set[int] = set()
    for part in text.split(","):
        part = part.strip()
        body, _, step_text = part.partition("/")
        step = int(step_text) if step_text else 1
        if step < 1:
            raise ValueError(f"bad step in {part!r}")
        if body == "*":
            start, stop = lo, hi
        elif "-" in body:
            a, b = body.split("-")
            start, stop = int(a), int(b)
        else:
            if step_text:
                raise ValueError(f"unsupported part {part!r}")
            start = stop = int(body)
        if start < lo or stop > hi:
            raise ValueError(f"part {part!r} outside {lo}-{hi}")
        values.update(range(start, stop + 1, step))
    return values


def _cron_weekday(d: date) -> int:
    # Python: Monday=0 .. Sunday=6; cron here: Sunday=0, Monday=1 .. Saturday=6.
    return (d.weekday() + 1) % 7


class _Schedule:
    def __init__(self, expr: dict) -> None:
        self.sets = {name: _field_set(expr[name], lo, hi) for name, (lo, hi) in _RANGES.items()}
        self.both_restricted = expr["dom"] != "*" and expr["dow"] != "*"

    def day_matches(self, d: date) -> bool:
        if d.month not in self.sets["month"]:
            return False
        in_dom = d.day in self.sets["dom"]
        in_dow = _cron_weekday(d) in self.sets["dow"]
        if self.both_restricted:
            return in_dom or in_dow
        return in_dom and in_dow

    def runs(self, when: datetime) -> bool:
        return (
            when.minute in self.sets["minute"]
            and when.hour in self.sets["hour"]
            and self.day_matches(when.date())
        )

    def next_after(self, after: datetime, year: int) -> datetime:
        times = sorted((h, m) for h in self.sets["hour"] for m in self.sets["minute"])
        d = after.date()
        while d.year == year:
            if self.day_matches(d):
                for h, m in times:
                    candidate = datetime(d.year, d.month, d.day, h, m)
                    if candidate > after:
                        return candidate
            d += timedelta(days=1)
        raise ValueError(f"no run after {after} in {year}")


def solve(world: dict) -> dict:
    assert date(2027, 1, 1).weekday() == 4  # the spec's anchor: 1 January 2027 is a Friday
    schedule = _Schedule(world["expr"])
    out: dict = {}
    if "runs" in world["ask"]:
        out["runs"] = schedule.runs(datetime.strptime(world["probe"], _FMT))
    if "next" in world["ask"]:
        after = datetime.strptime(world["after"], _FMT)
        first = schedule.next_after(after, world["year"])
        matches = [
            oid for oid, text in world["next_options"].items() if datetime.strptime(text, _FMT) == first
        ]
        assert len(matches) == 1, f"expected exactly one option for {first}, got {matches}"
        out["next"] = matches[0]
    return out
