# G41 `reconcile`: do two documents agree once split lines are added?

Domain `documents_policy`, category `G41_reconcile`, default 250 cases (125 worlds, fair then
stress). Generator `src/s1bench/gens/g41_reconcile.py`, version 1.

Two documents list SKUs with quantities. The questions: does a named SKU have the same total on
both, how many SKUs disagree, and which SKU of the first document is absent from the second.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `site`, `doc_first`, `doc_second` | str | *render only* (the documents' names) |
| `first` | list | lines `{sku, qty}` of the first document; each SKU appears once |
| `second` | list | lines `{sku, qty}` of the second document; an SKU may appear on several lines |
| `ask` | list | one of `["same"]`, `["level"]`, `["same", "level"]`, `["absent"]`, `["same", "absent"]` |
| `probe` | str or null | when `same` is asked: an SKU of the first document |
| `absent_options` | object or null | when `absent` is asked: option id -> SKU, or `null` for "every SKU of the first document appears on the second" |

## Gold rules

SKUs match only when they are identical character for character (`VO-1180` and `V0-1180` are
different SKUs). The **total** of an SKU on a document is the sum of the quantities of all its
lines on that document; an SKU with no line on a document is absent from it.

An SKU **disagrees** when its totals differ between the two documents, or when it is present on
only one of them. Each such SKU counts once (an SKU of the first document and its lookalike on
the second are two disagreeing SKUs).

- `same` (noul): `true` iff `probe` is present on both documents with equal totals.
- `level` (score, 4 levels): with `D` the number of disagreeing SKUs over the union of both
  documents: level 0 when `D == 0`, level 1 when `D == 1`, level 2 when `D` is 2 or 3, level 3
  when `D >= 4`.
- `absent` (choice): the option id whose value is the SKU of the first document that has no line
  at all on the second document (worlds asking this have at most one such SKU); the option whose
  value is `null` when there is none.

## Renderings

Both regimes state the exact-match rule, the split-line rule and the definition of a
disagreement. **fair** gives one aligned table with the precomputed total of every SKU on each
document ("not listed" when absent). **stress** gives the two raw lists in different orders.

## Traps

`split_lines_not_added` (stress only: only the first line of an SKU is read),
`lookalike_treated_as_same` (O and 0, I and 1 treated as the same character).
