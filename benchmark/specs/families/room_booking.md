# G29 `room_booking`: can a room host a requested meeting, and which room is booked?

Domain `everyday`, category `G29_room_booking`, default 250 cases (125 worlds, fair then stress).
Generator `src/s1bench/gens/g29_room_booking.py`, version 1.

An office floor has 3-4 meeting rooms with distinct capacities and a day of existing bookings. A
turnover buffer may be required between meetings in the same room. One meeting request arrives.

## World schema

All times are integers: minutes after midnight. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `site`, `day`, `style` | | *render only* |
| `buffer` | int (0, 10 or 15) | minutes that must separate two meetings in the same room |
| `rooms` | list of 3-4 objects | |
| `rooms[i].id` | str | room id (also the option id) |
| `rooms[i].capacity` | int | seats; distinct across rooms |
| `rooms[i].bookings` | list | existing bookings `{start, end, by}`; `by` is *render only* |
| `request` | object | `{start, end, people, by}`; `by` is *render only* |
| `ask` | list | `["free"]`, `["room"]` or `["free", "room"]` |
| `probe` | str or null | when `free` is asked: the room id asked about |

## Gold rules

A room **can host** the request iff both hold:

1. `capacity >= request.people`;
2. for every booking `b` of that room: `b.end + buffer <= request.start` **or**
   `request.end + buffer <= b.start`.

So with `buffer = 0` a meeting may start at the very minute another ends, and with a buffer a gap
of exactly `buffer` minutes is enough.

- `free` (noul): `true` iff the room `probe` can host the request.
- `room` (choice; options are every room id plus `no_room`): among the rooms that can host the
  request, the id of the one with the smallest capacity; `no_room` when none can.

## Constraints written into cases

When both are asked: `implies(room is <probe>, free is true)`.

## Renderings

Both regimes state the half-open booking rule, the turnover rule and the booking rule. **fair**
adds, per booking, the precomputed gap to the request ("ends 15 min before the request starts",
"starts exactly when the request ends", "overlaps the request"). **stress** gives raw 24-hour
clock times, bookings unsorted (JSON, table, log or chat messages).

## Traps

`touching_is_conflict` (reads "exactly enough gap" as a conflict: uses strict `<` in rule 2),
`buffer_ignored` (uses buffer 0), `capacity_ignored` (drops rule 1), `largest_room` (books the
largest free room).
