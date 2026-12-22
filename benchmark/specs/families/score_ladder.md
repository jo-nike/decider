# G17 `score_ladder`: one magnitude scored on a thresholded rubric

Domain `core_skills`, category `G17_score_ladder`, default 150 cases (75 worlds, each rendered
fair then stress). Generator `src/s1bench/gens/g17_score_ladder.py`, version 1.

A world holds one magnitude, given through raw readings, and a rubric of 3, 5 or 10 thresholded
levels. The single question asks which rubric level the magnitude falls in. Four kinds of
magnitude exist:

| `kind` | Magnitude | Rubric unit |
|---|---|---|
| `minutes_out` | total minutes a cold-chain asset spent outside its temperature range | minutes |
| `over_budget` | dollars by which spending exceeds a budget | dollars |
| `pct_delayed` | delayed parcels as a percentage of parcels shipped | percent |
| `days_overdue` | days an invoice was paid after its due date | days |

Worlds come in **ladders** of five: world indices `5j .. 5j+4` share everything (kind, rubric,
boundary convention, direction, question id, names, layout) and differ only in the readings, hence
the magnitude. `rung` is a world's rank by magnitude inside its ladder (0 = smallest, 4 = largest);
magnitudes are strictly increasing with `rung`, so the gold is monotonic along a ladder (rising for
a normal rubric, falling for a reversed one).

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `ladder` | str, 8 hex digits | *render only*: ladder id, shared by the five worlds of a ladder |
| `rung` | int 0-4 | *render only*: rank by magnitude within the ladder |
| `kind` | `"minutes_out"` \| `"over_budget"` \| `"pct_delayed"` \| `"days_overdue"` | which magnitude (see below) |
| `levels` | int, one of 3, 5, 10 | number of rubric levels |
| `thresholds` | list of `levels - 1` numbers, strictly increasing, all > 0 | band limits in the rubric unit. Integers for minutes, dollars and days; for `pct_delayed` a number of percent with at most one decimal (e.g. `7.5`) |
| `boundary` | `"upper"` \| `"lower"` | which band a value exactly on a threshold belongs to (rules below) |
| `reversed` | bool | `true` when level 0 is the most severe band |
| `readings` | object | kind-specific raw readings (below) |
| `qid` | str, one of `rating`, `grade`, `band`, `tier` | the question id |
| `context` | object | *render only*: names (company, place, asset, budget name, invoice number, date, ...), the rubric's name, the allowed temperature range text |
| `style` | object | *render only*: `fair` format, `stress` format, `template` (0-2) |

### `readings` by kind

**`minutes_out`**: `{"excursions": [ {"start": "HH:MM", "value": number, "unit": "min" | "s" | "h"}, ... ]}`,
0 to 5 excursions. `start` is *render only*. Each excursion lasts `value` minutes (`min`),
`value / 60` minutes (`s`, seconds; always a multiple of 60) or `value * 60` minutes (`h`, hours;
a multiple of 0.25). An empty list means no excursion (magnitude 0).

**`over_budget`**: `{"budget": int, "lines": [ {"label": str, "value": number, "unit": "$" | "k$"}, ... ]}`,
3 to 7 lines. `budget` is in dollars. A line is `value` dollars (`$`, an integer) or
`value * 1000` dollars (`k$`, thousands of dollars, at most one decimal, so a whole number of
dollars). `label` is *render only*.

**`pct_delayed`**: `{"depots": [ {"name": str, "shipped": int, "delayed": int}, ... ]}`, 2 to 6 depots,
`0 <= delayed <= shipped`, `shipped >= 1`. `name` is *render only*.

**`days_overdue`**: `{"issued": "YYYY-MM-DD", "terms": int, "terms_unit": "days" | "weeks", "closed": "YYYY-MM-DD"}`.
`issued` is the invoice date, `terms` the payment terms (in days, or in weeks of 7 days),
`closed` the date payment was received.

## Gold rules

Use exact arithmetic throughout (integers or rationals; read decimal numbers such as `1.25` or
`34.9` as the exact decimal written, never via binary floating point).

1. **Magnitude `m`** (in the rubric unit):
   - `minutes_out`: `m = sum over excursions of minutes(excursion)` with `min -> value`,
     `s -> value / 60`, `h -> value * 60`; `m = 0` for no excursions.
   - `over_budget`: `m = sum over lines of dollars(line) - budget` with `$ -> value`,
     `k$ -> value * 1000`.
   - `pct_delayed`: `m = 100 * (sum of delayed) / (sum of shipped)`, an exact rational, **not
     rounded**.
   - `days_overdue`: `due = issued + terms` days (`terms * 7` days when `terms_unit` is `weeks`);
     `m = closed - due` in calendar days (0 when paid on the due date).
