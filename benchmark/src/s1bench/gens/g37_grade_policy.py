"""G37 `grade_policy`: a student's course mark under a syllabus with drops, late penalties and a hurdle.

A world is a syllabus (weighted components, a drop-lowest rule on some of them, a late penalty in
points per day, grade bands and, in some worlds, a minimum mark on one component) and one
student's raw scores. The gold is the band the course mark falls in (score ``band``, five levels)
and whether the student passes (noul ``pass``). The full specification is
``specs/families/grade_policy.md``.

Fair renderings precompute each component mark and the course mark; stress renderings give raw
scores and days late.
"""

from __future__ import annotations

import random
from fractions import Fraction
from typing import Any

from s1bench.gens._common import PEOPLE, control_fields, md_table
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("lowest_not_dropped", "late_penalty_ignored", "hurdle_ignored", "mark_rounded")
COURSES = ["Statistics 201", "Welding Theory 110", "Intro to Hydrology", "Business Law 215", "Anatomy 140", "Networks 230", "Forest Ecology 120", "Accounting 101"]  # fmt: skip
BAND_SETS = ([50, 60, 70, 80], [50, 65, 75, 85], [55, 65, 75, 85], [60, 70, 80, 90])
WEIGHTS = ([20, 30, 20, 30], [10, 30, 25, 35], [15, 25, 20, 40], [20, 20, 20, 40], [25, 25, 10, 40])


def dec(value: Fraction) -> str:
    """Exact decimal text of a fraction whose denominator divides a power of ten."""
    scaled = value * 10000
    assert scaled.denominator == 1, value
    text = f"{int(scaled) / 10000:.4f}".rstrip("0").rstrip(".")
    return text


def component_mark(component: dict[str, Any], penalty: int, mode: str = "") -> Fraction:
    per_day = 0 if mode == "late_penalty_ignored" else penalty
    marks = [max(0, item["score"] - per_day * item["days_late"]) for item in component["items"]]
    if component["drop_lowest"] and mode != "lowest_not_dropped":
        marks.remove(min(marks))
    return Fraction(sum(marks), len(marks))


def course_mark(world: dict[str, Any], mode: str = "") -> Fraction:
    return sum(
        (
            Fraction(c["weight"], 100) * component_mark(c, world["late_penalty"], mode)
            for c in world["components"]
        ),
        Fraction(0),
    )


def band_of(world: dict[str, Any], mark: Fraction) -> int:
    return sum(mark >= bound for bound in world["bands"])


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    mark = course_mark(world, mode)
    if mode == "mark_rounded":
        mark = Fraction(int(mark + Fraction(1, 2)))
    out: dict[str, Any] = {}
    if "band" in world["ask"]:
        out["band"] = band_of(world, mark)
    if "pass" in world["ask"]:
        ok = mark >= world["bands"][0]
        hurdle = world["hurdle"]
        if hurdle is not None and mode != "hurdle_ignored":
            component = next(c for c in world["components"] if c["name"] == hurdle["component"])
            ok = ok and component_mark(component, world["late_penalty"], mode) >= hurdle["min"]
        out["pass"] = ok
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = TRAPS[2:] if regime == "fair" else TRAPS  # fair gives the marks after drops and penalties
    return [t for t in modes if _answers(world, t) != truth]


def _shapes(world: dict[str, Any], regime: str) -> list[str]:
    out = []
    if regime == "stress":
        if any(c["drop_lowest"] for c in world["components"]):
            out.append("lowest_not_dropped")
        if any(i["days_late"] for c in world["components"] for i in c["items"]):
            out.append("late_penalty_ignored")
    if world["hurdle"] is not None:
        out.append("hurdle_ignored")
    return out


