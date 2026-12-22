# G07 `network_reach`: reachability in a lane graph with closures

Domain `transportation`, category `G07_network_reach`, default 180 cases (90 worlds, each rendered
`fair` then `stress`). Generator: `src/s1bench/gens/g07_network_reach.py`, version 3 (v3 makes the
node codes independent of PYTHONHASHSEED; gold rules unchanged).

One world is one regional freight network for one operating day: 5 to 12 nodes (hubs and
stations), directed lanes with transit minutes and, on some lanes, fixed departure times, closures
that block departures on a lane for a time window, a load ready at an origin hub, a target station
and a deadline. Every answer is an earliest-arrival computation.

This document is enough to implement `solve(world) -> dict` without the generator code.

## World schema

All times are **integers in minutes since 00:00 of the operating day** (`07:55` is `475`). All
durations are integer minutes. Every field below is present in every world.

| Field | Type | Meaning, range |
|---|---|---|
| `network` | str | Fictional network name. Rendering only. |
| `nodes` | list | 5 to 12 nodes. A node is referred to everywhere by its **0-based index** in this list. |
| `nodes[].code` | str | Three lowercase ASCII letters, unique within the world, never `none`. It is the node's option id in choice questions. |
| `nodes[].name` | str | Display name (`Rimouski hub`, `Station Lac-des-Aulnes`), unique within the world. Rendering only. |
| `nodes[].kind` | str | `hub` or `station`. At least 4 hubs and at least 1 station. |
| `lanes` | list | Directed lanes. At most one lane per ordered (from, to) pair. |
| `lanes[].id` | str | Lane id such as `L07`, `R42`, `V81`; unique. |
| `lanes[].from`, `lanes[].to` | int | Tail and head node indices (different). |
| `lanes[].transit` | int | Minutes from departure to arrival, 10 to about 210. |
| `lanes[].departures` | list[int] or null | null: the lane can depart at any minute. A list: the only minutes it departs (3 to 8 values, ascending, all between 300 and 1379). |
| `lanes[].carrier` | str | Carrier name. Rendering only. |
| `closures` | list | 0 to 4 closures; at most one per lane in generated worlds, but a solver must accept several. |
| `closures[].lane` | str | The `lanes[].id` it applies to. |
| `closures[].start`, `closures[].end` | int | The closed window `[start, end)`; `0 <= start < end < 1440`. |
| `closures[].reason` | str | Rendering only. |
| `origin` | int | Node index of the hub where the load is ready (kind `hub`). |
| `ready` | int | Minute the load is ready at `origin`, 360 to 728. |
| `target` | int | Node index of the destination station (kind `station`). |
| `deadline` | int | Delivery deadline at `target`, `ready < deadline < 1440`. Only the `reach` question uses it. |
| `via_hubs` | list[int] | Candidate transfer hubs for the `via` question (3 to 5 hub indices, none equal to `origin`; never the target, which is a station). Empty when `via` is not asked. |
| `origins` | list | Candidate origins for the `hub` question; empty when `hub` is not asked. |
| `origins[].node` | int | A hub index, never equal to `origin`. 3 to 5 entries, distinct nodes. |
| `origins[].ready` | int | Minute that origin's own load is ready, 300 to 788. |
| `questions` | list | 1 to 3 questions, at most one of each kind, in the order asked. |
| `questions[].qid` | str | The question id: `reach`, `via` or `hub` (same as the kind). |
| `questions[].kind` | str | `reach`, `via` or `hub`. |
| `style` | object | Template indices for rendering. Never affects any answer. |

## Movement rules (shared by every question)

A load sits at a node at time `t` and may take any lane leaving that node.

1. **Departure.** The load may wait at any node for as long as it likes; transfers take no time.
   For a lane `L` and a load ready at its tail at minute `t`, the departure time is:
   - if `L.departures` is null: the smallest minute `d >= t` that lies in no closure window of
     `L`. Concretely, start with `d = t`; while `d` lies in some closure `[start, end)` of `L`,
     set `d = end`; repeat until `d` lies in none.
   - if `L.departures` is a list: the smallest `d` in the list with `d >= t` (**inclusive**: a load
     ready exactly at a departure minute catches it) that lies in no closure window of `L`. If no
     such `d` exists the lane cannot be used from time `t`.
