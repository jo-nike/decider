# G25 `gsm_isomorph`: fresh grade-school maths word problems as multiple choice

Domain `reasoning`, category `G25_gsm_isomorph`, default 150 cases (150 worlds, one rendering
each). Generator `src/s1bench/gens/g25_gsm_isomorph.py`, version 2 (v2 raises the difficulty to
GSM8K's: 2-8 arithmetic steps with carried intermediate quantities, unit conversions, fractions,
stacked percentages, remainders, distractor numbers about other entities, and multi-step controls;
the `totals` kind is replaced by `savings` and the trap `irrelevant_detail` is added).

Each world is one fresh word problem in the Decision Index GSM8K style (production rates,
discounts, ages, work rates, nested percentages, saving up) with new numbers and surface text,
posed as a single choice question with numeric options built by the Decision Index distractor
recipe. The family exists to measure the **contamination gap** (Decision Index public score
minus isomorph score). Every case is tagged `isomorph:gsm8k`.

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `kind` | str, one of `rate`, `discount`, `ages`, `work`, `mixture`, `savings` | the problem template; selects which `params` fields exist and which gold formula applies |
| `params` | object | the problem's numbers, per kind below. Every kind has `other` (int >= 0): a distractor number about another entity, 0 when absent |
| `surface.theme` | int | *render only*: index of the wording theme within the kind (for `discount`, the index of the good that is looked at but not bought) |
| `surface.names` | list of 5 str | *render only*: fictional first names |
| `surface.place` | str | *render only*: a Québec place name |
| `surface.shop` | str | *render only*: a fictional shop name |
| `n_options` | int, 4 or 10 | number of options |
| `options` | object, letter -> int | the option values; keys are `A`-`D` when `n_options` is 4 and `A`-`J` when 10. Values are distinct positive integers, and exactly one equals the problem's answer |

### `params` per kind

| Kind | Fields | Problem |
|---|---|---|
| `rate` | `amount` >= 1, `per` >= 1 (minutes), `hours` >= 1, `brk` >= 0 (minutes), `share`: `[num, den]` with 0 <= `num` < `den` (`[0, 1]` when absent), `other` | a machine makes `amount` units every `per` minutes (when `per` is 1: "`amount` per minute") at a steady rate; on one day it runs for `hours` hours (or from a start to an end clock time `hours` apart), minus a stop of `brk` minutes inside that window. When `num` > 0, `num/den` of that day's output is set aside, and the question asks how many units are left; otherwise how many units it makes that day. `other` (when > 0) is the per-`per`-minute output of a different machine that does not count |
| `discount` | `items`: list of `[qty, unit_price]` pairs (1-3 pairs, ints >= 1), `d1` (percent), `d2` (percent, 0 when absent), `paid` (dollars, 0 when absent), `other`, `item_ids`: list of int (*render only*: which goods) | a buyer purchases `qty` of each item at `unit_price` dollars each (tax included); the whole purchase is `d1`% off, and when `d2` > 0 a further `d2`% is taken off the **already reduced** total. When `paid` > 0 the buyer pays `paid` dollars and the question asks for the change; otherwise it asks what the buyer pays. `other` (when > 0) is the price of a good the buyer looks at but does not buy |
| `ages` | `a` >= 1, `mult` >= 1, `gap` (non-zero int, may be negative), `years` (int, may be negative or 0), `ask`: `"c"` or `"sum"`, `anchor` (int >= 0), `other` | person A is `a` years old (when `anchor` > 0 the text instead says A's parent is `anchor` now and was `anchor - a` at A's birth). When `mult` > 1, person B is `mult` times as old as A and person C is `gap` years older than B (younger when `gap` < 0); when `mult` is 1, B does not appear and C is `gap` years older than A. `ask` `"c"` asks C's age `years` years from now (`years` < 0: `-years` years ago; 0: now); `ask` `"sum"` (only with `mult` > 1) asks the sum of B's and C's ages at that time. `other` (when > 0) is the age of a fourth person who is not in the chain |
| `work` | `crew` >= 1, `hours` >= 1, `tasks` >= 1, `new_crew` >= 2, `target` >= 1, `done` (0 <= `done` < `target`), `other` | `crew` workers together complete `tasks` tasks in `hours` hours, every worker at the same rate; the goal is `target` tasks of which `done` are already finished; how many hours do `new_crew` workers need to finish the rest (all `target` when `done` is 0)? `other` (when > 0) is a task count by a different group that does not count toward the goal |
| `mixture` | `rows` >= 1, `per_row` >= 1, `pct` (percent), `sub_pct` (percent, or 100 when absent), `ask`: `"sub"` or `"rest"`, `other` | a population of `rows * per_row` (stated as rows of `per_row`, or as one count when `rows` is 1); `pct`% of it is a part; when `sub_pct` < 100, `sub_pct`% **of that part** is a sub-part (the target group), otherwise the part itself is the target group. `ask` `"sub"` asks the size of the target group, `"rest"` the number of members of the population outside it. `other` (when > 0) is the size of a different population that does not count |
| `savings` | `wage` >= 1, `hours` >= 1, `keep` (percent, 1-100), `prices`: list of 1-3 ints (dollars), `saved` (dollars >= 0), `other` | a person earns `wage` dollars an hour for `hours` hours a week (when `hours` is 1 the text states `wage` as a weekly amount) and saves `keep`% of each week's pay; the person already has `saved` dollars and wants to buy goods costing `prices`; after how many weeks do the savings exactly cover the total? `other` (when > 0) is another person's savings |

