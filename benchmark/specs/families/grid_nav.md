# G34 `grid_nav`: where a robot ends up after turn and move commands

Domain `reasoning`, category `G34_grid_nav`, default 250 cases (125 worlds, fair then stress).
Generator `src/s1bench/gens/g34_grid_nav.py`, version 1.

A robot moves on a rectangular grid with blocked cells. The questions: its final cell, its final
heading, and whether it ever occupies a named cell.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `robot`, `site` | str | *render only* |
| `cols`, `rows` | int (5-8) | grid size |
| `start` | str | start cell, e.g. `"C4"`: a column letter (`A` is the westernmost column) and a row number (row 1 is the southernmost row) |
| `facing` | `"north"`, `"east"`, `"south"` or `"west"` | start heading |
| `blocked` | list of str | blocked cells |
| `commands` | list | `{"op": "F", "n": k}` (forward k cells), `{"op": "L"}` or `{"op": "R"}` (turn 90 degrees left or right on the spot) |
| `ask` | list | one of `["cell"]`, `["visit"]`, `["cell", "visit"]`, `["cell", "facing"]`, `["facing", "visit"]` |
| `probe` | str or null | when `visit` is asked: a cell |
| `cell_options` | object or null | when `cell` is asked: option id -> cell |

## Gold rules

Moving north increases the row number by 1; east moves to the next column letter; south and west
are the opposites. Turning left from north gives west, from west south, from south east, from
east north; turning right is the reverse.

Run the commands in order. `F n`: repeat n times: if the next cell in the current heading is
inside the grid and not blocked, move into it; otherwise stop this command at once (the remaining
steps of this `F` are dropped) and go on with the next command. Turns never move the robot.

- `cell` (choice): the option id whose value is the robot's cell after the last command.
- `facing` (choice; options `east`, `north`, `south`, `west`): the heading after the last command.
- `visit` (noul): `true` iff the robot is in cell `probe` at any time, counting the start cell
  and the final cell.

## Renderings

Both regimes state the coordinate convention and the blocked-move rule. **fair** resolves the
heading after every turn ("L: turn left, now facing west", "F3: forward 3 while facing west").
**stress** gives the bare program, e.g. `F2 L F3 R F1`.

## Traps

`obstacles_ignored` (moves through blocked cells; the grid edge still stops it),
`turns_mirrored` (stress only: L and R swapped), `all_or_nothing_move` (when an `F` cannot be
completed in full the robot does not move at all).
