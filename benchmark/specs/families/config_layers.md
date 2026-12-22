# G44 `config_layers`: effective value of a setting after layered overrides

Domain `ops_security`, category `G44_config_layers`, default 250 cases (125 worlds, fair then
stress). Generator `src/s1bench/gens/g44_config_layers.py`, version 1.

A service is configured by 3-4 layers, each a nested map with a priority number. The questions:
the effective value of one key, and whether it equals a stated value (or is not set).

## World schema

| Field | Type | Meaning |
|---|---|---|
| `service` | str | *render only* |
| `layers` | list of 3-4 objects | `{name, priority, config}` **in file order, which is not priority order**; priorities are distinct integers; `config` is a nested JSON object whose leaves are numbers, strings, booleans, lists or `null` |
| `key` | str | a dotted path of two parts, `section.leaf` |
| `ask` | list | `["value"]`, `["claim"]` or `["value", "claim"]` |
| `claimed` | any or null | when `claim` is asked: a value, or the string `"<unset>"` meaning "the key is not set" |
| `value_options` | object or null | when `value` is asked: option id -> value, where the string `"<unset>"` stands for "not set" |

## Gold rules

Start with an empty result map and apply the layers in **ascending `priority`** order. Applying
a layer map `L` onto a result map `R`, for each key `k` of `L` with value `v`:

- `v` is `null`: remove `k` (and everything under it) from `R` if present;
- `v` is a map and `R[k]` is currently a map: merge `v` into `R[k]` recursively, by these rules;
- `v` is a map and `R[k]` is absent or not a map: `R[k]` becomes the result of applying `v` onto
  an empty map (so `null` entries inside `v` set nothing);
- otherwise (number, string, boolean, list): `R[k]` is replaced by `v`. A list replaces an
  earlier list as a whole.

The **effective value** of `key` is the value found by following its two parts in the final
result; it is `"<unset>"` when either part is missing. (Worlds never ask for a key whose
effective value is a map.)

- `value` (choice): the option id whose value equals the effective value.
- `claim` (noul): `true` iff the effective value equals `claimed`.

## Constraints written into cases

When both are asked: for each option, `implies(value is <id>, claim is <option value ==
claimed>)`.

## Renderings

Both regimes state the merge policy. **fair** lists the layers already sorted in the order they
apply ("step 1", "step 2", ...). **stress** lists the layer files in file order with their
priority numbers.

## Traps

`lowest_priority_wins` (layers applied from the highest priority down), `lists_combined` (a list
is appended to the earlier list), `null_ignored` (a `null` leaves the earlier value),
`maps_replaced_whole` (a map replaces the earlier map, dropping its other keys),
`file_order_applied` (stress only: layers applied in the listed order).
