"""Independent solver for the `score_ladder` family, written from specs/families/score_ladder.md only."""

from __future__ import annotations

from datetime import date, timedelta
from fractions import Fraction


def _exact(x) -> Fraction:
    """Exact value of a JSON number as written (floats via their shortest decimal repr)."""
    if isinstance(x, bool):
        raise TypeError("bool is not a number")
    if isinstance(x, int):
        return Fraction(x)
    return Fraction(str(x))


def _magnitude(kind: str, r: dict) -> Fraction:
    if kind == "minutes_out":
        per_unit = {"min": Fraction(1), "s": Fraction(1, 60), "h": Fraction(60)}
        return sum((_exact(e["value"]) * per_unit[e["unit"]] for e in r["excursions"]), Fraction(0))
    if kind == "over_budget":
        per_unit = {"$": Fraction(1), "k$": Fraction(1000)}
        spent = sum((_exact(ln["value"]) * per_unit[ln["unit"]] for ln in r["lines"]), Fraction(0))
        return spent - _exact(r["budget"])
    if kind == "pct_delayed":
        delayed = sum(d["delayed"] for d in r["depots"])
        shipped = sum(d["shipped"] for d in r["depots"])
        return Fraction(100 * delayed, shipped)
    if kind == "days_overdue":
        terms = r["terms"] * (7 if r["terms_unit"] == "weeks" else 1)
        due = date.fromisoformat(r["issued"]) + timedelta(days=terms)
        return Fraction((date.fromisoformat(r["closed"]) - due).days)
    raise ValueError(f"unknown kind {kind!r}")


def solve(world: dict) -> dict:
    m = _magnitude(world["kind"], world["readings"])
    thresholds = [_exact(t) for t in world["thresholds"]]
    if world["boundary"] == "upper":
        s = sum(1 for t in thresholds if m > t)
    else:
        s = sum(1 for t in thresholds if m >= t)
    levels = world["levels"]
    level = levels - 1 - s if world["reversed"] else s
    return {world["qid"]: level}
