# G39 `kinship`: family relations from parent and marriage facts

Domain `reasoning`, category `G39_kinship`, default 250 cases (125 worlds, fair then stress).
Generator `src/s1bench/gens/g39_kinship.py`, version 1.

A family of 8-15 people over three or four generations. The questions: what one person is to
another, and whether a stated relation holds.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `sex` | object | name -> `"F"` or `"M"` for every person (*render only*) |
| `couples` | list of `[wife, husband]` | the married couples; nobody is in two couples |
| `parents` | object | child name -> `[mother, father]`; the two parents of a child are always a listed couple. People absent from the keys have no listed parents |
| `pair` | `[x, y]` | the two people asked about (different people) |
| `ask` | list | `["rel"]`, `["claim"]` or `["rel", "claim"]` |
| `claimed` | str or null | when `claim` is asked: a relation id (never `none_of_these`) |

## Gold rules

Define `rel(x, y)`, "what x is to y", as the first rule that applies:

| Order | Relation id | Condition |
|---|---|---|
| 1 | `spouse` | x and y are a listed couple |
| 2 | `parent` | x is one of y's parents |
| 3 | `child` | y is one of x's parents |
| 4 | `sibling` | x and y have the same two listed parents |
| 5 | `grandparent` | x is a parent of one of y's parents |
| 6 | `grandchild` | y is a parent of one of x's parents |
| 7 | `aunt_or_uncle` | x is a sibling (rule 4) of one of y's parents |
| 8 | `niece_or_nephew` | y is a sibling of one of x's parents |
| 9 | `cousin` | a parent of x is a sibling of a parent of y |
| 10 | `none_of_these` | anything else (relations through a marriage only, great-grandparents, no relation) |

Relations count by blood only, never through a marriage; `spouse` is the one exception.

- `rel` (choice over the ten relation ids): `rel(pair[0], pair[1])`.
- `claim` (noul): `true` iff `rel(pair[0], pair[1]) == claimed`.

## Constraints written into cases

When both are asked: `equiv(rel is <claimed>, claim is true)`.

## Renderings

Both regimes state that every marriage and parent-child link is listed, that relations count by
blood only, and the definitions of sibling, aunt or uncle and first cousin. **fair** groups the
facts by couple ("A and B are married; their children are C, D"). **stress** gives one fact per
line, shuffled, in mixed phrasings ("C's mother is A", "B is the father of D", "D is a son of A").

## Traps

`direction_reversed` (answers what y is to x), `marriage_counted_as_blood` (when x and y are not
related by blood, the relation of x's spouse to y, or of x to y's spouse, is used instead).
