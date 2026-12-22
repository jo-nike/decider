"""Independent solver for the `everyday_money` family, written from specs/families/everyday_money.md only."""

from __future__ import annotations

import math
from fractions import Fraction


def _round(x) -> int:
    return math.floor(Fraction(x) + Fraction(1, 2))


def _gst(p) -> int:
    return _round(Fraction(p) * 5 / 100)


def _qst(p) -> int:
    return _round(Fraction(p) * Fraction(9975, 1000) / 100)


def _with_tax(p: int) -> int:
    return p + _gst(p) + _qst(p)


def _compare(cmp: str, v, x) -> bool:
    if cmp == "gt":
        return v > x
    if cmp == "ge":
        return v >= x
    if cmp == "lt":
        return v < x
    if cmp == "le":
        return v <= x
    raise ValueError(cmp)


def _lowest(options: list[dict], value) -> str:
    return min(options, key=lambda o: (value(o), o["id"]))["id"]


def _unit_price(world: dict) -> dict:
    data, check = world["data"], world["check"]
    basis = data["basis"]
    by_id = {o["id"]: o for o in data["options"]}

    def qty(o):
        return o["count"] * o["size_base"]

    def up(o):
        return Fraction(o["price_cents"] * basis, qty(o))

    out: dict = {}
    if "best" in world["questions"]:
        out["best"] = min(data["options"], key=lambda o: (up(o), qty(o), o["id"]))["id"]
    if "pair" in world["questions"]:
        out["pair"] = up(by_id[check["first"]]) < up(by_id[check["second"]])
    return out


def _discount_values(o: dict) -> tuple[int, int]:
    p = o["list_cents"]
    for pct in o["percents"]:
        p = p - _round(Fraction(p * pct, 100))
    if o["coupon_cents"] > 0 and o["coupon_when"] == "before_tax":
        final = _with_tax(p - o["coupon_cents"])
    else:
        final = _with_tax(p) - o["coupon_cents"]
    saving = _with_tax(o["list_cents"]) - final
    return final, saving


def _discount(world: dict) -> dict:
    data, check = world["data"], world["check"]
    out: dict = {}
    if "deal" in world["questions"]:
        out["deal"] = _lowest(data["options"], lambda o: _discount_values(o)[0])
    if "total" in world["questions"]:
        o = next(o for o in data["options"] if o["id"] == check["subject"])
        final, saving = _discount_values(o)
        v = final if check["measure"] == "total" else saving
        out["total"] = _compare(check["cmp"], v, check["threshold_cents"])
    return out


def _split(world: dict) -> dict:
    data, check = world["data"], world["check"]
    n = len(data["people"])
    subject = data["subject"]
    own = sum(i["price_cents"] for i in data["items"] if i["who"] == subject)
    shared = sum(i["price_cents"] for i in data["items"] if i["who"] == "shared")
    share = _round(own + Fraction(shared, n))
    g, q = _gst(share), _qst(share)
    mode = data["tip_mode"]
    if mode == "pre_tax":
        tip = _round(Fraction(share * data["tip_pct"], 100))
    elif mode == "post_tax":
        tip = _round(Fraction((share + g + q) * data["tip_pct"], 100))
    else:
        tip = data["tip_flat_cents"]
    owed = share + g + q + tip

    out: dict = {}
    if "share" in world["questions"]:
        matches = [o["id"] for o in data["options"] if o["amount_cents"] == owed]
        assert len(matches) == 1, (owed, data["options"])
        out["share"] = matches[0]
    if "owe" in world["questions"]:
        out["owe"] = _compare(check["cmp"], owed, check["threshold_cents"])
    return out


def _bulk_cost(o: dict, qty: int, rule: str) -> int:
    deal = o["deal"]
    if deal is None:
        return qty * o["regular_cents"]
    k, d = deal["k"], deal["price_cents"]
    if rule == "groups":
        return (qty // k) * d + (qty % k) * o["regular_cents"]
    return _round(Fraction(qty * d, k))


def _bulk(world: dict) -> dict:
    data, check = world["data"], world["check"]
    qty, rule = data["qty"], data["rule"]
    out: dict = {}
    if "store" in world["questions"]:
        out["store"] = _lowest(data["options"], lambda o: _bulk_cost(o, qty, rule))
    if "cost" in world["questions"]:
        o = next(o for o in data["options"] if o["id"] == check["subject"])
        cost = _bulk_cost(o, qty, rule)
        v = cost if check["measure"] == "total" else qty * o["regular_cents"] - cost
        out["cost"] = _compare(check["cmp"], v, check["threshold_cents"])
    return out


SOLVERS = {"unit_price": _unit_price, "discount": _discount, "split": _split, "bulk": _bulk}


def solve(world: dict) -> dict:
    out = SOLVERS[world["kind"]](world)
    return {qid: out[qid] for qid in world["questions"]}
