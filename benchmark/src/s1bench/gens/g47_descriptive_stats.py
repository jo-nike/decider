"""G47 `descriptive_stats`: median, mean and simple flags over a short list of numbers.

A world is 7-14 whole-number observations in the order they were recorded. The gold is the
median (choice ``median``) and one yes/no check (noul ``check``): is the mean greater than the
median, is the median at least a stated value, or does any observation exceed a stated multiple
of the median. The full specification is ``specs/families/descriptive_stats.md``.

Fair renderings give the values sorted with their count and sum; stress renderings give them in
recording order only.
"""

from __future__ import annotations

import random
from fractions import Fraction
from typing import Any

from s1bench.gens._common import TOWNS, control_fields, letter_ids, md_table, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("middle_of_unsorted", "even_count_lower_middle", "mean_used_as_median")
TOPICS = [
    ("delivery times", "min", (12, 70)), ("checkout queue lengths", "people", (0, 14)), ("daily rainfall totals", "mm", (0, 40)),
    ("quiz scores", "points", (35, 100)), ("call durations", "s", (40, 600)), ("parcel weights", "kg", (1, 30)),
    ("bus delays", "min", (0, 25)), ("pump pressures", "kPa", (180, 420)),
]  # fmt: skip
RULES = (
    "Definitions: the median is the middle value once the observations are sorted from smallest to "
    "largest; with an even number of observations it is the average of the two middle values. The mean "
    "is the sum of the observations divided by how many there are. Nothing is rounded."
)


