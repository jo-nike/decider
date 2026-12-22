# G01 `cutoff`: linehaul ETA versus an inbound or sort cutoff

Domain `transportation`, category `G01_cutoff`, default 180 cases (90 worlds, each rendered fair
then stress). Generator `src/s1bench/gens/g01_cutoff.py`, version 3 (v2 rewords "the morning
sort sort cutoff" as "the sort cutoff of the morning sort"; v3 drops the fair per-sort feasibility
line, which stated the outcome outright; the gold is unchanged).

A linehaul truck heads for a last-mile station in a fictional Montreal-area parcel network. Each
sort at the station has two cutoffs:

- the **inbound cutoff** = the sort's **start**: the last moment a linehaul can feed that sort;
- the **sort cutoff** = the sort's **end**: the end of sorting.

The question is whether the truck is ready by the named cutoff of the first sort, and in some worlds
which sort its freight feeds and how late or early it is.

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `network` | str | *render only*: fictional network name |
| `season` | `"summer"` \| `"winter"` | *render only*: explains the offsets below (summer = daylight time) |
| `station.code`, `station.name` | str | *render only*: station code (e.g. `LVO2`) and name |
| `station.zone` | `"Eastern"` | always Eastern |
| `station.utc_offset_min` | int | station UTC offset in minutes: -240 (EDT, summer) or -300 (EST, winter) |
| `hub.code`, `hub.name` | str | *render only*: origin hub |
| `hub.zone` | `"Eastern"` \| `"Central"` \| `"Atlantic"` | *render only* |
| `hub.utc_offset_min` | int | *render only*: Eastern -240/-300, Central -300/-360, Atlantic -180/-240 (summer/winter) |
| `truck.id`, `truck.carrier`, `truck.trailer`, `truck.door`, `truck.parcels`, `truck.departed` | str/int | *render only*. `departed` is a local time in the hub's zone |
| `asked` | `"inbound"` \| `"sort"` | which cutoff of the **first** sort the `miss` and `band` questions are about |
| `buffer_min` | int, one of 0, 10, 15, 20, 30 | dock buffer in minutes, added to the arrival |
| `sorts` | list of 1 or 2 objects | sorts in chronological order; `sorts[0]` is the sort the questions name |
| `sorts[i].label` | str | *render only*: e.g. `night sort`, `pre-dawn sort`, `second night sort` |
| `sorts[i].start` | str `YYYY-MM-DDTHH:MM` | local wall time of the sort start (= its inbound cutoff) |
| `sorts[i].end` | str `YYYY-MM-DDTHH:MM` | local wall time of the sort end (= its sort cutoff) |
| `sorts[i].utc_offset_min` | int | offset of both times of that sort (always the station's offset) |
| `arrival.kind` | `"eta"` \| `"scheduled"` | *render only* (the arithmetic is the same) |
| `arrival.time` | str `YYYY-MM-DDTHH:MM` | local wall time: the ETA, or the scheduled arrival |
| `arrival.delay_min` | int | minutes late (positive) or early (negative); always 0 when `kind` is `eta` |
| `arrival.zone` | str | *render only*: zone name of `arrival.time` |
| `arrival.utc_offset_min` | int | offset of `arrival.time` (the station's or the hub's) |
| `distractor` | null or object | *render only*: another station's cutoff (`station_code`, `station_name`, `kind`, `time`, `utc_offset_min`) |
| `ask.outcome` | bool | the `outcome` question is asked (only when `sorts` has 2 entries) |
| `ask.band` | bool | the `band` question is asked |
| `option_ids` | null or object | when `ask.outcome`: maps the outcomes `makes_sort`, `next_sort`, `misses_day` to the option ids used in the request (e.g. `{"makes_sort": "B", "next_sort": "C", "misses_day": "A"}`); otherwise null |
| `q_style` | int 0-2 | *render only*: question wording template |

Offsets are minutes **east** of UTC (negative in the Americas). Times have minute resolution; no
seconds. Dates may differ between fields (cutoffs and arrivals cross midnight).

## Gold rules

All arithmetic in whole minutes on absolute (UTC) instants.

1. `utc(t, off) = t - off` minutes, where `t` is the local wall time (so `23:40` at -240 is `03:40`
   UTC the next day).
2. `arrive = utc(arrival.time, arrival.utc_offset_min) + arrival.delay_min`.
3. `ready = arrive + buffer_min`.
4. `start_i = utc(sorts[i].start, sorts[i].utc_offset_min)`, `end_i` likewise from `sorts[i].end`.
5. `cutoff = start_0` if `asked == "inbound"`, else `end_0`.
6. `margin = ready - cutoff` (minutes; positive = after the cutoff).

### `miss` (noul, always asked)

`true` iff `margin > 0`. Being ready **exactly at** the cutoff (`margin == 0`) is **not** a miss.

### `outcome` (choice, asked iff `ask.outcome`)

Options: the three values of `option_ids`. Gold, evaluated in order:

1. `ready <= start_0` -> `option_ids.makes_sort`
2. else, if a second sort exists and `ready <= start_1` -> `option_ids.next_sort`
3. else -> `option_ids.misses_day`

The outcome always uses the **inbound** cutoffs (sort starts), whatever `asked` is. Equality meets
the cutoff (rule 1 or 2 applies).

### `band` (score, asked iff `ask.band`)

Five levels on `margin` (against the asked cutoff), inclusive bounds:

| Level | margin (minutes) | Description in the request |
|---|---|---|
| 0 | `<= -31` | more than 30 minutes before the cutoff |
| 1 | `-30 .. 0` | 0 to 30 minutes before (exactly at counts here) |
| 2 | `1 .. 30` | 1 to 30 minutes after |
| 3 | `31 .. 90` | 31 to 90 minutes after |
| 4 | `>= 91` | more than 90 minutes after |

Tolerance 0. Generated margins lie in -180..+180, but the rule holds for any margin.

`solve(world)` returns `{"miss": bool}` plus `"outcome": <option id>` when `ask.outcome`, plus
`"band": <level int>` when `ask.band`, keyed exactly so.

## Constraints written into cases

- `band` asked: `equiv(miss is true, band >= 2)`.
- `outcome` asked and `asked == "inbound"`: `equiv(miss is false, outcome is makes_sort id)`.
- `outcome` asked and `asked == "sort"`: `implies(outcome is makes_sort id, miss is false)`.

## Sampling and balance (informative)

`index % 12` picks a slot fixing (outcome asked, outcome, asked cutoff, miss, allowed score levels):
six slots with the outcome question (two per outcome), six without; six with `miss` true. The score
level rotates through the slot's allowed levels with `index // 12`; `band` is asked in half the
worlds. The margin is drawn inside the chosen level's range clipped to -180..+180, skewed toward
the edge nearest 0 (so a margin of exactly 0 is common), then the sort lengths (60-240 min) and the
gap to the second sort (30-240 min) are chosen to produce the slot's outcome. About 40% of worlds
are drawn as controls: the arrival is in station time, no distractor, and the draw is retried
until no stress trap fires.

## Renderings

Both renderings ask the same questions with the same ids, instructions, criteria and option ids.
Every state states the cutoff definitions and the meeting rule (arrival plus buffer at or before
the cutoff meets it), and, when `outcome` is asked, the roll-over rule.

- **fair** (`prose`, `json` or `table`): all times converted to station time with dates; the ready
  time; the precomputed margin of the ready time against both cutoffs of each sort ("ready 22
  minutes after the inbound cutoff", "ready exactly at the inbound cutoff"). The outcome itself is
  not stated: the reader applies the roll-over rule to the margins.
- **stress** (`json`, `log`, `email` or `table`): raw times, each in a random format: ISO with
  offset (`2026-07-14T23:40-04:00`), 24-hour with zone abbreviation (`2026-07-14 23:40 EDT`),
  12-hour (`11:40 PM CDT, Tue Jul 14` or `Tue Jul 14, 11:40 p.m. CDT`), or explicit offset
  (`14 Jul 2026 23:40 (UTC-04:00)`). The arrival may be in the hub's zone, given as a scheduled
  time plus a delay ("running 35 min late", "ahead of schedule") or as an ETA; the dock buffer is a
  separate number; sorts are given as start/end, not as named cutoffs; a hub departure time and
  dock details are filler.

## Knobs and traps

`meta.traps` lists the traps whose naive reading flips `miss` for that rendering; `meta.control`
is true when none does. Fair renderings can only carry the first and fourth (other station).

| Trap | Fires when the naive reading gives the other `miss` answer |
|---|---|
| `inbound_vs_sort_cutoff` | comparing `ready` with the other cutoff of the first sort |
| `midnight_wrap` | comparing station-local times of day only, ignoring dates |
| `timezone_mismatch` | reading the arrival's wall clock as station time (arrival zone differs) |
| `distractor_time` | using another station's cutoff, or the scheduled time without its delay |
| `dock_buffer` | ignoring the dock buffer (added to the brief's four; the buffer is a knob) |

Difficulty: `1 + (|margin| <= 60) + (|margin| <= 15) + min(2, traps fired)`, capped at 5.
