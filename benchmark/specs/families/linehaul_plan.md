# G05 `linehaul_plan`: linehaul planning decisions, solved exactly

Domain `transportation`, category `G05_linehaul_plan`, default 180 cases (90 worlds, each rendered
`fair` then `stress`). Generator `src/s1bench/gens/g05_linehaul_plan.py`, version 1.

Each world is one linehaul planning decision of one **sub-type** (`subtype`):

| `subtype` | Decision | Choice qid |
|---|---|---|
| `mode` | FTL, LTL or rail: the cheapest option that arrives by the deadline | `mode` |
| `consolidate` | two loads on one trailer, or split onto two | `plan` |
| `dispatch` | dispatch the trailer now, or wait for a late inbound | `call` |
| `crossdock` | which of 2-4 hubs, by earliest final delivery among hubs with enough free doors | `hub` |
| `loading` | which of 3-5 candidate loads earns the most revenue within the weight and volume caps | `load` |

Every world asks exactly one choice question plus 1 to 3 feasibility nouls. Every answer is
computed exactly in integer arithmetic from the world; this document is enough to implement
`solve(world) -> dict` without the generator code.

## Common conventions

- **Times** are integers in **minutes since Monday 00:00** of one week (`Tue 14:30` is
  `1440 + 870 = 2310`). All times in a world are in `0 .. 10079`.
- **Durations** are integer minutes. **Money** is integer **cents** (`$1,174.20` is `117420`).
  Weights are integer pounds (lb), volumes integer cubic feet (ft³), pallets and doors integers.
- **Driving time**: `transit(miles, speed_mph) = miles * 60 / speed_mph`. The generator only draws
  distances for which this is an exact integer (`miles * 60` is divisible by `speed_mph`); use
  exact integer division.
- **Every limit is inclusive**: arriving exactly at a deadline is on time; a total exactly equal
  to a cap fits; adding exactly the threshold meets it; exactly the needed number of free doors
  is enough.
- `questions` is the list of asked questions in order. `questions[0]` is always the choice
  question. Each entry has `qid` (the question id in the request), `kind`, and for some nouls
  `target` (an option id). For targeted nouls `qid == kind + "_" + target` (e.g. `time_birch`);
  otherwise `qid == kind`.
- `context` (names, towns, the freight-ready time) and `style` (template indices, `flip`) are for
  rendering only and never affect an answer.
- `none` is the literal option id `none` where a choice has a "nothing qualifies" option. Every
  other option id is a lowercase word (tree, mineral or bird names, for example `alder`, `onyx`,
  `redpoll`), unique within the world and never `none`.

`solve(world)` returns a dict with one entry per element of `questions`, keyed by its `qid`: a
string option id for the choice, a bool for each noul.

## Sub-type `mode`

### Fields

| Field | Type | Meaning, range |
|---|---|---|
| `subtype` | `"mode"` | |
| `weight_lb` | int | Shipment weight, a multiple of 100, 1,500 to 42,000. |
| `deadline` | int (time) | Delivery deadline. |
| `options` | list, 3 or 4 | The quotes. At least one each of `ftl`, `ltl`, `rail`; a fourth (FTL or LTL) in some worlds. |
| `options[].id` | str | Option id. |
| `options[].mode` | `"ftl"` \| `"ltl"` \| `"rail"` | Rendering label; the formulas below do not branch on it. |
| `options[].carrier` | str | Rendering only. |
| `options[].depart` | int (time) | Departure. |
| `options[].miles` | int | Distance. |
| `options[].speed_mph` | int | Average speed (25 to 60). |
| `options[].handling_min` | int | Stop, terminal dwell or ramp time added to the trip. |
| `options[].rate_cents` | int | The rate, in cents per unit of `rate_unit`. |
| `options[].rate_unit` | `"mile"` \| `"cwt"` | Per mile of `miles`, or per hundredweight (100 lb) of `weight_lb`. |
| `options[].min_cents` | int | Minimum charge on the rate part (0 = none). |
| `options[].fixed_cents` | int | Flat charge added after the minimum (rail drayage; 0 = none). |
| `context` | object | `shipper`, `origin`, `destination`, `ready` (freight-ready time). Rendering only. |

