# G35 `glob_match`: which ownership rule does a path fall under?

Domain `ops_security`, category `G35_glob_match`, default 250 cases (125 worlds, fair then
stress). Generator `src/s1bench/gens/g35_glob_match.py`, version 1.

An ownership file lists 4-7 rules (a wildcard pattern and an owner), with a precedence policy
and a default owner. The questions: which owner a path gets, and whether one numbered rule
matches the path.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `repo` | str | *render only* |
| `rules` | list of 4-7 objects | `{pattern, owner}`, in file order; rule numbers are 1-based positions in this list |
| `precedence` | `"first"` or `"last"` | which matching rule decides the owner |
| `default` | str | the owner of a path that no rule matches (never also a rule owner) |
| `path` | str | the file path |
| `ask` | list | `["owner"]`, `["hit"]` or `["owner", "hit"]` |
| `probe` | int or null | when `hit` is asked: a 1-based rule number |

## Gold rules

**Pattern syntax.** `**` matches any run of characters, possibly empty, including `/`. A single
`*` (one that is not part of `**`) matches any run of characters, possibly empty, that contains no
`/`. `?` matches exactly one character other than `/`. Every other character matches only itself.
Matching is case-sensitive and the pattern must match the **whole** path. Patterns are read left
to right and two adjacent stars always form one `**` token.

- `hit` (noul): `true` iff the pattern of rule number `probe` matches `path`.
- `owner` (choice; options are the distinct rule owners plus `default`): among the rules whose
  pattern matches `path`, the owner of the first one in file order when `precedence` is `first`,
  of the last one when it is `last`; `default` when no rule matches.

## Renderings

Both regimes state the pattern syntax, the precedence policy and the default owner. **fair**
adds, per rule, a precomputed "matches" / "does not match" against the path. **stress** gives
the patterns only (OWNERS-file text, JSON or table).

## Traps

`star_crosses_slash` (a single `*` also matches `/`), `prefix_is_enough` (a pattern that matches
the beginning of the path counts as a match), `case_ignored`, `precedence_swapped` (first and
last exchanged). In fair only `precedence_swapped` can fire.
