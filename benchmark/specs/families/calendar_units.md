# G21 `calendar_units`: calendar windows, business days, month ends, time zones and unit tolerances

Domain `reasoning`, category `G21_calendar_units`, default 150 cases (75 worlds, each rendered fair
then stress). Generator `src/s1bench/gens/g21_calendar_units.py`, version 1.

Each world is one of five **kinds**:

| `kind` | Scenario | Noul question | Choice `last` possible |
|---|---|---|---|
| `window` | a return, exchange or price-adjustment window of N days after delivery or purchase, inclusive or exclusive | `inside` | yes |
| `month_end` | a warranty or plan of M months ending on the same day of the month (clamped to the month's last day) | `inside` | yes |
| `business` | a carrier's delivery commitment of K business days, excluding weekends and listed holidays | `inside` | yes |
| `timezone` | a submission deadline in one time zone and a submission timestamp in another | `inside` | no |
| `units` | a measurement against a nominal value with a ± tolerance, mm/in, kg/lb or °C/°F | `pass` | no |

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `kind` | str | one of `window`, `month_end`, `business`, `timezone`, `units` |
| `names` | object | *render only*: `store`, `customer`, `product`, `carrier`, `ref` (strings) and `theme` (int 0-2) |
| `params` | object | kind-specific parameters, below |
| `candidates` | object or null | the `last` question's options: option id -> date `YYYY-MM-DD`. Exactly 4 entries with distinct dates, ids are single capital letters (`ABCD`, `PQRS`, `KLMN`, `WXYZ` or `EFGH`). Null when `last` is not asked; always null for `timezone` and `units` |
| `q_style` | int 0-2 | *render only*: wording of the noul question |

Dates are ISO strings `YYYY-MM-DD` on the proleptic Gregorian calendar (years 2026-2032; 2028 and
2032 are leap years). All date arithmetic is in whole calendar days.

### `params` for `window`

| Field | Type | Meaning |
|---|---|---|
| `event` | `"delivery"` \| `"purchase"` | *render only*: what the window counts from |
| `start` | date | the delivery or purchase date (day 0) |
| `days` | int, one of 7, 10, 14, 15, 21, 30, 45, 60, 90 | the window length N |
| `convention` | `"inclusive"` \| `"exclusive"` | inclusive: a request on day N is accepted; exclusive: a request on day N is refused |
| `request` | date | the date of the customer's request, always after `start` |

### `params` for `month_end`

| Field | Type | Meaning |
|---|---|---|
| `plan` | str | *render only*: `warranty`, `protection plan` or `satisfaction guarantee` |
| `start` | date | the purchase date |
| `months` | int, one of 1, 2, 3, 6, 12, 18, 24, 36 | the coverage term M |
| `convention` | `"inclusive"` \| `"exclusive"` | inclusive: a claim on the end date is covered; exclusive: a claim must be filed before the end date |
| `request` | date | the claim date |

### `params` for `business`

| Field | Type | Meaning |
|---|---|---|
| `start` | date | the order date (any weekday, weekends included) |
| `bdays` | int 2-10 | the commitment K in business days |
| `holidays` | list of 0-3 objects `{"date": date, "name": str}` | holidays; every one falls on a Monday; some may lie outside the counting range (they then change nothing). `name` is *render only* |
| `request` | date | the delivery date; always a business day after `start` |

### `params` for `timezone`

| Field | Type | Meaning |
|---|---|---|
| `portal`, `place` | str | *render only* |
| `deadline.local` | str `YYYY-MM-DDTHH:MM` | the deadline's local wall time |
| `deadline.utc_offset_min` | int | the deadline zone's offset in minutes **east** of UTC (e.g. -300 for UTC−05:00) |
| `deadline.zone`, `deadline.abbr` | str | *render only*: zone name and abbreviation |
| `submit.local`, `submit.utc_offset_min`, `submit.zone`, `submit.abbr` | as above | the submission's receipt time, in the submitter's zone |

Dates fall in 8 Jan-24 Feb or 5 Jun-25 Aug, with the matching standard or daylight offset, so no
daylight-saving transition is involved; the offsets in the world are authoritative.

### `params` for `units`

| Field | Type | Meaning |
|---|---|---|
| `quantity` | `"length"` \| `"mass"` \| `"temperature"` | the measured quantity |
| `item`, `site`, `tool` | str | *render only* |
| `spec_unit` | `"mm"` \| `"kg"` \| `"C"` | the spec's unit: `mm` for length, `kg` for mass, `C` (°C) for temperature |
| `nominal` | decimal string | the nominal value, in `spec_unit` |
| `tol` | decimal string, > 0 | the symmetric tolerance (±), in `tol_unit` |
| `tol_unit` | str | `spec_unit` or the other unit of the pair: `in` (length), `lb` (mass), `F` (°F, temperature) |
| `measured` | decimal string | the reading, in `measured_unit` |
| `measured_unit` | str | `spec_unit` or the other unit of the pair |

Decimal strings (e.g. `"25.40"`, `"-18.0"`, `"88.09"`) must be parsed as **exact** decimals (no
binary floating point).

## Gold rules

### The last valid date `L` (date kinds)

- `window`: `L = start + days` (inclusive) or `L = start + (days - 1)` (exclusive), in calendar
  days. Day 0 is `start`; a request on day N is accepted only under `inclusive`.
- `month_end`: the **end date** `E = add_months(start, months)`: year and month advance by `months`;
  the day of the month stays the same, except that when the target month is shorter than that day,
  `E` is the target month's last day (Jan 31 + 1 month = Feb 28, or Feb 29 in a leap year;
  Feb 29 2028 + 12 months = Feb 28 2029; Aug 31 + 6 months = Feb 28/29). `L = E` (inclusive) or
  `L = E - 1 day` (exclusive).
