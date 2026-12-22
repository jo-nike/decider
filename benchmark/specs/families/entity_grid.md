# G11 `entity_grid`: per-entity rule decisions over a table

Domain `core_skills`, category `G11_entity_grid`, generator `entity_grid@1`, default count 150
cases. Worlds with at most 10 questions are rendered fair (the base) then stress; worlds with 11
or more questions are rendered stress only.

A world is a rule of 2-3 conditions (numbers, categories, day counts) combined with "all" or
"any", a table of rows about 5-20 entities whose ids look alike (`C-14`, `C-41`, `C-114`), and one
yes/no question per asked entity: does that entity satisfy the rule? A row marked as a correction
replaces the earlier row for the same id. This document is complete: `solve(world)` can be
written from it alone.

## World schema

The world is a JSON object. Dates are ISO strings `YYYY-MM-DD`; all numbers are integers.

| Field | Type | Meaning |
|---|---|---|
| `theme` | string | One of `rebate`, `drivers`, `shipments`, `suppliers`, `units`. Vocabulary only; never affects the gold. |
| `as_of` | date | The review date. Every day count is measured to it. Range 2026-01-12 to 2026-12-08. |
| `rule` | object | `{"combine": "all" \| "any", "conditions": [condition, ...]}` with 2 or 3 conditions. |
| `sibling` | object | `{"of": <number field>, "field": <number field>}`. Rendering and trap bookkeeping only (a look-alike column shown beside the rule's number column); never affects the gold. |
| `rows` | list of row objects | The table in listed order, 5-23 rows. |
| `asks` | list of `{"qid": string, "id": string}` | The questions, 5-16 entries. Each `id` appears in `rows`; each `id` and each `qid` appears at most once in `asks`. |
| `pattern` | string | Informative only (`control`, `lookalike`, `duplicate`, `strict`, `column`, `combo`); ignore it. |
| `big` | bool | Informative only (the world was drawn with 11-16 questions); ignore it. |
| `surface` | object | `{"seed": int}`. Rendering only; ignore it. |

### Row object

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Entity id, `<PREFIX>-<digits>` (e.g. `C-14`, `SUP-305`). Compare ids as exact strings. |
| `correction` | bool | `true` for a correction row. |
| `numbers` | object string -> `{"total": int, "parts": [int, ...]}` | Every number field of the theme (3 fields). `total` is the authoritative quantity (0 or more); `parts` are 1-5 non-negative integers summing to `total` (stress renderings show the parts). |
| `categories` | object string -> string | Every category field of the theme (2 fields), each one value. |
| `dates` | object string -> date | Every date field of the theme (2 fields), each on or before `as_of`. |

The same `id` may appear in more than one row. In generated worlds an id appears at most twice:
an original row and, later in the list, a row with `correction: true`.

### Conditions

Each condition is an object with a `kind`. Within one rule each `field` appears at most once.

| `kind` | Other fields | Holds for a row when |
|---|---|---|
| `number` | `field` (a key of `row.numbers`), `op`, `value` | `row.numbers[field].total <op> value` |
| `days` | `field` (a key of `row.dates`), `op`, `value` | `days(row.dates[field]) <op> value` |
| `category` | `field` (a key of `row.categories`), `op`: `in` or `not_in`, `values`: 1-3 strings | `in`: `row.categories[field]` is in `values`; `not_in`: it is not |

`op` for `number` and `days` is one of `>=`, `>`, `<=`, `<`, with their exact integer meaning:
`>=` and `<=` are inclusive, `>` and `<` are strict. A row value equal to the threshold is
deliberate and common: `>=` and `<=` hold, `>` and `<` do not.

`days(d)` is the calendar-day difference `as_of - d` as an integer (a date equal to `as_of` gives
0; no rounding, no time of day). Day thresholds are one of 14, 21, 30, 45, 60, 90, 120, 180, 270,
365; generated day counts lie in 0-730.

Every rule has exactly one `number` condition on one of the theme's two paired fields (the
`sibling.of` field); the other 1-2 conditions are on a category field, a date field or the theme's
third number field.

## Gold rules

