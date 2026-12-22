# G09 `decision_list`: first-match policy precedence

Domain `core_skills`, category `G09_decision_list`, generator `decision_list@1`, default count 150
cases (75 worlds, each rendered fair then stress).

A world is a policy: an ordered list of 3-15 numbered rules (conditions -> outcome) applied to
one case record. Rules may carry a dated amendment, and a rule may say "notwithstanding Rule k".
The gold is the outcome of the first rule, in evaluation order, whose conditions all hold. This
document is complete: `solve(world)` can be written from it alone.

## World schema

The world is a JSON object. All dates are ISO strings `YYYY-MM-DD`; all numbers are integers.

| Field | Type | Meaning |
|---|---|---|
| `theme` | string | One of `returns`, `claims`, `permits`, `disputes`, `fares`. Vocabulary only; never affects the gold. |
| `case_date` | date | The date the case was submitted (filed, reviewed, opened, received). Every day count and every amendment check is judged against it. Range 2026-01-05 to 2026-12-11. |
| `record` | object | The case record, below. |
| `outcomes` | list of strings | The outcome ids, sorted ascending, 3-6 entries. Every rule outcome, amendment outcome and `default` is one of them. They are the options of the `result` question. |
| `default` | string | The outcome when no rule matches. |
| `rules` | list of rule objects | The policy in listed order, 3-15 entries. |
| `ask_rule` | integer or null | When not null, the rule number asked about by the `decider` question. |
| `surface` | object | `{"seed": int}`. Rendering only (organisation name, phrasings); ignore it. |

### `record`

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Case id such as `RMA-20844`. Rendering only. |
| `category` | string | One snake_case category, e.g. `in_store`. |
| `flags` | object string -> bool | Exactly 3 boolean facts, e.g. `{"opened": true, "member": false, "receipt": true}`. At least one is true and one is false. |
| `numbers` | object string -> `{"value": int, "parts": [int, ...]}` | 1 or 2 numeric facts. `value` (>= 1) is the authoritative quantity; `parts` are 1-5 positive integers that sum to `value` (stress renderings show only the parts). |
| `dates` | object string -> date | Exactly 2 event dates, each on or before `case_date`. |

### Rule object

| Field | Type | Meaning |
|---|---|---|
| `no` | int | Rule number. Rules are numbered 1..n in listed order, so `rules[i]["no"] == i + 1`. |
| `when` | list of atoms | 1-4 conditions, all of which must hold (logical AND). Never empty. |
| `then` | string | The rule's outcome. |
| `overrides` | int or null | When not null, the rule reads "Notwithstanding Rule `overrides`". The target is always a lower-numbered rule and is never itself an override rule. |
| `amendment` | object or null | `{"effective": date, "when": [atoms], "then": string}`: a replacement text for the rule. |

### Atoms

Each atom is a JSON object with a `kind`. Within one `when` list each field appears at most once.

| `kind` | Other fields | Holds when |
|---|---|---|
| `category` | `op`: `in` or `not_in`; `values`: 1-2 category strings | `in`: `record.category` is in `values`. `not_in`: it is not. |
| `flag` | `field`: a key of `record.flags`; `value`: bool | `record.flags[field] == value`. (`value: false` is a negated condition such as "the item has not been opened".) |
| `number` | `field`: a key of `record.numbers`; `op`; `value`: int | `record.numbers[field].value <op> value`. |
| `days` | `field`: a key of `record.dates`; `op`; `value`: int | `days_since(field) <op> value`. |

`op` is one of `>=`, `>`, `<=`, `<`, with their exact integer meaning: `>=` and `<=` are
inclusive, `>` and `<` are strict. A threshold equal to the fact (a margin of 0) is common and
deliberate: `<=` holds and `<` does not.

`days_since(field)` is the calendar-day difference `case_date - record.dates[field]` as an integer
(the same day gives 0; no rounding, no time of day).

## Gold rules

1. **Version in force.** For each rule, if it has an `amendment` and
   `amendment.effective <= case_date` (inclusive: an amendment effective on the case date applies),
   the rule's conditions and outcome are `amendment.when` and `amendment.then`; otherwise they are
   the rule's own `when` and `then`. An amendment never changes `no` or `overrides`.
