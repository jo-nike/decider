# G19 `oos_intents`: intent catalogs with an out-of-scope option

Domain `core_skills`, category `G19_oos_intents`, default 150 cases (75 worlds, each rendered fair
then stress). Generator `src/s1bench/gens/g19_oos_intents.py`, version 1.

A fictional Québec telecom or bank runs a virtual agent that routes each customer request to one
intent of its catalog. The catalog always has a fallback option for requests it does not cover,
and that option's id varies across worlds (`none`, `other`, `zz_other`, `aa_none`, `unknown`,
`out_of_scope`), so it lands at different positions in Clef's id-sorted option list. One choice
question asks which option the request routes to.

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `domain` | `"telecom"` \| `"bank"` | the company's business; the fair catalog is drawn from this domain only |
| `org` | str | *render only*: the company name (fictional) |
| `sister_org` | str | *render only*: a company of the other domain whose intents the stress catalog adds |
| `qid` | str | the question id, one of `route`, `intent`, `queue`, `label`, `topic` |
| `q_style` | int 0-3 | *render only*: instruction wording |
| `policy_style` | int 0-2 | *render only*: wording of the routing rule |
| `customer` | str | *render only*: fictional customer name |
| `none_id` | str | the fallback option's id: one of `none`, `other`, `zz_other`, `aa_none`, `unknown`, `out_of_scope` |
| `none_description` | str | *render only*: the fallback option's description |
| `intents` | list of objects, 10-49 entries | the fair catalog, in written order |
| `intents[i].key` | str | the intent's canonical pool key (snake_case, e.g. `change_plan`) |
| `intents[i].id` | str | the option id used in the request (an alias of the key, e.g. `plan_change`; may equal `key`) |
| `intents[i].description` | str | the option description |
| `extra_intents` | list of objects, same fields | intents the stress rendering adds (both domains); may be empty in principle, 10-110 entries in practice |
| `message.kind` | `"in_scope"` \| `"near_oos"` \| `"far_oos"` | *render only* (informative): how the request was built |
| `message.intent` | str or null | the pool key of the intent the customer's request expresses; null when the request is about nothing the company handles (`far_oos`) |
| `message.request` | str | the customer's request text |
| `message.negation` | str or null | *render only*: a sentence saying what the customer does **not** want (e.g. "I don't want to cancel my service.") |
| `message.negated` | str or null | *render only*: the pool key of the intent the negation sentence names |
| `message.negation_first` | bool | *render only*: whether the negation sentence comes before the request |
| `surface_seed` | int | *render only*: seed for timestamps, channel and other surface details shared by both renderings |

Guarantees (from construction): all `id` values in `intents`, `extra_intents` and `none_id` are
pairwise distinct; no `key` appears twice across `intents` and `extra_intents`; a `key` equal to
`message.intent` never appears in `extra_intents`; `message.negated`, when set, never equals
`message.intent`. Within one domain the catalog descriptions are mutually exclusive, and intents
whose description could also be defended for the request are never offered together with it.

## Gold rules

### `<qid>` (choice, always asked; the id is the world's `qid`)

Options: every `intents[i].id` plus `none_id` in the fair rendering; those plus every
`extra_intents[i].id` in the stress rendering.

Gold:

1. If `message.intent` is not null and some entry of `intents` or `extra_intents` has
   `key == message.intent`, the gold is that entry's `id` (the option id as written, not the key).
2. Otherwise the gold is `none_id`.

Nothing else matters: the negation sentence, keywords shared between the request and other
intents, and near-domain siblings never change the gold. Because rule 1 never matches an
`extra_intents` entry (see the guarantees), the fair and stress golds are identical.

`solve(world)` returns `{world["qid"]: <option id>}`.

No constraints are written into cases (one question).

## Sampling and balance (informative)

- `balanced_slot(k=20, salt="scenario")` picks the request kind and trap pattern: 8/20 in scope
  (4 controls, 4 with a negated offered intent), 6/20 near-domain out of scope (2 of them with a
  negated offered intent), 6/20 far-domain out of scope (3 controls, 2 keyword bait, 1 keyword bait
  plus a negated offered intent). So 40% of golds are a catalog intent, 60% the fallback, and 35%
  of worlds are controls.
- The gold's rank in Clef's sorted option order is fixed first: `u = (balanced_slot(k=10,
  salt="rank") + U[0,1)) / 10`, `rank = floor(u * n)` with `n` = fair options. The catalog is then
  built around it: most pool intents have two or three id aliases (`cancel_service`,
  `service_cancellation`), and the builder chooses which intents and which alias of each sort
  before and after the gold's id (an in-scope intent's alias, or the fallback id). The domain comes
  from `balanced_slot(k=2, salt="domain")`.
- Pools: 52 telecom and 52 bank intents, each with three paraphrased requests, keywords, near
  siblings and a negation phrase; 45 far-domain requests (cooking, sport, weather, pets,
  homework...), about half containing a word that is also a catalog keyword ("card game", "running
  plan", "transfer my sourdough starter").
- Near-domain requests come from a pool intent held out of the catalog, with at least one of its
  near siblings offered (a pause request with only "cancel service" in the catalog).
- The stress catalog adds intents of both domains up to 60-120 options in total, skipping any
  intent whose keyword appears in the message, any intent conflicting with the named intents, and
  any intent of the other domain on the same topic (address, login, rewards, travel, ...).

## Renderings

Both renderings ask one choice question with the same id, the same instructions and the same gold.
The stress option set is a superset of the fair one (the extra intents). Every state states the
routing rule: pick the one intent whose description covers what the customer is asking for, and
use the fallback id (named in the rule) when no catalog intent covers it.

- **fair** (`prose`, `json`, `email` or `table`): the customer's request isolated as one message
  (negation sentence included when present), the company's own single-domain catalog of at most 49
  intents plus the fallback, and the precomputed catalog size ("49 intents plus the fallback
  `zz_other`").
- **stress** (`messages`, `log`, `json` or `email`): a chat transcript (greeting, identity check,
  assistant filler) in which the request is one customer turn or, with a negation, two turns; the
  catalog is shared with a sister company of the other domain, so it holds 60-120 options.

## Knobs and traps

`meta.traps` lists the traps that fire in that rendering; `meta.control` is true when none does.
A control that imitates a trap gets a `shape:<trap>` tag. Keyword matching is case-insensitive,
on whole words, with an optional plural `s`.

| Trap | Fires when |
|---|---|
| `keyword_overlap_oos` | the gold is the fallback and the request (not the negation sentence) contains a keyword of an offered intent: a keyword matcher routes it there |
| `negated_intent_word` | the negation sentence names an offered intent (always one that is not the gold): a reader who ignores "don't" routes it there |
| `near_domain_oos` | the request is near-domain (`message.intent` set but not offered) and at least one of its near siblings is offered: a reader picks the closest intent instead of the fallback |

Shapes: `shape:keyword_overlap_oos` (an in-scope request containing its own intent's keyword, or a
far-domain control whose keyword belongs to a domain intent that is not offered),
`shape:negated_intent_word` (a negation of an intent that is not offered), `shape:near_domain_oos`
(an in-scope request whose near sibling is also offered).

Difficulty: `1 + (gold is the fallback) + (traps fired) + (stress) + (fair with more than 30
intents)`, capped at 5. Tags: `domain:<domain>`, `request:<kind>`, `fallback:<none_id>`.
