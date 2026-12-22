# G46 `bom_build`: buildable units and the limiting part

Domain `specialist`, category `G46_bom_build`, default 250 cases (125 worlds, fair then stress).
Generator `src/s1bench/gens/g46_bom_build.py`, version 1.

A product needs 4-7 parts. The questions: how many complete units can be built from the stock,
which part limits the build, and whether a named quantity can be built.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `site`, `product` | str | *render only* |
| `parts` | list of 4-7 objects | `{id, per_unit, packs, pack_size, reserved}` |
| `parts[i].per_unit` | int | pieces of this part needed for one unit |
| `parts[i].packs`, `pack_size` | int | stock on hand is `packs * pack_size` pieces (`pack_size` 1 means loose pieces) |
| `parts[i].reserved` | int | pieces set aside for another order (not usable) |
| `ask` | list | one of `["units"]`, `["limit"]`, `["enough"]`, `["units", "limit"]`, `["limit", "enough"]`, `["units", "enough"]` |
| `wanted` | int or null | when `enough` is asked: a number of units |
| `unit_options` | object or null | when `units` is asked: option id -> number of units |

## Gold rules

For each part: pieces available = `packs * pack_size - reserved` (never negative in a world);
units covered = `floor(available / per_unit)`. The number of buildable units `U` is the minimum
of the units covered over all parts. Worlds guarantee a single part attains that minimum.

- `units` (choice): the option id whose value equals `U`.
- `limit` (choice over the part ids): the id of the part with the fewest units covered.
- `enough` (noul): `true` iff `U >= wanted`.

## Constraints written into cases

When `units` and `enough` are both asked: for each option, `implies(units is <id>, enough is
<value >= wanted>)`.

## Renderings

Both regimes state the pack, reservation, whole-unit and limiting-part rules. **fair** gives,
per part, the precomputed pieces available and the units they cover with the remainder.
**stress** gives packs on hand, pack size and reserved pieces.

## Traps

`packs_read_as_pieces` and `reservation_ignored` (stress only), `lowest_stock_limits` (the part
with the fewest pieces available is taken as the limiting part, and its coverage as the answer).
