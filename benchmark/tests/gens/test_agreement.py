"""Independent re-implementations must agree with each generator's gold on 1,000 worlds.

An agent that has read only ``specs/families/<name>.md`` (never the generator code) writes
``tests/gens/solver_<name>.py`` exposing ``solve(world: dict) -> dict``.
"""

from __future__ import annotations

import copy
import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from s1bench.gens import registry

HERE = Path(__file__).parent
FAMILIES = sorted(registry())
SOLVERS = {path.stem.removeprefix("solver_"): path for path in HERE.glob("solver_*.py")}


def load_solver(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"solver_{name}", SOLVERS[name])
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.slow
@pytest.mark.parametrize("name", sorted(set(FAMILIES) & set(SOLVERS)))
def test_independent_solver_agrees(name):
    gen = registry()[name]
    solver = load_solver(name)
    for index in range(1000):
        world = gen.sample_world(gen.world_rng(9, index), index)
        expected = gen.solve(copy.deepcopy(world))
        got = solver.solve(copy.deepcopy(world))
        assert got == expected, f"{name} world {index}: solver {got} != generator {expected}\n{world}"


@pytest.mark.parametrize("name", FAMILIES)
def test_family_has_spec_and_solver(name):
    assert (HERE.parents[1] / "specs" / "families" / f"{name}.md").exists(), (
        f"missing specs/families/{name}.md"
    )
    assert name in SOLVERS, f"missing tests/gens/solver_{name}.py"
