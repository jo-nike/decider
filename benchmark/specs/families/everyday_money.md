# G27 `everyday_money`: unit prices, stacked discounts, bill splits with tax and tip, bulk deals

Domain `everyday`, category `G27_everyday_money`, default 225 cases (113 worlds, each rendered
fair then stress). Generator `src/s1bench/gens/g27_everyday_money.py`, version 1.

Everyday money arithmetic in a Québec setting. Each world is one of four **kinds**:

- `unit_price`: which pack is cheapest per 100 g, per kg, per 100 mL or per L;
- `discount`: stacked percentage discounts, a coupon taken before or after tax, Québec sales tax;
- `split`: one diner's share of a restaurant bill with GST, QST and a tip on the pre-tax or
  after-tax share (or a flat tip);
- `bulk`: buying an exact quantity where stores offer multi-buy deals ("3 for $10").

Each world asks a choice question, a noul question, or both.

## Arithmetic conventions (all kinds)

- Money is in **integer cents**. Every computation is exact (rational arithmetic); nothing is
  rounded except where a rule below says "round".
- **round(x)** means: round a non-negative amount of cents to a whole cent, **half a cent rounds
  up** (`round(x) = floor(x + 1/2)`). Example: 50.5 → 51, 100.7475 → 101, 618.45 → 618.
- **GST** = 5%, **QST** = 9.975%. For a pre-tax amount `p` (cents):
  `gst(p) = round(p × 5 / 100)`, `qst(p) = round(p × 9.975 / 100)`, and
  `with_tax(p) = p + gst(p) + qst(p)`. Each tax is computed on `p` and rounded separately.

## World schema

A world is a JSON object:

| Field | Type | Meaning |
|---|---|---|
| `kind` | `"unit_price"` \| `"discount"` \| `"split"` \| `"bulk"` | which block `data` holds |
| `questions` | list of 1 or 2 str | question ids asked, in order (see Questions) |
| `data` | object | the kind's data, below |
| `check` | object or null | the noul question's parameters; null when no noul is asked |
| `style` | object | *render only*: `q` (int 0-2, question template), `rules` (int 0-2, rule wording), `fair` (`prose`/`json`/`table`), `stress` (`json`/`table`/`log`/`messages`/`email`), `money` (`"en"` = `$1,234.56`, `"fr"` = `1 234,56 $`, stress only), `inv` (bool, threshold-question phrasing) |

Fields marked *render only* never affect the gold. Option ids are strings from one of four pools
(`A`-`H`, `K`-`S`, two-letter syllables such as `ko`, or `opt1`-`opt8`); compare ids as plain
strings (Python `str` ordering).

### `unit_price` data

| Field | Type | Meaning |
|---|---|---|
| `product`, `container`, `store`, `shopper` | str | *render only* |
| `unit` | `"g"` \| `"mL"` | base unit of every size |
| `basis` | int, 100 or 1000 | the unit price is per `basis` base units (100 g, 1 kg = 1000 g, 100 mL, 1 L = 1000 mL) |
| `options` | list of 3-5 objects | the packs |
| `options[i].id` | str | option id |
| `options[i].brand` | str | *render only* |
| `options[i].count` | int ≥ 1 | items in the pack (multipacks have count > 1) |
| `options[i].size_base` | int | size of one item in base units (g or mL) |
| `options[i].big_unit` | bool | *render only*: show the size in kg or L |
| `options[i].price_cents` | int | shelf price of the whole pack |

`check` (when `pair` is asked): `{"first": <option id>, "second": <option id>}`, two different ids.

### `discount` data

