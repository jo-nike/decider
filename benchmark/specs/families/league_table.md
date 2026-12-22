# G30 `league_table`: league standings from match results

Domain `everyday`, category `G30_league_table`, default 250 cases (125 worlds, fair then stress).
Generator `src/s1bench/gens/g30_league_table.py`, version 1.

A small league has 4-6 teams and a list of played matches. The questions: which team is first,
and is one named team ranked above another.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `league`, `style` | | *render only* |
| `teams` | list of 4-6 str | team ids (lowercase ASCII; the display name is the id capitalised) |
| `points` | object | `{win: 3 or 2, draw: 1}`; a loss is worth 0 |
| `matches` | list | `{home, away, home_goals, away_goals}`; only these matches have been played. A team may have played fewer matches than another |
| `ask` | list | `["top"]`, `["ahead"]` or `["top", "ahead"]` |
| `pair` | `[a, b]` or null | when `ahead` is asked: two team ids |

## Gold rules

For each team compute, over the listed matches: points (`win` for a win, `draw` for a draw, 0
for a loss), goals scored, goals conceded, goal difference = scored - conceded.

Standings order, first to last:

1. more points first;
2. then higher goal difference first;
3. then more goals scored first;
4. then team id in ascending alphabetical order.

- `top` (choice over all team ids): the first team in the standings.
- `ahead` (noul): `true` iff `pair[0]` is ranked above `pair[1]` in the standings.

## Constraints written into cases

When both are asked: `implies(top is pair[1], ahead is false)` and
`implies(top is pair[0], ahead is true)`.

## Renderings

Both regimes state the points scheme and the four ordering rules. **fair** gives each team's
precomputed record (played, won, drawn, lost, scored, conceded, difference, points), rows in
random order. **stress** gives the raw results only.

## Traps

`wins_before_points` (ranks by number of wins first), `goals_scored_before_difference` (applies
rule 3 before rule 2), `three_points_assumed` (stress only: counts 3 points for a win whatever the
state says).
