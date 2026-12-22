# G03 `custody_log`: parcel status from an event-sourced scan log

Domain `transportation`, category `G03_custody_log`, default 180 cases (90 worlds, each rendered
`fair` then `stress`). Generator `src/s1bench/gens/g03_custody_log.py`, version 1.

One world is the scan log of one parcel in a fictional Québec parcel network. The log holds scan
events (ARRIVE, SORT, LOAD, OUT_FOR_DELIVERY, DELIVERED, RETURN, EXCEPTION, HOLD), VOID lines that
cancel an earlier event by id, CORRECT lines that replace one field of an earlier event, and scan
lines of other parcels whose tracking numbers look like this parcel's. The questions ask the
parcel's current status, whether it is delivered, and whether it passed through a named station.

This document is enough to implement `solve(world) -> dict` without the generator code.

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning, range |
|---|---|---|
| `carrier` | str | *render only*: fictional carrier name |
| `tracking_id` | str | the parcel's tracking number, e.g. `CRN4471093825QC` (3 letters, 10 digits, optional `QC`) |
| `stations` | object str -> str | *render only*: station code -> place name for every code used in `events` plus `visited_station` |
| `events` | list of objects | every log line, **in listed (line) order**; 15 to 40 lines in generated worlds |
| `ask.delivered` | bool | the `delivered` question is asked |
| `ask.visited` | bool | the `visited` question is asked |
| `visited_station` | str or null | station code the `visited` question names; non-null exactly when `ask.visited` |
| `option_ids` | object | maps each of the six statuses `at_station`, `on_route`, `delivered`, `returned`, `held`, `exception` to the option id used for it in the `where` question; the six ids are distinct |
| `scenario` | str | *render only*: `control`, `void`, `correct`, `out_of_order` or `lookalike` (the construction pattern) |
| `style` | object | *render only*: template indices `q`, `rules`, `ts` |

### Event objects

Every event object has all ten keys; keys that do not apply are `null`.

| Key | Type | Meaning |
|---|---|---|
| `id` | str | event id, unique across the whole world (e.g. `E04417`, `SCN52210`, `EV-31877`) |
| `tracking_id` | str | the parcel this line belongs to: `world.tracking_id`, or a lookalike tracking number (one adjacent-digit transposition or one changed digit away) |
| `ts` | str `YYYY-MM-DDTHH:MM` | timestamp, local wall time, one time zone for the whole world, minute resolution |
| `type` | str | a scan type (`ARRIVE`, `SORT`, `LOAD`, `OUT_FOR_DELIVERY`, `DELIVERED`, `RETURN`, `EXCEPTION`, `HOLD`) or `VOID` or `CORRECT` |
| `location` | str or null | station code of a scan (e.g. `LVO3`); `null` for VOID and CORRECT |
| `route` | str or null | *render only*: route id on some scans |
| `note` | str or null | *render only*: free text ("address not found", "mis-scan") |
| `target` | str or null | VOID and CORRECT: the id of the event they act on; otherwise null |
| `field` | str or null | CORRECT only: `"location"` or `"type"` |
| `value` | str or null | CORRECT only: the new value of that field (a station code, or a scan type) |

Generated worlds guarantee: every VOID and CORRECT line has `tracking_id == world.tracking_id`
and targets a scan event of that parcel; lookalike lines are scans only; all `ts` values in a
world are pairwise distinct; at least one scan of the parcel remains after VOIDs; at most one
CORRECT per target. The rules below still define every case.

## Gold rules

1. **Own lines.** Keep only events whose `tracking_id` equals `world.tracking_id` exactly. Lines
   of other tracking numbers are other parcels and are ignored entirely (their VOID or CORRECT
   lines too, if any existed).
2. **Scans.** The parcel's scans are its own events whose `type` is a scan type. Work on copies.
3. **CORRECT.** For each own CORRECT line, in increasing order of its own `ts` (ties: earlier line
   position first), if `target` is the id of one of the parcel's scans, set that scan's `field`
   to `value`. A later CORRECT of the same field therefore wins. A CORRECT never changes `ts`.
   A CORRECT whose target is not a scan of the parcel is ignored.
4. **VOID.** Remove every scan whose id is the `target` of an own VOID line. A voided scan is
   removed even if it was also corrected. The timestamp of the VOID line does not matter.
5. **Replay.** Sort the remaining scans by `ts` ascending (string order on `YYYY-MM-DDTHH:MM` is
   chronological). Ties on `ts` are broken by line position in `events`: the line listed later
   counts as later. Listed order otherwise plays no part. The **last** scan of this order is the
   *latest remaining scan*.
6. **Status** of the latest remaining scan's (possibly corrected) `type`:

   | type | status |
   |---|---|
   | `ARRIVE`, `SORT` | `at_station` |
   | `LOAD`, `OUT_FOR_DELIVERY` | `on_route` |
   | `DELIVERED` | `delivered` |
   | `RETURN` | `returned` |
   | `HOLD` | `held` |
   | `EXCEPTION` | `exception` |

7. **Visited set**: the set of (possibly corrected) `location` values of all remaining scans
   (after steps 3 and 4), regardless of type or time.

