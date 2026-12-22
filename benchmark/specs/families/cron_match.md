# G43 `cron_match`: does a cron schedule run at a given time, and when next?

Domain `ops_security`, category `G43_cron_match`, default 250 cases (125 worlds, fair then
stress). Generator `src/s1bench/gens/g43_cron_match.py`, version 1.

A job has a five-field cron expression. All date-times are in 2027, local time, written
`YYYY-MM-DD HH:MM`. The questions: does the job run at a named date-time, and which listed
date-time is its first run strictly after a reference time.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `job` | str | *render only* |
| `year` | 2027 | |
| `expr` | object | the five fields as strings: `minute`, `hour`, `dom` (day of month), `month`, `dow` (day of week) |
| `ask` | list | `["runs"]`, `["next"]` or `["runs", "next"]` |
| `probe` | str or null | when `runs` is asked: a date-time |
| `after` | str or null | when `next` is asked: the reference date-time |
| `next_options` | object or null | when `next` is asked: option id -> date-time |

## Gold rules

**Field ranges**: minute 0-59, hour 0-23, day of month 1-31, month 1-12, day of week 0-6 where 0
is Sunday, 1 Monday, ..., 6 Saturday.

**Field syntax**: a field is a comma-separated list of parts; the field's value set is the union
of its parts. A part is one of:

| Part | Values |
|---|---|
| `*` | every value of the field's range |
| `a` | the single value a |
| `a-b` | every value from a to b inclusive |
| `*/n` | lo, lo+n, lo+2n, ... up to the top of the range, where lo is the lowest value of the range (0 for minute, hour and day of week; 1 for day of month and month) |
| `a-b/n` | a, a+n, a+2n, ... not exceeding b |

**Run rule.** The job runs at a date-time iff its minute is in the minute set, its hour in the
hour set, its month in the month set, and its **day matches**:

- if both `dom` and `dow` are restricted (neither string is exactly `*`): the day matches when
  the day of month is in the `dom` set **or** the weekday is in the `dow` set;
- otherwise: the day of month must be in the `dom` set **and** the weekday in the `dow` set (a
  `*` field contains every value).

Weekdays follow the real 2027 calendar (1 January 2027 is a Friday).

- `runs` (noul): `true` iff the job runs at `probe`.
- `next` (choice): the option id whose value is the earliest date-time strictly later than
  `after` at which the job runs (worlds guarantee it is in 2027 and among the options).

## Renderings

Both regimes state the field order, ranges, syntax and the day rule. **fair** expands every
field into its value list (weekdays by name) and gives the weekday of every date-time involved.
**stress** gives the raw expression and the calendar anchor "1 January 2027 is a Friday; 2027 is
not a leap year".

## Traps

`day_fields_both_required` (the day must satisfy both fields even when both are restricted),
`weekday_starts_monday` (0 read as Monday), `step_read_as_value` (`*/n` read as the single value
n), `range_end_excluded` (`a-b` without b). In fair only the first can fire.
