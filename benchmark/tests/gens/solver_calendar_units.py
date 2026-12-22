"""Independent solver for the `calendar_units` family, written from specs/families/calendar_units.md only."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction

IN_TO_MM = Fraction(Decimal("25.4"))
LB_TO_KG = Fraction(Decimal("0.45359237"))


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _add_months(start: date, months: int) -> date:
    total = start.year * 12 + (start.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _last_valid(kind: str, p: dict) -> date:
    start = _d(p["start"])
    if kind == "window":
        n = p["days"] if p["convention"] == "inclusive" else p["days"] - 1
        return start + timedelta(days=n)
    if kind == "month_end":
        end = _add_months(start, p["months"])
        return end if p["convention"] == "inclusive" else end - timedelta(days=1)
    if kind == "business":
        holidays = {_d(h["date"]) for h in p["holidays"]}
        day, count = start, 0
        while count < p["bdays"]:
            day += timedelta(days=1)
            if day.weekday() < 5 and day not in holidays:
                count += 1
        return day
    raise ValueError(kind)


def _utc_min(side: dict) -> int:
    local = datetime.strptime(side["local"], "%Y-%m-%dT%H:%M")
    return local.toordinal() * 1440 + local.hour * 60 + local.minute - side["utc_offset_min"]


def _to_spec(value: Fraction, unit: str, spec_unit: str, difference: bool) -> Fraction:
    if unit == spec_unit:
        return value
    if unit == "in":
        return value * IN_TO_MM
    if unit == "lb":
        return value * LB_TO_KG
    if unit == "F":
        return value * Fraction(5, 9) if difference else (value - 32) * Fraction(5, 9)
    raise ValueError(unit)


def solve(world: dict) -> dict:
    kind = world["kind"]
    p = world["params"]
    if kind == "units":
        spec_unit = p["spec_unit"]
        m = _to_spec(Fraction(Decimal(p["measured"])), p["measured_unit"], spec_unit, False)
        t = _to_spec(Fraction(Decimal(p["tol"])), p["tol_unit"], spec_unit, True)
        dev = m - Fraction(Decimal(p["nominal"]))
        return {"pass": abs(dev) <= t}
    if kind == "timezone":
        return {"inside": _utc_min(p["submit"]) <= _utc_min(p["deadline"])}

    last_valid = _last_valid(kind, p)
    out: dict = {"inside": _d(p["request"]) <= last_valid}
    candidates = world.get("candidates")
    if candidates is not None:
        valid = [(_d(v), k) for k, v in candidates.items() if _d(v) <= last_valid]
        out["last"] = max(valid)[1]
    return out
