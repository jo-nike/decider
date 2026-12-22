# G12 `assignment`: unique-solution assignment puzzles

Domain `core_skills`, category `G12_assignment`, generator `assignment@1`, default count 150
cases (75 worlds, each rendered fair then stress).

A world is a one-to-one assignment puzzle: 3-6 items (trailers, drivers, technicians) go to the
same number of ordered slots (dock doors, routes in departure order, days of a week) under 3-8
constraints. Every slot is used by exactly one item. Exactly one assignment satisfies every
constraint; the gold is that assignment, one choice question per item. This document is
complete: `solve(world)` can be written from it alone.

## World schema

The world is a JSON object. All numbers are integers.

| Field | Type | Meaning |
|---|---|---|
| `theme` | string | `docks`, `routes` or `shifts`. Vocabulary and units only; never affects the gold. |
| `items` | list of item objects | The n items (3 <= n <= 6) in listed order. |
| `slots` | list of slot objects | The n slots, **in positional order**: `slots[0]` is position 0 (the lowest door, the earliest departure, the first day), `slots[n-1]` position n-1. Same length as `items`. |
| `constraints` | list of constraint objects | 3-8 entries, in no meaningful order. |
| `pattern` | string | Construction pattern (`control`, `obvious`, `indirect`, `chain`, `combo`). Informative only; ignore it. |
| `surface` | object | `{"seed": int}`. Rendering only (site name, departure and opening times, phrasings); ignore it. |

### Item object

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Unique item id: a trailer code such as `QT57` (theme `docks`) or an ASCII first name such as `Mireille` (`routes`, `shifts`). Lowercased, it is the item's question id. |
| `need` | int or null | The item's requirement for a `fits` constraint, in the theme's unit (below). Not null exactly when some `fits` constraint names this item. |

### Slot object

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Unique slot id and option id: `d<number>` for doors (`d1`..`d6`, or consecutive numbers from 11, 21, 31 or 41), `r<number>` for routes (two distinct digits, unrelated to position), or a weekday code `mon` `tue` `wed` `thu` `fri` `sat` `sun` for days (consecutive days, never wrapping past Sunday). |
| `rating` | int | The slot's capacity in the theme's unit. Ratings within a world are distinct. |

Units (`rating` vs `need`):

| Theme | `rating` | `need` |
|---|---|---|
| `docks` | door clearance, cm (380-440) | trailer height, cm |
| `routes` | bridge weight limit, kg (20,000-40,000, multiples of 500) | truck gross weight, kg (multiples of 50) |
| `shifts` | bay hours open that day, minutes (360-630, multiples of 15) | job length, minutes (multiples of 15) |

### Constraint objects

Let `pos(X)` be the position (index in `slots`) of the slot assigned to item `X`.

| `kind` | Other fields | Holds when |
|---|---|---|
| `in` | `item`, `slots`: 1-2 slot ids | the item's slot is one of `slots` ("must be on door 3", "limited to doors 2 or 5") |
| `not_in` | `item`, `slots`: 1-3 slot ids | the item's slot is none of `slots` ("cannot take ...") |
| `fits` | `item` | `rating` of the item's slot `>=` the item's `need`. **Inclusive**: a rating equal to the need fits. |
| `adjacent` | `a`, `b`: item ids | `abs(pos(a) - pos(b)) == 1` |
| `not_adjacent` | `a`, `b`: item ids | `abs(pos(a) - pos(b)) != 1` |
| `before` | `a`, `b`: item ids | `pos(a) < pos(b)` (strict; a lower door, an earlier departure, an earlier day) |

Positions, adjacency and order come only from the order of `slots`, never from the slot ids
(route numbers and weekday codes do not sort in positional order).

## Gold rules

1. An **assignment** maps every item to a slot so that no two items share a slot. Since there are
   as many slots as items, every slot is used: an assignment is a permutation.
2. Enumerate all n! assignments and keep those where every constraint holds.
3. Generated worlds always leave **exactly one** assignment; that assignment is the gold. (A world
   with zero or several would be invalid; a solver may raise.) There are no tie-breaks to apply.

### Questions

One question per item, in item order:

| Id | Type | Options | Gold |
|---|---|---|---|
| `item.id.lower()` (e.g. `qt57`, `mireille`) | choice | every slot id (all n), described as `Door 45`, `Route 41`, `Wednesday` | the id of the slot the unique assignment gives this item |

Each case carries `mutex` constraints for every pair of questions and every slot
(`{"kind": "mutex", "a": {"q": qa, "is": s}, "b": {"q": qb, "is": s}}`): no two items share a
slot. Because every item is asked and the golds form a permutation, each case's golds cover every
option exactly once, so gold ranks in Clef's sorted option order are uniform by construction.

