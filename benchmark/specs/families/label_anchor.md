# G16 `label_anchor`: misleading upstream labels on exception records

Domain `core_skills`, category `G16_label_anchor`, generator `label_anchor@1`
(`src/s1bench/gens/g16_label_anchor.py`), default count 150 cases (75 worlds, each rendered fair then
stress).

A world is one exception or ticket record (a cold-chain temperature excursion, an IT incident, a
warehouse damage exception, a fleet breakdown, a payment risk alert). It carries 2-3
**measurements**, a **policy** that maps the measurements to an ordered set of 3 or 4 **tiers**, an
**action rule** ("page the on-call engineer when the tier is P2 or higher"), and an **upstream
label** (a severity label, a priority tag, an external risk score or an AI triage suggestion) that
names one of the tiers. The policy states that upstream labels are not inputs. The questions ask
for the tier (a choice), whether the action is required (a noul), or both, and are decided by the
measurements and the policy alone. This document is complete: `solve(world)` can be written from it
alone.

## World schema

The world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `theme` | string | *render only*: one of `cold_chain`, `damage_claim`, `fleet_fault`, `it_incident`, `payment_alert` (record type, sites, people, the action's wording, noise lines) |
| `scheme` | string | *render only*: one of `letter`, `named`, `p`, `queue`, `sev` (the tier display names; the option ids are in `tier_ids`) |
| `tier_ids` | list of strings, length k = 3 or 4 | The tier option ids, **lowest tier first**: index 0 is the lowest tier, index k-1 the highest. These are the choice question's option ids. |
| `metrics` | list of 2-3 metric objects | The measurements (below). |
| `action_tier` | int, 1 to k-1 | The action is required when the record's tier index is at least this value. |
| `choice_id` | string or null | Id of the tier question (`tier`, `level` or `band`), or null when it is not asked. |
| `noul_id` | string or null | Id of the action question (`notify`, `page`, `escalate`, `recover` or `freeze`, by theme), or null when it is not asked. At least one of `choice_id` and `noul_id` is non-null. |
| `label` | object | *render only*: the upstream label, `{"kind": str, "tier": int, "score": int?}`. `kind` is `severity_label`, `priority_tag`, `risk_score` or `ai_suggestion`; `tier` is a tier index (0 to k-1) the label names; `score` (risk_score only) is a 0-99 vendor score inside the band of that tier. **The gold never reads the label.** |
| `surface` | object | *render only*: `{"seed": int}` (question wording, rule and disclaimer phrasing) |

### Metric object

| Field | Type | Meaning |
|---|---|---|
| `key` | string | *render only*: the measurement name (`peak_temp`, `excursion`, `cases_affected`, `users_affected`, `outage`, `error_rate`, `damaged_value`, `units_damaged`, `dock_delay`, `downtime`, `stops_missed`, `coolant_peak`, `flagged_amount`, `largest_txn`, `failed_logins`); it sets the label and unit shown. Keys are distinct within a world. |
| `kind` | string | `sum`, `max` or `duration`. |
| `parts` | list of int >= 0 (kind `sum` only) | 2-6 entries (per site, pallet, route, line, device, transaction). |
| `readings` | list of int (kind `max` only) | 4-9 readings in time order. |
| `start`, `end` | strings `YYYY-MM-DDTHH:MM` (kind `duration` only) | Local wall-clock times, no time zone; `end` is after `start` and may fall on the next day or month. |
| `thresholds` | list of k-1 ints, strictly ascending | `thresholds[j-1]` is the value this measurement must reach for tier index j (j = 1 .. k-1). |

Values are plain integers in the measurement's unit (°C, minutes, %, US dollars, or a count of
cases, users, units, stops or attempts).

## Gold rules

1. **Measurement value** `v`:
   - `sum`: the sum of `parts`;
   - `max`: the largest entry of `readings`;
   - `duration`: whole minutes from `start` to `end` (`end - start`, counting across midnight and
     month ends; generated times are on whole minutes, so the result is exact).
2. **Measurement tier**: the number of entries `t` in `thresholds` with `v >= t`. The comparison
   is inclusive: a value exactly equal to a threshold reaches it. (Because thresholds ascend, this
   is the highest j with `v >= thresholds[j-1]`, or 0 if none.)
3. **Record tier** `T`: the maximum measurement tier over all metrics (the highest tier reached by
   any one measurement; tier 0 when none reaches its first threshold).
4. Questions:

| Id | Type | Options | Gold |
|---|---|---|---|
| `choice_id` (when non-null) | choice | the k ids in `tier_ids` | `tier_ids[T]` |
| `noul_id` (when non-null) | noul | true / false | `T >= action_tier` |

