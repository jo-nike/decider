"""Independent solver for the ``capacity`` family, written from specs/families/capacity.md only."""

from __future__ import annotations

from fractions import Fraction
from math import ceil

FACTORS = {
    "kg": Fraction(1),
    "lb": Fraction("0.45359237"),
    "L": Fraction(1),
    "ft3": Fraction("28.316846592"),
    "pallet": Fraction(1),
    "parcel": Fraction(1),
}


def capacity(unit: dict) -> Fraction:
    return unit["amount"] * FACTORS[unit["unit"]]


def line_amount(world: dict, line: dict) -> Fraction:
    dim = world["dimension"]
    count, per, unit = line["count"], line["per"], line["unit"]
    if dim == "weight":
        tare = count * line["tare_per"] if world["include_tare"] else 0
        return (count * per + tare) * FACTORS[unit]
    if dim == "volume":
        return count * per * FACTORS[unit]
    if dim == "pallets":
        if unit == "pallet":
            return Fraction(count)
        if unit == "case":
            return Fraction(ceil(Fraction(count, per)))
        raise ValueError(f"unknown pallet unit {unit!r}")
    if dim == "parcels":
        return Fraction(count * per)
    raise ValueError(f"unknown dimension {dim!r}")


def band(u: Fraction) -> int:
    if u < Fraction(1, 2):
        return 0
    if u < Fraction(4, 5):
        return 1
    if u < 1:
        return 2
    return 3


def solve(world: dict) -> dict:
    total = sum((line_amount(world, line) for line in world["lines"]), Fraction(0))
    answers: dict = {}
    for q in world["questions"]:
        if q == "over":
            answers[q] = total > capacity(world["resource"])
        elif q == "band":
            answers[q] = band(total / capacity(world["resource"]))
        elif q == "pick":
            fits = [(capacity(c), c["id"]) for c in world["candidates"] if total <= capacity(c)]
            answers[q] = min(fits)[1] if fits else "none"
        else:
            raise ValueError(f"unknown question {q!r}")
    return answers