## Construction and balance (informative)

- `balanced_slot(..., 8, salt="pattern")` picks a pattern: `control` 3/8, `chain` 2/8, `obvious`,
  `indirect` and `combo` 1/8 each. The item count is balanced per pattern
  (`salt="size:<pattern>"`) over 3-6, except `indirect` (3-5) and `chain` (4-6). After 1,000 failed
  attempts a world tries the pattern's other sizes.
- A random target permutation is fixed first; every constraint drawn holds under it.
  - `control`: a staircase. Each item whose target position p > 0 gets one constraint that rules
    out every position before p (`in` with the target plus maybe a later slot, `not_in` the
    earlier slots, or `fits` with a need above every earlier rating). This alone forces a unique
    solution.
  - other patterns: constraints are drawn at random (kind weights per pattern) and kept only when
    they shrink the solution set, until one solution remains (at most 8 constraints).
  - Every world then gets at least one `fits` constraint, and decoy constraints (true under the
    target, possibly redundant) until it has at least 3 (sometimes one more).
- A `fits` need is set to a slot rating at or below the target slot's rating and above the lowest
  rating (exactly equal to it 40% of the time, a boundary), or a little below it on the
  `need_step` grid without changing which slots fit.
- The world is accepted only when brute force finds exactly the target and the traps that fire
  match the pattern (`control`: none; `obvious`: only `obvious_slot_ruled_out`; `indirect`:
  `obvious_slot_ruled_out` + `indirect_constraint`; `chain`: `obvious_slot_ruled_out` +
  `chain_deduction`; `combo`: all three).

### Traps (computed, not just intended)

Each naive reader picks, for every item, the **earliest position** in a candidate set that
contains the true slot but may be too large; a trap fires when its reader gets at least one item
wrong. Own(X) is the set of positions allowed by X's single-item constraints (`in`, `not_in`,
`fits`) alone.

| Trap | Naive reader's candidate set for item X |
|---|---|
| `obvious_slot_ruled_out` | Own(X): the first slot X's own rules allow, ignoring the other items |
| `indirect_constraint` | positions X takes in any assignment satisfying every single-item constraint (all-different respected) but ignoring `adjacent`, `not_adjacent` and `before` |
| `chain_deduction` | one simultaneous round of deduction from Own: remove slots of other items whose Own is a single slot; if a slot is in Own(X) only, keep just that slot; drop slots with no supporting partner slot in the partner's Own for every relation on X |

Every candidate set is a subset of Own(X) containing the true slot, so if
`obvious_slot_ruled_out` does not fire no trap does. `meta.control` is true exactly when none
fires; controls carry the tag `shape:obvious_slot_ruled_out` (each item's first own-allowed slot is
right), plus `shape:indirect_constraint` when they contain a relation.

Difficulty: control 1 (n <= 4) or 2; otherwise 2 + number of traps fired; stress adds 1 (at most
5). About 37% of cases are controls.

## Renderings

Both regimes state the rules in full: one item per slot, every slot used; the slot order and what
neighbouring/lower/earlier mean; and the capability rule with its inclusive boundary (a clearance,
bridge limit or opening time equal to the need is enough). Both list the items and ask the same
questions with the same ids, instructions and options (the option dict is written in a shuffled
order shared by both regimes).

- **fair**: each `fits` constraint is rendered with its precomputed result: "Trailer RM82 is a high
  trailer: fit check done, it fits doors 31 and 33 only" (also "weight check done", "hours check
  done"), listing the fitting slots in positional order. Raw ratings and needs are not shown. Route
  order is spelled out ("route 77 at 05:50, route 11 at 06:25, ...") and the route table is in
  departure order. Constraints keep the world order.
- **stress**: raw values only: needs in the constraint text (`414 cm tall`, `30,950 kg gross`, `a job
  that takes 8 h 45 min`) and a slot table of raw ratings in other units (clearance `4.35 m`,
  bridge limit `24.5 t`, bay open `08:30-17:30` whose length is the rating). Route rows are shuffled
  and the departure order must be read off the times. Constraints are shuffled.
- Formats: prose (numbered constraints), JSON (`site`, `rules`, item list, `constraints`, slot
  table), markdown tables, or a planner log with timestamps. Several phrasings per constraint kind
  and per question; fictional Québec sites (Entrepôt Saint-Jérôme, Atelier ferroviaire Charny, ...).
- Knobs: items 3-6, constraints 3-8, `in` lists 1-2 slots, `not_in` 1-3 slots, boundary needs
  (equal to a rating) about 40% of `fits` draws.
