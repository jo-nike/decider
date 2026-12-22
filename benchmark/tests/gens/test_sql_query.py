"""G31 `sql_query`: hand-worked gold fixtures, an SQLite cross-check and rendering checks (spec: specs/families/sql_query.md)."""

from __future__ import annotations

import copy
import sqlite3
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g31_sql_query import build_sql, fired_traps, run_query
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("sql_query")
COLUMNS = ["id", "region", "status", "amount", "discount"]
ROWS = [
    (1, "east", "open", 100, 10),
    (2, "east", "shipped", 50, None),
    (3, "west", "open", 70, 0),
    (4, "west", "open", 30, 5),
    (5, "east", "open", 20, None),
]


def world(
    kind: str,
    conds: list[tuple[str, str, Any]],
    ops: list[str],
    group: list[int] | None,
    *,
    agg: str | None = None,
    group_col: str | None = None,
    options: dict[str, Any] | None = None,
    check: Any = None,
    rows: list[tuple[Any, ...]] | None = None,
) -> dict[str, Any]:
    w: dict[str, Any] = {
        "table": "orders",
        "columns": list(COLUMNS),
        "rows": [dict(zip(COLUMNS, r, strict=True)) for r in (rows or ROWS)],
        "where": {
            "conds": [{"col": c, "cmp": o, "value": v} for c, o, v in conds],
            "ops": ops,
            "group": group,
        },
        "kind": kind,
        "agg_col": agg,
        "group_col": group_col,
        "ask": [q for q, on in (("result", options is not None), ("check", check is not None)) if on],
        "check": check,
        "options": options,
        "style": 0,
    }
    w["sql"] = build_sql(w)
    return w


MIXED = [("region", "=", "east"), ("status", "=", "open"), ("amount", ">", 60)]

FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # region = 'east' OR status = 'open' AND amount > 60: AND first -> rows 1 and 3 (open, > 60);
        # OR east -> rows 1, 2, 5. Union {1, 2, 3, 5}: COUNT(*) = 4 (option B). "At least 4" is true.
        "and_binds_tighter_than_or",
        world("count_star", MIXED, ["or", "and"], None, options={"A": 2, "B": 4, "C": 3, "D": 5}, check=4),
        {"result": "B", "check": True},
    ),
    (
        # (region = 'east' OR status = 'open') AND amount > 60 -> rows 1 and 3: COUNT(*) = 2 (option A).
        "parentheses_change_the_grouping",
        world("count_star", MIXED, ["or", "and"], [0, 1], options={"A": 2, "B": 4, "C": 3, "D": 5}, check=3),
        {"result": "A", "check": False},
    ),
    (
        # discount != 5: NULL != 5 is not true, so only rows 1 (10) and 3 (0) match; COUNT(discount) = 2.
        "null_never_satisfies_not_equal",
        world(
            "count_col",
            [("discount", "!=", 5)],
            [],
            None,
            agg="discount",
            options={"A": 4, "B": 3, "C": 2, "D": 1},
        ),
        {"result": "C"},
    ),
    (
        # discount < 10: rows 3 (0) and 4 (5); 10 is not < 10 and NULLs never match. SUM(amount) = 70 + 30.
        "sum_with_strict_bound",
        world(
            "sum",
            [("discount", "<", 10)],
            [],
            None,
            agg="amount",
            options={"A": 200, "B": 100, "C": 170, "D": 90},
        ),
        {"result": "B"},
    ),
    (
        # status = 'open' grouped by region: east 100 + 20 = 120, west 70 + 30 = 100 -> east. Not 'west'.
        "group_with_highest_total",
        world(
            "group_top",
            [("status", "=", "open")],
            [],
            None,
            agg="amount",
            group_col="region",
            options={"A": "west", "B": "east"},
            check="west",
        ),
        {"result": "B", "check": False},
    ),
    (
        # Two groups level on 50: ORDER BY total DESC, region ASC puts east first.
        "group_tie_goes_to_the_name_that_sorts_first",
        world(
            "group_top",
            [("amount", ">=", 50)],
            [],
            None,
            agg="amount",
            group_col="region",
            options={"A": "west", "B": "east"},
            rows=[(1, "west", "open", 50, 0), (2, "east", "open", 50, 0), (3, "east", "open", 10, 0)],
        ),
        {"result": "B"},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert "left_to_right_logic" in fired_traps(by_name["and_binds_tighter_than_or"], "stress")
    assert "left_to_right_logic" not in fired_traps(by_name["parentheses_change_the_grouping"], "stress")
    assert "null_treated_as_value" in fired_traps(by_name["null_never_satisfies_not_equal"], "stress")


def _sqlite_value(w: dict[str, Any]) -> Any:
    db = sqlite3.connect(":memory:")
    cols = w["columns"]
    db.execute(f"CREATE TABLE {w['table']} ({', '.join(cols)})")
    db.executemany(
        f"INSERT INTO {w['table']} VALUES ({', '.join('?' * len(cols))})",
        [[r[c] for c in cols] for r in w["rows"]],
    )
    return db.execute(w["sql"]).fetchone()[0]


def test_sql_text_means_what_solve_computes():
    """The rendered SQL, run by SQLite, returns the value the generator computed from the structured query."""
    for _name, w, _expected in FIXTURES:
        assert _sqlite_value(w) == run_query(w)
    for index in range(300):
        w = GEN.sample_world(GEN.world_rng(13, index), index)
        assert _sqlite_value(w) == run_query(w), w["sql"]


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
