# G42 `board_state`: k in a row on a grid, and one move from it

Domain `reasoning`, category `G42_board_state`, default 250 cases (125 worlds, fair then stress).
Generator `src/s1bench/gens/g42_board_state.py`, version 1.

A square board holds X and O marks. The questions: which player, if any, has a line of k, and
whether a named player can complete a line of k with one more mark.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `game` | str | *render only* |
| `size` | int (5-7) | the board is `size` by `size` |
| `k` | int (3 or 4) | line length |
| `x`, `o` | lists of str | the cells holding X marks and O marks, e.g. `"C4"`: a column letter (`A` is the leftmost column) and a row number (row 1 is the top row). Every other cell is empty |
| `ask` | list | `["line"]`, `["move"]` or `["line", "move"]` |
| `mover` | `"x"`, `"o"` or null | when `move` is asked: the player to move (a player who has no line yet) |

## Gold rules

A player **has a line** when `k` of that player's marks occupy `k` adjacent cells in a straight
line: along a row, along a column, or along either diagonal direction, with no gap. Worlds never
give both players a line.

- `line` (choice; options `neither`, `o_player`, `x_player`): `x_player` when X has a line,
  `o_player` when O has a line, `neither` otherwise.
- `move` (noul): `true` iff there is an empty cell (inside the board, holding neither mark) such
  that the player `mover` would have a line after placing one mark there.

## Renderings

Both regimes state the coordinate convention and the line rule (including that `k-1` in a row
and marks with a gap are not a line). **fair** draws the board as a labelled grid (`.` for an
empty cell). **stress** lists the marks as coordinates, in no particular order.

## Traps

`diagonals_missed` (only rows and columns are checked), `gap_counts_as_line` (`k` marks among
`k+1` consecutive cells count as a line), `one_short_counts` (`k-1` in a row counts).
