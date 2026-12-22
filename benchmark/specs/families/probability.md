# G23 `probability`: Bayes and base rates, comparing rates, percent versus points, expected value

Domain `reasoning`, category `G23_probability`, default 150 cases (75 worlds, each rendered fair
then stress). Generator `src/s1bench/gens/g23_probability.py`, version 1.

Each world is one of four kinds, chosen per world:

- **`bayes`**: a screen (a fraud model, an X-ray scanner, an alarm, a filter) with a base rate, a
  sensitivity and a false-positive rate. Either a noul asks whether the chance that a flagged item
  really has the condition (the posterior) clears a threshold, or a choice asks at which of 2-3
  sites that chance is highest.
- **`rates`**: 2-4 groups (depots or carriers) with an event count out of a total; a choice asks
  for the group with the highest or lowest rate, and/or a noul compares two groups.
- **`points`**: a percentage moved from one value to another; 1-2 nouls ask whether it rose (or
  fell) by more than / at least a threshold, measured in percentage points or in percent
  (relative change).
- **`ev`**: 2-3 options, each a list of outcomes with probabilities and dollar amounts (revenue or
  cost); a choice asks for the best expected value, and/or a noul compares two options.

All arithmetic is exact (rational numbers). No rounding is ever applied to a gold computation.

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

### Common fields

| Field | Type | Meaning |
|---|---|---|
| `kind` | `"bayes"` \| `"rates"` \| `"points"` \| `"ev"` | the kind of world |
| `questions` | list of 1-2 objects | the questions asked, in order; each has `id` (str) and `type` (`"noul"` or `"choice"`) plus kind-specific fields below. `solve` answers exactly these ids |
| `network` | str | *render only*: fictional network name |
| `q_style` | int 0-2 | *render only*: question wording template |
| `theme` | int | *render only* (bayes, rates, ev): vocabulary index |

Probabilities and percentages are integers in **basis points** (`_bp`): 1 bp = 1/10,000, so
`9950` = 99.5% = 0.995 and `5` = 0.05%.

### `bayes`

| Field | Type | Meaning |
|---|---|---|
| `population` | int, a power of 10 from 1,000 to 1,000,000 | *render only*: base of the natural frequencies in the fair rendering |
| `screens` | list of 1-3 objects | one per site |
| `screens[i].key` | str | option id of the site (the choice criteria keys); for a single screen, just a site slug |
| `screens[i].name` | str | *render only*: site label |
| `screens[i].base_bp` | int, 5..5000 | base rate: share of items that have the condition |
| `screens[i].sens_bp` | int, 6000..9990 | sensitivity: share of items with the condition that the screen flags |
| `screens[i].fpr_bp` | int, 10..1500 | false-positive rate: share of items without the condition that the screen flags |

Questions (exactly one per bayes world):

- `{"id": "odds", "type": "noul", "threshold_bp": int, "strict": bool}`: asked when `screens` has
  one entry. `threshold_bp` is one of 1000, 2000, 2500, 3000, 4000, 5000, 7500. When
  `threshold_bp == 5000` and `strict` is true the question reads "more likely than not";
  otherwise the state carries a policy ("at least T%" when `strict` is false, "above T%" when
  true).
- `{"id": "site", "type": "choice"}`: asked when `screens` has 2 or 3 entries; options are the
  screens' `key`s.

### `rates`

| Field | Type | Meaning |
|---|---|---|
| `groups` | list of 2-4 objects | |
| `groups[i].key` | str | option id (choice criteria key); also referenced by the noul |
| `groups[i].name` | str | *render only*: label |
| `groups[i].events` | int >= 1 | event count (damaged parcels, late deliveries, ...) |
| `groups[i].total` | int, one of 200 .. 12,500 | the denominator (parcels handled, deliveries, ...); always >= `events` |
| `group_kind` | `"depot"` \| `"carrier"` | *render only* |
| `period` | int | *render only*: reporting period index |

Questions (one or both, in either order):

- `{"id": "rate", "type": "choice", "goal": "highest" | "lowest"}`; options are all groups' keys.
- `{"id": "compare", "type": "noul", "a": key, "b": key}` with `a != b`.