- `business`: a **business day** is a Monday-Friday date not in `holidays`. Count business days
  strictly after `start` (the order date is never counted, even if it is a business day): the
  first one is business day 1. `L` = business day number `bdays`.

### `inside` (noul, asked for every kind except `units`)

- Date kinds: `true` iff `request <= L`.
- `timezone`: convert both times to UTC: `utc = local - utc_offset_min` minutes. `true` iff
  `utc(submit) <= utc(deadline)`. A submission exactly at the deadline instant counts (`true`).

### `pass` (noul, asked only for `units`)

Convert exactly, using the stated conversions:

- length: `mm = in × 25.4`
- mass: `kg = lb × 0.45359237`
- temperature: a temperature value `°C = (°F − 32) × 5/9`; a temperature **difference** (the
  tolerance) `Δ°C = Δ°F × 5/9` (no 32 offset)

Let `m` = `measured` converted to `spec_unit` (unchanged if already in it), `t` = `tol` converted
as a difference to `spec_unit`, `dev = m − nominal`. `true` iff `|dev| <= t`: a deviation exactly
equal to the tolerance passes. No rounding anywhere.

### `last` (choice, asked iff `candidates` is not null; date kinds only)

Options: the keys of `candidates`. Gold: the option whose date is the **latest** among the
candidates with `date <= L`. At least one candidate is always `<= L` and at least one is `> L`;
dates are distinct, so there is no tie.

`solve(world)` returns `{"inside": bool}` (or `{"pass": bool}` for `units`), plus `"last": <option
id>` when `candidates` is not null, keyed exactly so.

## Constraints written into cases

When `last` is asked, for each candidate X (dates in chronological order, X' the next later
candidate): if `request <= date(X)`, `implies(last is X, inside is true)`; else if X' exists and
`request >= date(X')`, `implies(last is X, inside is false)`.

## Sampling and balance (informative)

Labels are fixed first with `balanced_slot`, one salt each: `kind` (5 slots), noul truth (2),
`last` asked (2 of 3 slots, date kinds only), the gold's rank in the sorted option ids (4), and
whether a trap is wanted (3 of 5 slots). The wanted trap is drawn from those that can fire for the
kind, truth and question set. The scenario is then built around the labels (the request date,
deadline margin or measurement deviation is placed on the required side of the limit, often within
a day or a few percent of it; candidate dates cluster around `L`), and the option letters are
assigned so the gold sits at the drawn rank. Scenario draws are retried, labels held fixed, until
the wanted trap fires in the stress rendering, or, for an unwanted trap, until no trap fires.

## Renderings

Both renderings ask the same questions with the same ids, instructions, criteria and option ids.
Choice option descriptions are `<Weekday> YYYY-MM-DD`. Every state states the deciding rule in
both regimes: the window and its convention (with "day 0" defined), the month-end clamp rule and
whether the end date is covered, the business-day definition (order date not counted, listed
holidays excluded), the deadline and that a receipt exactly at it counts, the tolerance and that a
deviation equal to it passes, and the exact conversion factors.

- **fair** (`prose`, `json`, `table` or `email`): ISO dates (sometimes with weekday), plus
  precomputed derived facts that leave the decision to the reader: the day number of the request
  ("the request came 31 days after delivery (day 31)"); the coverage end date `E` and the claim's
  distance from it ("filed 2 days after the coverage end date", "on the coverage end date"); the
  business-day number of the delivery; the receipt time converted to the deadline's zone and its
  margin ("37 minutes before the deadline", "exactly at the deadline"); the reading and tolerance
  converted to the spec unit with the deviation from nominal. With `last`, each candidate carries
  its own fact (its day number, its distance from `E`, or its business-day number).
- **stress** (`json`, `log`, `table`, `email` or `prose`): raw values only. Dates in a random style
  (`2027-03-14`, `March 14, 2027`, `14 Mar 2027`, `Sun 2027-03-14`, `Sunday, March 14, 2027`);
  timestamps as ISO with offset, `HH:MM ABBR (UTC±hh:mm)` or 12-hour with zone name and offset;
  readings and tolerances in their own units. No day counts, end dates, conversions or margins.

## Knobs and traps

`meta.traps` lists the traps whose naive reader gets at least one question wrong in that
rendering; `meta.control` is true exactly when none does (controls carry `shape:<trap>` tags for
the trap shapes present). Fair renderings precompute the counts and conversions, so only
`inclusive_boundary` can fire there.

| Trap | Kinds | Naive reader |
|---|---|---|
| `inclusive_boundary` | all | reads the boundary convention the other way: window inclusive <-> exclusive; month_end end date covered <-> not; business "within K business days" read as before business day K; timezone receipt at the deadline is late; units deviation equal to the tolerance fails |
| `leap_day` | window, month_end (stress) | ignores leap days: a window spanning Feb 29 ends one day later; a month-end clamp into February of a leap year stops at Feb 28 |
| `holiday_monday` | business (stress) | ignores the listed (Monday) holidays when counting business days |
| `zone_offset` | timezone (stress) | compares the two local wall-clock times as if they were in one zone (added to the brief's four) |
| `unit_tolerance` | units (stress) | applies the tolerance's number in the spec unit without converting it (e.g. ±0.005 in read as ±0.005 mm) |

Difficulty: `1 + (stress) + (a date within one day of L, a margin within 10 minutes, or a deviation
within 10% of the tolerance) + min(2, traps fired)`, capped at 5.