2. **Severity `s`** (0 = least severe), with thresholds `t_1 < ... < t_{levels-1}`:
   - `boundary == "upper"`: `s = number of thresholds t with m > t`. Bands include their upper
     limit: a value exactly equal to a threshold stays in the **lower** band.
   - `boundary == "lower"`: `s = number of thresholds t with m >= t`. Bands include their lower
     limit: a value exactly equal to a threshold moves to the **higher** band.
   Compare exactly (for `pct_delayed`, compare `1000 * delayed_total` with
   `10 * t * shipped_total`, where `10 * t` is an integer).
3. **Level**: `level = s` when `reversed` is false; `level = levels - 1 - s` when `reversed` is true.

The rules hold for any `m`, including a negative one (severity 0); generated magnitudes are `>= 0`.

### The question

`solve(world)` returns `{world["qid"]: level}`: one **score** question, id `qid`, with `levels`
criteria. Tolerance 0. There are no constraints.

The criteria (rubric) are the band descriptions in level order. Band `s` (severity order) reads:

| `boundary` | `s = 0` | `0 < s < levels-1` | `s = levels-1` |
|---|---|---|---|
| `upper` | `0 to t_1 <unit> <suffix>` | `more than t_s up to t_{s+1} <unit> <suffix>` | `more than t_{levels-1} <unit> <suffix>` |
| `lower` | `under t_1 <unit> <suffix>` | `t_s to under t_{s+1} <unit> <suffix>` | `t_{levels-1} <unit> or more <suffix>` |

with suffixes `out of range`, `over budget`, `of parcels delayed`, `overdue`, and quantities written
as `20 minutes`, `$1,500`, `7.5%`, `14 days`. A normal rubric lists bands `s = 0, 1, ...`; a reversed
rubric lists them in the opposite order, so criteria index 0 is the most severe band.

## Renderings

Both renderings ask the same question with the same id, instructions and criteria. Every state
states the magnitude's definition, the boundary rule ("Each band includes its upper limit: a value
exactly equal to a threshold belongs to the lower band", or the lower-limit version) and the
direction ("The rubric lists levels from least severe (level 0) to most severe", or most to least),
and repeats the rubric as `level i: <band>` lines.

- **fair** (`prose`, `json` or `table`, fixed per ladder): one precomputed number in the rubric
  unit, as a sentence starting `Precomputed:` ("Precomputed: total time outside 2-8 °C is 47
  minutes.", "Precomputed: spending is $668 over the dock equipment budget.", "Precomputed: 4.1% of
  parcels shipped were delayed.", "Precomputed: the invoice was paid 12 days after its due date.").
  The level is not stated.
- **stress** (`json`, `log`, `table` or `email`, fixed per ladder): only the raw readings: excursion
  start times and durations in their own units, the budget and each spending line (thousands
  written `$34.9k`, or `amount_kusd` in JSON), per-depot shipped and delayed counts, or the invoice
  date, the payment terms and the payment date. No total.

## Knobs and traps

Ladder-level attributes are balanced over ladders with `balanced_slot`: kind (4-way), level count
(3/5/10), reversed (2 in 5 ladders), boundary convention (half), and, for every kind but
`pct_delayed`, mixed units in the readings (half). A ladder's covered severities are fixed before any
magnitude is drawn: all five levels of a 5-level rubric, five distinct levels of a 10-level rubric,
every level of a 3-level rubric (one level twice). About a third of the bands that have a threshold
edge get a magnitude exactly on it; others are often drawn near it; some severity-0 bands get a
magnitude of exactly 0.

`meta.traps` lists the traps whose naive reader gets the level wrong in that rendering; `meta.control`
is true exactly when none does, and a control records the trap shapes it carries as `shape:<trap>`
tags (magnitude within one unit of a threshold, a reversed rubric, readings in a non-rubric unit).

| Trap | Naive reader | Regimes |
|---|---|---|
| `threshold_boundary` | applies the opposite boundary convention (fires exactly when `m` equals a threshold) | fair, stress |
| `reversed_rubric` | answers the severity `s` as the level, as if level 0 were always the best | fair, stress |
| `unit_conversion` | reads every reading's number as if it were in the rubric unit (seconds or hours as minutes, `k$` as dollars, weeks as days) | stress |

Tags on every case: `ladder:<ladder>` and `rung:<rung>`.
Difficulty: `1 + (stress) + (levels == 10) + min(2, traps fired)`, capped at 5.
