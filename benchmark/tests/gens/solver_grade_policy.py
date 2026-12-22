"""Independent solver for the `grade_policy` family, written from specs/families/grade_policy.md only."""

from __future__ import annotations

from fractions import Fraction


def _component_mark(component: dict, late_penalty: int) -> Fraction:
    marks = [max(0, item["score"] - late_penalty * item["days_late"]) for item in component["items"]]
    if component["drop_lowest"]:
        marks.remove(min(marks))
    if not marks:
        raise ValueError(f"component {component['name']!r} has no item left to average")
    return Fraction(sum(marks), len(marks))


def solve(world: dict) -> dict:
    components = world["components"]
    marks = {c["name"]: _component_mark(c, world["late_penalty"]) for c in components}
    course = sum((Fraction(c["weight"], 100) * marks[c["name"]] for c in components), Fraction(0))
    bands = world["bands"]
    hurdle = world["hurdle"]
    out: dict = {}
    for qid in world["ask"]:
        if qid == "band":
            out["band"] = sum(1 for bound in bands if bound <= course)
        elif qid == "pass":
            ok = course >= bands[0]
            if hurdle is not None:
                ok = ok and marks[hurdle["component"]] >= hurdle["min"]
            out["pass"] = ok
        else:
            raise ValueError(f"unknown question {qid!r}")
    return out