1. **Effective row.** For an entity id, its effective row is the **last** row in `rows` (listed
   order) whose `id` equals it exactly. (In generated worlds this is the correction row when one
   exists, otherwise the entity's only row.) Rows with other ids, even look-alike ones, are
   irrelevant to it.
2. **Qualifies.** Evaluate every condition of `rule.conditions` on the effective row. With
   `combine == "all"` the entity qualifies iff every condition holds; with `"any"`, iff at least
   one holds.
3. For each entry of `asks`, the gold of question `qid` is `true` iff entity `id` qualifies.

`solve(world)` returns `{qid: bool}` for every entry of `asks`, keyed by `qid`, and nothing else.

### Questions

| Id | Type | Options | Gold |
|---|---|---|---|
| each `asks[i].qid` (a neutral tree noun: `oak`, `elm`, `ash`, ..., `walnut`) | noul | `true` / `false` | rule 3 for `asks[i].id` |

The instruction names the entity's id ("Does account C-14 qualify for the year-end rebate?").
No constraints are written into cases.

## Construction and balance (informative)

- Labels are fixed first. The asked entities' gold is exactly half true; for an odd count the extra
  label is true or false by `balanced_slot(..., salt="extra")`. Values are then drawn to produce
  those labels; retries redraw values only, never labels.
- `balanced_slot(..., 8, salt="pattern")` picks a pattern: control (3 of 8), lookalike, duplicate,
  strict, column, combo (two of the four traps). `balanced_slot(..., 5, salt="size")` makes one
  world in five a stress-only world with 11-16 questions; others ask 5-10.
- Ids are built in look-alike clusters: a 2-3 digit base with distinct digits plus permutations
  and doubled-digit variants (`14`, `41`, `114`, `144`). Rows are listed sorted by id (40%) or
  shuffled; a correction row is placed somewhere after its original, often at the end.
- Thresholds sit in the middle half of each number field's range, rounded; row values are often
  close to the threshold. A value exactly on a threshold appears only where a pattern puts it.

### Traps (computed, not just intended)

Each trap has a naive reader. A trap is listed in `meta.traps` only when its reader gets at least
one asked answer wrong; `meta.control` is true exactly when no reader does (then `traps` is `[]`
and the case carries `shape:<trap>` tags for the trap shapes present). Construction retries until
the pattern's intended traps fire, or, for controls, until none does. Traps are properties of the
world, so both renderings of a world list the same traps.

| Trap | Naive reader |
|---|---|
| `lookalike_ids` | answers for entity `e` from a look-alike id's effective row: same prefix, and the digit strings are permutations of each other or differ by one inserted digit (`C-14` / `C-41` / `C-114`) |
| `duplicate_row_correction` | uses the first row listed for the id instead of the correction |
| `strict_vs_nonstrict` | swaps every inclusive and strict operator (`>=` <-> `>`, `<=` <-> `<`) |
| `column_order` | reads the rule's number condition from the sibling column (`sibling.field`), shown immediately before the real column |

Controls keep the shapes: look-alike ids whose rows give the same answer, correction rows that do
not change the answer, a value on a threshold where another condition settles the answer, and the
sibling column on the same side of the threshold. About 38% of cases are controls.

Difficulty: control 1 (at most 10 rows, no correction or threshold shape) or 2; one trap 3; two or
more 4; stress adds 1; a world with more than 10 questions adds 1; capped at 5.

## Renderings

Both regimes state the rule in full with its conditions numbered, whether every condition or at
least one must hold, and the conventions: "at least" and "or more" include the threshold, "more
than" and "above" do not, "at most" and "or less" include it, "less than", "fewer than" and
"below" do not; day counts are calendar days from the date to the review date (a date on the
review date counts 0); a row marked CORRECTION replaces every earlier row with the same id. Both
ask the same questions with the same ids and instructions.

- **fair**: number columns show totals (`$5,734`, `12,400 km`), date columns are shown as
  precomputed day counts (`days since join date: 292`), and the review date is ISO. At most 10
  questions; about 2,400 Clef tokens at most.
- **stress**: each number column used by the rule shows only its parts (`$3,327 + $2,407`), with
  a note that the figure is the sum of its column; dates are raw (ISO, `June 25, 2025`,
  `25 Jun 2025` or `2025/06/25`, one style per rendering), including the review date. Up to 16
  questions; about 4,300 Clef tokens at most.
- Formats: a markdown table, JSON (`{"review": {title, rule, notes}, "rows": [...]}`), a log of
  `key=value` row lines, or a prose list. The table always includes every theme field (three
  number fields, two categories, two dates), so most columns are irrelevant to the rule; the
  sibling column (a field with the same unit and range as the rule's number field) sits
  immediately before it. A `note` column marks correction rows.
- Themes (fictional Québec organisations): co-op year-end rebate, driver safety bonus, shipment
  release without inspection, municipal supplier audit, rental unit site visits.
- Knobs: entities 5-20, asked 5-16, conditions 2-3, `all` (65%) or `any`, look-alike cluster sizes
  1-4, 0-2 correction rows.
