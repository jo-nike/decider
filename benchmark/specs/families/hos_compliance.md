# G06 `hos_compliance`: hours-of-service rules versus a duty log

Domain `transportation`, category `G06_hos_compliance`, default 180 cases (90 worlds, each rendered
fair then stress). Generator `src/s1bench/gens/g06_hos_compliance.py`, version 1.

A truck driver's duty log (status changes between off duty, sleeper berth, driving and on duty not
driving) covers 1-3 calendar days and ends "now". A fictional rule set, varied per world, limits
driving per shift, sets an on-duty window, requires a break after so much driving, defines an
off-duty reset, and caps on-duty time over a multi-day cycle. The questions: does the log comply,
which rule is broken first, and may the driver start a 2-hour driving leg now.

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `carrier`, `driver`, `unit`, `rule_set` | str | *render only*: fictional carrier, driver name, unit id, rule set name |
| `design` | str | *render only*: `control`, `reset`, `midnight` or `mixed` (how the log was built; see Sampling) |
| `rules.max_drive_min` | int | driving limit per shift, minutes: 600, 660 or 720 |
| `rules.window_min` | int | on-duty window, minutes: 840, 900 or 960 (always at least `max_drive_min + 180`) |
| `rules.break_after_min` | int | driving allowed between qualifying breaks, minutes: 300, 360, 420 or 480 |
| `rules.break_min` | int | minimum length of a qualifying break, minutes: 30 or 45 |
| `rules.reset_min` | int | minimum length of a reset, minutes: 480, 600 or 660 |
| `rules.cycle_cap_min` | int | cycle cap on on-duty time, minutes: 3600, 4200 or 4800 |
| `rules.cycle_days` | int | *render only*: the cycle's nominal length in days (7 or 8) |
| `prior_days` | list of `{"date": "YYYY-MM-DD", "on_duty_min": int}` | on-duty minutes (0-960 each) already in the cycle on the days before the log; their **sum** is the prior cycle total. `date` is *render only* |
| `entries` | list of objects, at least 1 | the duty log in time order |
| `entries[i].start` | str `YYYY-MM-DDTHH:MM` | local wall time the status begins; strictly increasing |
| `entries[i].status` | `"off"` \| `"sleeper"` \| `"driving"` \| `"on_duty"` | off duty, sleeper berth, driving, on duty not driving |
| `entries[i].place`, `entries[i].note` | str | *render only*: location and remark ("pre-trip inspection", "quick break", "driving to Lévis") |
| `now` | str `YYYY-MM-DDTHH:MM` | the end of the log; later than the last entry's start |
| `leg_min` | int | length of the proposed driving leg, minutes; always 120 |
| `ask.audit`, `ask.rule`, `ask.leg` | bool | which questions the request asks (at least one) |
| `option_ids` | object | maps the outcomes `none`, `drive`, `window`, `break`, `cycle` to the option ids of the `rule` question (e.g. `{"none": "clean", "drive": "drive", "window": "window", "break": "break", "cycle": "cycle"}` or letters `{"none": "Q", "drive": "S", ...}`) |
| `q_style` | int 0-2 | *render only*: question wording template |

All times are local wall times in one zone with no clock change (dates avoid daylight-saving
transitions), at minute resolution. Treat them as continuous: the minutes between two times are
the plain difference, across midnight and across days.

## Gold rules

### Timeline

Entry `i` covers the half-open interval `[start_i, start_{i+1})`; the last entry covers
`[start_last, now)`. Work at minute resolution: minute `m` stands for `[m, m+1)`. A **rest** minute
has status `off` or `sleeper`; a **work** minute has status `driving` or `on_duty`. Consecutive rest
minutes form one **rest period**, whether they are off duty, sleeper berth or a mix.

The driver completed a reset before the first entry: at the log start every shift clock is zero
and no shift is open. Leading rest entries continue that reset.

### State, walked minute by minute from the first entry's start

- `prior = sum(prior_days[*].on_duty_min)`; the cycle total `cycle` starts at `prior`.
- `open` (is a shift open), `shift_start`, `drive` (driving minutes in the shift), `since`
  (driving minutes since the last qualifying break or the shift start), `rest` (length of the
  current rest period so far).

For each minute `m` from the first entry's start up to `now - 1`:

1. **Rest minute**: `rest += 1`. If `rest >= break_min`, set `since = 0` (a qualifying break has
   happened). If `rest >= reset_min`, a **reset** has happened: `open = false`, `drive = 0`,
   `since = 0`. Nothing else changes; the cycle total is not touched.
2. **Work minute**: `rest = 0`. If no shift is open, open one: `open = true`, `shift_start = m`.
   - `on_duty`: `cycle += 1`.
   - `driving`: first check the four rules **before** counting the minute. The minute breaks
     - **drive** if `drive >= max_drive_min`,
     - **window** if `m - shift_start >= window_min`,
     - **break** if `since >= break_after_min`,
     - **cycle** if `cycle >= cycle_cap_min`.

     Then `drive += 1`, `since += 1`, `cycle += 1`.

Consequences, all deliberate and all stated in every rendering:

- Driving exactly `max_drive_min` in a shift is allowed; the next driving minute breaks it.
- The window runs from the shift start through everything (driving, on-duty work, breaks shorter
  than a reset) and only a reset ends it. Driving that ends exactly at `shift_start + window_min`
  is allowed. On-duty work (not driving) after the window closes breaks nothing.
- A rest period shorter than `break_min` does not reset `since`; on-duty time never does. Driving
  exactly `break_after_min` and then stopping is allowed.
- A reset (one rest period of at least `reset_min`) clears `drive`, `since` and the window; the
  next work minute starts a new shift. A reset never clears the cycle total.
- The cycle total counts every driving and on-duty minute in the log plus `prior`.

