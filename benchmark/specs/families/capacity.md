# G02 `capacity`: trailer, door-lane and route capacity checks

Domain `transportation`, category `G02_capacity`, default 180 cases (90 worlds, each rendered
`fair` then `stress`). Generator: `src/s1bench/gens/g02_capacity.py`, version 1.

One world is one load (a manifest of 2 to 40 lines) checked against capacity in a single
dimension: weight, volume, pallet positions or parcel count. Either one assigned unit is named
(a trailer, a door staging lane, a delivery route) and the questions ask whether the load exceeds
it and how full it would be, or 3 to 5 units are listed and the question asks for the smallest one
that takes the load. All arithmetic is **exact** (rational numbers; no rounding anywhere in the
gold).

This document is enough to implement `solve(world) -> dict` without the generator code.

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold. Every field below is
present in every world (`resource` and `candidates` may be `null`).

| Field | Type | Meaning, range |
|---|---|---|
| `dimension` | str | `"weight"`, `"volume"`, `"pallets"` or `"parcels"`. |
| `carrier`, `site`, `ref` | str | *render only*: fictional carrier, Québec site, load reference. |
| `include_tare` | bool | Weight only: `true` = the capacity is on gross weight (goods plus tare), `false` = net goods only. Present in every world; it has no effect when every `tare_per` is 0 or the dimension is not weight. |
| `lines` | list | The manifest, 2 to 40 lines. |
| `lines[].label` | str | *render only*: goods or delivery zone. |
| `lines[].kind` | str | *render only*: `pallet`, `case`, `crate`, `drum`, `roll`, `bundle`, `tote`, `carton`, `bag`, `cage`, `loose`. |
| `lines[].count` | int | Number of pieces, at least 1 (cases at most 999). |
| `lines[].per` | int | At least 1. Meaning depends on `unit`, see below. |
| `lines[].unit` | str | Weight: `kg` or `lb`. Volume: `L` or `ft3`. Pallets: `pallet` or `case`. Parcels: `parcel`. |
| `lines[].tare_per` | int | Tare of one piece, in the line's `unit`; at least 0. Non-zero only on weight lines (pallets and crates). |
| `lines[].late` | bool | The line was added after the manifest was printed. At most one line per world is `true`. It is part of the load like any other line. |
| `resource` | object or null | The assigned unit; non-null exactly when `over` or `band` is asked. |
| `resource.name` | str | *render only*, e.g. `53-ft dry van T-5317`, `door staging lane D07`. |
| `resource.amount` | int | Capacity in `resource.unit`. |
| `resource.unit` | str | Weight `kg` or `lb`; volume `L` or `ft3`; pallets `pallet`; parcels `parcel`. |
| `candidates` | list or null | 3 to 5 units; non-null exactly when `pick` is asked. Same fields as `resource` plus `id`. |
| `candidates[].id` | str | Option id: a lowercase Québec town or bird name. Unique; never `none`. |
| `questions` | list[str] | Question ids in the order asked: `["over"]`, `["band"]`, `["over", "band"]` or `["pick"]`. |
| `style` | object | *render only*: number format (`sep`), template indices and formats. Never affects any answer. |

### Units and the meaning of `per`

| `unit` | `per` is | Conversion to the base unit |
|---|---|---|
| `kg` | kg per piece | base unit kg; factor 1 |
| `lb` | lb per piece | 1 lb = **0.45359237 kg exactly** |
| `L` | litres per piece (rendered as m³; 1 m³ = 1000 L) | base unit L; factor 1 |
| `ft3` | cubic feet per piece | 1 ft³ = **28.316846592 L exactly** |
| `pallet` | always 1 (ignored) | one pallet = one position |
| `case` | cases per pallet (20 to 120) | see the pallet rule |
| `parcel` | parcels per piece (1 for loose parcels, otherwise per bag, tote or cage) | base unit parcel |

Capacities convert with the same factors: `capacity(u) = u.amount × factor(u.unit)`.

## Gold arithmetic

**Line amount** in base units (kg, L, pallet positions, parcels):

- weight: `(count × per + (count × tare_per if include_tare else 0)) × factor(unit)`
- volume: `count × per × factor(unit)`
- pallets: `count` when `unit == "pallet"`; `ceil(count / per)` when `unit == "case"` (each line
  is palletised on its own, a partial pallet takes a full position, lines are never combined)
- parcels: `count × per`

**Load** `T` = the sum of every line amount, **including** the `late` line.

### `over` (noul)

`true` iff `T > capacity(resource)` (**strict**: a load exactly equal to capacity is not over).

### `band` (score, 4 levels)

`u = T / capacity(resource)`, exact.

| Level | Rule | Description in the request |
|---|---|---|
| 0 | `u < 1/2` | Under 50% of capacity |
| 1 | `1/2 <= u < 4/5` | 50% to under 80% of capacity |
| 2 | `4/5 <= u < 1` | 80% to under 100% of capacity |
| 3 | `u >= 1` | 100% of capacity or more |

Lower bounds are inclusive: exactly 50% is level 1, exactly 80% level 2, exactly 100% level 3
(while `over` is false). Tolerance 0.

