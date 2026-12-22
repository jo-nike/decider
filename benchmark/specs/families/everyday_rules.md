# G26 `everyday_rules`: reading everyday rules

Domain `everyday`, category `G26_everyday_rules`, generator `everyday_rules@1`, default count 225
cases (113 worlds, each rendered fair then stress). Generator
`src/s1bench/gens/g26_everyday_rules.py`.

A world is one everyday rule-reading situation of one of five sub-types (`kind`): a Montréal-style
multi-panel parking sign, a suburban bus timetable, store hours around Québec statutory holidays,
best-before versus expiry dates in a fridge, or a recipe scaled to a number of servings. Every rule
the gold needs is written into the state in both regimes. This document is complete: `solve(world)`
can be written from it alone.

## Conventions

- Dates are ISO strings `YYYY-MM-DD`. The weekday of a date is the proleptic Gregorian weekday,
  numbered **Monday = 0 ... Sunday = 6** (Python's `date.weekday()`).
- Times of day are strings `HH:MM` (24-hour). `minutes(t) = 60 * HH + MM`. The string `24:00` may
  appear as a parking panel end time and means 1440. No interval in this family crosses midnight.
- "Calendar days between dates a and b" is the integer `(b - a).days`; no time of day is involved.
- Fields marked *render only* never affect the gold.

## Top-level world

| Field | Type | Meaning |
|---|---|---|
| `kind` | string | `parking`, `transit`, `store`, `food` or `recipe` |
| `date` | date | "Today" (2026-01-01 to 2027-12-31). Every question is about this date unless it names another. Unused (and not rendered) for `recipe`. |
| `holidays` | list of objects | Statutory holidays observed. Non-empty only for `transit` and `store` (then the eight Québec holidays of the date's year); `[]` otherwise. Each is `{"date": date, "name": str, "rule": str}`; `name` and `rule` are *render only*. |
| `data` | object | The kind-specific block, below. |
| `surface` | object | `{"seed": int}`, *render only*. |

`is_holiday(world)` is true iff some entry of `holidays` has `date == world.date`.

## `parking`: may you park here for the planned stay?

### `data`

| Field | Type | Meaning |
|---|---|---|
| `street` | string | *render only* |
| `time` | `HH:MM` | Arrival time, 07:00 to 23:10, multiple of 5 minutes |
| `stay_min` | int | Planned stay in minutes: one of 15, 20, 30, 45, 60, 75, 90, 120, 150, 180, 240. `minutes(time) + stay_min <= 1440` always. |
| `permit_zone` | int or null | The driver's resident permit zone (100-399), or null for no permit |
| `snow_operation` | bool | A snow-removal operation is under way on the street right now |
| `panels` | list of 1-4 panel objects | The panels on the pole, top to bottom (order never affects the gold) |

Panel object:

| Field | Type | Meaning |
|---|---|---|
| `kind` | string | `no_parking`, `no_stopping`, `snow_removal`, `permit_only`, `time_limit` |
| `days` | list of ints | Weekdays (0-6, ascending) on which the panel applies |
| `start`, `end` | `HH:MM` | The panel's hours; `start < end`; `end` may be `24:00` |
| `season` | null or `{"from": "MM-DD", "to": "MM-DD"}` | The panel applies only between these month-days, **both ends included**. When `from > to` the season wraps the new year (e.g. `12-01` to `04-01` means Dec 1 ... Dec 31 and Jan 1 ... Apr 1). Null means all year. |
| `zone` | int or null | For `permit_only`: the zone whose permit holders are exempt; otherwise null |
| `max_min` | int or null | For `time_limit`: the posted maximum in minutes (15, 30, 60, 90, 120, 180 or 240); otherwise null |

### Gold: `park` (noul, the only question)

Let `a = minutes(data.time)` and the stay be the minutes `m = a, a+1, ..., a + stay_min - 1` (all on
`world.date`). For each panel P:

1. `in_season(P)`: `season` null, or with `md = date[5:]` (the `MM-DD` part, compared as strings):
   `from <= md <= to` when `from <= to`, else `md >= from or md <= to`.
2. `n(P)` = 0 if `weekday(date)` is not in `P.days` or not `in_season(P)`; otherwise the number of
   stay minutes m with `minutes(start) <= m < minutes(end)` (the end minute is excluded).
3. P **forbids** the stay iff `n(P) > 0` and:
   - `no_parking` or `no_stopping`: always;
   - `snow_removal`: iff `snow_operation` is true;
   - `permit_only`: iff `permit_zone != P.zone` (no permit, or another zone);
   - `time_limit`: iff `n(P) > P.max_min` (a stay exactly at the limit is allowed).

`park` is true iff no panel forbids the stay. All panels apply at once; a permissive panel never
cancels a restrictive one, whatever their order.

## `transit`: the latest bus that arrives by a deadline, and the last bus

### `data`

| Field | Type | Meaning |
|---|---|---|
| `carrier`, `line`, `stop`, `dest` | string | *render only* (origin stop `stop`, destination `dest`) |
| `deadline` | `HH:MM` | Arrive at `dest` by this time |
| `query_time` | `HH:MM` | When you reach the origin stop, for the `late` question |
| `schedules` | object | `{"weekday": [runs], "saturday": [runs], "sunday": [runs]}`; each run is `{"run": int (100-999, unique across all schedules), "depart": HH:MM, "travel_min": int}`. Departures within a schedule are strictly increasing. |
| `options` | object | Option id -> run number (int) or null. Exactly one id maps to null (the "no run" option, id `none` or `no_trip`); the others are a prefix letter plus the run number (e.g. `d704`). These are the `trip` options. |

### Service day

If `is_holiday(world)`: `sunday`. Otherwise by `weekday(date)`: 0-4 `weekday`, 5 `saturday`,
6 `sunday`. Only the service day's schedule runs today.

### Gold: `trip` (choice)

A run arrives at `minutes(depart) + travel_min`. Among the runs of today's schedule with arrival
`<= minutes(deadline)` (arriving exactly at the deadline is on time), take the one with the
**latest departure** (departures are unique within a schedule, so there is no tie). The gold is
the option id whose value is that run number. If no run of today's schedule arrives by the
deadline, the gold is the id whose value is null. The generator guarantees the best run is listed.

### Gold: `late` (noul)

True iff today's schedule has a run with `minutes(depart) >= minutes(query_time)` (a bus departing
exactly when you reach the stop can be caught).

## `store`: which store is open, and is one store open at a time

### `data`

| Field | Type | Meaning |
|---|---|---|
| `town` | string | *render only* |
| `time` | `HH:MM` | The time for the `store` question |
| `stores` | list of 3-5 store objects | |
| `none_id` | string | The "none of these stores" option id (`none`, `no_store` or `aucun`) |
| `ask_store` | string | Id of the store the `open` question asks about |
| `ask_time` | `HH:MM` | The time for the `open` question |

Store object: `{"id": str, "name": str (render only), "week": [7 entries], "holiday": entry}`. A
`week` entry, indexed by weekday 0-6, and `holiday` are each `[open, close]` (`HH:MM`, open < close)
or null (closed all day).

### Hours that apply today

`hours(S)` = `S.holiday` if `is_holiday(world)`, else `S.week[weekday(date)]`. On a holiday a store
with `holiday: null` is closed all day, whatever its weekday hours.

`open(S, t)` iff `hours(S)` is not null and `minutes(open) <= minutes(t) < minutes(close)` (open at
the opening minute; closed from the closing minute on).

### Gold: `store` (choice)

Options: every store id plus `none_id`. The gold is the id of the store open at `data.time`; if no
store is open, `none_id`. The generator guarantees at most one store is open at `data.time` (were
there several, the alphabetically first id would be taken).

### Gold: `open` (noul)

`open(S, data.ask_time)` for the store S with `id == data.ask_store`.

## `food`: best-before versus expiry dates

### `data`

| Field | Type | Meaning |
|---|---|---|
| `household` | string | *render only* |
| `items` | list of 3-5 item objects | |
| `none_id` | string | The "nothing has to go" option id (`none`, `nothing` or `keep_all`) |
| `ask_item` | string | Id of the item the `ok` question asks about |
| `ask_date` | date | The date for the `ok` question (today to 6 days after today) |

Item object:

| Field | Type | Meaning |
|---|---|---|
| `id`, `name` | string | Option id; `name` is *render only* |
| `label` | `best_before` or `expiry` | Kind of printed date |
| `date` | date | The printed date |
| `opened` | date or null | The day the item was opened (on or before today), or null if unopened |
| `open_days` | int | Once opened, use within this many days (opening day = day 0) |
| `grace_days` | int | For `best_before`: days after the printed date an unopened item may still be used. 0 for `expiry` items (unused). |

### Usable on day d

`usable(item, d)`, evaluated in this order:

1. If `label == "expiry"` and `d > date`: false (the expiry date itself is still fine).
2. If `opened` is not null: true iff `days(opened, d) <= open_days`. For an opened best-before item
   this replaces the best-before rule; an opened expiry item has already passed step 1.
3. If `label == "best_before"` (unopened): true iff `d <= date + grace_days` (calendar days).
4. Otherwise (unopened expiry item not past its date): true.

### Gold: `toss` (choice)

Options: every item id plus `none_id`. The gold is the id of the item not usable today
(`world.date`); if every item is usable, `none_id`. The generator guarantees at most one unusable
item (were there several, the alphabetically first id would be taken).

### Gold: `ok` (noul)

`usable(item, data.ask_date)` for the item with `id == data.ask_item`.

## `recipe`: scaling a recipe against the pantry

### `data`

| Field | Type | Meaning |
|---|---|---|
| `dish` | string | *render only* |
| `base_servings` | int | Servings the recipe makes: 2, 4, 6, 8 or 12 |
| `target_servings` | int | Servings planned, for the `short` question (2-24, never equal to `base_servings`) |
| `ingredients` | list of 3-5 objects | `{"id", "name", "unit", "amount", "pantry", "packages"}` |
| `none_id` | string | The "enough of everything" option id (`none`, `nothing_short` or `all_enough`) |
| `ask_ingredient` | string | Id of the ingredient the `enough` question asks about |
| `ask_servings` | int | Servings for the `enough` question (2-30, never equal to `target_servings`) |

Ingredient fields: `amount` (int, the recipe amount for `base_servings`), `pantry` (int, total on
hand), both in `unit` (`g`, `ml` or `each`); `packages` (list of ints summing to `pantry`) and
`name` are *render only*.

### Enough for s servings

`enough(ing, s)` iff `pantry * base_servings >= amount * s` (exact integer arithmetic; having
exactly the scaled amount is enough). The generator makes every `amount` a multiple of
`base_servings`, so scaled amounts are whole numbers, but the rule holds regardless.

### Gold: `short` (choice)

Options: every ingredient id plus `none_id`. The gold is the id of the ingredient with
`enough(ing, target_servings)` false; if none, `none_id`. The generator guarantees at most one
(were there several, the alphabetically first id would be taken).

### Gold: `enough` (noul)

`enough(ing, ask_servings)` for the ingredient with `id == data.ask_ingredient`.

## Output of `solve(world)`

| kind | keys |
|---|---|
| `parking` | `{"park": bool}` |
| `transit` | `{"trip": option id, "late": bool}` |
| `store` | `{"store": option id, "open": bool}` |
| `food` | `{"toss": option id, "ok": bool}` |
| `recipe` | `{"short": option id, "enough": bool}` |

No constraints are written into the cases.

## Sampling and balance (informative)

The sub-type comes from `balanced_slot(name, index, 5, salt="kind")`, so each block of five indices
holds every sub-type once; within a sub-type the local index is `index // 5`. On the local index,
separate balanced slots fix the noul truth (2 slots), the pattern (2 of 5 slots are controls, 3 are
trap patterns) and a stratum (12 slots) for the choice gold's rank in Clef's sorted option order.
The scenario is then built for those labels; only random details are redrawn until the gold, the
fired traps and the single-answer guarantee match. Times are often on a boundary (stay minutes
exactly at a time limit, a deadline equal to an arrival, a store closing exactly at the asked
time, an item on its expiry date, a pantry exactly equal to the scaled amount).

## Renderings

Both renderings ask the same questions with the same ids, instructions and options. Every state
states the decisive rules: all panels apply together and how a panel is in force (end time
excluded, season ends included); which schedule runs on which day and that holidays run the Sunday
schedule; that holiday hours replace weekday hours and a store with none is closed; the
best-before, expiry and opened-item rules; and the proportional scaling rule with "exactly equal is
enough".

- **fair** (`prose`, `json` or `table`): today's date with its weekday and whether it is a listed
  holiday (and which). Parking: per panel, whether today is one of its days, whether the date is
  within its season, and the minutes of the stay within its hours (time of day only). Transit: each
  run's arrival time precomputed, all three schedules shown. Store: a full week-plus-holiday
  hours table. Food: per item the days until or since its printed date, days since opening, and a
  line for the asked date with the same counts for the asked item. Recipe: base amounts, scaled
  amounts for the planned servings, the pantry total, and the scaled amount of the asked
  ingredient for the other serving count. The decision itself is never stated.
- **stress** (parking `prose`, `json` or `mixed`; transit `table`, `json` or `log`; store `prose`,
  `json` or `table`; food `log`, `json` or `prose`; recipe `prose`, `json` or `messages`): raw
  dates without weekdays in ISO, English or French formats; holidays given as rules ("the first
  Monday of September", "the last Monday before May 25", Good Friday by date); parking signs as
  full panel texts, sometimes in French (`STATIONNEMENT INTERDIT`, `MARDI`, `1 AVRIL AU
  1 DÉCEMBRE`) with times as `11 h 30`; run departures plus travel times; printed and opening dates
  instead of day counts; base recipe amounts and pantry stock as package lists (`1 kg + 340 g`).

## Knobs and traps

`meta.traps` lists the traps whose naive reader gets at least one answer wrong; `meta.control` is
true exactly when none does (then a `shape:<trap>` tag records a trap-shaped feature when present).
Traps are judged on the world, so both renderings of a world carry the same traps. Every case also
has a `kind:<kind>` tag.

| Trap | Sub-type | Naive reader |
|---|---|---|
| `permissive_panel_under_restrictive` | parking | a satisfied permissive panel (a time limit the stay fits, or a permit panel for the driver's zone) in force during the stay overrides a forbidding panel listed above it |
| `seasonal_range` | parking | ignores every panel's season |
| `holiday_hours` | transit, store | uses the regular schedule or hours of the weekday, ignoring the holiday |
| `best_before_not_safety` | food | treats a best-before date as a hard safety limit (no grace, and still binding after opening) |
| `recipe_not_scaled` | recipe | compares the pantry with the unscaled recipe amount (added to the brief's four) |

For the choice questions a trap fires when the naive reader's set of qualifying options differs
from the true set.

Difficulty: 2 + traps fired, or 2 for a trap-shaped control and 1 for a plain control; +1 in
stress; +1 for a parking sign of 3 or more panels; capped at 5.