### `points`

| Field | Type | Meaning |
|---|---|---|
| `from_bp` | int, 400..9050 | the percentage in the earlier period, in bp (`2000` = 20%) |
| `to_bp` | int, 100..9900, != `from_bp` | the percentage in the later period |
| `metric`, `periods`, `site` | int, int, str | *render only* |

Questions (1 or 2, ids `shift` then `growth`), each
`{"id": "shift" | "growth", "type": "noul", "measure": "pp" | "pct", "direction": "up" | "down",
"threshold_x100": int, "inclusive": bool}`:

- `measure` `"pp"`: the threshold is in percentage points; `"pct"`: in percent of the starting
  value (relative change).
- `threshold_x100`: the threshold in **hundredths** of the measure's unit (`550` = 5.5 percentage
  points or 5.5%).
- `direction`: `"up"` asks "rise by", `"down"` asks "fall by". (The generator always asks in the
  direction the value actually moved, but the rule below handles either.)
- `inclusive`: true reads "at least" (boundary included), false reads "more than" (excluded).

### `ev`

| Field | Type | Meaning |
|---|---|---|
| `frame` | `"gain"` \| `"cost"` | amounts are revenue (higher is better) or costs (lower is better) |
| `options` | list of 2-3 objects | |
| `options[i].key` | str | option id (choice criteria key); also referenced by the noul |
| `options[i].name` | str | *render only* |
| `options[i].outcomes` | list of 1-3 `{"p_bp": int, "value": int}` | probability in bp (multiples of 500; they sum to 10,000 per option) and amount in whole dollars (>= 0) |
| `place` | str | *render only* |

Questions (one or both, in either order):

- `{"id": "pick", "type": "choice"}`; options are all options' keys.
- `{"id": "edge", "type": "noul", "a": key, "b": key}` with `a != b`.

## Gold rules

Write `b = base_bp / 10000`, `s = sens_bp / 10000`, `f = fpr_bp / 10000`, all exact fractions.

### `bayes`

`posterior(screen) = b*s / (b*s + (1 - b)*f)` (exact; the denominator is never 0).

- `odds` (noul): with `t = threshold_bp / 10000` and the single screen,
  `strict` true -> `posterior > t`; `strict` false -> `posterior >= t`.
  So a posterior of exactly 1/2 is **not** "more likely than not" (`false`), but it does meet an
  "at least 50%" policy (`true`).
- `site` (choice): the `key` of the screen with the largest posterior. Tie-break (never generated):
  among tied screens, the key that sorts first (Python string order, code points).

### `rates`

`rate(group) = events / total` (exact).

- `rate` (choice): `goal` `"highest"` -> key of the group with the largest rate; `"lowest"` -> the
  smallest. Tie-break (never generated): the tied key that sorts first.
- `compare` (noul): `true` iff `rate(a) > rate(b)` (strict; equal rates give `false`).

### `points`

- Signed changes: `pp = to_bp - from_bp` (hundredths of a percentage point) and
  `pct = (to_bp - from_bp) * 10000 / from_bp` (hundredths of a percent, exact fraction).
- The question's value `v` is `pp` or `pct` by `measure`, negated when `direction` is `"down"`
  (so a fall counts as a positive amount for a "fall by" question, and a move in the other
  direction is negative).
- Gold: `inclusive` true -> `v >= threshold_x100`; false -> `v > threshold_x100`.

Example: 40% -> 46%: `pp = 600` (6 points), `pct = 1500` (15%). "Rise by more than 5 percentage
points" (`pp`, 500, exclusive) is `true`; "rise by more than 20%" (`pct`, 2000) is `false`;
"rise by at least 6 percentage points" (`pp`, 600, inclusive) is `true`; "more than 6" is `false`.

### `ev`

`EV(option) = sum(p_bp / 10000 * value)` over its outcomes (exact).

- `pick` (choice): `frame` `"gain"` -> key with the largest EV; `"cost"` -> the smallest.
  Tie-break (never generated): the tied key that sorts first.
