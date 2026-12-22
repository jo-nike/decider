"""G45 `rate_limit`: hand-worked gold fixtures and rendering checks (spec: specs/families/rate_limit.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g45_rate_limit import decide, fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("rate_limit")
TIMES = [1, 5, 9, 10, 10, 19, 19, 20]
FIXED = {"kind": "fixed_window", "limit": 2, "window": 10}
SLIDING = {"kind": "sliding_window", "limit": 2, "window": 10}
BUCKET = {"kind": "token_bucket", "capacity": 2, "refill_every": 10}


def world(
    policy: dict[str, Any], ask: list[str], probe: int | None = None, options: dict[str, int] | None = None
) -> dict[str, Any]:
    return {
        "client": "kiosk-14",
        "api": "quotes API",
        "origin_clock": 9 * 3600,
        "policy": dict(policy),
        "requests": list(TIMES),
        "ask": ask,
        "probe": probe,
        "rejected_options": options,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Windows 0-9, 10-19, 20-29, two per window. 1 ok, 5 ok, 9 rejected; 10 ok, 10 ok, 19 and 19
        # rejected; 20 ok. Three rejected; request 4 (second 10) opens a new window.
        "fixed_window",
        world(FIXED, ["ok", "rejected"], 4, {"A": 3, "B": 4, "C": 5, "D": 2}),
        {"ok": True, "rejected": "A"},
    ),
    (
        # Sliding 10 s: at 9 both 1 and 5 count -> rejected. At 10: seconds later than 0 -> 1 and 5 still
        # count -> both requests at 10 rejected. At 19: later than 9 -> none -> ok, and the second one at 19
        # sees one -> ok. At 20: later than 10 -> 19, 19 -> rejected. Four rejected.
        "sliding_window",
        world(SLIDING, ["ok", "rejected"], 4, {"A": 3, "B": 4, "C": 5, "D": 2}),
        {"ok": False, "rejected": "B"},
    ),
    (
        # Bucket of 2, +1 at 10 and 20. 1 ok (1 left), 5 ok (0), 9 rejected; 10: +1 -> ok (0), second at 10
        # rejected; 19, 19 rejected; 20: +1 -> ok. Four rejected; request 8 is allowed.
        "token_bucket",
        world(BUCKET, ["ok", "rejected"], 8, {"A": 3, "B": 4, "C": 5, "D": 6}),
        {"ok": True, "rejected": "B"},
    ),
    ("sliding_window_edge_no_longer_counts", world(SLIDING, ["ok"], 6), {"ok": True}),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_decisions_and_traps():
    assert decide(world(FIXED, [])) == [True, True, False, True, True, False, False, True]
    assert decide(world(SLIDING, [])) == [True, True, False, False, False, True, True, False]
    assert decide(world(BUCKET, [])) == [True, True, False, True, False, False, False, True]
    by_name = {name: w for name, w, _ in FIXTURES}
    assert "policy_confused" in fired_traps(by_name["fixed_window"], "stress")
    # if the rejected request at 9 counted, nothing changes for fixed windows here, but a sliding window
    # that counts rejected requests would still see three at second 19
    assert "rejected_requests_counted" in fired_traps(by_name["sliding_window_edge_no_longer_counts"], "fair")


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
