"""How answers are graded. Standard library only, so anybody can read it in one go and run it anywhere.

A yes/no question is answered "yes" at a probability of 0.5 or more. A choice is the most probable option, a
score the most probable level. An answer that breaks the format, or that is missing, is wrong.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable


def right(question: dict, gold: dict, answer: object) -> bool:
    """Is this answer the expected one? ``gold`` is {"answer": ..., "tolerance": levels, for a score}."""
    if not isinstance(answer, dict) or answer.get("type") != question["type"]:
        return False
    if question["type"] == "noul":
        p = answer.get("noul")
        return p is not None and _probability(p) and (p >= 0.5) == gold["answer"]
    criteria = question["criteria"]
    keys = sorted(criteria) if question["type"] == "choice" else [str(i) for i in range(len(criteria))]
    probs = answer.get("probabilities")
    if not isinstance(probs, dict) or set(probs) != set(keys) or not all(map(_probability, probs.values())):
        return False
    if abs(sum(probs.values()) - 1) > _rounding(probs.values()):
        return False
    highest = max(probs.values())
    tied = [k for k in keys if probs[k] == highest]
    if question["type"] == "choice":
        choice = answer.get("choice")
        # the named option has to be the most probable one, give or take a rounding step
        if choice not in probs or probs[choice] < highest - 10.0 ** -_places(probs.values()):
            return False
        return (choice if choice in tied else tied[0]) == gold["answer"]
    expected = answer.get("score")
    if isinstance(expected, bool) or not isinstance(expected, int | float) or not math.isfinite(expected):
        return False
    level = min(map(int, tied), key=lambda i: (abs(i - expected), i))
    return abs(level - gold["answer"]) <= gold.get("tolerance", 0)


def _probability(p: object) -> bool:
    return isinstance(p, int | float) and not isinstance(p, bool) and 0 <= p <= 1


def _places(values: Iterable[float]) -> int:
    """The decimals the probabilities were rounded to, at least 2."""

    def places(v: float) -> int:
        return next((n for n in range(8) if abs(v - round(v, n)) < 1e-9), 8)

    return max(2, *map(places, values))


def _rounding(values: Iterable[float]) -> float:
    """How far a sum of rounded probabilities may be from 1."""
    values = list(values)
    return 1e-3 + 0.5 * 10.0 ** -_places(values) * len(values)


def seconds(ms: Iterable[float]) -> dict:
    """Median, the time the slowest 5% go over, and the worst."""
    ordered = sorted(x / 1000 for x in ms)

    def at(share: float) -> float:
        place = share * (len(ordered) - 1)
        low = math.floor(place)
        high = min(low + 1, len(ordered) - 1)
        return ordered[low] + (ordered[high] - ordered[low]) * (place - low)

    return {"median": round(at(0.5), 3), "p95": round(at(0.95), 3), "worst": round(ordered[-1], 2)}


def score_text(cases: Iterable[dict], answers: dict[str, dict], part: str = "test") -> dict:
    """Totals as [right, asked], for "fair" and "stress" cases, by question type and by family.
    ``answers`` maps a case's id to its line in an answers file."""
    out = {}
    for case in cases:
        if case["split"] != part:
            continue
        given = answers.get(case["id"], {}).get("answers") or {}
        marks = {q: right(question, case["gold"][q], given.get(q))
                 for q, question in case["request"]["questions"].items()}  # fmt: skip
        totals = out.setdefault(case["regime"], {"cases": [0, 0], "questions": [0, 0],
                                                 "types": defaultdict(lambda: [0, 0]),
                                                 "families": defaultdict(lambda: [0, 0])})  # fmt: skip
        _add(totals["cases"], all(marks.values()))
        for q, ok in marks.items():
            for tally in (totals["questions"], totals["types"][case["request"]["questions"][q]["type"]],
                          totals["families"][case["meta"]["category"]]):  # fmt: skip
                _add(tally, ok)
    for totals in out.values():
        totals["types"], totals["families"] = (dict(sorted(totals[k].items())) for k in ("types", "families"))
    return dict(sorted(out.items()))


def score_images(images: Iterable[dict], answers: dict[str, dict]) -> dict:
    """Totals as [right, asked] for the photos and the drawn images, and for each kind of drawing."""
    out = {name: {"images": 0, "questions": [0, 0], "ms": []} for name in ("all", "photos", "drawn")}
    kinds: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for image in images:
        given, gold = answers.get(image["file"], {}), image["gold"]
        photo = image["group"] == "coco"
        marks = [
            _probability(given.get("there")) and (given["there"] >= 0.5) == gold["there"],
            _probability(given.get("absent")) and (given["absent"] >= 0.5) == gold["absent"],
            given.get("main") == gold["main"],
        ]
        for name in ("all", "photos" if photo else "drawn"):
            out[name]["images"] += 1
            if "ms" in given:
                out[name]["ms"].append(given["ms"])
            for ok in marks:
                _add(out[name]["questions"], ok)
        if not photo:
            for ok in marks:
                _add(kinds[image["group"]], ok)
    for totals in out.values():
        ms = totals.pop("ms")
        totals["seconds"] = seconds(ms) if ms else None
    return out | {"kinds": dict(sorted(kinds.items()))}


def _add(tally: list[int], ok: bool) -> None:
    tally[0] += ok
    tally[1] += 1
