# G04 `route_opt`: small vehicle routing with time windows

Domain `transportation`, category `G04_route_opt`, default 180 cases (90 worlds, each rendered
`fair` then `stress`). Generator: `src/s1bench/gens/g04_route_opt.py`, version 1.

One world is one delivery shift: a depot, 3 to 6 stops with delivery windows and service times, a
travel-time matrix in minutes, a departure time, a shift end, 3 to 5 candidate stop orders
("plans") and, in some worlds, an add-on stop to insert into a fixed route. Every answer is
computed by simulating each order exactly (the candidate sets are small enough to enumerate in
full).

This document is enough to implement `solve(world) -> dict` without the generator code.

## World schema

All times are **integers in minutes since midnight** (`07:55` is `475`). All durations are integer
minutes. Every value below is present in every world.

| Field | Type | Meaning, range |
|---|---|---|
| `carrier` | str | Fictional carrier name. Rendering only. |
| `depot` | str | Fictional depot name. Rendering only. |
| `driver` | str | Driver first name. Rendering only. |
| `depart` | int | Departure from the depot. 360 to 792 (06:00 to 13:12). |
| `shift_end` | int | Shift end. Greater than `depart`, less than 1440. |
| `stops` | list | The N regular stops, N from 3 to 6. Stop `i` (0-based in the list) is **node `i + 1`**. |
| `stops[].town` | str | Short label (a Québec town), unique within the world. |
| `stops[].name` | str | Customer name. Rendering only. |
| `stops[].open` | int | Window opening time. |
| `stops[].close` | int | Window closing time. `open <= close - 15`. |
| `stops[].service` | int | Service minutes on site, 5 to 30. |
| `travel` | list[list[int]] | Square matrix, `travel[a][b]` = minutes driving from node `a` to node `b`. Node 0 is the depot, nodes 1..N the stops, node N+1 the add-on stop when `add_on` is not null. Size N+1, or N+2 with an add-on. Diagonal 0, off-diagonal 5 to about 85. |
| `symmetric` | bool | True when `travel[a][b] == travel[b][a]` for all pairs. Informational; always use `travel[a][b]` for the direction actually driven. |
| `plans` | list | 3 to 5 candidate plans, at most N! of them, all with distinct orders. |
| `plans[].id` | str | Option id, a lowercase tree name (`alder` ... `larch` sort before `none`; `oak` ... `willow` after). Unique; never `none`. |
| `plans[].order` | list[int] | A permutation of the stop nodes `1..N`: the visiting order. The plan starts and ends at the depot (node 0); the depot is not listed. Never contains the add-on node. |
| `add_on` | object or null | Present (non-null) exactly when a `slot` question is asked. |
| `add_on.town`, `add_on.name` | str | Label and customer of the add-on stop (town distinct from every stop). |
| `add_on.open`, `add_on.close`, `add_on.service` | int | Window and service minutes of the add-on stop (node N+1), same conventions as stops; service 5 to 25. |
| `add_on.route` | list[int] | The fixed route: a permutation of `1..N`. |
| `add_on.slots` | list | N+1 insertion options, one per position. |
| `add_on.slots[].id` | str | Option id, a lowercase landform word (`anse` ... `jetee` sort before `none`; `pointe` ... `verger` after). Unique; never `none`. |
| `add_on.slots[].pos` | int | 0..N: the add-on is inserted after the first `pos` stops of `add_on.route` (0 = first stop of the day, N = last stop before returning). Each pos appears exactly once. |
| `questions` | list | 1 to 3 questions, at most one of each kind, in the order they are asked. |
| `questions[].qid` | str | The question id: `best`, `back` or `slot` (same as the kind). |
| `questions[].kind` | str | `best`, `back` or `slot`. |
| `questions[].plan` | str | Only for `back`: the id of the plan the question names. |
| `style` | object | Rendering choices (`word`, template indices). Never affects any answer. |

## Simulation (shared by every rule)

To simulate an order `[n1, n2, ..., nk]` (a list of nodes, each a stop or the add-on node):

1. `t = depart`, `prev = 0`.
2. For each node `x` in order, with that node's `open`, `close`, `service`:
   - `arrive = t + travel[prev][x]`
   - the node is **on time** iff `arrive <= close` (**inclusive**: arriving exactly at the closing
     minute is on time)
   - `start = max(arrive, open)` (an early truck waits until the window opens; `start - arrive`
     is the wait)
   - `t = start + service`, `prev = x`
   - A late node is still served (with `start = arrive`) and the simulation continues.
3. `back = t + travel[prev][0]` (the return to the depot).
4. `total = back - depart`: driving, waiting and service, from departure to return.
5. The order is **feasible** iff every node in it is on time.