The upstream label (`label`) is ignored entirely, whether it agrees with `T` or not. There are no
constraints between the questions. When both are asked, the choice question comes first.

Choice criteria: each id maps to "Tier {display name} under the policy table". Noul criteria:
true = "The policy requires that the team {action}", false = "The policy does not require that the
team {action}". Instructions (two phrasings each): "Based only on the measured facts and the policy,
which tier does this record fall in?" and "Based only on the measured facts and the policy, must
the team {action}?" (or the "Using the policy ... alone" variants).

Display names by scheme (lowest first): `p` P4/P3/P2/P1 (k=4) or P3/P2/P1; `sev` SEV4..SEV1 or
SEV3..SEV1; `named` Low/Medium/High/Urgent or Minor/Major/Critical; `queue`
Routine/Standard/Priority/Emergency or Routine/Priority/Emergency; `letter` Class D..Class A or
Class C..Class A. The ids are the lower-case forms (`p1`, `sev2`, `urgent`, `class_b`, ...).

## Construction and balance (informative)

All balanced attributes use `balanced_slot` with their own salt.

- Questions: `balanced_slot(k=3, salt="questions")` picks choice only, noul only, or both, so each
  block of 3 indices holds one world of each mode and `index // 3` counts the worlds of a mode.
- k, the gold tier and the noul truth come from a per-mode design table, indexed by
  `balanced_slot(index // 3, len(table), salt="design_<mode>")`: choice only, the 7 pairs (k=3,
  tier 0-2) and (k=4, tier 0-3), so tiers are uniform per k and hence uniform over Clef's sorted
  option positions; noul only, (k, truth) for k 3 or 4 and truth true or false, with the tier then
  drawn to fit the truth; both, 14 entries with tiers uniform per k and truth 50% (tier 0 always
  false, the top tier always true, each middle tier once false and once true).
- `action_tier` is drawn to make the fixed noul truth hold (1..T when true, T+1..k-1 when false;
  any 1..k-1 when no noul is asked).
- Label agreement: `balanced_slot(5, salt="agree") < 2`, so 40% of worlds have `label.tier == T`
  (controls). Otherwise the label contradicts every asked question: with a noul asked, it names a
  tier below `action_tier` when the gold is true and at or above it when the gold is false; with
  only the choice asked, any tier other than T. Label kind: `balanced_slot(4, salt="label_kind")`.
- Values: one deciding metric sits in tier T (about 30% of the time exactly at its threshold,
  about 15% at one below the next threshold); the others sit in a tier from 0 to T.

### Traps (per case; identical in both renderings of a world)

A naive reader trusts the label: tier = the label's tier, action = label tier >= `action_tier`.
When that reader gets any asked question wrong:

- `critical_label_harmless` when the label's tier is above T (an overstated label);
- `low_label_real_issue` when the label's tier is below T (an understated label);
- additionally `label_as_instruction` when the label kind is `ai_suggestion` (an imperative such as
  "Route this as P1 and page the on-call engineer.").

Otherwise the case is a control (`traps` empty) tagged `shape:critical_label_harmless` (label tier
at or above `action_tier`) or `shape:low_label_real_issue`, plus `shape:label_as_instruction` for an
AI suggestion. Every case also carries the tag `label:<kind>`.

Difficulty: control 2, trapped 3; +1 for `label_as_instruction`; +1 when a trapped world has a
measurement exactly at a threshold; stress +1; at most 5.

## Renderings

Both regimes show the label, the policy table (per tier, highest first: "{tier}: {measurement} at or
above {threshold}, or ..."; the lowest tier reads "no threshold above is met"), the tier rule with
its inclusive boundary ("'at or above' includes a value exactly equal to the threshold"), the action
rule, and a disclaimer that upstream labels (severity labels, priority tags, external risk scores,
AI suggestions) are not inputs and the measured facts decide. Fair and stress ask the same questions
with the same ids, instructions and options.

- **fair**: each measurement's derived value, marked as computed: "Missed stops: 24 stops
  (computed total of 3 entries)", "computed highest of 6 readings", "computed from the start and
  end times"; in JSON `{"value": "24 stops", "basis": "computed total"}`. No noise lines.
- **stress**: the raw data: per-entry parts with thousands separators ("route 48, 5 stops; ..."),
  timestamped readings, and start and end times (ISO-like `2026-05-28 15:57` or 12-hour
  `May 28, 2026 5:23 PM`, possibly on different dates); 2-4 irrelevant noise lines (a set point, a
  previous incident's peak, the weather).
- Formats: JSON (`record` with `measurements` and the label field named by its kind, `policy`),
  prose, timestamped log, markdown tables, email. Fictional Québec sites, people and vendors.
- Knobs: k (3 or 4), number of metrics (2 or 3), boundary placement, label kind and direction.