2. **Closure window.** A closure blocks a departure at minute `d` iff `start <= d < end`: the
   start minute is closed, the **end minute is open** again. A closure only affects departures; a
   load already on the lane continues. Closures of one lane affect no other lane.
3. **Arrival** at the lane's head is `d + transit`.
4. Time never wraps at midnight: values of 1440 or more are simply later minutes (the generator
   keeps every relevant arrival below 1440). A timetable is not repeated after midnight: each
   listed minute is one departure on the operating day, and a load ready after a lane's last listed
   departure cannot use that lane (there is no departure at `d + 1440`).

**Earliest arrival** `EA(s, t0, x)`: the minimum arrival time at node `x` over all routes (any
sequence of lanes) starting at node `s` at time `t0`, taking at each lane the departure defined
above; `EA(s, t0, s) = t0`; undefined (unreachable) if no route reaches `x`. Because a load may
wait anywhere, arriving at a node earlier never leads to a later departure, so a time-dependent
Dijkstra (settle nodes in order of arrival time, relax each outgoing lane with the departure
rule) is exact, and so is the minimum over all **simple** paths (no node repeated) of the time
obtained by following the path, taking the earliest allowed departure on each lane in turn.

`EA_avoid(s, t0, x, y)` is the same with node `y` forbidden: routes may not enter `y` at all.

## Questions and gold rules

### `reach` (noul)

Can the load at `origin`, ready at `ready`, reach `target` by `deadline`?

- Gold `true` iff `EA(origin, ready, target)` is defined and `EA(origin, ready, target) <= deadline`
  (**inclusive**: arriving exactly at the deadline minute is on time).
- Gold `false` if the target is unreachable.

### `via` (choice)

Options: the `code` of every node in `via_hubs`, plus `none`.

For each candidate hub `h`:

1. `t_h = EA_avoid(origin, ready, h, target)`: the earliest arrival at `h` by a route that does
   not pass through the target first. Only the target is forbidden: this first leg may pass
   through any other node, including other hubs listed in `via_hubs`.
2. `v_h = EA(h, t_h, target)` (this second leg may pass through any node, including `origin`).
3. `v_h` is undefined if either step is unreachable.

- If every `v_h` is undefined, the gold is `none`.
- Otherwise the gold is the code of the hub with the smallest `v_h`.
- Tie-break (never produced by the generator, which rejects exact ties): the code that sorts
  first by plain string comparison.

### `hub` (choice)

Options: the `code` of every node in `origins[].node`, plus `none`.

- For each entry, `a = EA(node, origins[].ready, target)`; each origin's load starts from its own
  node at its own ready time.
- If every `a` is undefined, the gold is `none`.
- Otherwise the gold is the code of the origin with the smallest `a` (earliest arrival time, not
  shortest duration).
- Tie-break (never produced by the generator): the code that sorts first.

`origin`, `ready` and `deadline` play no part in `hub`; `deadline` plays no part in `via`.

## Renderings

Both renderings of a world ask the same questions with the same ids, instructions, option ids and
option descriptions; only the state differs. Every state carries the movement rules in one of three
phrasings (wait anywhere, zero-minute transfers, timetabled lanes leave only at listed times,
others leave immediately, a closure blocks departures from its start minute up to but not
including its end minute, loads already on a lane are unaffected, arrival = departure + transit,
arriving at the deadline minute is on time, routes may pass through any node). Nodes are shown as
`Name [code]`.

- Question instructions (three phrasings each): `reach` asks whether the load at the origin can
  reach the target by the deadline; `via` asks which listed hub, routed through, gives the
  earliest arrival at the target, and states that the load must reach the hub without passing
  through the target first (this overrides the general "routes may pass through any node"), `none`
  if no listed hub can; `hub` asks which listed origin's
  load arrives at the target earliest given each ready time, `none` if no listed origin can.
