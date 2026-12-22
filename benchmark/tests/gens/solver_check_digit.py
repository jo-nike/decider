"""Independent solver for the `check_digit` family, written from specs/families/check_digit.md only."""

from __future__ import annotations

_DIGITS = "0123456789"


def _check_digit(body: str, weights: list[int], formula: str) -> int:
    s = sum(int(ch) * weights[i % len(weights)] for i, ch in enumerate(body))
    if formula == "plain":
        return s % 10
    if formula == "complement":
        return (10 - s % 10) % 10
    raise ValueError(f"unknown formula {formula!r}")


def _valid(ident: str, scheme: dict) -> bool:
    n = scheme["digits"]
    if len(ident) != n + 3:
        return False
    if ident[:2] not in scheme["prefixes"]:
        return False
    rest = ident[2:]
    if any(ch not in _DIGITS for ch in rest):
        return False
    return int(rest[-1]) == _check_digit(rest[:-1], scheme["weights"], scheme["formula"])


def solve(world: dict) -> dict:
    scheme = world["scheme"]
    out: dict = {}
    for qid in world["ask"]:
        if qid == "valid":
            out["valid"] = _valid(world["probe"], scheme)
        elif qid == "which":
            matches = [oid for oid, ident in world["which_options"].items() if _valid(ident, scheme)]
            assert len(matches) == 1, f"expected exactly one valid option, got {matches}"
            out["which"] = matches[0]
        elif qid == "digit":
            body = world["stem"][2:]
            assert len(body) == scheme["digits"], f"stem body {body!r} has the wrong length"
            out["digit"] = str(_check_digit(body, scheme["weights"], scheme["formula"]))
        else:
            raise ValueError(f"unknown question {qid!r}")
    return out