| Field | Type | Meaning |
|---|---|---|
| `item`, `buyer` | str | *render only* |
| `options` | list of 2-4 objects | offers for the same item |
| `options[i].id` | str | option id |
| `options[i].store` | str | *render only*: store name (the choice option's description) |
| `options[i].list_cents` | int | list price before discounts and tax |
| `options[i].percents` | list of 0-2 int | percentage discounts, applied in list order |
| `options[i].coupon_cents` | int ≥ 0 | coupon value (0 = no coupon) |
| `options[i].coupon_when` | `"before_tax"` \| `"after_tax"` | when the coupon comes off (irrelevant when `coupon_cents` is 0) |

`check` (when `total` is asked): `{"subject": <option id>, "measure": "total" | "saving", "cmp":
"gt" | "ge" | "lt" | "le", "threshold_cents": int}`.

### `split` data

| Field | Type | Meaning |
|---|---|---|
| `venue` | str | *render only* |
| `people` | list of 2-5 str | everyone at the table (distinct names); `n = len(people)` |
| `subject` | str | the person the questions are about (one of `people`) |
| `items` | list of objects | the bill: `name` (*render only*), `price_cents` (int), `who` (a name from `people`, or `"shared"`) |
| `tip_mode` | `"pre_tax"` \| `"post_tax"` \| `"flat"` | tip basis |
| `tip_pct` | int | tip percentage (15, 18, 20, 22 or 25); 0 when `tip_mode` is `flat` |
| `tip_flat_cents` | int | flat tip per person; 0 unless `tip_mode` is `flat` |
| `options` | null or list of 4 objects | when `share` is asked: `{"id": str, "amount_cents": int}` |

`check` (when `owe` is asked): `{"subject": <same as data.subject>, "measure": "total", "cmp": ...,
"threshold_cents": int}`.

### `bulk` data

| Field | Type | Meaning |
|---|---|---|
| `item`, `single`, `shopper` | str | *render only* (`single` is the unit noun, e.g. `can`) |
| `qty` | int 2-14 | units bought, exactly |
| `rule` | `"groups"` \| `"any"` | how multi-buy prices apply (same for every store) |
| `options` | list of 2-4 objects | stores |
| `options[i].id` | str | option id |
| `options[i].store` | str | *render only*: store name |
| `options[i].regular_cents` | int | regular price per unit |
| `options[i].deal` | null or `{"k": int 2-6, "price_cents": int}` | "k for price" multi-buy offer |

`check` (when `cost` is asked): as for `discount` (`subject` is an option id).

## Questions

| kind | choice id | noul id |
|---|---|---|
| `unit_price` | `best` | `pair` |
| `discount` | `deal` | `total` |
| `split` | `share` | `owe` |
| `bulk` | `store` | `cost` |

`questions` is `[choice id]`, `[noul id]` or `[choice id, noul id]`. Choice options are exactly the
ids in `data.options` (for `split`, the ids of `data.options`). Option descriptions: the brand,
product and pack (`unit_price`), the store name (`discount`, `bulk`), the amount as `$41.27`
(`split`).

## Gold rules

`solve(world)` returns a dict with exactly the ids in `world["questions"]`: noul answers as `bool`,
choice answers as the option id string.

### `unit_price`

- `qty(o) = o.count × o.size_base`;
  `unit_price(o) = o.price_cents × basis / qty(o)` (exact rational, never rounded for the gold).
- **`best`**: the option with the lowest `unit_price`. Tie-break: the smaller `qty`; if still
  tied, the id that sorts first.
- **`pair`**: `true` iff `unit_price(first) < unit_price(second)` (strict: equal is `false`).

### `discount`

For an offer `o`:

1. `p = o.list_cents`; for each `pct` in `o.percents`, in order: `p = p − round(p × pct / 100)`
   (each percentage applies to the already reduced price; percentages are never added together).
2. If `o.coupon_cents > 0` and `o.coupon_when == "before_tax"`: `final = with_tax(p − o.coupon_cents)`.
3. Otherwise: `final = with_tax(p) − o.coupon_cents` (with no coupon, simply `with_tax(p)`).
4. `full = with_tax(o.list_cents)`; `saving = full − final`.

- **`deal`**: the option with the lowest `final`; ties go to the id that sorts first.
- **`total`**: let `v = final` of the subject offer if `measure == "total"`, else its `saving`.
  Answer `compare(cmp, v, threshold_cents)`.

### `split`

For the subject:

1. `own` = sum of `price_cents` of items whose `who` is the subject; `shared` = sum of items
   whose `who` is `"shared"`.
2. `share = round(own + shared / n)` (exact division, then one rounding).
3. `g = gst(share)`, `q = qst(share)`.
4. Tip: `pre_tax` → `tip = round(share × tip_pct / 100)`; `post_tax` →
   `tip = round((share + g + q) × tip_pct / 100)`; `flat` → `tip = tip_flat_cents`.
5. `owed = share + g + q + tip`.

- **`share`**: the option whose `amount_cents == owed` (exactly one option matches).
- **`owe`**: `compare(cmp, owed, threshold_cents)`.

Other diners' own items never enter the subject's amount.

### `bulk`

For a store `o` and `qty`:

- no deal: `cost = qty × regular_cents`;
- deal `(k, d)` and `rule == "groups"`: `cost = (qty // k) × d + (qty mod k) × regular_cents`
  (the deal applies only to complete groups; leftovers pay the regular price; the shopper never
  buys extra units);
- deal `(k, d)` and `rule == "any"`: `cost = round(qty × d / k)`.
- `saving = qty × regular_cents − cost`.

- **`store`**: the option with the lowest `cost`; ties go to the id that sorts first.
- **`cost`**: `v = cost` of the subject store if `measure == "total"`, else its `saving`;
  answer `compare(cmp, v, threshold_cents)`.

### `compare`

`compare("gt", v, x) = v > x`, `"ge"`: `v ≥ x`, `"lt"`: `v < x`, `"le"`: `v ≤ x`. A value exactly
equal to the threshold is `true` for `ge`/`le` and `false` for `gt`/`lt`. Every noul question's
criteria state this.

## Constraints written into cases

- `unit_price` with both questions: `implies(best is first, pair is true)` and
  `implies(best is second, pair is false)`.
- `split` with both questions: for every option `o`,
  `implies(share is o.id, owe is compare(cmp, o.amount_cents, threshold_cents))`.

## Renderings

Both renderings ask identical questions (same ids, instructions, criteria and options). Every
state states the rules the gold needs in words: the unit-price definition and the smaller-pack
tie-break; the stacking, coupon, tax, saving and tie rules for discounts; the share, tax, tip and
rounding rules for splits (with `n`); the group or any-quantity multi-buy rule, "buys exactly
`qty`", no tax, the saving definition and the tie rule for bulk. Rounding is stated as nearest
cent, half a cent up.

- **fair** (`prose`, `json` or `table`; dollars as `$1,234.56`): derived facts precomputed, not
  the decision. `unit_price`: every pack's unit price rounded to the cent (rounded values never tie
  within a world). `discount`: each offer's final price with tax, full price with tax and saving.
  `split`: only the subject's and the shared items, the subject's pre-tax share, and the subject's
  total with the tip on the pre-tax share and with the tip on the after-tax share (or the one total
  for a flat tip); the state's tip rule says which applies. `bulk`: each store's total for `qty`
  and, for stores with a deal, the saving.
