# G08 `carrier_pick`: carrier selection with per-quote feasibility

Domain `transportation`, category `G08_carrier_pick`, default 180 cases (90 worlds, each rendered
`fair` then `stress`). Generator: `src/s1bench/gens/g08_carrier_pick.py`, version 1.

One world is one shipment with requirements (a deadline in calendar days, an all-in budget, and
which of three services it needs) and 3 to 6 carrier quotes (base rate, fuel surcharge, transit
days, and each service as offered, not offered or "on request"). The model answers, for every
carrier, whether it meets every requirement, and which qualifying carrier is cheapest.

This document is enough to implement `solve(world) -> dict` without the generator code.

## World schema

Money is in **whole Canadian dollars** (integers). Durations are whole **calendar days**. Every
field below is present in every world.

| Field | Type | Meaning, range |
|---|---|---|
| `shipment.ref` | str | Load reference (`PO-48213`). Rendering only. |
| `shipment.shipper` | str | Fictional shipper name. Rendering only. |
| `shipment.origin`, `shipment.destination` | str | Québec towns, distinct. Rendering only. |
| `shipment.commodity` | str | What is shipped. Rendering only (it never decides a requirement; `needs` does). |
| `shipment.pickup` | str | Pickup date, ISO `YYYY-MM-DD`, 2026-01-01 to 2027-12-01. Rendering only (dates in renderings are `pickup + days`). |
| `shipment.deadline_days` | int | 2 to 10. Delivery must happen at most this many calendar days after pickup. |
| `shipment.budget` | int | All-in budget, about 630 to 6,820 dollars. |
| `shipment.needs` | object | `{"hazmat": bool, "liftgate": bool, "temp": bool}`: which services the load requires. At least one is `true`. `temp` means temperature control (a reefer). |
| `carriers` | list | 3 to 6 quotes, in the order they are rendered. |
| `carriers[].id` | str | Option id, lowercase ASCII, unique, never `none`. |
| `carriers[].name` | str | Fictional carrier name (`Fret Cabot`). Rendering only. |
| `carriers[].base` | int | Base rate (linehaul), a multiple of 25, at least 25. |
| `carriers[].fuel_pct` | int | Fuel surcharge percent, one of 4, 8, 12, 16, 20, 24. Informational: `fuel` already equals `base * fuel_pct / 100` exactly. |
| `carriers[].fuel` | int | Fuel surcharge in dollars. |
| `carriers[].transit_days` | int | 1 to 14: delivery is this many calendar days after pickup. |
| `carriers[].caps` | object | `{"hazmat": s, "liftgate": s, "temp": s}`, each `s` one of `"yes"`, `"no"`, `"on_request"`. |
| `carriers[].valid_days` | int | Quote validity in days. Distractor; never affects an answer. |
| `carriers[].extra` | str | An irrelevant service note. Distractor; never affects an answer. |
| `style` | object | Rendering choices (template indices, question order, where `none` is written). Never affects an answer. |

## Definitions

- **All-in price** of a carrier: `total = base + fuel`.
- **Within budget**: `total <= budget` (**inclusive**: a total exactly equal to the budget is within
  budget).
- **On time**: `transit_days <= deadline_days` (**inclusive**: delivering on the deadline day is on
  time).
- **Service confirmed**: for each service `k` with `needs[k] == true`, the carrier's `caps[k]` must
  be exactly `"yes"`. `"on_request"` does **not** count, and neither does `"no"`. Services the load
  does not need are ignored whatever their value.
- A carrier **qualifies** when it is within budget, on time, and confirms every needed service.

## Questions and gold rules

The questions are `ok_<id>` for every carrier and `best`. There is nothing else to read: the set of
questions is fully determined by `carriers`.

### `ok_<id>` (noul), one per carrier

The question id is the literal prefix `ok_` followed by the carrier's `id` (`ok_cabot`). Gold
`true` iff that carrier qualifies.

### `best` (choice)

Options: every `carriers[].id`, plus `none`.