### Derived values

- `base = rate_cents * miles` if `rate_unit == "mile"`, else `rate_cents * weight_lb / 100`
  (exact: `weight_lb` is a multiple of 100).
- `cost = max(base, min_cents) + fixed_cents`.
- `arrival = depart + transit(miles, speed_mph) + handling_min`.
- An option is **on time** iff `arrival <= deadline`.

### Questions

- `mode` (choice; options: every `options[].id` plus `none`). Gold: among on-time options, the one
  with the smallest `cost`; ties broken by earlier `arrival`, then by the id that sorts first
  (plain string comparison). If no option is on time, `none`. Speed beyond meeting the deadline
  earns nothing. (The generator never produces equal costs among on-time options.)
- `time` (noul, `target` = an option id): `true` iff that option is on time.

## Sub-type `consolidate`

### Fields

| Field | Type | Meaning, range |
|---|---|---|
| `subtype` | `"consolidate"` | |
| `cap_lb` | int | Trailer weight limit (42,000 to 45,000). |
| `positions` | int | Trailer pallet positions (24 to 30). |
| `depart` | int (time) | Departure of the consolidated run. |
| `speed_mph` | int | Average speed on both legs. |
| `leg_miles` | [int, int] | Leg 1: origin to the first drop; leg 2: first drop to the second drop. |
| `unload_min` | int | Unloading time at the first drop. |
| `loads` | list of 2 | `loads[0]` is dropped first, `loads[1]` second. |
| `loads[].ref` | str | Bill of lading (`BL-73705`). Rendering and question text. |
| `loads[].consignee`, `loads[].town` | str | Rendering only. |
| `loads[].weight_lb` | int | Multiple of 100. |
| `loads[].pallets` | int | At least 1. |
| `loads[].deadline` | int (time) | The load's delivery deadline. |
| `option_ids` | object | `{"consolidate": <id>, "split": <id>}`: the two option ids used in the request (e.g. `{"consolidate": "merge", "split": "separate"}`). |
| `context` | object | `origin`, `carrier`. Rendering only. |

### Derived values

- `fit` iff `loads[0].weight_lb + loads[1].weight_lb <= cap_lb` **and**
  `loads[0].pallets + loads[1].pallets <= positions`.
- `a1 = depart + transit(leg_miles[0], speed_mph)`;
  `a2 = a1 + unload_min + transit(leg_miles[1], speed_mph)`.
- `t1` iff `a1 <= loads[0].deadline`; `t2` iff `a2 <= loads[1].deadline`.

### Questions

- `plan` (choice; options: the two values of `option_ids`). Gold: `option_ids.consolidate` iff
  `fit and t1 and t2`, else `option_ids.split`.
- `fit` (noul): `fit`.
- `first` (noul): `t1`.
- `second` (noul): `t2`.

## Sub-type `dispatch`

### Fields

| Field | Type | Meaning, range |
|---|---|---|
| `subtype` | `"dispatch"` | |
| `positions` | int | Trailer pallet positions (24 to 30). |
| `loaded` | int | Pallets already on the trailer (`1 <= loaded < positions`). |
| `threshold` | int | Minimum pallets the inbound must add to justify waiting (3 to 10). |
| `deadline` | int (time) | Dispatch deadline. |
| `transfer_min` | int | Cross-load time once the inbound arrives. |
| `inbound.origin` | str | Rendering only. |
| `inbound.depart` | int (time) | Inbound departure from its origin. |
| `inbound.miles`, `inbound.speed_mph` | int | Inbound distance and average speed. |
| `inbound.pallets` | int | Pallets on the inbound (at least 1). |
| `option_ids` | object | `{"now": <id>, "wait": <id>}`: the two option ids used in the request. |
| `context` | object | `terminal`, `destination`, `carrier`. Rendering only. |

### Derived values

- `space = positions - loaded` (open positions).
- `room` iff `inbound.pallets <= space`.
- `added = min(inbound.pallets, space)` (pallets that do not fit add nothing).
- `ready = inbound.depart + transit(inbound.miles, inbound.speed_mph) + transfer_min`.
- `arrival_ok` iff `ready <= deadline`; `volume_ok` iff `added >= threshold`.