2. **Evaluation order.** Start from the rules whose `overrides` is null, in listed order. Then take
   each override rule in listed order and insert it immediately before its target's current
   position. (If two override rules named the same target, the one listed first would end up
   first, directly followed by the other and then the target. Generated worlds never do this.)
   An override only jumps ahead of its own target; a rule that precedes the target in evaluation
   order still precedes the override.
3. **First match.** Walk the evaluation order; the deciding rule is the first rule whose in-force
   conditions all hold. Specificity, listed position of later rules and outcome are irrelevant.
4. **Default.** If no rule matches, there is no deciding rule and the outcome is `default`.

### Questions

| Id | Type | When asked | Options | Gold |
|---|---|---|---|---|
| `result` | choice | always | the ids in `outcomes` (descriptions are fixed per theme) | the deciding rule's in-force outcome, or `default` if none matches |
| `decider` | noul | when `ask_rule` is not null | `true` / `false` | `true` iff a rule decides and its `no == ask_rule`; `false` when another rule or the default decides |

A case asking `decider` carries the constraint `decider = true -> result = <in-force outcome of
rule ask_rule>`.

## Construction and balance (informative)

- `index % 3 != 0` asks `decider`; among those, `index % 6 in {1, 4}` targets `true` (the asked
  rule is the decider), the rest target `false` (the asked rule is the rule a naive reader would
  pick when a trap fires, otherwise any other rule). Noul gold is true 50% of the time.
- The `result` gold is placed at sorted position `floor(frac * k)` of the k outcomes, where
  `frac = (index * 0.6180339887...) mod 1`, a low-discrepancy sequence, so gold ranks are spread
  evenly over Clef's sorted option order.
- `(index + index // 8) % 8` picks a pattern: 0 and 4 control, 1 later more specific rule, 2 pending amendment,
  3 negated condition, 5 distractor rule, 6 override, 7 two traps combined.

### Traps (computed, not just intended)

Every world is also evaluated by one naive reader per trap. A trap is recorded in `meta.traps`
only when its reader reaches an outcome different from the gold; `meta.control` is true exactly
when no trap fires (the plain first-match reading is right). Construction retries until the
pattern's intended trap fires, or, for controls, until none does.

| Trap | Naive reader |
|---|---|
| `later_more_specific_rule` | picks a matching rule evaluated after the decider with more conditions than the decider |
| `amendment_not_yet_effective` | applies every amendment regardless of its effective date |
| `negated_condition` | drops negations (`not_in` read as `in`, flag `value: false` read as `true`) |
| `distractor_rule` | takes the last matching rule in listed order, or reads in listed order ignoring overrides |

Controls still carry trap-shaped features that do not change the answer: a later more specific
rule with the same outcome, an amendment already in force, a pending amendment to a rule that
would not match, or an override whose conditions fail. About 25% of worlds are controls; some
controls are decided by the default.

Difficulty: control 1 (decider is Rule 1 or 2 in a list of at most 5) or 2; one trap 3; two or
more 4; stress adds 1 (at most 5).

## Renderings

Both regimes state the precedence policy in full (first match; "Notwithstanding Rule k" checked
immediately before Rule k; amendments replace conditions and outcome for cases on or after the
effective date; day counts run from the event date to the case date; the default outcome), list
the rules as "Rule n", and ask the same questions with the same ids, instructions and options.
Outcomes appear in rules as their option id in backticks.

- **fair**: the record shows precomputed facts: `days since <event>: N` for each date and each
  number's total (`order total: $321`). Each amendment is listed with its effective date and a
  precomputed status ("In effect for this return request: no (takes effect 5 days after ...)").
  At most 2 questions, at most 6 options, about 1,300 Clef tokens at most.
- **stress**: raw values only: the event dates and the case date (ISO, `April 3, 2026`,
  `3 April 2026` or `2026/04/03`), each number as its parts ("line items (together the order
  total): $231, $44, $46"), amendments in a separate chronological amendment log without status,
  and day thresholds that are multiples of 7 (at least 14) sometimes written in weeks.
- Formats: prose list, JSON (`{"policy": {...}, "<entity>": {...}}`), markdown tables, or a log of
  record lines. Five themes (returns desk, freight damage claims, building permits, card disputes,
  fare refunds) with fictional Québec organisations, plus irrelevant record fields (channel, agent,
  terminal, branch).
- Knobs: rule count 3-15, conditions per rule 1-4, outcome count 3-6, boundary thresholds
  (about 15% of numeric atoms sit exactly on the fact), amendment lead 1-30 days.
