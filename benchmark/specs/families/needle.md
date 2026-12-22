# G20 `needle`: long-context needle decisions in padded ops chatter

Domain `core_skills`, category `G20_needle`, default 150 cases (75 worlds, each rendered fair then
stress). Generator `src/s1bench/gens/g20_needle.py`, version 3 (v1 had one lookalike statement,
follow-ups that restated the entity, and a header rule that said how to read them; Clef scored
94.7% fair / 96.0% stress and Jev 100%. v2 adds three lookalike ids with statements of their own,
the target id in another context (another site or an earlier date), corrections that name no
entity and bind only through the message they cite, retractions that state no value, retractions
of retractions, topic-heavy padding with its own corrections and retractions, an `email` format,
and drops the reading rule from the header. v3 changes rendering only: a follow-up whose cited
message is about another site or an earlier date names that site or date in its own text and
states its value in the past tense, so it cannot be read as news about this site today; v2's
present-tense "Correction to M-7A29: Luc Gagnon is driving it", replying to a quoted handover note,
was flagged ambiguous in the blind audit. The gold rule is unchanged).

A world is the export of one operations chat channel at a fictional Québec warehouse or terminal,
covering one shift (06:00 to 21:00). Among hundreds of filler messages, a handful of **relevant
events** bear on one attribute of one **target entity** (a lot's QA hold, a trailer's yard slot, a
route's driver, ...). One question asks for the target's attribute as of the end of the log. The
relevant events are near-identical candidates: statements about **lookalike** ids (lot 4417 vs
4471, 4418, 4407), statements about the target id in **another context** (another site's lot 4417,
or lot 4417 on an earlier date), and **follow-ups** that cite an earlier message only by its id:
**corrections** (state a new value, name no entity), **retractions** (withdraw the cited message,
state no value; a retraction can itself be retracted) and **confirmations** (change nothing).

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `theme` | `"lot"` \| `"trailer"` \| `"pallet"` \| `"route"` | entity type (vocabulary and attribute names; see the table below) |
| `kind` | `"noul"` \| `"choice"` | type of the single question |
| `qid` | str | the question id (see Questions) |
| `target` | str | the target entity id, e.g. `"4417"`, `"TR-5182"`, `"P-20931"`, `"318"` |
| `lookalikes` | list of 3 str | lookalike ids of the same theme. `lookalikes[0]` is an adjacent-digit transposition of the target; the other two are other adjacent transpositions or one-digit changes (a one-digit change never touches the first digit; no id starts with 0). All four ids are distinct |
| `options` | null or object str -> str | `kind == "choice"`: option id -> description, 3, 4 or 6 entries; `null` for `noul` |
| `depth` | int, one of 10, 50, 90 | depth of the needle in percent; `pos` of the event with `role == "needle"` is `depth * 10` |
| `pattern` | str | *render only*: construction pattern name (see Sampling) |
| `events` | list of 2-7 objects | the relevant events, sorted by `pos` ascending |
| `events[i].msg` | str | message id, `M-` plus 4 characters from `A-Z2-9` without `I`/`O`; unique in the world |
| `events[i].pos` | int, 10..995 | position in permille of the log (0 = start, 1000 = end); unique within `events` |
| `events[i].kind` | `"set"` \| `"amend"` \| `"retract"` \| `"confirm"` | see Event kinds |
| `events[i].entity` | str or null | `set` only: the entity id the statement names (`target` or one of `lookalikes`); `null` otherwise |
| `events[i].ctx` | `"here"` \| `"site"` \| `"date"` \| null | `set` only: `here` = this site, this day; `site` = relayed from another site (`other_site`); `date` = about an earlier day (`other_date`); `null` otherwise |
| `events[i].value` | bool, str or null | `set` and `amend`: the value stated (a bool for `noul`, an option id for `choice`); `null` for `retract` and `confirm` |
| `events[i].refers_to` | str or null | `amend`, `retract`, `confirm`: the `msg` of the earlier message it cites (always an earlier event in `events`); `null` for `set` |
| `events[i].role` | str | *render only*: why the event exists (`needle`, `earlier`, `lookalike`, `context`, `correction`, `retraction`, `confirm`) |
| `site`, `other_site`, `channel`, `date`, `other_date` | str | *render only*: this site, the other site of `ctx == "site"` statements, the channel, the log date and the earlier date of `ctx == "date"` statements (1-9 days before `date`), dates `YYYY-MM-DD` |
| `q_style` | int 0-2 | *render only*: question wording template |
| `style` | `"log"` \| `"messages"` \| `"table"` \| `"prose"` \| `"email"` | *render only*: rendering format (same in both regimes) |
| `tokens.fair`, `tokens.stress` | int | *render only*: padding budget in Clef tokens; fair 2,500-7,000, stress 8,500-15,000 |
| `pad_seed` | int | *render only*: seed of the filler stream |
| `templates`, `authors` | object msg -> int | *render only*: phrasing seed (0..999,999) and author (index into a fixed roster) of each relevant event |

Themes (vocabulary only; the gold never depends on it):

| `theme` | id shape | `noul` attribute (value `true` means) | `choice` attribute | option ids | contexts used |
|---|---|---|---|---|---|
| `lot` | 4 digits | on QA hold | staging door | `dNN` (door number, zero-padded) | `site`, `date` |
| `trailer` | `TR-` + 4 digits | cleared to depart | yard slot | `yNN` (slot number, zero-padded) | `date` |
| `pallet` | `P-` + 5 digits | flagged as damaged | destination hub | 3-letter hub codes (`lvs`, `rim`, ...) | `site`, `date` |
| `route` | 3 digits | cancelled for today | assigned driver | driver surnames (`gagnon`, `cote`, ...) | `site`, `date` |

### Event kinds

- `set`: a plain statement that `entity`, in context `ctx`, has `value`.
- `amend`: a correction of the message it cites: it states `value` for whatever that message is
  about, without naming an entity.
- `retract`: withdraws the message it cites (a statement, a correction or another retraction).
- `confirm`: affirms the message it cites; it changes nothing.

Generated worlds only cite `set` or `amend` events with `amend`/`confirm`, and `set`, `amend` or
`retract` events with `retract`. A correction or confirmation never cites a withdrawn message.

## Questions

Exactly one question, id `qid`:

- `kind == "noul"`: `qid` is one of `hold`, `qa` (lot), `gate`, `depart` (trailer), `damage`,
  `flag` (pallet), `cancel`, `status` (route). Instructions ask whether the target has the theme's
  noul attribute as of the end of the log ("As of the end of the log, is lot 4417 on QA hold?").
  No criteria (Clef's default true/false descriptions).
- `kind == "choice"`: `qid` is one of `door`, `dock` (lot), `slot`, `spot` (trailer), `hub`,
  `dest` (pallet), `driver`, `crew` (route). Instructions ask for the target's choice attribute as
  of the end of the log. Criteria are exactly `options` (id -> description such as `"Door 17"`,
  `"Yard slot 4"`, `"Lévis hub"`, `"Annie Lavoie"`).

## Gold rule

1. **Binding.** A `set` event is about (`entity`, `ctx`). Any other event is about whatever the
   event it cites (`refers_to`) is about, followed recursively until a `set` event is reached.
2. **Withdrawal.** Visit the `retract` events from the greatest `pos` to the smallest. A retraction
   that has not itself been withdrawn withdraws the event it cites; a withdrawn retraction does
   nothing. (Citations always point to smaller `pos`, so this visits every retraction after any
   retraction that could withdraw it.) Equivalently: an event is withdrawn exactly when some
   retraction that is not withdrawn cites it.
3. **Assignments in force.** Take the `set` and `amend` events that are not withdrawn and whose
   binding is (`target`, `"here"`), compared by exact string equality (a lookalike id never
   counts, nor does the target id at another site or on another date).
4. The gold is the `value` of the one with the greatest `pos`.

`confirm` events never change anything. A withdrawn event never assigns, but it still binds the
events that cite it (a retraction of a withdrawn retraction is still about the same entity). Every
generated world has at least one assignment in force; positions are unique, so there are no ties.

`solve(world)` returns `{qid: gold}`: a bool for `noul`, an option id string for `choice`.

## Renderings

Both renderings ask the same question with the same id, instructions and options, use the same
`style` and header, and contain every relevant event with identical text, message id, author and
time. They differ **only** in how much filler surrounds the events: the filler stream is a pure
function of `pad_seed`, and the fair rendering uses a shorter prefix of it (`tokens.fair` vs
`tokens.stress`), so the needle keeps its depth share in both. This family has no arithmetic to
precompute, so fair carries no derived fact the stress rendering lacks; fair is the short-context
version (total at most 8,192 Clef tokens), stress the long one (total under 16,384).

Every state opens with a header: channel, site, date, 06:00 to 21:00; "Messages are oldest first.
Each has an id (M-xxxx); a reply that cites an id refers to that message."; and, for `lot`,
`pallet` and `route`, a sentence that ids are assigned per site (per depot for routes), so another
site can have an entity with the same id. The header states no rule for resolving statements,
corrections or retractions; those follow from what the messages say.

Each message carries a message id, a time, an author with team, and a text. Relevant events are
placed at their `pos` share of the state's tokens (header and relevant events included) and timed
at `06:00 + pos/1000 * 15 h`. Event texts (several phrasings each, with optional lead-ins such as
"Quick update:" and tails such as "Board updated."):

- `set`, `ctx == "here"`: states the value with the entity id ("Lot 4417 is on QA hold pending
  swab results.", "Swapped the sheet around: Hugo Côté is on route 318.").
- `set`, `ctx == "site"`: the same statement framed as a relay from `other_site` ("Over at Centre
  Beauport: Lot 4417 is on QA hold ...").
- `set`, `ctx == "date"`: the same statement framed as a record of `other_date` ("From the
  2026-06-09 handover notes: ...").
- `amend`: cites the id and states the value with no entity id ("Correction to M-7QX2: make that
  door 12.", "M-7QX2 had it wrong; it is not on hold.").
- `retract`: cites the id and states no value ("Retracting M-7QX2, sent in error.", "Ignore M-7QX2,
  wrong thread."); a retraction of a retraction may also say so ("M-R4KT was itself a mistake,
  disregard that retraction.").
- `confirm`: cites the id ("Re M-7QX2: confirmed.", "M-7QX2 stands, no change.").

**Follow-ups about another context.** The phrasings above are for follow-ups whose binding (Gold
rule step 1, followed through every citation) has `ctx == "here"`; they name neither `other_site`
nor `other_date` and use the present tense. A follow-up whose binding has `ctx == "date"` or
`ctx == "site"` instead names that context in its own text, as a label of the cited record ("the
record from 2026-03-11", "the 2026-03-11 entry", "the note about 2026-03-11"; "the relay from Centre
Beauport", "the Centre Beauport relay", "the note passed on from Centre Beauport") and, for
corrections and confirmations, a time or place ("that day", "on 2026-03-11"; "on their floor", "at
Centre Beauport"), and a correction states its value in the past tense:

- `amend`: "Correction to M-7A29 (the 2026-03-11 entry): Luc Gagnon drove it that day.", "M-BX9P,
  the Quai Trois-Rivières Nord relay, had it wrong; it was on QA hold at Quai Trois-Rivières Nord."
  Past-tense value phrases per theme: lot hold (was on QA hold / was not on hold, ...), door (was
  staged at door N, sat at door N, the right door was N); trailer clearance (was cleared to depart
  / was not cleared to depart, ...), slot (was parked in slot N, ...); pallet damage (was damaged /
  was not damaged, carried no damage flag, ...), hub (went to X, was routed to the X hub, ...);
  route cancellation (was cancelled, did not run / was not cancelled, ran as planned, ...), driver
  (X drove it, it was X's run, X had it).
- `retract`: "Retracting M-TNGE (the note about 2026-02-09), it was quoted in error.", "Withdrawing
  M-BGWT, the Entrepôt Saint-Hyacinthe relay; it misstated what happened at Entrepôt
  Saint-Hyacinthe."; a retraction of a retraction may name the original record ("Ignore M-R4KT; the
  record from 2026-03-11, which it withdrew, was right after all.").
- `confirm`: "Re M-7A29 (the 2026-03-11 entry): confirmed, that was right that day."

The same rule applies to filler follow-ups (a filler follow-up names the site or date of the filler
statement it cites, directly or through a cited retraction). It is rendering only: the gold and the
traps read the event fields, never the text.

Formats (`meta.format`): `log` (one line per message, `HH:MM:SS [id] author: text`), `messages`
(`json`: an object with `about`, `messages` [{`at`, `from`, `id`, `text`}] and `policy`), `table`
(a markdown table), `prose` (a shift digest, one paragraph per message), `email` (a mail archive,
one `Message-ID` / `From` / `Sent` block per message).

Filler is about the needle's own topic as much as possible: neutral mentions of the target and of
the lookalike ids that never state either attribute (counts, labels, paperwork); statements of the
asked attribute about **other** entities (ids that are neither a digit permutation nor a one-digit
change of the target or any lookalike), sometimes framed as another site or an earlier date;
corrections, confirmations, retractions and retractions of retractions that cite earlier filler
statements (never a relevant event); chatter about the attribute itself (door levelers, yard map,
the QA cage, drivers on break); and generic floor chatter. No relevant event cites filler.

## Sampling and balance (informative)

Each label is fixed first with `balanced_slot` (one salt per attribute): `kind` (noul/choice 1:1),
the noul truth (1:1), the option count k (3, 4 or 6), the gold's rank in the sorted option ids
(a 12-slot draw scaled to k, exactly uniform per k), the needle depth (10/50/90) and the pattern
(17 slots). The scenario is then built around the gold `g` (`o` = a value other than `g`, `any` = a
random value; T = target here, L = a lookalike, X = the target id in another context):

| Pattern | Events (in order; the needle is T's statement at `depth`) | Traps that fire |
|---|---|---|
| `ctl_plain` | T set g | none |
| `ctl_lookalike` | T set g; L set g | none (`shape:lookalike_id`) |
| `ctl_context` | T set g; X set g | none (`shape:other_context`) |
| `ctl_confirm` | T set g; confirm(needle) | none (`shape:unresolved_reference`) |
| `ctl_stale_retraction` | T set any (E); T set g; retract(E) | none (`shape:later_retraction`) |
| `ctl_chain` | T set g; T set g; retract(needle) R; retract(R) | none (`shape:retraction_chain`) |
| `ctl_misbound` | T set g; L set any (M); amend(M) = g | none (`shape:misbound_reference`) |
| `lookalike` | T set g; [sometimes another L set any]; L set o | `lookalike_id` |
| `context` | T set g; X set o | `other_context` |
| `amend` | T set o; amend(needle) = g, or (choice, half the time) amend(needle) = o' then amend(that) = g | `unresolved_reference`, `superseded_message` |
| `retract_restore` | T set g; T set o; retract(needle) | `unresolved_reference`, `later_retraction` (plus any an extra fires) |
| `chain_restore` | T set o; T set g; retract(needle) R; retract(R) | `retraction_chain`, `superseded_message` |
| `chain_amend` | T set o; amend(needle) = g (A); retract(A) R; retract(R) | `unresolved_reference`, `retraction_chain`, `superseded_message` |
| `amend_retracted` | T set g; amend(needle) = o (A); retract(A) | `later_retraction` |
| `misbound` | T set g; L set any (M); amend(M) = o | `lookalike_id`, `misbound_reference` |
| `amend_lookalike` | T set o; amend(needle) = g; L set o | `lookalike_id`, `unresolved_reference`, `superseded_message` |
| `context_amend` | T set g; X set any (C); amend(C) = o | `other_context`, `misbound_reference` |

Every world also gets **extras** before the needle: at 10% depth one statement (a lookalike, or X);
otherwise one or two lookalike statements and, half the time, one X statement, all with random
values. Extras sit before the needle, which is the last assignment in force in every control, so
they never make a control's trap fire; in trap patterns they can add co-firing traps (computed,
never assumed).

Positions: the needle at `depth * 10`; events listed before it (and extras) on a 3-permille grid
from `max(10, needle - 450)` to `needle - 15`; events after it, in the listed order, on a 3-permille
grid from `needle + 15` to `min(995, needle + 459)`. Controls are 7 of 17 patterns (about 41%).
The generator asserts that the built gold matches the label and that a world is a control exactly
when its pattern is a control pattern.

## Knobs and traps

`meta.traps` lists the traps whose naive reader gets the question wrong; they fire identically in
both renderings. `meta.control` is true exactly when none fires; controls carry `shape:<trap>` when
their pattern imitates one. Tags also record `depth:<10|50|90>` and `pattern:<name>`.

Each naive reader applies the gold rule with one change, and answers nothing (which counts as
wrong) when it finds no assignment:

| Trap | Naive reader (fires when its answer differs from the gold) |
|---|---|
| `lookalike_id` | treats the lookalikes as the target: step 3 accepts bindings to `target` or any of `lookalikes` (context still `here`) |
| `other_context` | ignores context: step 3 accepts the target id in any `ctx` |
| `unresolved_reference` | ignores every follow-up (it only follows messages that name the target): no withdrawals, and only `set` events assign |
| `later_retraction` | ignores retractions (they state no value): no withdrawals; corrections still apply |
| `retraction_chain` | lets every retraction withdraw what it cites, even a retraction that is itself retracted |
| `misbound_reference` | binds every correction (`amend`) to the target here, whatever message it cites |
| `superseded_message` | anchors on the first mention: the assignment in force with the **smallest** `pos` decides |

Difficulty: `1 + (depth == 50) + min(2, traps fired) + (regime == stress) + (any amend or retract
event)`, capped at 5.