### Questions

- `call` (choice; options: the two values of `option_ids`). Gold: `option_ids.wait` iff
  `arrival_ok and volume_ok`, else `option_ids.now`.
- `arrival` (noul): `arrival_ok`.
- `volume` (noul): `volume_ok`.
- `room` (noul): `room`.

## Sub-type `crossdock`

### Fields

| Field | Type | Meaning, range |
|---|---|---|
| `subtype` | `"crossdock"` | |
| `doors_needed` | int | Free doors the transfer needs (1 to 3). |
| `depart` | int (time) | Departure from the origin. |
| `deadline` | int (time) | Customer appointment at the destination. |
| `hubs` | list, 2 to 4 | Candidate cross-docks. |
| `hubs[].id` | str | Option id. |
| `hubs[].name` | str | Rendering and question text. |
| `hubs[].in_miles`, `hubs[].out_miles` | int | Origin to hub, hub to destination. |
| `hubs[].speed_mph` | int | Average speed on both legs of this routing. |
| `hubs[].door_open` | int (time) | First time a door is free at the hub. |
| `hubs[].doors_free` | int | Free doors at the hub (0 or more). |
| `hubs[].handling_min` | int | Cross-dock handling time. |
| `context` | object | `origin`, `destination`, `carrier`. Rendering only. |

### Derived values (per hub)

- `arrive = depart + transit(in_miles, speed_mph)`.
- `start = max(arrive, door_open)` (an early truck waits for a door).
- `final = start + handling_min + transit(out_miles, speed_mph)`.
- The hub **qualifies** iff `doors_free >= doors_needed`.

### Questions

- `hub` (choice; options: every `hubs[].id` plus `none`). Gold: the qualifying hub with the
  smallest `final`; ties broken by the id that sorts first. If no hub qualifies, `none`. The
  appointment (`deadline`) plays **no** part in this choice. (The generator never produces equal
  `final` values.)
- `door` (noul, `target` = a hub id): `true` iff that hub qualifies.
- `time` (noul, `target` = a hub id): `true` iff that hub's `final <= deadline` (computed whether or
  not the hub qualifies).

## Sub-type `loading`

### Fields

| Field | Type | Meaning, range |
|---|---|---|
| `subtype` | `"loading"` | |
| `cap_lb` | int | Weight cap (about 30,000 to 52,000). |
| `cap_cuft` | int | Volume cap in ft³ (about 2,800 to 4,600). |
| `shipments` | list, 4 to 7 | |
| `shipments[].ref` | str | Shipment reference (`PRO 423700`), unique. |
| `shipments[].weight_lb` | int | Multiple of 100. |
| `shipments[].cuft` | int | Volume. |
| `shipments[].rate_cents` | int | Rate in cents per hundredweight. |
| `candidates` | list, 3 to 5 | Candidate loads. |
| `candidates[].id` | str | Option id. |
| `candidates[].items` | list[str] | 2 to 4 distinct shipment refs. |
| `context` | object | `terminal`, `carrier`. Rendering only. |

### Derived values

- Shipment revenue `= rate_cents * weight_lb / 100` (exact).
- For a candidate: `W` = sum of its shipments' `weight_lb`, `V` = sum of `cuft`, `R` = sum of
  revenues.
- A candidate **fits** iff `W <= cap_lb` **and** `V <= cap_cuft`.

### Questions

- `load` (choice; options: every `candidates[].id` plus `none`). Gold: the fitting candidate with
  the largest `R`; ties broken by smaller `W`, then by the id that sorts first. If none fits,
  `none`. (The generator never produces equal revenues.)
- `fit` (noul, `target` = a candidate id): `true` iff that candidate fits.

## Renderings

Both renderings of a world ask the same questions with the same ids, instructions, option ids and
option descriptions; only the state differs. Every state states the decision rule and every
boundary convention used by the gold (inclusive deadlines, caps, threshold and door count; for
`dispatch`, that pallets beyond the open positions add nothing; for `crossdock`, that the
appointment does not change the hub choice), in one of two phrasings per sub-type.