## Gold rules

Compute the problem's answer `V` exactly (rational arithmetic; every generated world yields a
positive integer, so no rounding is ever needed):

| Kind | `V` |
|---|---|
| `rate` | `M = 60 * hours - brk`; `made = amount * M / per`; `V = made * (den - num) / den` |
| `discount` | `S = sum(qty * unit_price)`; `after = S * (100 - d1) * (100 - d2) / 10000` (successive discounts multiply); `V = paid - after` when `paid` > 0, else `V = after` |
| `ages` | `b = a * mult`; `c = b + gap`; `V = c + years` when `ask` is `"c"`, `V = b + c + 2 * years` when `"sum"` |
| `work` | `r = tasks / (crew * hours)` (one worker's hourly rate); `V = (target - done) / (new_crew * r)` |
| `mixture` | `W = rows * per_row`; `sub = W * pct * sub_pct / 10000`; `V = sub` when `ask` is `"sub"`, `V = W - sub` when `"rest"` |
| `savings` | `weekly = wage * hours * keep / 100`; `V = (sum(prices) - saved) / weekly` |

`other` and every *render only* field never enter `V`.

### `answer` (choice, always asked; the only question)

Options: the keys of `options`. Gold: the key whose value equals `V`. There is exactly one such
key (values are distinct), so there are no ties. `solve(world)` returns `{"answer": <letter>}`.

## Renderings

One rendering per world, regime **stress** only (`FamilySpec.regimes = ("stress",)`): the state
gives the raw numbers of the problem and nothing precomputed (no running time, unit rate,
subtotal, sale price, intermediate age, part size, weekly saving or remaining amount), and no
reading rule, verdict or hint about which numbers matter. Problems are short, far under the
token limits.

- Question id `answer`; type `choice`; instructions exactly
  `Choose the numeric answer to the problem in state. Do not provide reasoning.`; criteria map each
  option letter to its value as a decimal string (`{"A": "132", "B": "264", ...}`).
- Even world indices ask a 4-choice question (`A`-`D`), odd ones a 10-choice question (`A`-`J`).
- The text states only the definitions a careful reader needs, in several phrasings each: the
  constant rate ("works at a constant rate", "every planter works at the same pace"), that the
  stop falls inside the running window, that the second discount applies to the reduced total
  ("another 25% off the already reduced total", "an extra 10% off the sale total"), that tax is
  included, that the sub-percentage is of the part ("Of the students who take the bus, 30% ride
  route 7"), and which savings are the buyer's. Fractions appear as words or `num/den`, some
  percentages as "half", "a quarter", "three quarters", running windows as durations or clock
  times ("from 8:00 to 13:00"), and payments as a bill or an amount in cash.
- Distractor numbers (`other` > 0) are attributed to another entity in the same sentence (an
  idle or separate machine, a good put back on the shelf, a neighbour's age, another group's or
  last year's count, another town's population, a friend's savings). Some problems open with one
  number-free narrative sentence.
- Formats: plain prose (about 45%); a JSON object `{"worksheet", "item", "problem"}` (about 20%);
  an email to a tutor whose body holds the problem (about 17%); a `messages` array of student
  turns, the problem in one turn or split into facts and question (about 18%). A `discount` world
  with two or more items is rendered as a markdown order table (qty, item, unit price) with the
  discounts, tax note, distractor and payment below it in 35% of cases. Québec places, fictional
  shops and names.

## Options (informative: the generator's recipe; solve only looks the gold up)

The distractor pool is the Decision Index recipe in this order: `V+1, V-1, V+2, V-2, V+5, V-5,
V+10, V-10, 2V, 10V`, and `V/2` when `V` is even; values that are not positive, equal `V` or repeat
an earlier value are dropped. When the pool has at least `n_options - 1` values, that many are
drawn at random from it; otherwise the whole pool is used and padded with nearby integers
`V+3, V-3, V+4, V-4, ...` (positive, unused). The gold letter is fixed first; the distractors fill
the remaining letters in random order.

## Sampling and balance (informative)

- Gold letter: `balanced_slot("gsm_isomorph", index // 2, n_options, salt="gold4"|"gold10")`, so
  each letter is gold equally often within each option count (Clef's sorted order is the letter
  order).
- Kind: `balanced_slot(..., index, 6, salt="kind")`, each kind one world in six.
- Control: `balanced_slot(..., index, 3, salt="control") == 0`, one world in three. Draws repeat
  until `V` is a positive integer, the solution takes 2-8 steps and the world fires a trap exactly
  when it is not a control. Controls are still multi-step but carry no trap construct: `rate` with
  `per` 1, a break, 2-7 hours and no share; `discount` with 2-3 items, one percentage, no payment;
  `ages` with `mult` 2-4 and `years` 0; `work` with `crew` 1 and nothing done; `mixture` with
  `sub_pct` 100 and `ask` `"sub"` (mostly in rows); `savings` with a weekly wage and nothing saved.
  Controls never have a distractor (`other` 0).
- Trap worlds: `rate` `per` 2-12, `amount` 5-90, `hours` 1-7, a break of 10-45 minutes (60%), a
  share from {1/2, 1/3, 2/3, 1/4, 3/4, 1/5, 2/5, 3/5, 1/6, 1/8, 1/10, 3/10} (70%), at most 6,000
  made; `discount` 1-3 items, `d1` from {10, 15, 20, 25, 30, 40, 50}, a stacked `d2` (60%) only from
  pairs where `S` must be a multiple of at most 25, a payment (50%) by one of the two smallest of
  $20, $50, $100 and the next hundreds above `after` (never exactly `2 * after`); `ages` `a` 4-16,
  `mult` 2-4 (80%) or 1, `gap` -9..14, `years` +-2..12 (80%), an anchor parent 22-38 at birth (40%);
  `work` per-worker rate in halves 1-8, `crew` 1-6, `hours` 2-6, `new_crew` 2-9 (not `crew`),
  `V` 2-12, something done (60%); `mixture` population 40-3000, `pct` and `sub_pct` from
  {10, 20, 25, 30, 40, 50, 60, 75, 80} (`sub_pct` 75% of the time), `ask` `"rest"` 40%; `savings`
  hourly (70%) 12-25 $/h for 3-25 h or weekly 20-150, `keep` from {100, 90, 80, 75, 60, 50, 40, 25},
  weekly saving 10-400, `V` 3-20, something saved (60%). A distractor appears in about 30-35% of
  trap worlds.

## Knobs and traps

`meta.traps` lists each trap whose naive reader gives a value different from `V`, in the order
`multi_step`, `unit_rate`, `percent_of_percent`, `irrelevant_detail`; `meta.control` is true
exactly when none does (then `traps` is `[]` and the case carries `shape:<trap>`: `unit_rate` for
rate and work, `percent_of_percent` for discount and mixture, `multi_step` for ages and savings).

| Trap | Naive reader's value |
|---|---|
| `multi_step` | stops one step early: `rate` `made` (when `num` > 0); `discount` `after` (when `paid` > 0); `ages` the value at `years` = 0 (when `years` != 0); `work` `target / (new_crew * r)` (when `done` > 0); `mixture` `sub` (when `ask` is `"rest"`), else `W * pct / 100` (when `sub_pct` < 100); `savings` `sum(prices) / weekly` (when `saved` > 0) |
| `unit_rate` | uses a group or period total as a unit rate: `rate` `V` with `per` replaced by 1 (when `per` > 1); `work` `(target - done) / (new_crew * tasks / hours)` (the crew's hourly output as one worker's, when `crew` > 1); `savings` `(sum(prices) - saved) / (wage * keep / 100)` (the hourly wage as the weekly pay, when `hours` > 1) |
| `percent_of_percent` | `discount` adds the percentages: `S * (100 - d1 - d2) / 100`, then `paid` minus that when `paid` > 0 (when `d2` > 0); `mixture` applies the inner percentage to the whole: `sub` replaced by `W * sub_pct / 100` (when `sub_pct` < 100) |
| `irrelevant_detail` | uses the distractor (when `other` > 0): `rate` `V` with `amount` replaced by `other`; `discount` `V` with `S` replaced by `S + other`; `ages` `V` with `a` replaced by `other`; `work` `(target - done - other) / (new_crew * r)`; `mixture` `V` with `W` replaced by `other`; `savings` `(sum(prices) - saved - other) / weekly` |

Steps (the arithmetic operations of the intended solution): `rate` `1 + (brk > 0) + 1 + (per > 1)
+ 2 * (num > 0)`; `discount` `(items with qty > 1) + (len(items) - 1) + 1 + (d2 > 0) + (paid > 0)`;
`ages` `(anchor > 0) + (mult > 1) + 1 + (ask is sum) + (years != 0) * (1 + (ask is sum))`; `work`
`3 + (crew > 1) + (done > 0)`; `mixture` `(rows > 1) + 1 + (sub_pct < 100) + (ask is rest)`;
`savings` `(len(prices) - 1) + (hours > 1) + (keep < 100) + (saved > 0) + 1`. Every world takes
2-8 steps; about three quarters take 3-5.

Difficulty: `1 + (traps fired) + (steps >= 4) + (10 options)`, capped at 5. Tags:
`isomorph:gsm8k`, `kind:<kind>`, and `shape:<trap>` on controls.