def _rules(world: dict[str, Any]) -> str:
    b = world["bands"]
    parts = [
        "Each component mark is the plain average of its items, out of 100.",
        f"Late penalty: {world['late_penalty']} points are taken off an item for each day it is late (never below 0), before anything else.",
    ]
    for c in world["components"]:
        if c["drop_lowest"]:
            parts.append(f"The lowest {c['name']} item (after late penalties) is dropped before averaging.")
    parts.append(
        "The course mark is the weighted sum of the component marks. Nothing is rounded at any step. "
        f"Bands: below {b[0]} is level 0; {b[0]} to below {b[1]} is level 1; {b[1]} to below {b[2]} is level 2; "
        f"{b[2]} to below {b[3]} is level 3; {b[3]} or above is level 4."
    )
    hurdle = world["hurdle"]
    passing = f"A student passes the course with a course mark of at least {b[0]}"
    if hurdle is not None:
        passing += f", provided the {hurdle['component']} mark is at least {hurdle['min']}; otherwise the student fails whatever the course mark"
    return " ".join(parts) + " " + passing + "."


class GradePolicyGenerator(Generator):
    spec = FamilySpec(
        code="G37",
        name="grade_policy",
        version=1,
        domain="documents_policy",
        title="Course marks under a syllabus: weights, dropped items, late penalties, hurdles",
        skills=("weighted_average", "policy_application", "band_thresholds"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        weights = rng.choice(WEIGHTS)
        ability = rng.randint(38, 94)

        def score() -> int:
            return max(0, min(100, ability + rng.randint(-14, 14)))

        n_quiz = rng.choice([4, 5, 6])
        drop = n_quiz > 4 or rng.random() < 0.0
        penalty = rng.choice([5, 10, 10, 15])
        components = [
            {
                "name": "quizzes",
                "weight": weights[0],
                "drop_lowest": bool(drop),
                "items": [
                    {"label": f"quiz {i + 1}", "score": score(), "days_late": 0} for i in range(n_quiz)
                ],
            },
            {
                "name": "assignments",
                "weight": weights[1],
                "drop_lowest": False,
                "items": [
                    {
                        "label": f"assignment {i + 1}",
                        "score": score(),
                        "days_late": rng.choice([0, 0, 0, 1, 2, 3]),
                    }
                    for i in range(rng.choice([2, 4]))
                ],
            },
            {
                "name": "midterm",
                "weight": weights[2],
                "drop_lowest": False,
                "items": [{"label": "midterm", "score": score(), "days_late": 0}],
            },
            {
                "name": "final exam",
                "weight": weights[3],
                "drop_lowest": False,
                "items": [
                    {
                        "label": "final exam",
                        "score": max(0, score() - rng.choice([0, 0, 10, 20])),
                        "days_late": 0,
                    }
                ],
            },
        ]
        bands = list(rng.choice(BAND_SETS))
        hurdle = {"component": "final exam", "min": rng.choice([40, 45, 50])} if rng.random() < 0.6 else None
        return {
            "course": rng.choice(COURSES),
            "student": rng.choice(PEOPLE),
            "components": components,
            "late_penalty": penalty,
            "bands": bands,
            "hurdle": hurdle,
        }

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_pass = balanced_slot(name, index, 2, salt="truth") == 0
        level = balanced_slot(name, index, 5, salt="level")
        ask = (["band"], ["pass"], ["band", "pass"])[balanced_slot(name, index, 3, salt="ask")]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(12000):
            world = self._draw(rng)
            world["ask"] = ask
            answers = _answers(world)
            if "band" in ask and answers["band"] != level:
                continue
            if "pass" in ask and answers["pass"] != want_pass and not ("band" in ask and attempt > 9000):
                continue
            if attempt < 8000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _answers(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        marks = ", ".join(
            f"{c['name']} {dec(component_mark(c, world['late_penalty']))}" for c in world["components"]
        )
        mark = course_mark(world)
        fired = fired_traps(world, "stress")
        return f"component marks: {marks}; course mark {dec(mark)} (level {band_of(world, mark)})" + (
            f"; stress traps: {', '.join(fired)}" if fired else ""
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        b, student = world["bands"], world["student"]
        questions: dict[str, Any] = {}
        if "band" in world["ask"]:
            questions["band"] = {
                "type": "score",
                "instructions": f"Which band does {student}'s course mark fall in?",
                "criteria": [
                    f"Course mark below {b[0]}",
                    f"Course mark of {b[0]} or more, but below {b[1]}",
                    f"Course mark of {b[1]} or more, but below {b[2]}",
                    f"Course mark of {b[2]} or more, but below {b[3]}",
                    f"Course mark of {b[3]} or more",
                ],
            }
        if "pass" in world["ask"]:
            questions["pass"] = {
                "type": "noul",
                "instructions": f"Under the syllabus, does {student} pass the course?",
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["band", "pass"]:
            return []
        return [{"kind": "implies", "a": {"q": "pass", "is": True}, "b": {"q": "band", "ge": 1}}]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        rules, comps, student = _rules(world), world["components"], world["student"]
        penalty = world["late_penalty"]
        head = f"{world['course']}, syllabus rules and results for {student}."
        fmt: Format
        state: Any
        if regime == "fair":
            mark = dec(course_mark(world))
            applied = (
                "late penalties and drops already applied"
                if any(c["drop_lowest"] for c in comps)
                else "late penalties already applied"
            )
            fmt = rng.choice(["table", "json", "prose"])
            if fmt == "json":
                state = {
                    "course": world["course"],
                    "student": student,
                    "syllabus": rules,
                    "precomputed": {
                        "note": applied,
                        "component_marks": {
                            c["name"]: {
                                "weight_percent": c["weight"],
                                "mark": float(dec(component_mark(c, penalty))),
                            }
                            for c in comps
                        },
                        "course_mark": float(mark),
                    },
                }
            elif fmt == "table":
                state = "\n".join(
                    [
                        head,
                        rules,
                        "",
                        f"Precomputed ({applied}):",
                        md_table(
                            ["component", "weight", "component mark"],
                            [[c["name"], f"{c['weight']}%", dec(component_mark(c, penalty))] for c in comps],
                        ),
                        "",
                        f"Course mark (weighted sum): {mark}",
                    ]
                )
            else:
                state = (
                    f"{head} {rules} Precomputed, with {applied}: "
                    + "; ".join(
                        f"{c['name']} (weight {c['weight']}%) mark {dec(component_mark(c, penalty))}"
                        for c in comps
                    )
                    + f". Course mark (weighted sum): {mark}."
                )
        else:

            def item_text(item: dict[str, Any]) -> str:
                late = (
                    f" ({item['days_late']} day{'s' if item['days_late'] > 1 else ''} late)"
                    if item["days_late"]
                    else ""
                )
                return f"{item['label']} {item['score']}{late}"

            fmt = rng.choice(["table", "json", "prose", "email"])
            if fmt == "json":
                state = {
                    "course": world["course"],
                    "student": student,
                    "syllabus": rules,
                    "weights_percent": {c["name"]: c["weight"] for c in comps},
                    "raw_scores": [
                        {
                            "component": c["name"],
                            "item": i["label"],
                            "score": i["score"],
                            "days_late": i["days_late"],
                        }
                        for c in comps
                        for i in c["items"]
                    ],
                }
            elif fmt == "table":
                state = "\n".join(
                    [
                        head,
                        rules,
                        "Weights: " + ", ".join(f"{c['name']} {c['weight']}%" for c in comps) + ".",
                        "",
                        md_table(
                            ["component", "item", "raw score", "days late"],
                            [
                                [c["name"], i["label"], i["score"], i["days_late"]]
                                for c in comps
                                for i in c["items"]
                            ],
                        ),
                    ]
                )
            else:
                lines = [
                    f"{c['name'].capitalize()} ({c['weight']}%): "
                    + ", ".join(item_text(i) for i in c["items"])
                    for c in comps
                ]
                if fmt == "email":
                    state = (
                        f"Subject: {world['course']} results for {student}\n\nHello,\n\nRaw scores out of 100:\n"
                        + "\n".join(f"- {line}." for line in lines)
                        + f"\n\nSyllabus reminder: {rules}\n\nRegistrar's office"
                    )
                else:
                    state = f"{head} {rules} Raw scores out of 100. " + ". ".join(lines) + "."
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world, regime))
        difficulty = 1 + 2 * (regime == "stress") + (world["hurdle"] is not None) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )


GENERATOR = GradePolicyGenerator()