- Question instructions: three phrasings per choice question, two per noul kind, each at most
  25 words. Noul instructions name their target (option id plus carrier or hub name, candidate id,
  or the load's BL number and town).
- Option descriptions: `mode` "<mode label> with <carrier>"; `consolidate` "Both loads on one
  trailer, <BL> dropped first" / "Each load on its own trailer, direct"; `dispatch` "Dispatch the
  trailer now, without the inbound" / "Hold for the inbound, then dispatch"; `crossdock`
  "Cross-dock at <hub name>"; `loading` "Load <refs>"; `none` a short "nothing qualifies" text.
  The written order is the world's option order, reversed when `style.flip`.
- **fair** (format `prose`, `json`, `table` or `log`): precomputed facts, not the decision.
  `mode`: per option total cost, departure, arrival and its margin to the deadline ("2 h 05 min
  before the deadline", "exactly at the deadline"). `consolidate`: combined weight and pallets
  with their margin to each limit ("300 lb over the limit", "exactly at the limit") and each
  load's consolidated arrival with its margin to its deadline. `dispatch`: open positions, inbound
  pallets, pallets that would fit (with the overflow), and the inbound ready time with its margin
  to the dispatch deadline. `crossdock`: per hub free doors, hub arrival, door wait, final
  delivery and its margin to the appointment. `loading`: per candidate total weight and volume
  with margins to each cap, and total revenue.
- **stress** (format `prose`, `json`, `table` or `mixed`): raw values only, plus the formulas
  (cost from per-mile or per-cwt rates with minimum charge and drayage; arrival = departure +
  distance ÷ speed + handling; the consolidated-run timing; inbound ready time; hub timing;
  revenue = rate per cwt × weight ÷ 100). Clock times are `Tue 14:30`, or 12-hour
  (`Tue 2:30 p.m.`) in about 30% of stress renderings.

## Knobs, traps and balance

Traps are defined by **naive readers**. A trap fires in a world exactly when its reader answers
at least one asked question differently from the gold. `meta.traps` is the same for both
renderings of a world; `meta.control` is true exactly when no trap fires (then `meta.traps` is
empty and the case carries the tag `shape:<trap>` of its sub-type's main trap: `mode`
`cheapest_misses_deadline`, `dispatch` `threshold_not_met`, the others `capacity_just_exceeded`).
Every case also carries `subtype:<subtype>`.

| Trap | Reader | Sub-types |
|---|---|---|
| `cheapest_misses_deadline` | in the choice only, treats every deadline as met (books the cheapest; consolidates whenever it fits; waits whenever the volume is enough) | `mode`, `consolidate`, `dispatch` |
| `fastest_not_required` | picks the option with the earliest arrival, whatever its cost | `mode` |
| `capacity_just_exceeded` | in every question, accepts a limit exceeded by a hair: a weight or volume total up to 3% over its cap (`total * 100 <= cap * 103`), one pallet over the pallet positions or open positions (for `dispatch` the overflowing inbound then counts in full as added), or one door short when at least one door is free | `consolidate`, `dispatch`, `crossdock`, `loading` |
| `threshold_not_met` | in the choice only, waits whenever the inbound is ready in time, ignoring the threshold | `dispatch` |

Difficulty: 1 (fair) or 2 (stress), plus one per fired trap, plus one for stress `mode` and
`loading` (the most arithmetic), capped at 5.

Balance by construction, each target picked with `balanced_slot(family, index, k, salt)` and its
own salt: the sub-type (5 slots), the number of nouls (1-3), each noul's truth (2 slots per noul
position, so about half the nouls are true), the control intent (2 of 5 slots), and the gold's
rank in Clef's sorted option order (60 slots mapped onto the option count, so ranks are uniform).
The labels are fixed first and the scenario is built around them: deadlines are placed between
the sorted arrivals so the named options are on time or late as required, caps and pallet counts
are drawn on the required side of each limit, and option ids are assigned (from pools whose words
sort before or after `none`, or from id pairs whose order is known) so the gold lands at its
target rank. Only the scenario (magnitudes, routings) is redrawn, up to 40 times, until the world
is a control exactly when the control intent says so. About 40% of worlds are controls. About
15% of deadlines and caps sit exactly on the boundary (a margin of 0, which meets the limit).
