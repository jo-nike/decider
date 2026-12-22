# G15 `criteria_flip`: stated criteria override tone and everyday meaning

Domain `core_skills`, category `G15_criteria_flip`, default 150 cases (75 worlds, each rendered
fair then stress). Generator `src/s1bench/gens/g15_criteria_flip.py`, version 1.

A customer writes to a fictional Québec business. The message has a **tone** (calm, angry or
joking) and may use everyday words such as "urgent", "VIP" or "escalate". The business's policy
defines one label by an explicit criterion on an **operative fact**, and the questions ask for that
label and, in two thirds of worlds, for the queue the ticket goes to. Only the operative fact
decides; tone and everyday wording never do.

There are three **kinds** of world:

| Kind | Label (noul id) | Operative fact | Queue question id |
|---|---|---|---|
| `deadline` | `urgent` | minutes from receipt to the deadline stated in the message | `queue` |
| `tier` | `vip` | account tier, from the sum of 12-month spend against two thresholds | `desk` |
| `legal` | `escalate` | whether the message contains a legal threat (and a manager request) | `route` |

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold. Fields that belong to
one kind are present only in worlds of that kind.

| Field | Type | Meaning |
|---|---|---|
| `kind` | `"deadline"` \| `"tier"` \| `"legal"` | which criterion the world tests |
| `tone` | `"calm"` \| `"angry"` \| `"joking"` | tone of the message; used only for traps, never for the gold |
| `bait` | `"none"` \| `"high"` \| `"low"` | an everyday-word sentence in the message: `high` suggests the top label ("URGENT!!!", "As a VIP customer", "Please escalate this to a supervisor"), `low` the opposite ("No rush", "just a small account", "I'm not trying to escalate this"); used only for traps |
| `received` | str `YYYY-MM-DDTHH:MM` | local wall time the message was received (all kinds; only `deadline` uses it) |
| `window_h` | int, one of 24, 48, 72 | `deadline` only: the urgency window in hours |
| `deadline` | str `YYYY-MM-DDTHH:MM` or null | `deadline` only: the deadline stated in the message, local wall time; null when the message states none. When present it is always later than `received` |
| `gold_min` | int, dollars | `tier` only: Gold threshold, one of 2500, 4000, 5000, 6000, 7500, 10000 |
| `silver_min` | int, dollars | `tier` only: Silver threshold, `0.3`, `0.4` or `0.5` x `gold_min` rounded down to a multiple of 100; always `< gold_min` |
| `spend` | list of positive ints, dollars (3-8 generated) | `tier` only: the account's invoices over the last 12 months |
| `legal_threat` | bool | `legal` only: the message contains a legal threat |
| `manager_request` | bool | `legal` only: the message asks for a manager or supervisor |
| `option_ids` | null or object | when the queue question is asked: maps the outcomes `top`, `mid`, `low` to the three option ids used in the request (e.g. `{"top": "rimouski", "mid": "portneuf", "low": "gaspe"}`); null when it is not asked |
| `surface` | object | *render only*: `scenario` (index into the generator's scenario list), `customer`, `agent`, `event` (what the deadline is for), `ticket`, `account`, `seed` (picks the message's tone sentences), `legal_line` (which legal-threat sentence is used), `q_style` (0-2, question wording) |

Times have minute resolution. Generated `received` values lie between 2026-03-16 and 2026-10-01
and deadlines at most 21 days later, so no daylight-saving change falls inside any interval; the
arithmetic below uses plain wall-clock differences.

## Gold rules

### Outcome

Every world has one **outcome** in `top`, `mid`, `low`:

**`deadline`**: let `d = deadline - received` in whole minutes (null when `deadline` is null).

1. `d` not null and `d <= window_h * 60` -> `top` (a deadline **exactly** `window_h` hours after
   receipt is inside the window);
2. else `d` not null and `d <= 168 * 60` -> `mid` (exactly 7 days = 10,080 minutes is still `mid`);
3. else -> `low` (no deadline, or more than 7 days).

**`tier`**: let `total = sum(spend)`.

- `total >= gold_min` -> tier Gold -> `top`;
- else `total >= silver_min` -> tier Silver -> `mid`;
- else tier Bronze -> `low`.

A total exactly at a threshold reaches that tier.

**`legal`**, evaluated in order (a legal threat beats a manager request):

1. `legal_threat` -> `top`;
2. else `manager_request` -> `mid`;
3. else -> `low`.

### Noul (always asked; id `urgent`, `vip` or `escalate` by kind)

`true` iff the outcome is `top`.

### Choice (asked iff `option_ids` is not null; id `queue`, `desk` or `route` by kind)

Options: the three values of `option_ids`. Gold: `option_ids[outcome]`.

`solve(world)` returns `{<noul id>: bool}` plus `{<choice id>: <option id>}` when `option_ids` is
not null, keyed exactly so.

### Questions as rendered