### `where` (choice, always asked)

Options: the six values of `option_ids`. Gold: `option_ids[status]`.

### `delivered` (noul, asked iff `ask.delivered`)

`true` iff `status == "delivered"`.

### `visited` (noul, asked iff `ask.visited`)

`true` iff `visited_station` is in the visited set (exact string equality of codes).

`solve(world)` returns `{"where": <option id>}` plus `"delivered": bool` when `ask.delivered`,
plus `"visited": bool` when `ask.visited`, keyed exactly so.

## Constraints written into cases

- `delivered` asked: `equiv(delivered is true, where is option_ids["delivered"])`.

## Sampling and balance (informative)

Labels are fixed first with `balanced_slot` (one salt per attribute): the status (6 slots, so the
gold's sorted position is uniform under every id set), the scenario (6 slots: `control` twice,
`void`, `correct`, `out_of_order`, `lookalike`), whether `visited` is asked (2 of 3) and its truth
(1 of 2), whether `delivered` is asked (always when the status is `delivered`, else 1 in 5, so its
truth is about 50%), and the option id set (`at_station`...`exception`; `in_facility`,
`in_transit`, `delivered`, `sent_back`, `on_hold`, `problem`; `depot`, `vehicle`, `handed_over`,
`rts`, `hold`, `flagged`; or six shuffled letters).

The parcel's true journey passes through 2 to 4 stations (ARRIVE, SORT, LOAD at each; ARRIVE,
SORT, OUT_FOR_DELIVERY at the last) and is cut or extended to end in the chosen status (a failed
delivery attempt, a HOLD or EXCEPTION at a station, a RETURN). Mechanisms are then added:

- `void` trap: a bogus scan with a different status after the true last scan, then a VOID of it;
  `void` shape: a duplicate of a middle scan, then a VOID of the duplicate.
- `correct` trap: the true last scan is stored with a wrong type and a CORRECT restores it, or (when
  `visited` is asked and false) a middle scan is stored at the named station and a CORRECT moves it
  to its true station; `correct` shape: a middle scan stored at an unrelated station, corrected.
- lookalike parcels (1 to 3 tracking numbers) fill the log to 15-40 lines; normally all their lines
  are earlier than the parcel's latest remaining scan and avoid a station whose `visited` answer is
  false; the `lookalike` trap adds a later lookalike scan with a different status (sometimes at the
  named station).
- listed order: lines sorted by time, then a quarter to a half of them moved at random; normally the
  last-listed remaining scan of the parcel has the gold status, and the `out_of_order` trap moves an
  earlier scan with a different status after it.

A trap scenario adds a second trap 30% of the time. Each world is re-drawn (labels fixed) until its
scenario's trap fires in stress, or, for `control`, until none does.

## Renderings

Both renderings ask the same questions with the same ids, instructions, criteria and option ids.
Every state contains the rules: only lines of the parcel's tracking number count; VOID cancels the
named event; CORRECT replaces one field of the named event; events are ordered by timestamp, not by
line position; the status mapping above; "passed through a station" means a remaining scan, after
corrections, at that station. Three wordings of the rules rotate.

- **fair** (`log`, `table`, `json` or `prose`): only the parcel's own lines, sorted by timestamp
  (ties by line position), timestamps as `YYYY-MM-DD HH:MM`, station codes with place names.
  Precomputed facts: each VOID line names the scan it cancels with that scan's type, station and
  time (`cancels E04417 (the DELIVERED scan at LVO3, 2026-10-03 14:20)`), and each CORRECT line names
  its target scan and the old and new value (`corrects E04417 (the HOLD scan of 2026-10-03 11:58):
  type HOLD -> SORT`). The latest remaining scan and the status are not stated.
- **stress** (`log`, `table` or `json`): every line of `events` in listed order (15-40 lines,
  lookalike parcels included), codes only plus a station directory, timestamps in one of: ISO
  (`2026-10-03T14:20`), `2026-10-03 14:20`, `Oct 3, 2026 2:20 PM`, or per line a mix of ISO and
  `3 Oct 2026 2:20 PM`. VOID and CORRECT lines show only `ref=<id>` and `set <field>=<value>`.

## Knobs and traps

`meta.traps` lists the traps whose naive reader (one mistake, everything else right) changes at
least one asked answer in that rendering; `meta.control` is true exactly when none does. A control
carries `shape:<trap>` tags for the mechanisms present without effect (VOID or CORRECT lines; in
stress always out-of-order lines and lookalike parcels).

| Trap | Naive reader |
|---|---|
| `void_last_event` | ignores VOID lines |
| `correct_changes_location` | ignores CORRECT lines (location or type corrections) |
| `out_of_order` | orders scans by line position instead of timestamp (stress only; fair lines are sorted) |
| `lookalike_tracking_id` | treats lines of lookalike tracking numbers as this parcel's (stress only; fair omits them) |

Difficulty: `1 + (lines >= 12) + (lines >= 25) + min(2, traps fired)`, capped at 5, where `lines`
is the number of log lines rendered.
