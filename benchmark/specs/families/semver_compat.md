# G28 `semver_compat`: which listed versions satisfy every dependent's constraint?

Domain `ops_security`, category `G28_semver_compat`, default 250 cases (125 worlds, each rendered
fair then stress). Generator `src/s1bench/gens/g28_semver_compat.py`, version 1.

One package has 5-8 published versions. Two or three dependents each declare a version
constraint. The questions: does a named version satisfy every constraint, and which listed
version is the highest one that does.

## World schema

Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `package` | str | *render only* |
| `candidates` | list of 5-8 str | the published versions, each `MAJOR.MINOR.PATCH` with non-negative integers, all distinct |
| `constraints` | list of 2-3 objects | one per dependent |
| `constraints[i].by` | str | *render only*: the dependent's name |
| `constraints[i].op` | `">="`, `">"`, `"<"`, `"<="`, `"^"` or `"~"` | the operator |
| `constraints[i].version` | str | the bound, `MAJOR.MINOR.PATCH` (major is at least 1) |
| `ask` | list | the questions asked: `["ok"]`, `["pick"]` or `["ok", "pick"]` |
| `probe` | str or null | when `ok` is asked: the version asked about (one of `candidates`) |
| `pick_options` | object or null | when `pick` is asked: option id -> a version string, or `null` for the "no listed version" option. Every candidate appears exactly once and exactly one option is `null` |
| `style` | int | *render only* |

## Gold rules

Versions compare as triples of integers, major first, then minor, then patch (so `1.10.0` is
newer than `1.9.0`). A version `v` satisfies a constraint with bound `b = X.Y.Z`:

| `op` | satisfied iff |
|---|---|
| `>=` | `v >= b` |
| `>` | `v > b` |
| `<` | `v < b` |
| `<=` | `v <= b` |
| `^` | `b <= v < (X+1).0.0` |
| `~` | `b <= v < X.(Y+1).0` |

A version is **good** when it satisfies every constraint.

- `ok` (noul, asked iff `"ok"` in `ask`): `true` iff `probe` is good.
- `pick` (choice, asked iff `"pick"` in `ask`): the option id whose value is the highest good
  version among `candidates`; when no candidate is good, the option id whose value is `null`.

`solve(world)` returns a dict with exactly the asked question ids.

## Constraints written into cases

When both are asked: `implies(pick is <the option holding probe>, ok is true)`.

## Renderings

Both regimes state the comparison rule and the caret and tilde definitions. **fair** also spells
each range out ("at least 1.4.2 and below 2.0.0") and gives a precomputed ok/fails check of every
version against every constraint; the conjunction and the choice of the highest version are left
to the reader. **stress** gives only the raw constraints and the version list.

## Traps

Recorded when the naive reader answers any asked question wrong: `string_compare` (compares
version parts as text, so `10 < 9`), `caret_as_at_least` (reads `^` and `~` as `>=`),
`bound_inclusive` (reads `>` as `>=` and `<` as `<=`). In fair only `string_compare` can fire, on
the ordering of the good versions.
