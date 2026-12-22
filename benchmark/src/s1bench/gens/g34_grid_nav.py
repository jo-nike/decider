"""G34 `grid_nav`: where does a robot end up after turn and move commands on a grid with obstacles?

A world is a rectangular grid (columns A.., rows 1.. with row 1 at the south edge), a start cell
and heading, a set of blocked cells and a list of commands: ``F n`` (forward n cells), ``L`` and
``R`` (turn 90 degrees on the spot). A forward move stops in front of a blocked cell or the grid
edge and the rest of that command is dropped. The gold is the final cell (choice ``cell``), the
final heading (choice ``facing``) and whether a named cell is ever occupied (noul ``visit``).
The full specification is ``specs/families/grid_nav.md``.

Fair renderings resolve the heading after every turn; stress renderings give the bare command
string.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import control_fields, letter_ids, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("obstacles_ignored", "turns_mirrored", "all_or_nothing_move")
HEADINGS: tuple[str, ...] = ("north", "east", "south", "west")  # clockwise
DELTA = {"north": (0, 1), "east": (1, 0), "south": (0, -1), "west": (-1, 0)}
ROBOTS = ["cart R-12", "tug T-4", "rover Écho", "mower M-7", "drone base D-2", "shuttle S-9"]
SITES = ["the warehouse floor", "greenhouse 3", "the test yard", "the server hall", "the pressing plant"]
RULES = (
    "Columns are lettered from west to east starting at A; rows are numbered from south to north "
    "starting at 1, so moving north from B2 leads to B3 and moving east leads to C2. "
    "Commands run in the order given. L and R turn the robot 90 degrees to its left or right on the "
    "spot. F n moves it forward n cells, one cell at a time; if the next cell is blocked or outside "
    "the grid, the robot stays where it is, drops the rest of that F command and carries on with the "
    "next command."
)


def cell_name(col: int, row: int) -> str:
    return f"{chr(ord('A') + col)}{row + 1}"


def parse_cell(name: str) -> tuple[int, int]:
    return ord(name[0]) - ord("A"), int(name[1:]) - 1


def run(world: dict[str, Any], mode: str = "") -> tuple[list[str], str]:
    """(cells occupied in order, final heading). ``mode`` selects a naive reading (traps only)."""
    col, row = parse_cell(world["start"])
    heading = HEADINGS.index(world["facing"])
    blocked = set() if mode == "obstacles_ignored" else {parse_cell(c) for c in world["blocked"]}
    path = [(col, row)]

    def free(c: int, r: int) -> bool:
        return 0 <= c < world["cols"] and 0 <= r < world["rows"] and (c, r) not in blocked

    for command in world["commands"]:
        op = command["op"]
        if op in ("L", "R"):
            left = (op == "L") != (mode == "turns_mirrored")
            heading = (heading + (3 if left else 1)) % 4
            continue
        dc, dr = DELTA[HEADINGS[heading]]
        steps = command["n"]
        if mode == "all_or_nothing_move" and not all(
            free(col + dc * k, row + dr * k) for k in range(1, steps + 1)
        ):
            continue
        for _ in range(steps):
            if not free(col + dc, row + dr):
                break
            col, row = col + dc, row + dr
            path.append((col, row))
    return [cell_name(c, r) for c, r in path], HEADINGS[heading]


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    path, heading = run(world, mode)
    out: dict[str, Any] = {}
    if "cell" in world["ask"]:
        out["cell"] = path[-1]
    if "facing" in world["ask"]:
        out["facing"] = heading
    if "visit" in world["ask"]:
        out["visit"] = world["probe"] in path
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = [t for t in TRAPS if not (regime == "fair" and t == "turns_mirrored")]
    return [t for t in modes if _answers(world, t) != truth]


def _command_text(command: dict[str, Any]) -> str:
    return f"F{command['n']}" if command["op"] == "F" else command["op"]


class GridNavGenerator(Generator):
    spec = FamilySpec(
        code="G34",
        name="grid_nav",
        version=1,
        domain="reasoning",
        title="Grid navigation with turns, obstacles and blocked moves",
        skills=("spatial_tracking", "relative_directions", "state_tracking"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        cols, rows = rng.randint(5, 8), rng.randint(5, 8)
        cells = [(c, r) for c in range(cols) for r in range(rows)]
        start = rng.choice(cells)
        blocked = rng.sample([c for c in cells if c != start], rng.randint(3, 7))
        commands: list[dict[str, Any]] = []
        for _ in range(rng.randint(5, 10)):
            if (commands and commands[-1]["op"] == "F") or (not commands and rng.random() < 0.4):
                commands.append({"op": rng.choice("LR")})
                if rng.random() < 0.15:
                    commands.append({"op": commands[-1]["op"]})
            else:
                commands.append({"op": "F", "n": rng.randint(1, 5)})
        return {
            "robot": rng.choice(ROBOTS),
            "site": rng.choice(SITES),
            "cols": cols,
            "rows": rows,
            "start": cell_name(*start),
            "facing": rng.choice(HEADINGS),
            "blocked": sorted(cell_name(*c) for c in blocked),
            "commands": commands,
        }

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_visit = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["cell"], ["visit"], ["cell", "visit"], ["cell", "facing"], ["facing", "visit"])[
            balanced_slot(name, index, 5, salt="ask")
        ]
        face_rank = balanced_slot(name, index, 4, salt="face")
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(8000):
            world = self._draw(rng)
            path, heading = run(world)
            if len(set(path)) < 4:
                continue
            if "facing" in ask and sorted(HEADINGS).index(heading) != face_rank:
                continue
            naive_paths = [run(world, t)[0] for t in TRAPS]
            naive_cells = {c for p in naive_paths for c in p}
            if want_visit:
                pool = [c for c in path[1:-1] if c not in (world["start"],)] or path[1:]
                baits = [c for c in pool if any(c not in p for p in naive_paths)]
            else:
                near = {
                    cell_name(c, r)
                    for pc in path
                    for c, r in [parse_cell(pc)]
                    for c, r in [(c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)]
                    if 0 <= c < world["cols"] and 0 <= r < world["rows"]
                }
                pool = sorted((near | naive_cells) - set(path))
                baits = [c for c in pool if c in naive_cells]
            if "visit" in ask and not pool:
                continue
            world["ask"] = ask
            world["probe"] = rng.choice(baits or pool) if "visit" in ask else None
            world["cell_options"] = None
            if "cell" in ask:
                final = path[-1]
                wrong = [p[-1] for p in naive_paths if p[-1] != final]
                wrong += [c for c in [world["start"], *reversed(path[:-1])] if c != final]
                fc, fr = parse_cell(final)
                wrong += [
                    cell_name(c, r)
                    for c, r in [(fc + 1, fr), (fc - 1, fr), (fc, fr + 1), (fc, fr - 1), (fc + 1, fr + 1)]
                    if 0 <= c < world["cols"] and 0 <= r < world["rows"]
                ]
                others = list(dict.fromkeys(wrong))[:4]
                if len(others) < 3:
                    continue
                ids = letter_ids(rng, len(others) + 1)
                world["cell_options"] = place(rng, final, others, ids, target_rank(name, index, len(ids)))
            if attempt < 6000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        answers = _answers(world)
        if "cell" in answers:
            final = answers["cell"]
            answers["cell"] = next(oid for oid, c in world["cell_options"].items() if c == final)
        return answers

    def explain(self, world: dict[str, Any]) -> str | None:
        path, heading = run(world)
        fired = fired_traps(world, "stress")
        return f"path {' > '.join(path)}; ends at {path[-1]} facing {heading}" + (
            f"; stress traps: {', '.join(fired)}" if fired else ""
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        robot = world["robot"]
        questions: dict[str, Any] = {}
        if "cell" in world["ask"]:
            questions["cell"] = {
                "type": "choice",
                "instructions": f"In which cell is {robot} after the last command?",
                "criteria": {oid: f"Cell {c}" for oid, c in sorted(world["cell_options"].items())},
            }
        if "facing" in world["ask"]:
            questions["facing"] = {
                "type": "choice",
                "instructions": f"Which way is {robot} facing after the last command?",
                "criteria": {h: f"Facing {h}" for h in sorted(HEADINGS)},
            }
        if "visit" in world["ask"]:
            questions["visit"] = {
                "type": "noul",
                "instructions": f"Is {robot} in cell {world['probe']} at any time, counting its start and final cells?",
            }
        return questions

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        robot = world["robot"]
        grid = (
            f"The grid has {world['cols']} columns (A to {chr(ord('A') + world['cols'] - 1)}) and "
            f"{world['rows']} rows (1 to {world['rows']})."
        )
        blocked = ", ".join(world["blocked"])
        fmt: Format
        state: Any
        if regime == "fair":
            heading = HEADINGS.index(world["facing"])
            steps = []
            for command in world["commands"]:
                if command["op"] == "F":
                    steps.append(f"F{command['n']}: forward {command['n']} while facing {HEADINGS[heading]}")
                else:
                    heading = (heading + (3 if command["op"] == "L" else 1)) % 4
                    side = "left" if command["op"] == "L" else "right"
                    steps.append(f"{command['op']}: turn {side}, now facing {HEADINGS[heading]}")
            fmt = rng.choice(["prose", "json"])
            if fmt == "json":
                state = {
                    "site": world["site"],
                    "rules": RULES,
                    "grid": {
                        "columns": world["cols"],
                        "rows": world["rows"],
                        "blocked_cells": world["blocked"],
                    },
                    "robot": {"name": robot, "start_cell": world["start"], "start_facing": world["facing"]},
                    "commands_with_headings_precomputed": steps,
                }
            else:
                state = (
                    f"{robot} at {world['site']}. {grid} {RULES} Blocked cells: {blocked}. "
                    f"The robot starts in {world['start']} facing {world['facing']}. Commands, with the "
                    f"heading after each turn precomputed: " + "; ".join(steps) + "."
                )
        else:
            program = " ".join(_command_text(c) for c in world["commands"])
            fmt = rng.choice(["prose", "json", "log"])
            if fmt == "json":
                state = {
                    "site": world["site"],
                    "rules": RULES,
                    "grid": {
                        "columns": world["cols"],
                        "rows": world["rows"],
                        "blocked_cells": world["blocked"],
                    },
                    "robot": {"name": robot, "start_cell": world["start"], "start_facing": world["facing"]},
                    "program": program,
                }
            elif fmt == "log":
                state = "\n".join(
                    [
                        f"# {RULES}",
                        f"GRID cols={world['cols']} rows={world['rows']}",
                        f"BLOCKED {' '.join(world['blocked'])}",
                        f"START unit={robot.replace(' ', '_')} cell={world['start']} facing={world['facing']}",
                        f"PROGRAM {program}",
                    ]
                )
            else:
                state = (
                    f"{robot} at {world['site']}. {grid} {RULES} Blocked cells: {blocked}. "
                    f"The robot starts in {world['start']} facing {world['facing']} and runs the program: {program}."
                )
        traps, control, tags = control_fields(fired_traps(world, regime), ["obstacles_ignored"])
        difficulty = 2 + (regime == "stress") + (len(world["commands"]) >= 9) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
        )


GENERATOR = GridNavGenerator()
