"""G28 `semver_compat`: hand-worked gold fixtures and rendering checks (spec: specs/families/semver_compat.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g28_semver_compat import fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("semver_compat")


def world(
    candidates: list[str], constraints: list[tuple[str, str]], ask: list[str], probe: str | None
) -> dict[str, Any]:
    letters = "ABCDEFGHJ"
    return {
        "package": "libtarif",
        "candidates": candidates,
        "constraints": [{"by": f"svc-{i}", "op": op, "version": v} for i, (op, v) in enumerate(constraints)],
        "ask": ask,
        "probe": probe,
        "pick_options": dict(zip(letters, [*candidates, None], strict=False)) if "pick" in ask else None,
        "style": 0,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # ^1.4.2 means >=1.4.2 and <2.0.0. 1.9.0 ok, 1.10.0 ok (10 > 9 as numbers), 2.0.0 out, 1.4.1 below.
        # Highest good version is 1.10.0 = option B; the probe 1.10.0 is good.
        "caret_and_numeric_ordering",
        world(["1.9.0", "1.10.0", "2.0.0", "1.4.1"], [("^", "1.4.2")], ["ok", "pick"], "1.10.0"),
        {"ok": True, "pick": "B"},
    ),
    (
        # ~2.3.4 means >=2.3.4 and <2.4.0; and <2.3.9. 2.3.4 ok; 2.3.9 fails "<"; 2.4.0 fails "~";
        # 2.3.10 fails "<2.3.9" (10 > 9); 2.3.8 ok. Highest good = 2.3.8 = option E. Probe 2.3.10 is not good.
        "tilde_with_strict_upper_bound",
        world(
            ["2.3.4", "2.3.9", "2.4.0", "2.3.10", "2.3.8"],
            [("~", "2.3.4"), ("<", "2.3.9")],
            ["ok", "pick"],
            "2.3.10",
        ),
        {"ok": False, "pick": "E"},
    ),
    (
        # >3.0.0 and <=3.0.0 cannot both hold: no good version, so the null option (D) is the gold.
        "no_version_satisfies",
        world(["3.0.0", "3.0.1", "2.9.9"], [(">", "3.0.0"), ("<=", "3.0.0")], ["ok", "pick"], "3.0.0"),
        {"ok": False, "pick": "D"},
    ),
    (
        # >=1.2.3 and <=1.2.3 leave exactly 1.2.3 (inclusive bounds).
        "inclusive_bounds_meet",
        world(["1.2.4", "1.2.3", "1.2.2"], [(">=", "1.2.3"), ("<=", "1.2.3")], ["ok"], "1.2.3"),
        {"ok": True},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    # a text comparison ranks 1.9.0 above 1.10.0, so it picks A instead of B
    assert "string_compare" in fired_traps(by_name["caret_and_numeric_ordering"], "stress")
    assert fired_traps(by_name["caret_and_numeric_ordering"], "fair") == ["string_compare"]
    # reading "<" as "<=" lets 2.3.9 in, which then is the highest
    assert "bound_inclusive" in fired_traps(by_name["tilde_with_strict_upper_bound"], "stress")
    assert fired_traps(by_name["inclusive_bounds_meet"], "stress") == []


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