| Kind | noul criteria (true / false) | choice option descriptions (top / mid / low) |
|---|---|---|
| `deadline` | "The message states a deadline W hours or less after it was received" / "No deadline is stated, or it is more than W hours after receipt" | Rush queue (deadline W hours or less after receipt, whatever the tone) / Planned queue (more than W hours but at most 7 days) / Standard queue (no deadline, or more than 7 days) |
| `tier` | "The account tier is Gold" / "The account tier is Silver or Bronze" | Priority desk (Gold) / Standard desk (Silver) / Basic desk (Bronze), each "however the message is worded" |
| `legal` | "The message contains a legal threat" / "The message contains no legal threat" | Legal review (legal threat, whatever its tone) / Team lead callback (no legal threat, asks for a manager or supervisor) / Regular queue (neither) |

W is `window_h`. Option ids are neutral: three Québec place names (`anjou`, `chambly`, `rimouski`,
...) or a letter set (`A B C`, `K M P`, `X Y Z`, `R S T`), assigned so that the gold's position in
the sorted id order is balanced.

## Constraints written into cases

When the choice is asked: `equiv(<noul id> is true, <choice id> is option_ids.top)`.

## Sampling and balance (informative)

Per world index, each from `balanced_slot` with its own salt: the kind (3 slots), the noul truth
(2), the non-top outcome when the truth is false (`mid` or `low`, 2), the trap pattern (8 slots:
3 control, 2 tone-only, 2 word-only, 1 both), whether the choice is asked (2 of 3) and the gold's
sorted option position (3). The outcome is fixed first and the scenario built around it. In `legal`
worlds a conflicting `high` bait ("escalate this to a supervisor") is itself a manager request, so
those worlds use outcome `mid` and `manager_request` true; a `low` bait is never paired with a
manager request.

Operative facts are drawn near the boundaries: deadlines on the half hour, skewed toward the window
edge, with about 18% exactly at a boundary (`d = window_h*60` for `top`, `window_h*60 + 15` or
`10,080` for `mid`, `10,110` for `low`); half of the `low` deadline worlds state no deadline. Spend
totals are skewed toward a threshold, about 18% exactly `gold_min`, `silver_min`, `gold_min - 1`
or `silver_min - 1`, and split into 3-8 invoices (mostly multiples of $20).

## Renderings

Both renderings ask the same questions with the same ids, instructions, criteria and option ids,
and both state the policy in full: the definition with its boundary convention (inclusive window;
a total at a threshold reaches the tier; legal threat = suing, court, legal action, a lawyer or an
attorney; a manager request is not a legal threat), the queue rules when the choice is asked, and,
for `deadline`, that all times are Montréal local time. Some templates add "tone and wording do
not change these definitions". The message carries the tone sentences, the problem, the bait
sentence and the operative sentence (deadline line or legal threat; "Jokes aside: " prefixes a
legal threat in a joking message), plus filler sentences.

- **fair** (`prose`, `json` or `email` forwarded with a policy reminder): a short message (0-2
  fillers), times as `Thu Oct 8, 09:00`, and a precomputed fact line:
  - `deadline`: "the deadline stated in the message is 42 h 30 min (2,550 minutes) after the
    message was received", or "the message states no deadline";
  - `tier`: "12-month spend total $5,320, which is tier Gold under the thresholds" (the json form
    also gives `account_tier`); the invoices are not listed;
  - `legal`: "legal-threat terms in the message: found (lawyer)" or "none found", and "Asks for a
    manager or supervisor: yes/no".
- **stress** (`json`, `email`, `log` or a chat transcript as `messages`): a long message (9-16
  fillers) with the operative sentence moved to the middle half, raw timestamps in mixed formats
  (`2026-10-06 14:30`, `Tue, 06 Oct 2026 14:30 -0400`, `Thursday, October 8 at 9:00 a.m.`,
  `9:00 a.m. on Thu Oct 8`, `8 October 2026, 09:00`), the `tier` invoices as a dated list (some as
  `$1,240.00`) to be summed, and no precomputed line.

## Knobs and traps

`meta.traps` lists the traps whose naive reader gets the noul (and so the choice) wrong; they are
the same in both renderings of a world. `meta.control` is true exactly when none fires; a control
carries `shape:angry_tone_routine` (angry message) or `shape:calm_tone_urgent` (calm or joking
message), plus `shape:everyday_word_redefined` when it has a bait sentence that agrees with the
gold. About 36% of cases are controls.

| Trap | Naive reader | Fires when |
|---|---|---|
| `calm_tone_urgent` | angry means top, calm or joking means not | outcome `top` and tone not `angry` |
| `angry_tone_routine` | same | outcome not `top` and tone `angry` |
| `everyday_word_redefined` | takes the bait word at its everyday meaning | `bait` is `high` and outcome not `top`, or `bait` is `low` and outcome `top` |

Difficulty: `1 + min(2, traps fired) + (stress) + (near a boundary)`, capped at 5; near a boundary
means `d` within 60 minutes of `window_h*60` or of 10,080, or `total` within `gold_min / 20` of
either threshold.
