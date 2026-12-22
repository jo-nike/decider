"""G40 `run_rules`: does a run rule fire on an ordered series of readings, and when?

A world is an ordered series of 12-24 integer readings, a centre line, an upper limit and one
alarm rule: ``above_centre_run`` (k consecutive readings strictly above the centre line),
``rising_run`` (k consecutive readings, each strictly higher than the one before) or ``m_of_w``
(at least m of w consecutive readings strictly above the upper limit). The gold is whether the
rule fires (noul ``alarm``), the reading at which it first fires (choice ``first``) and the length
band of the longest run above the centre line (score ``streak``). The full specification is
``specs/families/run_rules.md``.

Fair renderings annotate every reading with its comparisons; stress renderings give raw values.
"""

from __future__ import annotations

import random
from itertools import pairwise
from typing import Any

from s1bench.gens._common import TOWNS, control_fields, letter_ids, md_table, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("equal_counts", "not_consecutive", "rising_needs_k_increases")
METRICS = [
    ("fill weight", "g", 500, 12), ("oven temperature", "°C", 180, 8), ("line pressure", "kPa", 320, 15),
    ("queue depth", "jobs", 40, 9), ("response time", "ms", 250, 30), ("chlorine residual", "ppb", 600, 40),
    ("spindle vibration", "µm", 85, 10), ("moisture", "‰", 140, 9),
]  # fmt: skip
STREAK_LEVELS = [(0, 1), (2, 3), (4, 5), (6, 99)]


def first_fire(world: dict[str, Any], mode: str = "") -> int | None:
    """1-based number of the reading at which the rule first fires, or None."""
    values, rule = world["readings"], world["rule"]
    kind, k = rule["kind"], rule.get("k", 0)
    equal = mode == "equal_counts"
    if kind == "m_of_w":
        m, w, limit = rule["m"], rule["w"], world["limit"]
        hot = [v >= limit if equal else v > limit for v in values]
        if mode == "not_consecutive":
            seen = 0
            for i, flag in enumerate(hot):
                seen += flag
                if seen >= m:
                    return i + 1
            return None
        for end in range(w, len(values) + 1):
            if sum(hot[end - w : end]) >= m:
                return end
        return None
    if kind == "above_centre_run":
        flags = [v >= world["centre"] if equal else v > world["centre"] for v in values]
        need = k
    else:  # rising_run: flags[i] says reading i is higher than reading i-1
        flags = [False] + [(b >= a if equal else b > a) for a, b in pairwise(values)]
        need = k if mode == "rising_needs_k_increases" else k - 1
    run = total = 0
    for i, flag in enumerate(flags):
        run = run + 1 if flag else 0
        total += flag
        if (total if mode == "not_consecutive" else run) >= need:
            return i + 1
    return None


def longest_above(world: dict[str, Any], mode: str = "") -> int:
    best = run = 0
    for v in world["readings"]:
        above = v >= world["centre"] if mode == "equal_counts" else v > world["centre"]
        if mode == "not_consecutive":
            run += above
        else:
            run = run + 1 if above else 0
        best = max(best, run)
    return best


def streak_level(length: int) -> int:
    return next(i for i, (lo, hi) in enumerate(STREAK_LEVELS) if lo <= length <= hi)


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    fire = first_fire(world, mode)
    out: dict[str, Any] = {}
    if "alarm" in world["ask"]:
        out["alarm"] = fire is not None
    if "first" in world["ask"]:
        out["first"] = fire
    if "streak" in world["ask"]:
        out["streak"] = streak_level(longest_above(world, mode))
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = [t for t in TRAPS if not (regime == "fair" and t == "equal_counts")]
    return [t for t in modes if _answers(world, t) != truth]


