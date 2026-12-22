"""G31 `sql_query`: what does a small SQL query return over a table shown in the state?

A world is one table of 7-12 rows (two text columns, one integer column, one nullable integer
column), and one query: a WHERE clause of 1-3 comparisons joined by AND / OR (with or without
parentheses) and an aggregate (COUNT(*), COUNT(col), SUM, MAX, MIN) or a grouped "top group"
query. The gold is the returned value (choice ``result``) and a threshold or identity check on it
(noul ``check``). The full specification is ``specs/families/sql_query.md``.

The world stores the WHERE clause as an ordered list of comparisons, the connectives between
them and the parenthesised pair (if any); ``sql`` is the same query as text. The family test runs
that text in SQLite and compares it with ``solve``.

Fair renderings add one precomputed column per comparison; stress renderings give the raw table.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import control_fields, letter_ids, md_table, numeric_options, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("left_to_right_logic", "null_treated_as_value", "strict_as_inclusive")
SEMANTICS = (
    "Standard SQL semantics apply: AND is evaluated before OR unless parentheses group otherwise; a "
    "comparison with NULL is never true; COUNT(column), SUM, MAX and MIN skip NULL values, while "
    "COUNT(*) counts rows."
)
THEMES: dict[str, dict[str, Any]] = {
    "orders": {
        "text": {"region": ["east", "west", "north", "south"], "status": ["open", "shipped", "returned", "cancelled"]},
        "num": ("amount", (20, 400, 10)),
        "nullable": ("discount", (0, 40, 5)),
    },
    "tickets": {
        "text": {"team": ["billing", "network", "onboarding", "platform"], "priority": ["low", "medium", "high", "urgent"]},
        "num": ("hours", (1, 30, 1)),
        "nullable": ("reopened", (0, 4, 1)),
    },
    "enrolments": {
        "text": {"campus": ["levis", "gaspe", "alma", "magog"], "program": ["nursing", "welding", "design", "forestry"]},
        "num": ("credits", (1, 9, 1)),
        "nullable": ("grade", (40, 100, 5)),
    },
    "devices": {
        "text": {"site": ["quay", "depot", "tower", "annex"], "model": ["k2", "m5", "r7", "t9"]},
        "num": ("uptime_days", (1, 90, 1)),
        "nullable": ("battery", (5, 100, 5)),
    },
}  # fmt: skip
AGG_SQL = {"count_star": "COUNT(*)", "count_col": "COUNT({c})", "sum": "SUM({c})", "max": "MAX({c})", "min": "MIN({c})"}  # fmt: skip


# ---- gold ------------------------------------------------------------------------------------


def cond_true(row: dict[str, Any], cond: dict[str, Any], mode: str = "") -> bool:
    value, target, cmp = row[cond["col"]], cond["value"], cond["cmp"]
    if value is None:
        if mode != "null_treated_as_value":
            return False
        if cmp in ("=", "!="):
            return cmp == "!="
        value = 0
    if mode == "strict_as_inclusive" and cmp in (">", "<"):
        cmp += "="
    if cmp == "=":
        return value == target
    if cmp == "!=":
        return value != target
    if cmp == ">":
        return value > target
    if cmp == ">=":
        return value >= target
    if cmp == "<":
        return value < target
    return value <= target


def where_true(row: dict[str, Any], where: dict[str, Any], mode: str = "") -> bool:
    truths = [cond_true(row, c, mode) for c in where["conds"]]
    ops, group = where["ops"], where["group"]
    if len(truths) == 1:
        return truths[0]
    if len(truths) == 2:
        return (truths[0] and truths[1]) if ops[0] == "and" else (truths[0] or truths[1])

    def join(a: bool, op: str, b: bool) -> bool:
        return (a and b) if op == "and" else (a or b)

    if mode == "left_to_right_logic" and group is None:
        return join(join(truths[0], ops[0], truths[1]), ops[1], truths[2])
    if group == [0, 1]:
        return join(join(truths[0], ops[0], truths[1]), ops[1], truths[2])
    if group == [1, 2]:
        return join(truths[0], ops[0], join(truths[1], ops[1], truths[2]))
    if ops == ["or", "and"]:  # AND binds tighter
        return truths[0] or (truths[1] and truths[2])
    return join(join(truths[0], ops[0], truths[1]), ops[1], truths[2])


def run_query(world: dict[str, Any], mode: str = "") -> Any:
    """The single value the query returns (an int, a group name, or None for an empty SUM/MAX/MIN)."""
    rows = [r for r in world["rows"] if where_true(r, world["where"], mode)]
    kind, col = world["kind"], world["agg_col"]
    if kind == "count_star":
        return len(rows)
    if kind == "count_col" and mode == "null_treated_as_value":
        return len(rows)
    values = [r[col] for r in rows if r[col] is not None]
    if kind == "count_col":
        return len(values)
    if kind == "group_top":
        totals: dict[str, int] = {}
        for r in rows:
            totals[r[world["group_col"]]] = totals.get(r[world["group_col"]], 0) + r[col]
        return min(totals, key=lambda g: (-totals[g], g)) if totals else None
    if not values:
        return None
    return {"sum": sum, "max": max, "min": min}[kind](values)


def _check(world: dict[str, Any], value: Any) -> bool:
    if world["kind"] == "group_top":
        return value == world["check"]
    return value is not None and value >= world["check"]


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    value = run_query(world, mode)
    out: dict[str, Any] = {}
    if "result" in world["ask"]:
        out["result"] = value
    if "check" in world["ask"]:
        out["check"] = _check(world, value)
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    fired = []
    for trap in TRAPS:
        if regime == "fair" and trap != "left_to_right_logic" and world["kind"] != "count_col":
            continue  # fair precomputes every comparison; only COUNT(col) still depends on NULLs
        if regime == "fair" and trap == "strict_as_inclusive":
            continue
        if regime == "fair" and trap == "null_treated_as_value":
            rows = [r for r in world["rows"] if where_true(r, world["where"])]
            naive: dict[str, Any] = {}
            if "result" in world["ask"]:
                naive["result"] = len(rows)
            if "check" in world["ask"]:
                naive["check"] = _check(world, len(rows))
            if naive != truth:
                fired.append(trap)
            continue
        if _answers(world, trap) != truth:
            fired.append(trap)
    return fired


def _shapes(world: dict[str, Any]) -> list[str]:
    where = world["where"]
    out = []
    if len(where["conds"]) == 3 and where["group"] is None and where["ops"][0] != where["ops"][1]:
        out.append("left_to_right_logic")
    if any(v is None for r in world["rows"] for v in r.values()):
        out.append("null_treated_as_value")
    if any(c["cmp"] in (">", "<") for c in where["conds"]):
        out.append("strict_as_inclusive")
    return out


# ---- text ------------------------------------------------------------------------------------


def _lit(value: Any) -> str:
    return f"'{value}'" if isinstance(value, str) else str(value)


def cond_sql(cond: dict[str, Any]) -> str:
    return f"{cond['col']} {cond['cmp']} {_lit(cond['value'])}"


def where_sql(where: dict[str, Any]) -> str:
    parts = [cond_sql(c) for c in where["conds"]]
    ops = [op.upper() for op in where["ops"]]
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} {ops[0]} {parts[1]}"
    if where["group"] == [0, 1]:
        return f"({parts[0]} {ops[0]} {parts[1]}) {ops[1]} {parts[2]}"
    if where["group"] == [1, 2]:
        return f"{parts[0]} {ops[0]} ({parts[1]} {ops[1]} {parts[2]})"
    return f"{parts[0]} {ops[0]} {parts[1]} {ops[1]} {parts[2]}"


def build_sql(world: dict[str, Any]) -> str:
    table, where = world["table"], where_sql(world["where"])
    if world["kind"] == "group_top":
        g, c = world["group_col"], world["agg_col"]
        return (
            f"SELECT {g}, SUM({c}) AS total FROM {table} WHERE {where} "
            f"GROUP BY {g} ORDER BY total DESC, {g} ASC LIMIT 1;"
        )
    return f"SELECT {AGG_SQL[world['kind']].format(c=world['agg_col'])} FROM {table} WHERE {where};"


def _cell(value: Any) -> str:
    return "NULL" if value is None else str(value)


class SqlQueryGenerator(Generator):
    spec = FamilySpec(
        code="G31",
        name="sql_query",
        version=1,
        domain="core_skills",
        title="SQL filters and aggregates over a small table",
        skills=("table_aggregation", "boolean_precedence", "null_semantics"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random, kind: str) -> dict[str, Any]:
        table = rng.choice(sorted(THEMES))
        theme = THEMES[table]
        text_cols = list(theme["text"])
        num, (lo, hi, step) = theme["num"]
        nullable, (nlo, nhi, nstep) = theme["nullable"]
        n = rng.randint(7, 12)
        rows = []
        for i in range(n):
            row: dict[str, Any] = {"id": 101 + i}
            for col in text_cols:
                row[col] = rng.choice(theme["text"][col][: rng.choice([3, 4])])
            row[num] = rng.randrange(lo, hi + 1, step)
            row[nullable] = None if rng.random() < 0.25 else rng.randrange(nlo, nhi + 1, nstep)
            rows.append(row)
        conds = []
        cols = rng.sample([*text_cols, num, nullable], rng.choice([1, 2, 2, 3, 3, 3]))
        for col in cols:
            if col in text_cols:
                conds.append(
                    {
                        "col": col,
                        "cmp": rng.choice(["=", "=", "!="]),
                        "value": rng.choice(theme["text"][col][:3]),
                    }
                )
            else:
                seen = [r[col] for r in rows if r[col] is not None]
                conds.append(
                    {"col": col, "cmp": rng.choice([">", ">=", "<", "<="]), "value": rng.choice(seen)}
                )
        ops = [rng.choice(["and", "or"]) for _ in conds[1:]]
        group = None
        if len(conds) == 3:
            if ops[0] == ops[1]:
                ops[1] = "or" if ops[0] == "and" else "and"
            group = rng.choice([None, None, [0, 1], [1, 2]])
        world: dict[str, Any] = {
            "table": table,
            "columns": ["id", *text_cols, num, nullable],
            "rows": rows,
            "where": {"conds": conds, "ops": ops, "group": group},
            "kind": kind,
            "agg_col": None
            if kind == "count_star"
            else num
            if kind == "group_top"
            else rng.choice([num, nullable]),
            "group_col": rng.choice(text_cols) if kind == "group_top" else None,
        }
        if kind == "count_col":
            world["agg_col"] = nullable
        world["sql"] = build_sql(world)
        return world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_check = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["result"], ["check"], ["result", "check"], ["result", "check"])[
            balanced_slot(name, index, 4, salt="ask")
        ]
        kind = ("count_star", "count_col", "sum", "max", "min", "group_top")[
            balanced_slot(name, index, 6, salt="kind")
        ]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(6000):
            world = self._draw(rng, kind)
            matched = sum(where_true(r, world["where"]) for r in world["rows"])
            gold = run_query(world)
            if not 1 <= matched < len(world["rows"]) or gold is None:
                continue
            naive = [run_query(world, t) for t in TRAPS]
            baits = [v for v in naive if v is not None and v != gold]
            if kind == "group_top":
                groups = sorted({r[world["group_col"]] for r in world["rows"]})
                if len(groups) < 3:
                    continue
                world["check"] = gold if want_check else rng.choice(baits or [g for g in groups if g != gold])
                options: list[Any] = [g for g in groups if g != gold]
            else:
                if want_check:
                    lower = [v for v in baits if v < gold]
                    world["check"] = (
                        gold if not lower or rng.random() < 0.5 else rng.randint(max(lower) + 1, gold)
                    )
                else:
                    higher = [v for v in baits if v > gold]
                    world["check"] = (
                        gold + 1 if not higher or rng.random() < 0.5 else rng.randint(gold + 1, min(higher))
                    )
                options = numeric_options(rng, gold, baits, rng.choice([4, 5]))
            world["ask"] = ask
            if "check" not in ask:
                world["check"] = None
            world["options"] = None
            if "result" in ask:
                ids = letter_ids(rng, len(options) + 1)
                world["options"] = place(rng, gold, options, ids, target_rank(name, index, len(ids)))
            world["style"] = rng.randrange(6)
            if attempt < 5000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        value = run_query(world)
        gold: dict[str, Answer] = {}
        if "result" in world["ask"]:
            gold["result"] = next(oid for oid, v in world["options"].items() if v == value)
        if "check" in world["ask"]:
            gold["check"] = _check(world, value)
        return gold

    def explain(self, world: dict[str, Any]) -> str | None:
        ids = [r["id"] for r in world["rows"] if where_true(r, world["where"])]
        fired = fired_traps(world, "stress")
        return f"rows matching WHERE: {ids}; query returns {run_query(world)}" + (
            f"; traps: {', '.join(fired)}" if fired else ""
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        grouped = world["kind"] == "group_top"
        questions: dict[str, Any] = {}
        if "result" in world["ask"]:
            questions["result"] = {
                "type": "choice",
                "instructions": (
                    f"Which {world['group_col']} does the query return?"
                    if grouped
                    else "What single value does the query return?"
                ),
                "criteria": {
                    oid: (f"'{v}'" if grouped else str(v)) for oid, v in sorted(world["options"].items())
                },
            }
        if "check" in world["ask"]:
            questions["check"] = {
                "type": "noul",
                "instructions": (
                    f"Does the query return the {world['group_col']} '{world['check']}'?"
                    if grouped
                    else f"Is the value returned by the query at least {world['check']}?"
                ),
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["result", "check"]:
            return []
        return [
            {"kind": "implies", "a": {"q": "result", "is": oid}, "b": {"q": "check", "is": _check(world, v)}}
            for oid, v in sorted(world["options"].items())
        ]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        cols, rows, table, sql = world["columns"], world["rows"], world["table"], world["sql"]
        conds = world["where"]["conds"]
        fmt: Format
        state: Any
        if regime == "fair":
            labels = [f"{cond_sql(c)} ?" for c in conds]
            marks = [
                ["yes" if cond_true(r, c) else ("no (NULL)" if r[c["col"]] is None else "no") for c in conds]
                for r in rows
            ]
            fmt = rng.choice(["table", "json"])
            if fmt == "json":
                state = {
                    "table": table,
                    "sql_semantics": SEMANTICS,
                    "query": sql,
                    "rows": [
                        {**r, "comparisons_precomputed": dict(zip(labels, m, strict=True))}
                        for r, m in zip(rows, marks, strict=True)
                    ],
                }
            else:
                state = "\n".join(
                    [
                        f"Table {table}, with each comparison of the WHERE clause precomputed per row.",
                        SEMANTICS,
                        "",
                        md_table(
                            [*cols, *labels],
                            [[*(_cell(r[c]) for c in cols), *m] for r, m in zip(rows, marks, strict=True)],
                        ),
                        "",
                        f"Query: {sql}",
                    ]
                )
        else:
            fmt = rng.choice(["code", "table", "json"])
            if fmt == "json":
                state = {"table": table, "sql_semantics": SEMANTICS, "rows": rows, "query": sql}
            elif fmt == "code":
                types = ["INTEGER PRIMARY KEY", "TEXT", "TEXT", "INTEGER", "INTEGER"]
                state = "\n".join(
                    [
                        f"-- {SEMANTICS}",
                        f"CREATE TABLE {table} ("
                        + ", ".join(f"{c} {t}" for c, t in zip(cols, types, strict=True))
                        + ");",
                        *(
                            f"INSERT INTO {table} VALUES ("
                            + ", ".join(_lit(r[c]) if r[c] is not None else "NULL" for c in cols)
                            + ");"
                            for r in rows
                        ),
                        "",
                        sql,
                    ]
                )
            else:
                state = "\n".join(
                    [
                        f"Table {table}. {SEMANTICS}",
                        "",
                        md_table(cols, [[_cell(r[c]) for c in cols] for r in rows]),
                        "",
                        f"Query: {sql}",
                    ]
                )
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world))
        difficulty = 1 + (regime == "stress") + (len(conds) == 3) + min(2, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=[*tags, f"kind:{world['kind']}"],
            constraints=self._constraints(world),
        )


GENERATOR = SqlQueryGenerator()