A rule's **first break time** is the first minute that breaks it (or none).

### `audit` (noul, asked iff `ask.audit`)

`true` iff no minute of the log breaks any rule.

### `rule` (choice, asked iff `ask.rule`)

Options: the five values of `option_ids`. Let `first` be the rule with the earliest first break
time; when several rules are first broken in the same minute, take the earliest in the order
`drive`, `window`, `break`, `cycle`. If no rule is broken, `first = "none"`. Gold:
`option_ids[first]`.

### `leg` (noul, asked iff `ask.leg`)

Continue the walk past `now` with `leg_min` (120) more **driving** minutes `now .. now + 119`,
starting from the state reached at `now` (so a rest period that runs up to `now` counts with its
full length, and a reset that completed by `now` has cleared the shift clocks). Gold `true` iff
none of those minutes breaks a rule. Violations earlier in the log do not matter by themselves.

Equivalently, with the state at `now`: let
`left_drive = max_drive_min - drive`,
`left_window = window_min - (now - shift_start)` if a shift is open, else `window_min`,
`left_break = break_after_min - since`,
`left_cycle = cycle_cap_min - cycle`.
Gold `true` iff all four are `>= 120` (a value of exactly 120 is allowed).

`solve(world)` returns `{"audit": bool}`, `{"rule": <option id>}` and `{"leg": bool}` for the asked
questions only, keyed exactly so.

## Constraints written into cases

- `audit` and `rule` asked: `equiv(audit is true, rule is option_ids.none)`.
- `rule` and `leg` asked: `implies(rule is option_ids.cycle, leg is false)` (a broken cycle cap
  never clears, so no driving is allowed afterwards).

## Questions as rendered

Ids are fixed: `audit` (does the log comply), `rule` (which rule is broken first), `leg` (may a
2-hour leg start now). Three wording templates each (`q_style`). Option descriptions name the rule
with its limit ("The driving limit of 11 h per shift", "No rule is broken anywhere in this log").
Fair and stress renderings of one world ask identical questions.

## Renderings

Every state states all five rules with their values, the conventions above (each entry lasts until
the next; consecutive off-duty and sleeper entries form one rest; a reset before the first entry;
no clock change; a rule is broken at the first driving minute it does not allow; the tie-break
order), in one of three phrasing templates.

- **fair** (`prose`, `json` or `table`): no raw log. Per shift (as the gold walk delimits them):
  start time, whether a reset ended it, driving total against the limit ("7 h 20 min (limit 11 h;
  3 h 40 min to spare)"), the longest driving without a qualifying break against the break limit,
  the window close time against the last driving minute, and each rule's first break time in that
  shift ("break rule first broken at Tue Apr 14 13:05"). The cycle: prior total, total at now,
  margin to the cap, and the cycle's first break time if any. "As of now": the four `left_*`
  values. The log span and its calendar-day count. Optionally (about half the eligible worlds each)
  two summary bait lines: the total driving across the whole log (multi-shift logs) and the driving
  per calendar day (logs over 2+ days).
- **stress** (`log`, `json`, `table` or `email`): the raw duty log as status changes with clock
  times (24-hour or 12-hour), dates as ISO dates or day headers, status codes with a legend
  (`OFF/SB/D/ON` and others), locations and remarks; the prior cycle days as a per-day list to sum;
  "now" as a clock time. Nothing is precomputed.

## Knobs and traps

`meta.traps` lists the traps whose naive reader gets at least one **asked** answer wrong in that
rendering; `meta.control` is true exactly when none does, and a control carries `shape:<trap>`
tags for the trap-shaped features its log contains. A naive reader is the gold walk with one
change:

| Trap | Naive reader |
|---|---|
| `reset_clears_clock` | applies no resets: the shift clocks and window never clear (qualifying breaks still clear `since`) |
| `window_counts_on_duty` | ignores the window rule (counts only driving time against it, which the driving limit already bounds) |
| `short_break_does_not_count` | treats every rest period, however short, as a qualifying break |
| `midnight_crossing` | restarts the shift clocks at every midnight, as if each calendar day stood alone |

In stress all four can fire. In fair only `reset_clears_clock` (when the whole-log driving total is
shown) and `midnight_crossing` (when per-day driving is shown) can fire.

Difficulty: `1 + (stress) + min(2, traps fired) + (closest margin <= 15 min)`, capped at 5, where
the closest margin is the smallest of `|left_* - 120|` and, per shift, the distance of the driving
total, the longest unbroken driving and the last driving end from their limits.

## Sampling and balance (informative)

`balanced_slot` picks, per world: the (first violation, leg) pair from a 16-slot cycle (8 compliant
worlds of which 5 have `leg` true; 2 each for drive, window and break, one with each `leg` answer;
2 cycle worlds, where `leg` is always false), so `audit` and `leg` are each true half the time; the
gold's target rank in Clef's sorted option order (5 slots, uniform), met by choosing among
semantic id sets and "none" ids, or opaque letters; the question set (all three, audit+leg,
rule+leg, rule only); and the design (2 of 5 control). The log is then built around the labels:
shifts of a pre-trip, driving blocks of 1-3 runs split by on-duty stops (or short rests) and
separated by qualifying breaks, resets between shifts; a violating shift overruns its limit by 1-90
minutes; an open last shift is tuned so the deciding `left_*` value is 0-119 (leg false) or every
value is at least 120 (leg true), with exact boundaries (0 left, 120 left, a total exactly at a
limit) on purpose. The prior cycle total is chosen last, to break the cycle at a chosen driving
minute (cycle worlds), to leave 0-119 minutes (a cycle-blocked leg) or to leave at least 120.
Control worlds are one shift inside one calendar day with no short rests, so no naive reader
differs.