def median(values: list[int], mode: str = "") -> Fraction:
    if mode == "mean_used_as_median":
        return Fraction(sum(values), len(values))
    ordered = list(values) if mode == "middle_of_unsorted" else sorted(values)
    n = len(ordered)
    if n % 2:
        return Fraction(ordered[n // 2])
    if mode == "even_count_lower_middle":
        return Fraction(ordered[n // 2 - 1])
    return Fraction(ordered[n // 2 - 1] + ordered[n // 2], 2)


def fmt_half(value: Fraction) -> str:
    """Median as text: ``12`` or ``12.5``."""
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator // 2}.5"


def check_true(world: dict[str, Any], mode: str = "") -> bool:
    values, check = world["values"], world["check"]
    med = median(values, mode)
    if check["kind"] == "mean_gt_median":
        return Fraction(sum(values), len(values)) > med
    if check["kind"] == "median_at_least":
        return med >= check["value"]
    return any(v > check["factor"] * med for v in values)  # "exceeds_multiple"


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "median" in world["ask"]:
        med = median(world["values"], mode)
        out["median"] = fmt_half(med) if 2 * med == int(2 * med) else "~"
    if "check" in world["ask"]:
        out["check"] = check_true(world, mode)
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = TRAPS[1:] if regime == "fair" else TRAPS  # fair lists the values sorted
    return [t for t in modes if _answers(world, t) != truth]


def _shapes(world: dict[str, Any], regime: str) -> list[str]:
    out = ["middle_of_unsorted"] if regime == "stress" else []
    if len(world["values"]) % 2 == 0:
        out.append("even_count_lower_middle")
    return [*out, "mean_used_as_median"]


class DescriptiveStatsGenerator(Generator):
    spec = FamilySpec(
        code="G47",
        name="descriptive_stats",
        version=1,
        domain="reasoning",
        title="Median, mean and simple flags over a short list of observations",
        skills=("order_statistics", "mean_vs_median", "sorting"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        topic, unit, (lo, hi) = rng.choice(TOPICS)
        n = rng.randint(7, 14)
        centre = rng.randint(lo + (hi - lo) // 4, hi - (hi - lo) // 4)
        spread = max(2, (hi - lo) // 5)
        values = [max(lo, min(hi, centre + rng.randint(-spread, spread))) for _ in range(n)]
        for _ in range(rng.choice([0, 0, 1, 1, 2])):  # a few values far out, so mean and median part ways
            values[rng.randrange(n)] = rng.choice(
                [hi + rng.randint(0, hi // 2 + 3), max(0, lo - rng.randint(0, 5))]
            )
        return {"site": rng.choice(TOWNS), "topic": topic, "unit": unit, "values": values}

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_check = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["median"], ["check"], ["median", "check"], ["median", "check"])[
            balanced_slot(name, index, 4, salt="ask")
        ]
        kind = ("mean_gt_median", "median_at_least", "exceeds_multiple")[
            balanced_slot(name, index, 3, salt="kind")
        ]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(6000):
            world = self._draw(rng)
            values = world["values"]
            med = median(values)
            mean = Fraction(sum(values), len(values))
            if mean == med or med <= 0:
                continue
            naive = [median(values, t) for t in TRAPS]
            if kind == "median_at_least":
                near = [int(v) for v in naive if v != med]
                if want_check:
                    low = [v for v in near if v < med]
                    value = rng.choice(
                        [max(low) + 1] if low and max(low) + 1 <= med else [int(med), int(med) - 1]
                    )
                else:
                    high = [v for v in near if v > med]
                    value = rng.choice(
                        [min(high)] if high and min(high) > med else [int(med) + 1, int(med) + 2]
                    )
                world["check"] = {"kind": kind, "value": value}
            elif kind == "exceeds_multiple":
                world["check"] = {"kind": kind, "factor": rng.choice([2, 2, 3])}
            else:
                world["check"] = {"kind": kind}
            world["ask"] = ask
            world["median_options"] = None
            if "check" not in ask:
                world["check"] = None
            elif check_true(world) != want_check:
                continue
            if "median" in ask:
                wrong = [fmt_half(v) for v in naive if v != med and 2 * v == int(2 * v)]
                step = Fraction(1, 2) if med.denominator == 2 else Fraction(1)
                wrong += [fmt_half(med + d * step) for d in (1, -1, 2, -2, 3) if med + d * step >= 0]
                others = [w for w in dict.fromkeys(wrong) if w != fmt_half(med)][: rng.choice([3, 4])]
                ids = letter_ids(rng, len(others) + 1)
                world["median_options"] = place(
                    rng, fmt_half(med), others, ids, target_rank(name, index, len(ids))
                )
            if attempt < 400 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        answers = _answers(world)
        if "median" in answers:
            answers["median"] = next(
                oid for oid, v in world["median_options"].items() if v == answers["median"]
            )
        return answers

    def explain(self, world: dict[str, Any]) -> str | None:
        values = world["values"]
        mean = Fraction(sum(values), len(values))
        fired = fired_traps(world, "stress")
        return f"sorted {sorted(values)}; median {fmt_half(median(values))}; mean {float(mean):.3f}" + (
            f"; stress traps: {', '.join(fired)}" if fired else ""
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        topic, unit = world["topic"], world["unit"]
        questions: dict[str, Any] = {}
        if "median" in world["ask"]:
            questions["median"] = {
                "type": "choice",
                "instructions": f"What is the median of the listed {topic}?",
                "criteria": {oid: f"{v} {unit}" for oid, v in sorted(world["median_options"].items())},
            }
        if "check" in world["ask"]:
            check = world["check"]
            if check["kind"] == "mean_gt_median":
                text = f"Is the mean of the listed {topic} greater than their median?"
            elif check["kind"] == "median_at_least":
                text = f"Is the median of the listed {topic} at least {check['value']} {unit}?"
            else:
                text = f"Is any single observation more than {check['factor']} times the median of the listed {topic}?"
            questions["check"] = {"type": "noul", "instructions": text}
        return questions

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        values, topic, unit = world["values"], world["topic"], world["unit"]
        head = f"{topic.capitalize()} recorded at {world['site']} ({unit})."
        fmt: Format
        state: Any
        if regime == "fair":
            ordered = sorted(values)
            facts = f"{len(values)} observations; their sum is {sum(values)}"
            fmt = rng.choice(["prose", "json", "table"])
            if fmt == "json":
                state = {
                    "dataset": head,
                    "definitions": RULES,
                    "sorted_values_precomputed": ordered,
                    "count": len(values),
                    "sum": sum(values),
                }
            elif fmt == "table":
                state = "\n".join(
                    [
                        f"{head} {RULES}",
                        f"Precomputed: {facts}. Sorted values:",
                        "",
                        md_table(["rank", f"value ({unit})"], [[i + 1, v] for i, v in enumerate(ordered)]),
                    ]
                )
            else:
                state = f"{head} {RULES} Precomputed: {facts}; sorted from smallest to largest they are {', '.join(map(str, ordered))}."
        else:
            fmt = rng.choice(["prose", "json", "table", "log"])
            if fmt == "json":
                state = {"dataset": head, "definitions": RULES, "values_in_recording_order": values}
            elif fmt == "table":
                state = "\n".join(
                    [
                        f"{head} {RULES}",
                        "",
                        md_table(["entry", f"value ({unit})"], [[i + 1, v] for i, v in enumerate(values)]),
                    ]
                )
            elif fmt == "log":
                state = "\n".join(
                    [f"# {head}", f"# {RULES}"]
                    + [f"entry={i + 1:02d} value={v}" for i, v in enumerate(values)]
                )
            else:
                state = f"{head} {RULES} In recording order: {', '.join(map(str, values))}."
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world, regime))
        difficulty = 1 + 2 * (regime == "stress") + (len(values) >= 12) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
        )


GENERATOR = DescriptiveStatsGenerator()