- `edge` (noul): `"gain"` -> `EV(a) > EV(b)`; `"cost"` -> `EV(a) < EV(b)`. Strict: equal EVs give
  `false`.

`solve(world)` returns `{question id: answer}` for every entry of `questions`: a bool for a noul,
an option key (str) for a choice.

## Renderings

Both renderings of a world ask the same questions with identical ids, instructions and option
ids. Choice criteria are written sorted by key. Every state states the rule the gold needs:

- bayes: "assume the stated rates hold exactly; the chance that a flagged item has the condition is
  the share of flagged items that have it", plus either "'more likely than not' means above 50%;
  exactly 50% is not" or the policy with its inclusive/exclusive wording;
- rates: "the rate is events divided by the total for that group";
- points: the conventions ("by N percentage points" = new minus old; "by N%" = relative to the old
  value; "more than" excludes the boundary, "at least" includes it);
- ev: "compare by expected value/cost only: sum of probability times amount; outcomes cover 100%".

**fair** (`prose`, `json` or `table`): derived facts precomputed, the decision itself not stated.

- bayes: natural frequencies per `population` items for each site: how many have the condition,
  how many of those are flagged, how many others are flagged, total flagged (e.g. "Of every
  10,000 parcels, 10 are fraudulent and the other 9,990 are legitimate ... 9.9 of the 10 ... 199.8
  of the 9,990 ... So per 10,000 parcels, 209.7 are flagged"). Decimals are exact.
- rates: each group's rate as a percentage (exact when it terminates, else "about x.xx%").
- points: the change in points ("up 6 percentage points") and the relative change ("a relative
  increase of 15%").
- ev: each option's expected value or cost in dollars and cents (prose adds the per-outcome terms).

**stress** (`prose`, `json`, `log`, `email` or `table`): raw values only.

- bayes: base rate as a percentage or "1 in N"; sensitivity as "x%" or "misses y% of cases"; the
  false-positive rate either directly or as "specificity (100 - f)%".
- rates: counts only; some groups give events and "without incident" instead of the total
  (total = events + without incident).
- points: the two percentages only.
- ev: the raw outcome probabilities and amounts.

## Knobs and traps

`meta.traps` lists the kind's trap when its naive reader gets at least one question of the world
wrong; `meta.control` is true exactly when it does not (then the tag `shape:<trap>` is added).
The cue each naive reader uses is present in both renderings, so a world's traps are the same in
fair and stress.

| Trap | Kind | Naive reader |
|---|---|---|
| `base_rate_neglect` | bayes | `odds`: compares the sensitivity (not the posterior) with the threshold; `site`: picks the screen with the highest sensitivity (ties by lowest false-positive rate) |
| `relative_vs_absolute` | rates | compares raw event counts instead of rates |
| `percent_vs_points` | points | evaluates the question with the other measure (percent for points, points for percent) |
| `headline_payoff` | ev | judges options by their single best amount (largest revenue / smallest cost), ignoring probabilities; added to the brief's three, since expected value has no natural percent or base-rate trap |

Sampling (informative): `balanced_slot` fixes, per world index, the kind (4 slots), a bait flag
(trap wanted in 3 of 5), the truth of each noul id (`truth_a` for the first noul, `truth_b` for
`growth`), the choice gold's sorted rank (`pos % k`), the number of options, and a near-miss flag.
The scenario is then drawn to match: bayes picks the base rate from a list of round values on the
required side of the threshold (the near-miss flag takes the closest, which can hit the posterior
exactly at the threshold); rates and ev resample counts or outcomes until the naive reader agrees
or disagrees as the bait flag asks; points picks a threshold near the value on the required side
(the near-miss flag sometimes sets it exactly at the value, with `inclusive` equal to the wanted
truth). Option keys are assigned after the gold is known, so the gold lands at the slotted rank
of Clef's sorted option order.

Difficulty: `1 + (stress) + (near miss) + 2 * (trap fires)`, capped at 5. Near miss: bayes
posterior within 20% (relative) of the threshold; points value within 1 unit of the threshold;
choice or comparison worlds whose top two (or bottom two) values are within 12.5% of each other.
