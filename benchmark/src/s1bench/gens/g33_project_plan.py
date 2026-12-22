"""G33 `project_plan`: earliest finish of a project whose tasks depend on one another.

A world is 5-9 tasks with durations in working days and prerequisite lists (an acyclic graph).
Every task starts as soon as all of its prerequisites are finished and any number of tasks may run
in parallel. The gold is the earliest day the whole project is finished (choice ``finish``),
whether it fits a deadline (noul ``meets``) and whether one more day on a named task would delay
the project (noul ``crit``). The full specification is ``specs/families/project_plan.md``.

Fair renderings precompute each task's earliest start and finish and the latest finish that does
not delay the project; stress renderings give durations and prerequisites only.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import control_fields, letter_ids, md_table, numeric_options, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("serial_sum", "first_prerequisite_only")
RULES = (
    "Work starts at day 0. A task starts as soon as every task it depends on is finished; a task "
    "with no prerequisite starts at day 0. A task that starts at day s and lasts d days is finished at day s + d. Any number of tasks can run at the same time. The "
    "project is finished when every task is finished. Durations are in working days."
)
PROJECTS: dict[str, list[str]] = {
    "office move": ["sign the lease", "order furniture", "run network cabling", "paint the walls", "install desks", "move the servers", "set up badges", "deep clean", "staff walkthrough"],
    "product launch": ["finalise pricing", "write the manual", "record the demo", "build the landing page", "train support", "brief resellers", "print packaging", "load the warehouse", "press day"],
    "kitchen renovation": ["demolition", "plumbing rough-in", "electrical rough-in", "drywall", "flooring", "cabinets", "countertops", "backsplash", "final inspection"],
    "conference": ["book the venue", "invite speakers", "open registration", "print badges", "order catering", "rent audio gear", "publish the programme", "recruit volunteers", "stage rehearsal"],
    "clinic opening": ["obtain the permit", "hire nurses", "install exam rooms", "configure the records system", "stock supplies", "train reception", "calibrate equipment", "mock patient day", "public notice"],
    "trail bridge": ["survey the site", "order steel", "pour the footings", "cure the concrete", "assemble the trusses", "lay the decking", "install railings", "load test", "signage"],
}  # fmt: skip


def schedule(tasks: list[dict[str, Any]], mode: str = "") -> dict[str, tuple[int, int]]:
    """Task id -> (earliest start, earliest finish). ``mode`` selects a naive reading (traps only)."""
    by_id = {t["id"]: t for t in tasks}
    done: dict[str, tuple[int, int]] = {}

    def finish(task_id: str) -> int:
        if task_id not in done:
            task = by_id[task_id]
            after = task["after"][:1] if mode == "first_prerequisite_only" else task["after"]
            start = max((finish(p) for p in after), default=0)
            done[task_id] = (start, start + task["days"])
        return done[task_id][1]

    for task in tasks:
        finish(task["id"])
    return done


def project_finish(tasks: list[dict[str, Any]], mode: str = "") -> int:
    if mode == "serial_sum":
        return sum(t["days"] for t in tasks)
    return max(f for _s, f in schedule(tasks, mode).values())


def is_critical(tasks: list[dict[str, Any]], task_id: str, mode: str = "") -> bool:
    longer = [{**t, "days": t["days"] + 1} if t["id"] == task_id else t for t in tasks]
    return project_finish(longer, mode) > project_finish(tasks, mode)


def latest_finish(tasks: list[dict[str, Any]]) -> dict[str, int]:
    """Latest finish of each task that leaves the project finish unchanged."""
    end = project_finish(tasks)
    by_id = {t["id"]: t for t in tasks}
    successors: dict[str, list[str]] = {t["id"]: [] for t in tasks}
    for task in tasks:
        for p in task["after"]:
            successors[p].append(task["id"])
    memo: dict[str, int] = {}

    def lf(task_id: str) -> int:
        if task_id not in memo:
            memo[task_id] = min((lf(s) - by_id[s]["days"] for s in successors[task_id]), default=end)
        return memo[task_id]

    return {t["id"]: lf(t["id"]) for t in tasks}


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    tasks = world["tasks"]
    end = project_finish(tasks, mode)
    out: dict[str, Any] = {}
    if "finish" in world["ask"]:
        out["finish"] = end
    if "meets" in world["ask"]:
        out["meets"] = end <= world["deadline"]
    if "crit" in world["ask"]:
        out["crit"] = is_critical(tasks, world["probe"], mode)
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    if regime == "fair":
        return []  # earliest and latest finishes are given
    truth = _answers(world)
    return [t for t in TRAPS if _answers(world, t) != truth]


class ProjectPlanGenerator(Generator):
    spec = FamilySpec(
        code="G33",
        name="project_plan",
        version=1,
        domain="reasoning",
        title="Project schedules: earliest finish and critical tasks in a dependency graph",
        skills=("dependency_graph", "longest_path", "counterfactual_delay"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        project = rng.choice(sorted(PROJECTS))
        n = rng.randint(5, 9)
        names = sorted(rng.sample(PROJECTS[project], n), key=PROJECTS[project].index)
        ids = [chr(ord("A") + i) for i in range(n)]
        tasks = []
        for i in range(n):
            k = 0 if i == 0 else rng.choice([0, 1, 1, 1, 2, 2, 3])
            after = rng.sample(ids[:i], min(k, i))
            tasks.append({"id": ids[i], "name": names[i], "days": rng.randint(1, 9), "after": after})
        return {"project": project, "tasks": tasks}

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_meets = balanced_slot(name, index, 2, salt="truth") == 0
        want_crit = balanced_slot(name, index, 2, salt="crit") == 0
        ask = (["finish"], ["meets"], ["crit"], ["finish", "crit"], ["finish", "meets"], ["meets", "crit"])[
            balanced_slot(name, index, 6, salt="ask")
        ]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(6000):
            world = self._draw(rng)
            tasks = world["tasks"]
            if not any(len(t["after"]) >= 2 for t in tasks):
                continue
            end = project_finish(tasks)
            baits = [project_finish(tasks, t) for t in TRAPS]
            probes = [t["id"] for t in tasks if is_critical(tasks, t["id"]) == want_crit]
            if "crit" in ask and not probes:
                continue
            deadline = end + rng.choice([0, 0, 1, 2, 4]) if want_meets else end - rng.choice([1, 1, 2, 3])
            world["ask"] = ask
            world["deadline"] = deadline if "meets" in ask else None
            world["probe"] = rng.choice(probes) if "crit" in ask else None
            world["finish_options"] = None
            if "finish" in ask:
                others = numeric_options(rng, end, baits, rng.choice([4, 5]), lo=1)
                ids = letter_ids(rng, len(others) + 1)
                world["finish_options"] = place(rng, end, others, ids, target_rank(name, index, len(ids)))
            world["style"] = rng.randrange(6)
            if attempt < 5000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        answers = _answers(world)
        if "finish" in answers:
            end = answers["finish"]
            answers["finish"] = next(oid for oid, v in world["finish_options"].items() if v == end)
        return answers

    def explain(self, world: dict[str, Any]) -> str | None:
        tasks = world["tasks"]
        plan = schedule(tasks)
        critical = [t["id"] for t in tasks if is_critical(tasks, t["id"])]
        fired = fired_traps(world, "stress")
        return (
            "earliest finishes: "
            + ", ".join(f"{t['id']}={plan[t['id']][1]}" for t in tasks)
            + f"; project finishes at day {project_finish(tasks)}; critical tasks: {', '.join(critical)}"
            + (f"; stress traps: {', '.join(fired)}" if fired else "")
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        questions: dict[str, Any] = {}
        if "finish" in world["ask"]:
            questions["finish"] = {
                "type": "choice",
                "instructions": "On which day is the whole project finished at the earliest?",
                "criteria": {oid: f"Day {v}" for oid, v in sorted(world["finish_options"].items())},
            }
        if "meets" in world["ask"]:
            questions["meets"] = {
                "type": "noul",
                "instructions": f"Can the whole project be finished by day {world['deadline']} (day {world['deadline']} or earlier)?",
            }
        if "crit" in world["ask"]:
            task = next(t for t in world["tasks"] if t["id"] == world["probe"])
            questions["crit"] = {
                "type": "noul",
                "instructions": f"If only task {task['id']} ({task['name']}) took one day longer, would the project finish later?",
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["finish", "meets"]:
            return []
        return [
            {
                "kind": "implies",
                "a": {"q": "finish", "is": oid},
                "b": {"q": "meets", "is": v <= world["deadline"]},
            }
            for oid, v in sorted(world["finish_options"].items())
        ]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        tasks, project = world["tasks"], world["project"]

        def deps(task: dict[str, Any]) -> str:
            return ", ".join(task["after"]) if task["after"] else "none"

        fmt: Format
        state: Any
        if regime == "fair":
            plan, late = schedule(tasks), latest_finish(tasks)
            fmt = rng.choice(["table", "json"])
            if fmt == "json":
                state = {
                    "project": project,
                    "rules": RULES,
                    "tasks_with_precomputed_schedule": [
                        {
                            "task": t["id"],
                            "name": t["name"],
                            "days": t["days"],
                            "depends_on": t["after"],
                            "earliest_start_day": plan[t["id"]][0],
                            "earliest_finish_day": plan[t["id"]][1],
                            "latest_finish_day_without_delaying_project": late[t["id"]],
                        }
                        for t in tasks
                    ],
                }
            else:
                rows = [
                    [
                        t["id"],
                        t["name"],
                        t["days"],
                        deps(t),
                        plan[t["id"]][0],
                        plan[t["id"]][1],
                        late[t["id"]],
                    ]
                    for t in tasks
                ]
                state = "\n".join(
                    [
                        f"Project: {project}. {RULES}",
                        "The schedule columns are precomputed from the durations and prerequisites.",
                        "",
                        md_table(
                            [
                                "task",
                                "name",
                                "days",
                                "depends on",
                                "earliest start",
                                "earliest finish",
                                "latest finish without delaying the project",
                            ],
                            rows,
                        ),
                    ]
                )
        else:
            listed = list(tasks)
            rng.shuffle(listed)
            fmt = rng.choice(["table", "json", "prose", "email"])
            if fmt == "json":
                state = {
                    "project": project,
                    "rules": RULES,
                    "tasks": [
                        {"task": t["id"], "name": t["name"], "days": t["days"], "depends_on": t["after"]}
                        for t in listed
                    ],
                }
            elif fmt == "table":
                state = "\n".join(
                    [
                        f"Project: {project}. {RULES}",
                        "",
                        md_table(
                            ["task", "name", "days", "depends on"],
                            [[t["id"], t["name"], t["days"], deps(t)] for t in listed],
                        ),
                    ]
                )
            else:
                lines = [
                    f"Task {t['id']} ({t['name']}) takes {t['days']} day{'s' if t['days'] != 1 else ''} and "
                    + (
                        f"needs {' and '.join(t['after'])} finished first"
                        if t["after"]
                        else "has no prerequisite"
                    )
                    for t in listed
                ]
                if fmt == "email":
                    state = (
                        f"Subject: plan for the {project}\n\nHello,\n\nHere is the task list.\n"
                        + "\n".join(f"- {line}." for line in lines)
                        + f"\n\nPlanning assumptions: {RULES}\n\nRegards,\nPlanning office"
                    )
                else:
                    state = f"Project: {project}. {RULES} " + ". ".join(lines) + "."
        traps, control, tags = control_fields(
            fired_traps(world, regime), list(TRAPS) if regime == "stress" else []
        )
        difficulty = 1 + 2 * (regime == "stress") + (len(tasks) >= 8) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )


GENERATOR = ProjectPlanGenerator()