### `pick` (choice)

Options: every `candidates[].id`, plus `none`.

- A candidate fits iff `T <= capacity(candidate)` (inclusive, as above).
- If none fits, the gold is `none`.
- Otherwise the gold is the fitting candidate with the smallest `capacity` (compared in base
  units after conversion, never by the printed number). Tie-break (never produced by the
  generator): the id that sorts first (plain string comparison).

`solve(world)` returns one entry per id in `questions`, keyed exactly so: `over` a bool, `band`
an int 0-3, `pick` an option id string.

## Constraints written into cases

When both `over` and `band` are asked: `implies(over is true, band >= 3)`.

## Renderings

Both renderings of a world ask the same questions with the same ids, instructions, criteria and
option ids; only the state differs. Every state states the rules the gold needs, each in one of
three phrasings: capacity is inclusive (equal fits, only above is over); with `pick`, the
smallest unit is the lowest capacity in a common unit; the lb/kg and ft³/m³ factors whenever both
units of a pair appear (lines, resource or candidates); the tare rule (gross or net) whenever a
line has tare; for pallets, the palletising rule (cases per pallet per line, partial pallet takes
a full position, no stacking); for parcels, that capacity counts parcels inside containers; and,
when a line is late, that late additions travel with the load.

- Instructions: `over` asks whether the load exceeds the dimension's capacity of the named unit;
  `band` asks what share of it the load uses; `pick` asks for the unit with the smallest capacity
  that takes the whole load, `none` if none can. Three phrasings each, at most 25 words.
  `over` criteria: true "more than the capacity", false "at or below (exactly equal is not
  over)". `pick` option descriptions are the unit names; `none` is "No listed unit can take the
  whole load".
- **fair** (`prose`, `json` or `table`): the manifest with each line's amount already converted
  into the display unit (the resource's unit, or the most common candidate unit), goods and tare
  separately; the load total (net, tare and gross when there is tare); for the resource, the margin
  ("918.6 lb over capacity", "exactly at capacity") and the utilisation ("101.7%") of each
  total; for candidates, each capacity converted to the display unit and each total's margin
  against it. The tare rule still has to be applied: with tare both net and gross figures are
  given. Weight figures are rounded to 0.1, volumes to 0.01 m³, percentages to 0.1 point; worlds
  are built so this rounding never changes a comparison (a non-zero margin is at least 1 kg, 50 L,
  1 position or 1 parcel; a utilisation that is not exactly 50%, 80% or 100% is at least 0.1
  point from it). Numbers use a comma for thousands, or (in 20-30% of worlds) a space for thousands and a
  comma for decimals, which the state then declares.
- **stress** (`json`, `table`, `log` or `email`): the raw manifest: count, per-piece amount and
  unit, tare per piece, cases per pallet, parcels per bag; the late line set apart ("added after
  the manifest was printed"); the raw capacities. Weight worlds often print a period for
  thousands and a comma for decimals (`52.900 lb`, `1 lb = 0,45359237 kg`); the state declares the
  convention. The model must convert, apply the tare rule, round pallets up and add everything.

## Knobs, traps and balance

Labels are fixed before the scenario, each with its own `balanced_slot` salt: a 19-slot plan
(questions asked, `over` gold, `band` gold) gives `over` true in 5 of 10 askings and each `band`
level 2 of 8; `pick` gold is `none` in 1 world of 5; the gold's rank in Clef's sorted option order
is uniform (`rank = slot60 × k // 60`, k options), reached by choosing how many ids sort before
`none`. The capacity is chosen from realistic unit types, the load total is targeted inside the
label's interval (often within 2-4% of the deciding boundary; about 15% of worlds hit a boundary
exactly: load = capacity, or exactly 50%, 80% or 100%), the regular lines are drawn, and one
adjuster line in the capacity's own unit lands the exact total.

Trap ids (`meta.traps`, per rendering), each fired when its naive reader answers at least one
asked question differently from the gold:

| Trap | Naive reader | Regimes |
|---|---|---|
| `unit_mix` | takes every printed number at face value in one unit (lb as kg, ft³ as m³; candidates compared by printed number); for pallets, counts cases as `count / per` positions without rounding up | stress |
| `tare_rule` | applies the opposite tare treatment (gross for net, net for gross) | fair and stress |
| `off_by_one_item` | leaves out the late line | stress |
| `thousands_separator` | reads every period-grouped number of 1,000 or more as a decimal (`1.250` as 1.25) | stress, weight |

`meta.control` is true exactly when no trap fires (`traps` is then empty); a control that carries
a trap-shaped feature gets the tag `shape:<trap>`. About 30% of worlds are drawn as controls
(features re-drawn until no stress trap fires, else removed); the others aim at one applicable
trap. Fair renderings are mostly controls. Tag `exact_boundary` marks a load exactly at capacity
or at a band boundary. Difficulty: 1 (fair) or 2 (stress), plus one per trap, plus one when the
load is within 2% of a capacity or exactly on a boundary, plus one for stress manifests of 15 or
more lines, capped at 5.