- If no carrier qualifies, the gold is `none`.
- Otherwise the gold is the qualifying carrier with the smallest `total`.
- Tie-break on equal `total`: the smaller `transit_days`; then the `id` that sorts first (plain
  string comparison). The generator never produces a tie on `total` among any carriers, but the
  rule is stated in every rendering.
- Carriers that do not qualify are ignored however cheap they are.

The case carries one constraint per carrier, `best = <id>` implies `ok_<id> = true`, which the gold
always satisfies.

## Renderings

Both renderings of a world ask the same questions with the same ids, instructions, option ids and
option descriptions; only the state differs. Every state states the rules in one of four phrasings:
all-in = base plus fuel, at or below budget (an exact match passes), delivery on or before the
deadline (the deadline day counts), required services must be confirmed (`on request`, `subject to
availability` and `to be confirmed` do not count), cheapest qualifying wins, ties by transit days
then by id.

- Question instructions: `ok_<id>` asks whether the named carrier (by display name) meets every
  requirement, three phrasings; `best` asks for the cheapest carrier that meets every requirement,
  `none` if none qualifies, three phrasings. The `best` options are described by the carrier's
  display name; `none` by a short "no carrier qualifies" text. `best` is asked first in about 40% of
  worlds, otherwise last.
- **fair** (format `json`, `table` or `prose`): the shipment (lane, commodity, pickup date, deadline
  as "N days after pickup (date)", budget "all-in", the required and the not-required services) and
  per quote the precomputed all-in price, a budget check (`$140 under budget`, `exactly at budget
  ($0 margin)`, `$35 over budget`), transit days, a deadline check (`1 day to spare`, `2 days
  late`), and each service as `yes`, `no` or `on request`. The base rate and fuel are not shown
  separately. The decision (qualifies or not) is never stated.
- **stress** (format `email`, `json`, `table` or `log`): the raw quotes: base rate, the fuel
  surcharge either as dollars or as a percent of base, an estimated delivery **date** (pickup date
  plus `transit_days`), and services in free prose ("TDG-certified drivers", "dry van only",
  "liftgate on request", "reefer to be confirmed at booking") mixed with an irrelevant note; the
  shipment gives a pickup date and a deliver-by date (pickup plus `deadline_days`), the budget
  "including fuel", and the needs in prose. Dates are ISO, `Sat Dec 19, 2026` or `19 December 2026`;
  money is `$2,310`, `2 310 $` or `CAD 2,310.00`. The model must add the fuel, compare dates and
  read the prose.

## Knobs, traps and balance

Labels are fixed first with `balanced_slot` (one salt per attribute) and the quotes are built
around them: the number of carriers (3 to 6), whether `best` is `none` (about one world in six),
how many carriers qualify (when not `none`, the gold carrier plus 0 to n-1 others, uniform), and
the gold's position in Clef's sorted option order (uniform over the n+1 positions; ids are drawn
from a pool that sorts before `none` and one that sorts after it). A scenario slot (3 of 8 control,
1 cheapest-infeasible, 2 surcharge, 1 on-request, 1 budget-boundary) shapes the prices and failure
reasons; prices and services are redrawn (labels unchanged) until the scenario's trap fires, or for
a control until none fires.

Trap ids (`meta.traps`), each defined by a naive reader whose answers differ from the gold on at
least one question:

- `cheapest_infeasible`: the carrier with the lowest all-in price overall does not qualify (always
  true when `best` is `none`).
- `surcharge_changes_ranking`: ignoring the fuel surcharge (budget check and ranking on `base`)
  changes some answer. **Stress only**: fair shows only fuel-inclusive totals.
- `available_on_request`: treating `on_request` as confirmed changes some answer.
- `budget_boundary`: reading the budget as strict (`total < budget`) changes some answer, that is a
  carrier priced exactly at the budget otherwise qualifies.

`meta.control` is true exactly when no trap fires in that rendering (about 35% of cases); a control
gets the tag `shape:surcharge_changes_ranking` when the trap fires only in the stress rendering of
the world, and `shape:available_on_request` when some quote lists a service as on request. Generated
worlds never have `transit_days == deadline_days`. Difficulty: 1 (fair) or 2 (stress), plus one per
trap, plus one for stress worlds with 5 or more carriers, capped at 5.
