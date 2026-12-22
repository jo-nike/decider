"""G32 `workflow_fsm`: hand-worked gold fixtures and rendering checks (spec: specs/families/workflow_fsm.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g32_workflow_fsm import fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("workflow_fsm")


def world(undefined: str, events: list[tuple[int, str]], ask: list[str], probe: str | None) -> dict[str, Any]:
    return {
        "theme": "purchase_order",
        "item": "PO-4471",
        "states": ["approved", "draft", "submitted"],
        "start": "draft",
        "transitions": [
            {"from": "draft", "event": "submit", "to": "submitted"},
            {"from": "submitted", "event": "approve", "to": "approved"},
            {"from": "submitted", "event": "reject", "to": "draft"},
        ],
        "undefined": undefined,
        "events": [{"seq": s, "event": e} for s, e in events],
        "noise": [{"seq": 15, "item": "PO-9000", "event": "approve"}],
        "ask": ask,
        "probe": probe,
    }


# arrival order differs from sequence order: by seq the events are submit, reject, approve, submit
EVENTS = [(30, "approve"), (10, "submit"), (20, "reject"), (40, "submit")]

FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # draft -submit-> submitted -reject-> draft; approve has no transition from draft -> ignored;
        # -submit-> submitted. Never in 'approved'.
        "undefined_event_ignored",
        world("ignore", EVENTS, ["final", "reached"], "approved"),
        {"final": "submitted", "reached": False},
    ),
    (
        # Same events under the halt policy: the approve at 'draft' sends the item to 'suspended' for good.
        "undefined_event_halts",
        world("halt", EVENTS, ["final", "reached"], "suspended"),
        {"final": "suspended", "reached": True},
    ),
    (
        # A state the item passes through but does not end in still counts as reached.
        "passed_through_state_is_reached",
        world("ignore", [(1, "submit"), (2, "approve")], ["final", "reached"], "submitted"),
        {"final": "approved", "reached": True},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_fixture_traps():
    w = FIXTURES[0][1]
    # in listed order: approve (ignored at draft), submit, reject, submit -> same final state, never approved
    assert "listed_order" not in fired_traps(w, "stress")
    # applying approve from 'draft' anyway would reach 'approved'
    assert "event_implies_target" in fired_traps(w, "stress")
    assert "policy_swapped" in fired_traps(w, "fair")


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
