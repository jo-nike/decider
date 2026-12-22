"""Independent solver for the `gsm_isomorph` family, written from specs/families/gsm_isomorph.md only."""

from __future__ import annotations

from fractions import Fraction


def _value(kind: str, p: dict) -> Fraction:
    if kind == "rate":
        num, den = p["share"]
        made = Fraction(p["amount"] * (60 * p["hours"] - p["brk"]), p["per"])
        return made * Fraction(den - num, den)
    if kind == "discount":
        total = sum(qty * price for qty, price in p["items"])
        after = Fraction(total * (100 - p["d1"]) * (100 - p["d2"]), 10000)
        return p["paid"] - after if p["paid"] > 0 else after
    if kind == "ages":
        b = p["a"] * p["mult"]
        c = b + p["gap"]
        if p["ask"] == "c":
            return Fraction(c + p["years"])
        return Fraction(b + c + 2 * p["years"])
    if kind == "work":
        rate = Fraction(p["tasks"], p["crew"] * p["hours"])
        return (p["target"] - p["done"]) / (p["new_crew"] * rate)
    if kind == "mixture":
        whole = p["rows"] * p["per_row"]
        sub = Fraction(whole * p["pct"] * p["sub_pct"], 10000)
        return sub if p["ask"] == "sub" else whole - sub
    if kind == "savings":
        weekly = Fraction(p["wage"] * p["hours"] * p["keep"], 100)
        return (sum(p["prices"]) - p["saved"]) / weekly
    raise ValueError(f"unknown kind {kind!r}")


def solve(world: dict) -> dict:
    v = _value(world["kind"], world["params"])
    matches = [key for key, val in world["options"].items() if val == v]
    assert len(matches) == 1, (v, world["options"])
    return {"answer": matches[0]}
