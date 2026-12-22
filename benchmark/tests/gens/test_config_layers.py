"""G44 `config_layers`: hand-worked gold fixtures and rendering checks (spec: specs/families/config_layers.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g44_config_layers import UNSET, fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("config_layers")

# file order differs from priority order: defaults (10) < environment (20) < region (30)
LAYERS = [
    {"name": "region", "priority": 30, "config": {"db": {"pool_size": 20}}},
    {
        "name": "defaults",
        "priority": 10,
        "config": {
            "db": {"host": "db-a.internal.test", "pool_size": 5, "replicas": ["r1"]},
            "cache": {"ttl_seconds": 60},
        },
    },
    {"name": "environment", "priority": 20, "config": {"db": {"replicas": ["r2"], "host": None}}},
]
EXTRA = [
    {"name": "tenant", "priority": 40, "config": {"cache": None}},
    {"name": "instance", "priority": 50, "config": {"cache": {"enabled": True}}},
]


def world(
    key: str, ask: list[str], claimed: Any = None, options: dict[str, Any] | None = None, extra: bool = False
) -> dict[str, Any]:
    return {
        "service": "quai-gateway",
        "layers": copy.deepcopy([*LAYERS, *(EXTRA if extra else [])]),
        "key": key,
        "ask": ask,
        "claimed": claimed,
        "value_options": options,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    # defaults 5, then region (highest priority) 20
    (
        "highest_priority_wins",
        world("db.pool_size", ["value", "claim"], 5, {"A": 5, "B": 20, "C": UNSET}),
        {"value": "B", "claim": False},
    ),
    # environment sets host to null: removed, and region does not set it again
    (
        "null_removes_the_key",
        world("db.host", ["value", "claim"], UNSET, {"A": "db-a.internal.test", "B": UNSET}),
        {"value": "B", "claim": True},
    ),
    # environment's list replaces the default list as a whole
    (
        "list_is_replaced",
        world("db.replicas", ["value"], None, {"A": ["r1", "r2"], "B": ["r1"], "C": ["r2"], "D": UNSET}),
        {"value": "C"},
    ),
    # no later layer mentions cache: the default stays
    ("untouched_key_keeps_its_default", world("cache.ttl_seconds", ["claim"], 60), {"claim": True}),
    # tenant removes the whole cache map; instance sets cache.enabled only, so ttl_seconds stays unset
    (
        "removed_section_then_partly_set_again",
        world("cache.ttl_seconds", ["value"], None, {"A": 60, "B": UNSET}, extra=True),
        {"value": "B"},
    ),
    ("key_set_after_a_removal", world("cache.enabled", ["claim"], True, extra=True), {"claim": True}),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert "lowest_priority_wins" in fired_traps(by_name["highest_priority_wins"], "fair")
    # in file order region (20) is applied first and defaults overwrite it with 5
    assert "file_order_applied" in fired_traps(by_name["highest_priority_wins"], "stress")
    assert "file_order_applied" not in fired_traps(by_name["highest_priority_wins"], "fair")
    assert "null_ignored" in fired_traps(by_name["null_removes_the_key"], "fair")
    assert "lists_combined" in fired_traps(by_name["list_is_replaced"], "fair")


def test_generated_options_hold_distinct_values():
    for index in range(120):
        w = GEN.sample_world(GEN.world_rng(29, index), index)
        if w["value_options"]:
            shown = [repr(v) for v in w["value_options"].values()]
            assert len(set(shown)) == len(shown)
            assert not any(isinstance(v, dict) for v in w["value_options"].values())


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