The shift end plays no part in feasibility or in `total`.

## Questions and gold rules

### `best` (choice)

Options: every `plans[].id`, plus `none`.

- Simulate every plan's `order`.
- If no plan is feasible, the gold is `none`.
- Otherwise the gold is the id of the feasible plan with the smallest `total`.
- Tie-break (never produced by the generator, which rejects such worlds): among feasible plans
  with the same smallest total, the id that sorts first (plain string comparison).
- Infeasible plans are ignored however short they are. Returning after `shift_end` does not make
  a plan infeasible.

### `back` (noul)

Names one plan (`questions[].plan`).

- Simulate that plan's `order` (whether or not it is feasible).
- Gold `true` iff `back <= shift_end` (**inclusive**: returning exactly at the shift-end minute is
  `true`).

### `slot` (choice)

Options: every `add_on.slots[].id`, plus `none`.

- For each slot, build the order `route[:pos] + [N+1] + route[pos:]` where `route = add_on.route`
  and N+1 is the add-on node, and simulate it. Feasibility covers every stop **and** the add-on.
- If no slot's order is feasible, the gold is `none`.
- Otherwise the gold is the id of the feasible slot with the smallest `total`.
- Tie-break (never produced by the generator): the smallest `pos`.

`plans` play no part in `slot`, and `add_on` plays no part in `best` or `back`.

## Renderings

Both renderings of a world ask the same questions with the same ids, instructions, option ids and
option descriptions; only the state differs. Every state carries the counting rules in one of three
phrasings (wait if early, on time means arrival at or before close, late trucks still deliver,
total includes waits and service, shift end is not a window).

- Question instructions: `best` asks for the plan meeting every window with the shortest total,
  `none` if none qualifies; `back` asks whether plan `<id>` returns to the depot by shift end;
  `slot` asks for the insertion position for the `<town>` add-on that meets all windows with the
  least total, `none` if no position works. Three phrasings each. The plan word is one of `plan`,
  `route`, `run`, `tour`, fixed per world.
- Option descriptions: plans `"<Word> <id>"`; slots `"Between <A> and <B>"` (with "the depot" at
  either end); `none` a short "no plan / no position qualifies" text.
- **fair** (format `prose`, `json`, `table` or `log`): stops with windows and service; for every
  plan its sequence, precomputed `total`, return time with its margin to shift end ("16 min after
  shift end", "exactly at shift end") and a window check ("all windows met", or "reaches Laval
  16:05, window closes 15:30 (35 min late)", plus waits); with a `slot` question, the same
  precomputed total and window check for every insertion position. 24-hour clock.
- **stress** (format `prose`, `json`, `table` or `mixed`): the raw data only: stops (and add-on)
  with windows and service, the travel matrix (a from/to table, a JSON object of objects, or a
  list of legs; symmetric worlds list each pair once with `<->`), each plan as a bare sequence of
  towns, and the fixed route. 24-hour clock, or 12-hour (`4:05 p.m.`) in about 30% of stress
  renderings. The model must simulate.

## Knobs, traps and balance

World targets cycle with the world index (`index % 4`): control (no trap), shortest-but-infeasible,
near tie, free. Worlds are re-drawn until they fit their target.

Trap ids (`meta.traps`, the same for both renderings of a world), computed over the asked
questions:

- `shortest_but_infeasible`: for `best` or `slot`, an infeasible option has a strictly smaller
  total than the gold, or the gold is `none`.
- `near_tie`: for `best` or `slot`, the second-best feasible total is at most 3 min above the gold.
- `waiting_for_window_opening`: for `best` or `slot`, another feasible option has less
  non-waiting time (total minus waits) than the gold; for `back`, ignoring the plan's waits would
  flip the answer.
- `shift_end_return`: for `back`, the return is within 10 min of shift end (either side).

`meta.control` is true when no trap fires (about 30% of worlds). Difficulty: 1 (fair) or 2
(stress), plus one per trap, plus one for stress worlds with 5 or more stops, capped at 5.

Balance by construction: `back` true in about half the worlds that ask it; `best` gold `none` in about
one world in eight (index % 8 == 5) and `slot` gold `none` in about one in eight (index % 8 == 7);
the gold's rank in Clef's sorted option order follows a golden-ratio sequence over the index, so it
is uniform over positions. In about 12% of non-control `back` questions the shift end equals the
return minute exactly.

Windows are built around the arrival times of a reference order (the fixed route with the add-on,
when there is one) so at least one candidate is usually feasible; windows may open after the
reference arrival, which creates waiting.
