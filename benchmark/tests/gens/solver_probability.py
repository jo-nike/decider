"""Independent solver for the `probability` family, written from specs/families/probability.md only."""

from __future__ import annotations

from fractions import Fraction

BP = 10000


def _best(values: dict[str, Fraction], largest: bool) -> str:
    target = max(values.values()) if largest else min(values.values())
    return sorted(key for key, value in values.items() if value == target)[0]


def _posterior(screen: dict) -> Fraction:
    b = Fraction(screen["base_bp"], BP)
    s = Fraction(screen["sens_bp"], BP)
    f = Fraction(screen["fpr_bp"], BP)
    return b * s / (b * s + (1 - b) * f)


def _ev(option: dict) -> Fraction:
    return sum((Fraction(o["p_bp"], BP) * o["value"] for o in option["outcomes"]), Fraction(0))


def _bayes(world: dict, q: dict):
    screens = world["screens"]
    if q["id"] == "odds":
        post = _posterior(screens[0])
        t = Fraction(q["threshold_bp"], BP)
        return post > t if q["strict"] else post >= t
    return _best({sc["key"]: _posterior(sc) for sc in screens}, largest=True)


def _rates(world: dict, q: dict):
    rates = {g["key"]: Fraction(g["events"], g["total"]) for g in world["groups"]}
    if q["id"] == "rate":
        return _best(rates, largest=q["goal"] == "highest")
    return rates[q["a"]] > rates[q["b"]]


def _points(world: dict, q: dict):
    diff = world["to_bp"] - world["from_bp"]
    v = Fraction(diff) if q["measure"] == "pp" else Fraction(diff * BP, world["from_bp"])
    if q["direction"] == "down":
        v = -v
    t = q["threshold_x100"]
    return v >= t if q["inclusive"] else v > t


def _ev_kind(world: dict, q: dict):
    evs = {o["key"]: _ev(o) for o in world["options"]}
    gain = world["frame"] == "gain"
    if q["id"] == "pick":
        return _best(evs, largest=gain)
    a, b = evs[q["a"]], evs[q["b"]]
    return a > b if gain else a < b


_KINDS = {"bayes": _bayes, "rates": _rates, "points": _points, "ev": _ev_kind}


def solve(world: dict) -> dict:
    handler = _KINDS[world["kind"]]
    return {q["id"]: handler(world, q) for q in world["questions"]}