def _rule_text(world: dict[str, Any]) -> str:
    rule, unit = world["rule"], world["unit"]
    if rule["kind"] == "above_centre_run":
        body = f"the alarm fires when {rule['k']} consecutive readings are all strictly above the centre line ({world['centre']} {unit})"
    elif rule["kind"] == "rising_run":
        body = (
            f"the alarm fires on a run of {rule['k']} consecutive readings in which every reading after the "
            f"first is strictly higher than the one before it ({rule['k']} readings, so {rule['k'] - 1} increases in a row)"
        )
    else:
        body = (
            f"the alarm fires when at least {rule['m']} of any {rule['w']} consecutive readings are strictly "
            f"above the upper limit ({world['limit']} {unit}); only full windows of {rule['w']} readings count, so "
            f"it cannot fire before reading {rule['w']}"
        )
    return (
        f"Centre line {world['centre']} {unit}, upper limit {world['limit']} {unit}. Rule: {body}. "
        "A reading exactly equal to the centre line or the limit is not above it, and a reading equal to the "
        "previous one is not higher. The rule fires at the reading that completes the pattern; readings are "
        "numbered from 1 in time order."
    )


class RunRulesGenerator(Generator):
    spec = FamilySpec(
        code="G40",
        name="run_rules",
        version=1,
        domain="ops_security",
        title="Run rules over ordered readings: consecutive runs, rising runs, m of w",
        skills=("sequence_patterns", "consecutive_counting", "strict_comparison"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random, kind: str) -> dict[str, Any]:
        metric, unit, centre, spread = rng.choice(METRICS)
        centre += rng.randint(-5, 5)
        limit = centre + spread
        n = rng.randint(12, 24)
        values, v = [], centre + rng.randint(-spread // 2, spread // 2)
        for _ in range(n):
            roll = rng.random()
            if roll < 0.12:
                v = centre
            elif roll < 0.22:
                pass  # repeat the previous value
            elif roll < 0.30:
                v = limit + rng.choice([0, 0, 1, 2, 3])
            else:
                v = v + rng.randint(-spread // 2, spread // 2 + 1)
                v = max(centre - 2 * spread, min(limit + spread // 2, v))
            values.append(v)
        if kind == "m_of_w":
            w = rng.choice([4, 5, 6])
            rule: dict[str, Any] = {"kind": kind, "m": rng.randint(2, w - 1), "w": w}
        else:
            rule = {"kind": kind, "k": rng.choice([3, 4, 4, 5, 6])}
        return {
            "site": rng.choice(TOWNS),
            "metric": metric,
            "unit": unit,
            "centre": centre,
            "limit": limit,
            "readings": values,
            "rule": rule,
        }

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_alarm = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["alarm"], ["first"], ["alarm", "first"], ["streak"], ["alarm", "streak"])[
            balanced_slot(name, index, 5, salt="ask")
        ]
        kind = ("above_centre_run", "rising_run", "m_of_w")[balanced_slot(name, index, 3, salt="kind")]
        level = balanced_slot(name, index, 4, salt="level")
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(9000):
            world = self._draw(rng, kind)
            world["ask"] = ask
            world["first_options"] = None
            fire = first_fire(world)
            if (ask in (["alarm"], ["alarm", "first"]) or attempt < 2500) and (
                fire is not None
            ) != want_alarm:
                continue
            if "streak" in ask and streak_level(longest_above(world)) != level:
                continue
            if "first" in ask:
                naive = [first_fire(world, t) for t in TRAPS]
                n = len(world["readings"])
                wrong: list[int | None] = [v for v in naive if v != fire]
                wrong += [None] if fire is not None else []
                base = fire if fire is not None else rng.randint(4, n - 2)
                wrong += [
                    v
                    for v in (base - 1, base + 1, base + 2, base - 2, base + 3, base)
                    if 1 <= v <= n and v != fire
                ]
                others = list(dict.fromkeys(wrong))[:4]
                ids = letter_ids(rng, len(others) + 1)
                world["first_options"] = place(rng, fire, others, ids, target_rank(name, index, len(ids)))
            if attempt < 7000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        answers = _answers(world)
        if "first" in answers:
            answers["first"] = next(oid for oid, v in world["first_options"].items() if v == answers["first"])
        return answers

    def explain(self, world: dict[str, Any]) -> str | None:
        fire = first_fire(world)
        fired = fired_traps(world, "stress")
        return (
            f"rule {world['rule']}; first fires at reading {fire}; longest run above centre {longest_above(world)}"
            + (f"; stress traps: {', '.join(fired)}" if fired else "")
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        questions: dict[str, Any] = {}
        if "alarm" in world["ask"]:
            questions["alarm"] = {
                "type": "noul",
                "instructions": "Does the stated rule fire at least once in this series of readings?",
            }
        if "first" in world["ask"]:
            questions["first"] = {
                "type": "choice",
                "instructions": "At which reading does the stated rule fire for the first time?",
                "criteria": {
                    oid: ("The rule never fires in this series" if v is None else f"Reading {v}")
                    for oid, v in sorted(world["first_options"].items())
                },
            }
        if "streak" in world["ask"]:
            questions["streak"] = {
                "type": "score",
                "instructions": "How long is the longest run of consecutive readings strictly above the centre line?",
                "criteria": [
                    "No run, or a single reading",
                    "2 or 3 readings",
                    "4 or 5 readings",
                    "6 or more readings",
                ],
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["alarm", "first"]:
            return []
        return [
            {"kind": "implies", "a": {"q": "first", "is": oid}, "b": {"q": "alarm", "is": v is not None}}
            for oid, v in sorted(world["first_options"].items())
        ]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        values, unit, centre, limit = world["readings"], world["unit"], world["centre"], world["limit"]
        head = f"{world['metric'].capitalize()} at the {world['site']} site."
        rules = _rule_text(world)
        fmt: Format
        state: Any
        if regime == "fair":

            def notes(i: int) -> tuple[str, str, str]:
                v = values[i]
                vs_centre = "above centre" if v > centre else "at centre" if v == centre else "below centre"
                vs_limit = "above limit" if v > limit else "at limit" if v == limit else "not above limit"
                if i == 0:
                    step = "first reading"
                else:
                    step = (
                        "higher than previous"
                        if v > values[i - 1]
                        else "same as previous"
                        if v == values[i - 1]
                        else "lower than previous"
                    )
                return vs_centre, vs_limit, step

            fmt = rng.choice(["table", "json"])
            if fmt == "json":
                state = {
                    "series": head,
                    "rule": rules,
                    "readings_with_precomputed_comparisons": [
                        {
                            "n": i + 1,
                            "value": values[i],
                            "vs_centre": notes(i)[0],
                            "vs_limit": notes(i)[1],
                            "vs_previous": notes(i)[2],
                        }
                        for i in range(len(values))
                    ],
                }
            else:
                state = "\n".join(
                    [
                        f"{head} {rules}",
                        "The comparison columns are precomputed.",
                        "",
                        md_table(
                            ["reading", f"value ({unit})", "vs centre", "vs limit", "vs previous"],
                            [[i + 1, values[i], *notes(i)] for i in range(len(values))],
                        ),
                    ]
                )
        else:
            hour, minute = rng.randint(0, 9), rng.choice([0, 15, 30, 45])
            stamps = []
            for _ in values:
                stamps.append(f"{hour:02d}:{minute:02d}")
                minute += 30
                hour, minute = hour + minute // 60, minute % 60
            fmt = rng.choice(["log", "table", "json", "prose"])
            if fmt == "json":
                state = {"series": head, "rule": rules, "readings_in_time_order": values, "unit": unit}
            elif fmt == "table":
                state = "\n".join(
                    [
                        f"{head} {rules}",
                        "",
                        md_table(
                            ["reading", "time", f"value ({unit})"],
                            [[i + 1, stamps[i], v] for i, v in enumerate(values)],
                        ),
                    ]
                )
            elif fmt == "log":
                state = "\n".join(
                    [f"# {head}", f"# {rules}"]
                    + [f"{stamps[i]} reading={i + 1:02d} value={v}" for i, v in enumerate(values)]
                )
            else:
                state = (
                    f"{head} {rules} Readings in time order ({unit}): " + ", ".join(map(str, values)) + "."
                )
        traps, control, tags = control_fields(fired_traps(world, regime), ["not_consecutive"])
        difficulty = (
            1 + 2 * (regime == "stress") + (world["rule"]["kind"] != "above_centre_run") + min(1, len(traps))
        )
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=[*tags, f"rule:{world['rule']['kind']}"],
            constraints=self._constraints(world),
        )


GENERATOR = RunRulesGenerator()
