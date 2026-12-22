# G31 `sql_query`: what does a small SQL query return?

Domain `core_skills`, category `G31_sql_query`, default 250 cases (125 worlds, fair then stress).
Generator `src/s1bench/gens/g31_sql_query.py`, version 1.

One table of 7-12 rows and one query with a WHERE clause and an aggregate. The questions: which
value the query returns, and a yes/no check on that value.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `table` | str | table name |
| `columns` | list of 5 str | `id`, two text columns, one integer column, one nullable integer column |
| `rows` | list of 7-12 objects | column -> value; the nullable column may hold `null` (SQL NULL) |
| `where.conds` | list of 1-3 objects | comparisons `{col, cmp, value}` in the order they appear in the SQL; `cmp` is `=`, `!=`, `>`, `>=`, `<` or `<=` |
| `where.ops` | list | the connective between consecutive comparisons, each `"and"` or `"or"` (length `len(conds) - 1`) |
| `where.group` | null, `[0, 1]` or `[1, 2]` | with three comparisons: which adjacent pair is inside parentheses (`null`: no parentheses) |
| `kind` | str | `count_star`, `count_col`, `sum`, `max`, `min` or `group_top` |
| `agg_col` | str or null | the aggregated column (null for `count_star`) |
| `group_col` | str or null | the GROUP BY column (`group_top` only; a text column, never null) |
| `sql` | str | the query as text (the same query; the family test runs it in SQLite) |
| `ask` | list | `["result"]`, `["check"]` or `["result", "check"]` |
| `options` | object or null | when `result` is asked: option id -> value (int, or a group name for `group_top`) |
| `check` | int, str or null | when `check` is asked: the threshold (int) or, for `group_top`, a group name |
| `style` | int | *render only* |

## Gold rules

**Comparison.** A comparison on a row is true iff the row's value is not `null` and the
comparison holds; a comparison with `null` is never true (including `!=`).

**WHERE.** With one comparison: its truth. With two: joined by the single connective. With three
comparisons `c0 op0 c1 op1 c2`:

- `group == [0, 1]`: `(c0 op0 c1) op1 c2`;
- `group == [1, 2]`: `c0 op0 (c1 op1 c2)`;
- `group == null`: standard SQL precedence, AND before OR: `c0 or c1 and c2` is
  `c0 or (c1 and c2)`; `c0 and c1 or c2` is `(c0 and c1) or c2`.

No NOT is used, so treating an unknown comparison as false gives the SQL result.

**Aggregate** over the matching rows `M`:

| `kind` | value |
|---|---|
| `count_star` | number of rows in `M` |
| `count_col` | number of rows in `M` whose `agg_col` is not `null` |
| `sum`, `max`, `min` | over the non-null `agg_col` values of `M` |
| `group_top` | group the rows of `M` by `group_col`; total = sum of `agg_col`; return the group with the highest total, ties broken by the group name in ascending order |

Worlds guarantee that `M` is never empty, that `sum`, `max` and `min` always have at least one
non-null value to aggregate, and that `group_top` aggregates the non-nullable integer column.
Comparisons on a text column are only `=` and `!=`.

- `result` (choice): the option id whose value equals the query's value.
- `check` (noul): for `group_top`, `true` iff the returned group equals `check`; otherwise `true`
  iff the returned value is `>= check`.

## Constraints written into cases

When both are asked: for each option, `implies(result is <id>, check is <what check would be for
that option's value>)`.

## Renderings

Both regimes state the SQL semantics (AND before OR, NULL comparisons never true, which
aggregates skip NULL). **fair** adds one precomputed yes/no column per comparison. **stress**
gives the raw table (markdown, JSON rows or CREATE/INSERT statements) and the query.

## Traps

`left_to_right_logic` (three comparisons without parentheses evaluated left to right),
`null_treated_as_value` (NULL `!=` anything is true, NULL compares as 0, COUNT(col) counts NULL
rows), `strict_as_inclusive` (`>` read as `>=`, `<` as `<=`).
