"""Independent solver for the `descriptive_stats` family, written from specs/families/descriptive_stats.md only."""

from __future__ import annotations

from fractions import Fraction


def _exact(number: int | float) -> Fraction:
    return Fraction(number) if isinstance(number, int) else Fraction(str(number))


def _median(values: list[int]) -> Fraction:
    ordered = sorted(values)
    n = len(ordered)
    if n % 2 == 1:
        return Fraction(ordered[n // 2])
    return Fraction(ordered[n // 2 - 1] + ordered[n // 2], 2)


def _text(median: Fraction) -> str:
    if median.denominator == 1:
        return str(median.numerator)
    assert median.denominator == 2
    whole = abs(median.numerator) // 2
    return f"{'-' if median < 0 else ''}{whole}.5"


def _check(check: dict, values: list[int], median: Fraction) -> bool:
    kind = check["kind"]
    if kind == "mean_gt_median":
        return Fraction(sum(values), len(values)) > median
    if kind == "median_at_least":
        return median >= _exact(check["value"])
    if kind == "exceeds_multiple":
        bound = _exact(check["factor"]) * median
        return any(v > bound for v in values)
    raise ValueError(f"unknown check kind {kind!r}")


def solve(world: dict) -> dict:
    values = world["values"]
    median = _median(values)
    out: dict = {}
    if "median" in world["ask"]:
        text = _text(median)
        matches = [oid for oid, option in world["median_options"].items() if option == text]
        assert len(matches) == 1, f"expected exactly one option for {text}, got {matches}"
        out["median"] = matches[0]
    if "check" in world["ask"]:
        out["check"] = _check(world["check"], values, median)
    return out
