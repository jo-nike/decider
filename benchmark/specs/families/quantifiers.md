# G13 `quantifiers`: does a quantified rule trigger over a set of readings?

Domain `core_skills`, category `G13_quantifiers`, default 150 cases (75 worlds, each rendered fair
then stress). Generator `src/s1bench/gens/g13_quantifiers.py`, version 1.

A site has 4-15 named items (cold-room probes, water samples, delivery stops, tires, network
nodes, handheld scanners, conveyor bearings, noise monitors), each with one numeric reading. A
rule compares every reading with one threshold and applies a quantifier to the items that pass:
"raise the alarm if at least 3 probes have a temperature above -15.0 °C". The question is whether
the rule triggers, and in some worlds how many items pass.

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `theme` | str | *render only*: one of `cold_room`, `turbidity`, `late_stops`, `tires`, `latency`, `scanners`, `vibration`, `noise` (vocabulary, unit, value ranges) |
| `site` | str | *render only*: fictional site name |
| `items` | list of 4-15 objects | the items the rule applies to, in rendering order |
| `items[i].name` | str | *render only*: unique item name within the world |
| `items[i].value` | number | the item's reading: an int when `decimals` is 0, otherwise a float with one decimal |
| `decimals` | int, 0 or 1 | *render only*: decimals shown when values are printed |
| `threshold` | number | the threshold, same type and resolution as the values |
| `cmp` | `"gt"` \| `"ge"` \| `"lt"` \| `"le"` | the per-item comparison: `value > threshold`, `>=`, `<`, `<=` |
| `quant` | str | one of `all`, `any`, `none`, `not_all`, `at_least`, `more_than`, `at_most`, `fewer_than`, `exactly` |
| `k` | int or null | the count bound for `at_least`, `more_than`, `at_most`, `fewer_than`, `exactly` (1 <= k <= n-1; at least 2 for `fewer_than`); null for the other four |
| `ask_count` | bool | the `count` question is asked |
| `count_options` | object or null | when `ask_count`: option id -> count (int). 4 or 5 options, ids are single capital letters, counts are distinct consecutive integers within 0..n, and exactly one of them equals the true qualifying count. Null otherwise |
| `q_style` | int 0-2 | *render only*: wording of the `rule` question |
| `rule_style` | int 0-5 | *render only*: wording of the rule sentence |

Values never need rounding: compare them numerically exactly as stored. Several values may equal
the threshold exactly.

## Gold rules

Let `n = len(items)`. An item **qualifies** when its value satisfies `cmp` against `threshold`:

| `cmp` | qualifies iff | a value exactly equal to the threshold |
|---|---|---|
| `gt` | `value > threshold` | does not qualify |
| `ge` | `value >= threshold` | qualifies |
| `lt` | `value < threshold` | does not qualify |
| `le` | `value <= threshold` | qualifies |

Let `c` = the number of qualifying items (0..n).

### `rule` (noul, always asked)

`true` iff the quantifier holds for `c`:

| `quant` | true iff |
|---|---|
| `all` | `c == n` |
| `any` | `c >= 1` |
| `none` | `c == 0` |
| `not_all` | `c < n` |
| `at_least` | `c >= k` |
| `more_than` | `c > k` |
| `at_most` | `c <= k` |
| `fewer_than` | `c < k` |
| `exactly` | `c == k` |

### `count` (choice, asked iff `ask_count`)

Options: the keys of `count_options`. Gold: the option id whose count equals `c` (there is
exactly one).

`solve(world)` returns `{"rule": bool}` plus `"count": <option id>` when `ask_count`, keyed
exactly so.

## Constraints written into cases

When `count` is asked, one constraint per option: `implies(count is <id>, rule is <the rule's
truth value if c were that option's count>)`.

## Sampling and balance (informative)

Labels are fixed first with `balanced_slot` (one salt each): rule truth (2 slots), quantifier (9
slots), whether to aim for a count trap (3 of 4), the threshold-equality mode (none, aim to flip
the rule, aim not to flip; 3 slots), whether `count` is asked (2 of 5), 4 or 5 count options, and
the gold's rank among the sorted option ids. Then `n` (4-15) is drawn, then `(k, c)` among the
pairs that give the fixed truth (preferring pairs that fire the quantifier's trap when aiming for
one, and `c` near `k`), then `cmp`, the threshold, how many values sit exactly at the threshold
(0-3), and the other values (1 to `span` resolution steps from the threshold on the correct side).
The count options are a window of consecutive counts containing `c`; the letters are assigned so
the gold sits at the chosen sorted rank.

## Renderings

Both renderings ask the same questions with the same ids, instructions, criteria and option ids.
Every state states the rule (quantifier, `k`, comparison and threshold with its unit), the
boundary convention ("A probe whose temperature is exactly -15.0 °C does not meet the condition")
and that only the listed items count.

- **fair** (`prose`, `json` or `table`): each item with its value and a precomputed comparison
  ("-14.2 °C > -15.0 °C is true: meets the condition", or "equal to -15.0 °C: does not meet the
  condition"; JSON also carries `meets_condition`). The qualifying count and the rule outcome are
  not given.
- **stress** (`json`, `log`, `table` or `prose`): raw values only, with timestamps as filler (log
  lines `2026-05-24T08:38 C2_bearing_6 mm_s=12.6`).

Question `rule` instructions use one of three templates (`q_style`); criteria `true`: "The rule's
condition holds, so staff must <action>", `false`: "The rule's condition does not hold". Question
`count`: "How many of the listed <items> have a <measure> <comparison> <threshold>?", options
"<count> <items>".

## Knobs and traps

`meta.traps` lists the traps whose naive reader gets an answer wrong in that rendering;
`meta.control` is true when none does, and then the case carries `shape:<trap>` tags for the
traps whose shape it has (the quantifier's trap for the seven quantifiers below; in stress,
`value_equals_threshold` when a value equals the threshold).

| Trap | Naive reader | Fires when |
|---|---|---|
| `more_than_vs_at_least` | swaps `at_least`<->`more_than` or `at_most`<->`fewer_than` (same `k`) | its `rule` answer differs (exactly when `c == k`) |
| `none_vs_not_all` | swaps `none`<->`not_all` | its `rule` answer differs (when `0 < c < n`) |
| `exactly_k_off_by_one` | reads `exactly k` as `at least k` | its `rule` answer differs (when `c > k`) |
| `value_equals_threshold` | stress only: flips the strictness of `cmp` (`gt`<->`ge`, `lt`<->`le`) | its count differs and either `count` is asked or its `rule` answer differs |

In fair the per-item comparisons are precomputed, so `value_equals_threshold` never fires there.

Difficulty: `1 + (quant not all/any) + (stress and n >= 10) + min(2, traps fired)`, capped at 5.
