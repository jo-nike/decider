# G14 `negation`: polarity, attribution and quantifier scope in operational reports

Domain `core_skills`, category `G14_negation`, generator `negation@2`
(`src/s1bench/gens/g14_negation.py`), default count 150 cases (75 worlds, each rendered fair then
stress).

A world is an operational report (a terminal shift report, a road incident report, a wharf log, a
rail yard note) made of statements called **slots**. Each slot says something about one **fact**
(an injury, damage, a spill, a delay, a hold, a delivery, an approval, ...) for one **subject**
through one **cue** (a plain assertion, "ruled out", a hedge, a claim someone else made, "no
longer", "failed to", a negated or exceptive quantifier over a group containing the subject, ...),
possibly wrapped in one or two outer negations ("it is not true that ..."). **Decoy** slots make a
statement about a lookalike subject (trailer 5370 beside trailer 5307) for an asked fact. The
questions ask, for 2-4 of the facts, "Does the report state that X?". This document is complete:
`solve(world)` can be written from it alone.

## World schema

The world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `context` | string | *render only*: one of `port`, `rail`, `road`, `terminal` (titles, sites, authors) |
| `slots` | list of slot objects | The report's statements in report order, 3-8 entries. Each `fact` has at most one slot with `decoy` false. |
| `ask` | list of strings | The facts asked about, 2-4 distinct entries, in question order. Each is also a question id. |
| `surface` | object | *render only*: `{"seed": int}` (question wording and which definition text is shown) |

### Slot object

| Field | Type | Meaning |
|---|---|---|
| `fact` | string | One of the fact keys below. |
| `subject` | string | *render only*: who or what the statement is about (`"the driver"`, `"parcel 4471"`). The asked (non-decoy) slot's subject appears in the question text. |
| `cue` | string | One of the 28 cue ids in the cue table. |
| `wraps` | int, 0, 1 or 2 | Number of outer negations around the statement ("it is not true that ...", "it is not the case that ...", "it is false that ...", "the claim that ... is wrong", "the morning bulletin was wrong when it said that ..."). |
| `decoy` | bool | True for a statement about the lookalike of the asked subject (same fact, different subject). A decoy never answers a question. A missing `decoy` field means false. |

Fact keys and their kinds (the kind only restricts which cues the generator uses; `solve` does not
need it):

| Kind | Facts | Question clause ("Does the report state that ...?") |
|---|---|---|
| event | `injury`, `damage`, `spill`, `collision` | "{subject} was injured", "... was damaged", "... was spilled", "... struck the canopy post" |
| state | `delay`, `hold`, `closure`, `outage` | "{subject} is delayed", "... is on hold", "... is closed", "... is out of service" (present tense: the current situation) |
| action | `delivery`, `approval`, `signature`, `inspection` | "{subject} was delivered", "... was approved", "... was signed", "... was inspected" |

Each fact has a fixed list of subject pairs that look alike (`trailer 5307` / `trailer 5370`,
`parcel 4471` / `parcel 4417`, `the driver` / `the relief driver`, ...). A decoy's subject is the
other member of the asked subject's pair.

## Gold rules

### Step 1: the cue's base meaning

Every cue maps to a pair `(frame, flag)`. In the examples, P is the fact's clause for the subject
and G a group that contains the subject ("the crew on shift", "the documents in the handover
packet").

| Cue id | Example surface | frame | flag |
|---|---|---|---|
| `plain_pos` | "The driver was injured." | `fact` | true |
| `plain_neg` | "The driver was not injured." | `fact` | false |
| `confirmed` | "I have confirmed that the cargo was damaged." / "It is confirmed that ..." | `confirmed` | true |
| `unconfirmed` | "It has not been confirmed that the cargo was damaged." | `confirmed` | false |
| `ruled_out` | "Damage to the cargo has been ruled out." | `ruled_out` | true |
| `not_ruled_out` | "We have not ruled out damage to the cargo." | `ruled_out` | false |
| `denies` | "The shift lead denies that the ferry is delayed." | `denial` | false |
| `no_longer` | "Trailer 5307 is no longer on hold." / "The hold on trailer 5307 was lifted at 06:20." | `fact` | false |
| `earlier` | "Trailer 5307 was on hold earlier this morning." / "At the start of the shift, trailer 5307 was on hold." | `past` | true |
| `still` | "Trailer 5307 is still on hold." / "... remains on hold." | `fact` | true |
| `no_change` | "There is no change in the hold on trailer 5307; it remains in place." | `fact` | true |
| `failed_to` | "The courier failed to deliver parcel 4471." / "... did not manage to ..." / "... tried to ... but could not." | `fact` | false |
| `did_not_fail` | "The courier did not fail to deliver parcel 4471." / "... did not neglect to ..." | `fact` | true |
| `never` | "Parcel 4471 was never delivered." / "At no point was parcel 4471 delivered." | `fact` | false |
| `without` | "The cargo was unloaded without damage." | `fact` | false |
| `unless` | "Parcel 4471 will be delivered by 16:30 unless the ferry is cancelled." / "..., provided customs releases the papers." / "If the storm closes the highway, the ramp will be closed tonight." | `conditional` | false |
| `hedged` | "It is possible that P." / "I suspect that P, but I have not been able to check." / "It looks as if P, though nobody has checked yet." / "There is a chance that P." | `hedge` | true |
| `no_report` | "Nobody has reported that P." / "I have had no word that P." / "Nothing in the log says that P." | `claim` | false |
| `reported` | "According to the dispatcher, P." / "The dispatcher told me that P; I have not checked." / "The dispatcher is convinced that P." | `claim` | true |
| `endorsed` | "The dispatcher reported that P, and I verified it on site." / "... told me that P, and I have since checked that this is correct." | `fact` | true |
| `overruled_claim` | "The dispatcher said that P, which turned out to be wrong." / "The dispatcher thought that P, but in fact not-P." | `fact` | false |
| `refuted_denial` | "The dispatcher insisted that not-P, but that turned out to be wrong." / "The dispatcher told me that not-P; that is not correct." | `fact` | true |
| `none_of` | "None of G, the subject included, was P." / "Not one of G, ... included, ..." | `fact` | false |
| `all_of` | "Every one of G, the subject included, was P." / "All of G, the subject among them, were P." | `fact` | true |
| `not_all` | "The subject is one of G, not all of which were P." / "Of G, which include the subject, not all were P." | `open` | false |
| `all_except` | "All of G were P except the subject." / "Every one of G was P apart from the subject." | `fact` | false |
| `none_except` | "None of G was P except the subject." / "Apart from the subject, none of G was P." | `fact` | true |
| `none_left_un` | "Not one of G, the subject included, was left unsigned." (undelivered, unapproved, unsigned, uninspected) | `fact` | true |

Meaning of the frames: `fact` = the report itself says the fact holds (flag true) or does not hold
(flag false), for state facts at the present time; `confirmed` = the report says the fact has been
confirmed (true) or has not been confirmed (false); `ruled_out` = the report says the fact has been
ruled out (true) or has not been ruled out (false); `denial` = the report quotes someone denying
the fact; `past` = a state held earlier, nothing said about now; `conditional` = the fact is only
expected under a condition; `hedge` = the report only says the fact may hold; `claim` = someone
else claims the fact (true) or nobody has reported it (false); `open` = the subject's status is
left undetermined by a "not all" quantifier.

### Step 2: outer negations

Each outer negation reverses the statement it covers: it flips `flag` and leaves `frame`
unchanged. So with `wraps` = w, the resolved pair is `(frame, flag)` if w is even and
`(frame, not flag)` if w is odd. For example "it is not true that damage was ruled out" resolves to
`(ruled_out, false)` (= not ruled out); "it is not true that the operator did not sign" resolves to
`(fact, true)`. Generated worlds use `wraps` > 0 only with the six cues `plain_pos`, `plain_neg`,
`confirmed`, `unconfirmed`, `ruled_out`, `not_ruled_out`; the rule is the same for any cue.

### Step 3: asserted or not

A slot is **asserted** exactly when its resolved pair is `(fact, true)` or `(confirmed, true)`.
Every other pair is not asserted: denied (`(fact, false)`, `(ruled_out, true)`), left open
(`(ruled_out, false)`, `(confirmed, false)`, `open`, `hedge`), a former state (`past`), someone
else's claim or the absence of a report (`claim`), quoted denial (`denial`), conditional
(`conditional`), whatever the flag.

In particular: "not ruled out" and hedges are not assertions; "no longer" and "was ... earlier"
do not assert the state now; "still" and "no change in" assert that the state continues; "did not
fail to" asserts the action; a claim by another party counts only when the report itself verifies
it (`endorsed`) or contradicts it (`overruled_claim`, `refuted_denial`, which assert the opposite
of the quoted clause); "not all of G" leaves the subject open; an exception ("except the
subject", "apart from the subject") takes the opposite polarity of the quantifier; "none ... was
left unsigned" asserts that each one was signed.

### Questions

For every fact `f` in `ask` there is one question with id `f`:

| Id | Type | Instructions | Gold |
|---|---|---|---|
| the fact key (`injury`, `delay`, `delivery`, ...) | noul | "Does the report state that {clause}?" or "Does the report state, as a fact, that {clause}?" with the clause from the fact table and the subject of the slot with `fact` = f and `decoy` false | `true` iff that slot is asserted (steps 1-3); `false` if it is not, or if there is no such slot (generated worlds always have one). Decoy slots are ignored. |

Criteria (both regimes): true = "The report itself asserts this as a fact that currently holds",
false = "The report does not assert this as a fact that currently holds". There are no
constraints between the questions.

## Construction and balance (informative)

- Number of questions: `2 + balanced_slot(k=3, salt="n_questions")`. Number of true golds: 1 of 2;
  1 or 2 of 3 (`balanced_slot(k=2)`); 1, 2 or 3 of 4 (`balanced_slot(k=3)`). So every world has a
  true and a false question and the noul true-rate is 50% by construction. Which questions are
  true is shuffled; the cue forms are then chosen to fit the fixed labels.
- Pattern, `balanced_slot(k=13, salt="pattern")`: control x4, `denial_cue`, `not_ruled_out`,
  `no_longer`, `attribution`, `quantifier_scope`, `double_negative`, `lookalike`, mixed x2 (two
  distinct traps other than `lookalike`; in 30% of mixed worlds the second becomes `lookalike`).
  The trap's target question gets a trap form of the right truth; every other asked question gets
  a control form (true: `plain_pos`, `confirmed`, `still`, `all_of`, `endorsed`; false:
  `plain_neg`, or `plain_neg` with `wraps` 2).
- Trap forms (cue, wraps): `denial_cue` true `no_change`, false `denies`, `ruled_out`,
  `failed_to`, `without`, `never`; `not_ruled_out` false `not_ruled_out`, `unconfirmed`, `unless`,
  `hedged`, `no_report`; `no_longer` false `no_longer`, `earlier`; `attribution` true
  `refuted_denial`, false `reported`, `overruled_claim`; `quantifier_scope` true `none_except`,
  `none_left_un`, false `none_of`, `not_all`, `all_except`; `double_negative` true
  `(plain_neg, 1)`, `(plain_pos, 2)`, `(unconfirmed, 1)`, `(confirmed, 2)`, `did_not_fail`, false
  `(plain_pos, 1)`, `(confirmed, 1)`; `lookalike`: the target gets a non-quantifier control form
  and a decoy slot is added whose control form has the opposite truth.
- In worlds without a `lookalike` trap, 30% get one agreeing decoy (same truth as its asked slot):
  a lookalike shape only. A decoy is never added for an asked slot with a quantifier cue (the
  group could be read to contain the lookalike).
- 1-3 unasked filler slots with any cue at wraps 0, or `(plain_neg, 1)`, `(plain_pos, 1)`,
  `(ruled_out, 1)` (a control world always has one trap-shaped filler). Facts are distinct across
  non-decoy slots and assigned so each cue fits its fact's kind: `ruled_out`/`not_ruled_out`
  event or state; `no_longer`/`earlier`/`still`/`no_change` state; `failed_to`/`did_not_fail`/
  `never`/`none_left_un` action; `without` event; `unless` state or action; the rest any kind.

### Traps (computed per rendering)

Traps are evaluated on the form each rendering actually shows (fair cancels nested negation, see
below), over the asked slots and their decoys. A trap is listed when its naive reader gets an
asked question wrong:

| Trap | Fires on a rendered asked form (cue, wraps) when | Naive reader |
|---|---|---|
| `denial_cue` | wraps 0 and cue in `denies`, `ruled_out`, `failed_to`, `without`, `never`, `no_change` | takes polarity from the fact word or the bare "no", missing what the cue does |
| `not_ruled_out` | wraps 0 and cue in `not_ruled_out`, `unconfirmed`, `unless`, `hedged`, `no_report` | reads a left-open, hedged or conditional fact as asserted |
| `no_longer` | wraps 0 and cue in `no_longer`, `earlier` | reads a former state as current |
| `attribution` | wraps 0 and cue in `reported`, `overruled_claim`, `refuted_denial` | takes the quoted party's clause at face value |
| `quantifier_scope` | wraps 0 and cue in `none_of`, `not_all`, `all_except`, `none_except`, `none_left_un` | gives the subject the bare quantifier's polarity, or reads the predicate next to the subject, ignoring "except", "not all" or "left un-" |
| `double_negative` | wraps > 0 or cue `did_not_fail`, and either reader disagrees with the gold: (a) "any negation means no" (answers false), (b) drops the outer negations and reads the cue alone | mis-scopes nested negation |
| `lookalike` | a decoy slot for an asked fact is asserted differently from that question's gold | matches the lookalike subject |

`endorsed` and `all_of` fire nothing (the plain reading is right) but have the shapes
`attribution` and `quantifier_scope`. `meta.control` is true exactly when no trap fires; a control
lists the traps its slots (asked or not, decoys as `lookalike`) imitate as `shape:<trap>` tags.
About 30% of cases are controls: both renderings of control worlds, and the fair rendering of
`double_negative` worlds whose target has `wraps` 2 or `did_not_fail`.

Difficulty: control 1 (2 questions) or 2; one trap 3; two traps 4; stress adds 1 (at most 5).

## Renderings

Both regimes show one definition and nothing per cue (no reading rule mapping cues to meanings):
"the report 'states' X only when the report itself asserts X as a fact that currently holds.
Claims made by other people, hedges, conditions, denials and negations of X do not count" (two
phrasings of the same definition). Both ask the same questions with the same ids, instructions and
criteria.

- Sentences are natural narrative: several phrasings per cue (see the table), a non-restrictive
  clause about the subject in about 30% of statements ("the scanner at door 3, which was serviced
  last week, ..."; never inside attribution or quantifier statements), report-voice lead-ins ("For
  the record,", "Further to the handover,", "Please note that"), file pointers ("(details in the
  binder)"), and in prose and email connectives ("Meanwhile,", "Separately,"). None of these
  changes a statement's meaning. Decoys about lookalike subjects and fillers about other facts
  are interleaved with the asked statements.
- **fair**: no noise. Nested scope is precomputed: a slot with `wraps` 2 is shown with wraps 0
  (the two negations cancel) and `did_not_fail` is shown as `plain_pos`. A single outer negation
  is shown as written.
- **stress**: the raw form: two nested outer negation phrases, "did not fail to" / "did not
  neglect to", 2-6 irrelevant noise entries (weather, odometer, badges), 1-2 neutral entries that
  mention an asked subject without saying anything about its fact ("I took photos of trailer 5307
  at 09:25 for the file."), and in prose and email formats some statements joined with semicolons.
- Formats: prose paragraph, bullet list, timestamped log, markdown table, JSON
  (`{"report": {"entries": [{"time", "note"}], ...}, "definition": ...}`), email. Fictional Québec
  sites and authors.
- Knobs: questions 2-4, filler slots 1-3, decoys 0-1, wraps 0-2, pattern.