- Option descriptions: the node's name; `none` a short "no listed origin can reach the target"
  text for `hub`, and for `via` either "no listed hub can get the load to the target" or "no
  listed hub can be reached without passing through the target first, or none leads on to it"
  (never a claim that no hub has a lane to the target, which can be false when the gold is
  `none`).
- **fair** (format `prose`, `json`, `table` or `log`): no raw lane list. For `reach`, up to five
  traced simple routes from origin to target: the four with the earliest arrival plus the route
  with the least total transit if it is not among them, in shuffled order, with the statement that
  no unlisted route arrives earlier than the earliest listed one. For `via`, the fastest route
  through each listed hub; for `hub`, the fastest route from each listed origin (or "no open route
  reaches ..."). Each route shows its lane sequence, total driving minutes, precomputed checks
  (scheduled-departure waits, each closure on a used lane and how it relates to the load: blocks
  it until a stated minute, reopened before the load is ready, starts after the load leaves) and
  the arrival time; `reach` routes add the margin to the deadline ("12 min before the deadline",
  "exactly at the deadline"). The decision (which route or option is earliest, whether the
  earliest meets the deadline) is never stated. 24-hour clock.
- **stress** (format `prose`, `json`, `table` or `log`): the raw network: node list with codes and
  kinds, every lane (id, from, to, transit, departures or "any time", carrier) in shuffled order,
  every closure (lane, from, reopens, reason), the load, deadline and origin ready times. 24-hour
  clock, or 12-hour (`4:05 p.m.`) in about 30% of stress renderings. The model must run the
  earliest-arrival search itself.

## Knobs, traps and balance

Labels are fixed before the scenario is drawn, each with `balanced_slot` and its own salt:
`reach` true in half the worlds that ask it (the deadline is placed after building the network,
relative to the earliest arrival); `via` gold `none` in one world in ten and `hub` gold `none` in
one in ten (by choosing only candidates that cannot reach the target); the choice gold's rank in Clef's sorted option order is a
uniform draw over the ranks (node codes are assigned after solving so the gold, or `none`, lands
at that rank). The question set cycles over the seven non-empty subsets of the three kinds.

A scenario target per world (`balanced_slot` over 8 slots: control x3, each trap once, free)
steers the draw; networks are redrawn until they fit (the labels above stay fixed). Trap ids, the
same for both renderings of a world, are computed over the asked questions by re-solving under a
naive reading and checking whether that question's gold changes:

- `shortest_path_closed`: ignoring every closure changes the answer.
- `closure_ends_in_time`: treating every lane that has any closure as unusable all day changes the
  answer.
- `departure_wait`: ignoring departure timetables (every lane leaves on demand, closures still
  apply) changes the answer.
- `near_tie`: for `reach`, the earliest arrival is within 3 min of the deadline (either side,
  including exactly at it); for a choice, the second-earliest defined arrival among the options is
  at most 3 min after the gold's.

`meta.control` is true exactly when no trap fires (about 45-50% of worlds). A control records
`shape:<trap>` tags for the naive readings that change some arrival time without changing an
answer (and `shape:near_tie` for a margin or gap of 4 to 15 min). Difficulty: 1 (fair) or 2
(stress), plus one per trap, plus one for stress worlds with 9 or more nodes, capped at 5.

Network shape: nodes placed at random on a plane; each node links to its 2-3 nearest neighbours
with transit about 1.3 x distance + 8-25 min; stations mostly receive lanes; 25-60% of lanes
carry a timetable (a first departure 05:00-12:00, a fixed step of 45-240 min, 3-8 departures).
Closures (1-4 drawn, duplicates on a lane dropped) are mostly placed on lanes of the least-transit
or fastest routes, around the time the load would reach them: covering that time, ended just
before it, starting just after it, or anywhere in the day.