- **stress** (`json`, `table`, `log`, `messages` or `email`; dollars as `$1,234.56` or in the
  Québec style `1 234,56 $`): raw shelf prices and pack sizes (sizes may be in kg or L, multipacks
  as `6 × 355 mL`), raw list prices, percentages and coupons, the whole bill with every diner's
  items, raw regular prices and deals. The reader computes everything.
- Threshold nouls have two phrasings: the amount as subject ("Does Sam owe more than $40?") or,
  when `style.inv`, the threshold as subject with the converse word ("Is $40 less than what Sam
  owes?"); both mean `compare(cmp, v, threshold)`.

## Knobs and traps

`meta.traps` lists the kind's trap when its naive reading changes at least one asked answer in that
rendering; `meta.control` is true exactly when it does not (then a `shape:<trap>` tag is added if
the trap's feature is present). Every case is tagged `kind:<kind>`; `tight_margin` marks a value
within max(50 cents, 2%) of its threshold or a runner-up within 2% of the best.

| Trap | Kind | Naive reading |
|---|---|---|
| `biggest_pack_not_cheapest` | `unit_price` | the largest total quantity is assumed cheapest per unit (both regimes) |
| `percent_of_percent` | `discount` | stacked percentages added and taken off the list price once (stress only; fair gives the finals) |
| `tip_on_tax` | `split` | the tip computed on the other basis (pre-tax ↔ after-tax); never for a flat tip (both regimes: fair shows both totals) |
| `bulk_deal_bait` | `bulk` | the deal's unit price applied to every unit, ignoring the complete-group rule (stress only) |

Difficulty: `(1 fair | 2 stress) + traps fired + tight_margin`, plus 1 in stress for a busy
world (9+ bill items; an after-tax coupon; 9+ units across 3+ stores; multipacks mixed with kg/L
sizes), capped at 5.

## Sampling and balance (informative)

`balanced_slot` fixes, per world and with separate salts: the kind (4), the question plan (3),
the noul truth (2), the choice gold's sorted rank (`rank60 × k // 60` for `k` options) and the
control intent (7 of every 20 worlds). The scenario is then drawn and the labels imposed: option
ids are assigned so the gold sorts at the chosen rank, and the noul threshold (a round dollar
amount near the value when possible, sometimes exactly the value) is placed on the side giving
the chosen truth. Retries redraw only scenario details until the stress trap fires (non-control)
or does not (control). Choice golds are always unique (no ties are generated), but the tie rules
above are part of the spec.
