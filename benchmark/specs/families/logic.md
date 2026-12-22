# G22 `logic`: solver-checked syllogisms, entailment, knights and knaves, orderings

Domain `reasoning`, category `G22_logic`, default 150 cases (75 worlds, each rendered fair then
stress). Generator `src/s1bench/gens/g22_logic.py`, version 1.

Every world is one small logic puzzle of one of five **kinds**, and asks exactly one question:

| `kind` | Question id | Type | What is asked |
|---|---|---|---|
| `syllogism` | `follows` | noul | does a categorical claim follow from categorical premises (all / no / some / some ... not)? |
| `propositional` | `follows` | noul | does a claim follow from premises about yes/no facts? |
| `must` | `must` | choice | which one of four statements must be true, given categorical or propositional premises? |
| `knights` | `roles` | choice | which assignment of knights (always truthful) and knaves (always lying) fits every statement? |
| `ordering` | `slot` | choice | which carrier arrived in a given position, or is it not determined? |

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold. Every world has:

| Field | Type | Meaning |
|---|---|---|
| `kind` | str | one of the five kinds above |
| `q_style` | int 0-2 | *render only*: wording template of the question |

### Statements and formulas

A **categorical statement** is an object `{"form": F, "a": A, "b": B}` with `F` one of `"all"`
("All A are B"), `"no"` ("No A are B"), `"some"` ("Some A are B"), `"some_not"` ("Some A are not
B"); `A` and `B` are distinct term ids (strings).

A **formula** is either an atom id (a string) or a JSON list whose first element is an operator:

| Formula | True iff |
|---|---|
| `"x"` (a string) | atom `x` is true |
| `["not", F]` | `F` is false |
| `["and", F1, F2, ...]` | every `Fi` is true |
| `["or", F1, F2, ...]` | at least one `Fi` is true (inclusive) |
| `["imp", F, G]` | `F` is false or `G` is true (material conditional) |
| `["iff", F, G]` | `F` and `G` have the same truth value |
| `["exactly", k, [x1, x2, ...]]` | exactly `k` of the listed atoms are true (`k` an int) |
| `["atleast", k, [...]]`, `["atmost", k, [...]]` | at least / at most `k` of the listed atoms are true |

Atoms are the strings in the formula (including the atoms listed inside `exactly`/`atleast`/`atmost`).

### `syllogism`, `propositional` and `must`

| Field | Type | Meaning |
|---|---|---|
| `system` | `"categorical"` \| `"propositional"` | `syllogism` is always categorical, `propositional` always propositional; `must` either |
| `premises` | list | the premises the gold is computed from: 2 or 3 categorical statements, or 2 or 3 formulas |
| `claim` | statement or formula | `syllogism` and `propositional` only: the claim the question is about |
| `options` | object | `must` only: 4 entries, option id (one capital letter) -> statement or formula of the world's `system` |
| `vocab` | object | *render only*: term or atom id -> `{"text", "neg"?, "role", "twin"}`; `role` is `core`, `chain` or `lookalike`; a lookalike's `twin` is the core id it imitates |
| `theme` | str | *render only*: vocabulary theme (categorical) or source line (propositional) |
| `chains` | list | *render only*: `[{"replaces": i, "steps": [...]}]`; the stress rendering spells premise `i` out as the `steps` through a fresh intermediate term or atom (role `chain`) |
| `distractors` | list | *render only*: 0-3 extra statements or formulas over lookalike terms or atoms, shown in stress |

Categorical premises use core terms `S`, `M`, `P` (2 premises) or `S`, `M`, `N`, `P` (3 premises);
propositional premises use atoms `p`, `q`, `r`. Other ids (`x1`, `x2`, `alt_S`, `alt_p`, ...) appear
only in `chains` and `distractors`. **The gold uses `premises` (and `claim` or `options`) only**;
the generator guarantees that the stress premise set (premises with chained ones replaced by their
steps, plus the distractors) gives the same answer, so a solver may ignore `chains`, `distractors`
and `vocab` entirely.

### `knights`

| Field | Type | Meaning |
|---|---|---|
| `people` | list of 2 or 3 `{"id", "name"}` | islanders; ids are `"a"`, `"b"`, `"c"`; `name` is *render only* |
| `statements` | list | `[{"speaker": id, "says": formula, "form", "others", "k"?}]`: what each speaker says, as a formula over person ids (atom `x` = "x is a knight"); `form`, `others` and `k` are *render only*. Each person speaks at most once; in a 3-person world one person may be silent |
| `options` | object | option id (one capital letter) -> assignment `{person id: bool}` (`true` = knight); there are `2^n` options, one per possible assignment |
| `visitor` | null or `{"who", "says"}` | *render only*: a non-islander's remark (stress only), a formula over person ids |
| `island` | str | *render only* |

### `ordering`

| Field | Type | Meaning |
|---|---|---|
| `items` | list of 4 or 5 `{"id", "name"}` | the carriers; `id` is also the option id; `name` is *render only* |
| `constraints` | list | arrival-order constraints, below |
| `slot` | int, 1..n | the position the question asks about (1 = earliest) |
| `unknown_id` | str | option id of the "Cannot be determined from the information given" option |
| `dock_b`, `distractors` | lists | *render only*: lookalike carriers at another dock and constraints about them (stress only) |
| `site`, `dock` | str, int | *render only* |

A constraint is an object with `kind` and fields; write `pos(x)` for the 1-based arrival position:

| `kind` | Fields | Holds iff |
|---|---|---|
| `before` | `a`, `b` | `pos(a) < pos(b)` (not necessarily immediately) |
| `next` | `a`, `b` | `pos(b) == pos(a) + 1` |
| `at` | `a`, `pos` | `pos(a) == pos` |
| `not_at` | `a`, `pos` | `pos(a) != pos` |
| `adjacent` | `a`, `b` | `abs(pos(a) - pos(b)) == 1` |
| `apart` | `a`, `b` | `abs(pos(a) - pos(b)) > 1` |
| `gate` | `a`, `ta`, `b`, `tb` | `(pos(a) < pos(b)) == (ta < tb)`: `ta`, `tb` are distinct same-day times `"HH:MM"` (24-hour, zero-padded), the earlier time arrived earlier |

## Gold rules

### Categorical entailment (`syllogism`, and `must` with `system: "categorical"`)

Semantics: a **model** assigns each term a set of individuals. "All A are B" holds iff every A is
a B; "No A are B" iff no A is a B; "Some A are B" iff at least one A is a B; "Some A are not B" iff
at least one A is not a B. Every term that occurs in the premises or in the statement being tested
is **non-empty** in every model (each named group has at least one member).

A statement **follows** from the premises iff it holds in every model in which all premises hold
(and every term occurring in the premises or the statement is non-empty). The premises are always
consistent (some such model exists).

(Equivalent finite check: the statement follows iff the premises plus the statement's negation,
with all those terms non-empty, have no model. Negations: all <-> some_not, no <-> some, same
`a` and `b`. Individuals can be represented by the subset of terms they belong to.)

### Propositional entailment (`propositional`, and `must` with `system: "propositional"`)

A formula **follows** from the premises iff it is true under every truth assignment to the atoms
(of the premises and the formula) that makes every premise true. The premises are always
satisfiable.

### `follows` (noul; `syllogism` and `propositional`)

`true` iff `claim` follows from `premises`.

### `must` (choice)

Options: the keys of `options`. Gold: the unique option id whose statement follows from `premises`
(exactly one does).

### `roles` (choice; `knights`)

A knight's statement is true and a knave's is false, so an assignment (person id -> bool, true =
knight) fits iff for every entry of `statements`, `says` evaluates to the speaker's value
(`["iff", speaker, says]` is true). Exactly one of the `2^n` assignments fits. Gold: the option id
whose assignment equals it. The `visitor` remark is not a constraint.

### `slot` (choice; `ordering`)

Consider every permutation of the item ids (positions 1..n) satisfying all `constraints` (at least
one does). If every such permutation has the same item at position `slot`, the gold is that item's
id; otherwise the gold is `unknown_id`. `dock_b` and `distractors` are not constraints.

`solve(world)` returns exactly one key: `{"follows": bool}`, `{"must": id}`, `{"roles": id}` or
`{"slot": id}`.

## Renderings

Both renderings of a world ask the same question with the same id, instructions, criteria and
option ids (options are listed in sorted id order). No case carries constraints. Every state states
the reading rules the gold needs:

- categorical: "'some' means at least one, possibly all; every group named has at least one
  member; a statement follows only if it is true in every situation where all the premises are
  true" (three wordings);
- propositional: facts are two-valued, "if A, then B" excludes only A true with B false, "or" is
  inclusive, and the same definition of following (three wordings);
- knights: what knights and knaves are, everyone is one or the other; in stress also that visitors
  are neither and their remarks may be true or false;
- ordering: carriers arrive one at a time (no ties), positions first (earliest) to last, "before"
  and "after" do not mean immediately unless stated; in stress also that the gate times are
  same-day clock times (earlier = earlier arrival) and that the other dock's log is not part of
  the question.

**Fair** (prose or JSON; precomputed derived facts, no distractors):

- entailment kinds: the premises in canonical wording ("All A are B.", "If A, then B.", "A, or B,
  or both.", "Not both of these hold: A; B."). A premise listed in `chains` is shown as its steps
  followed by "Together these give: <the premise>", so the composed premise is a derived fact on
  the page. The claim is quoted in the state ("Claim: ...").
- knights: each statement in plain first-person wording, followed by its truth condition in the
  third person ("[Her statement is true exactly when Théo is a knave or Mireille is a knave (or
  both).]").
- ordering: every `gate` constraint is given as the derived relation with its times ("Per the gate
  log, Beauce Cargo (06:52) arrived before Estrie Lignes (07:15).").

**Stress** (prose, JSON, log or messages; raw, longer):

- entailment kinds: premises with chained ones replaced by their steps (longer chains through
  intermediate terms or atoms), plus the distractors, in shuffled order and varied wording ("Every
  one of the A is among the B.", "Not all A are B." for some_not, "B whenever A.", ...). No
  "Together these give" line.
- knights: roundabout but equivalent wording ("Exactly 1 of us is a knave."), no truth-condition
  gloss, and the visitor's remark when present.
- ordering: varied wording, raw gate times only (24-hour or 12-hour "6:52 a.m."), and 1-2 lines
  about lookalike carriers at a separate dock.

Question instructions use one of three templates (`q_style`). `follows` criteria: true "The
premises guarantee the claim", false "The premises do not guarantee the claim". `must` options are
the canonical sentences of the option statements. `roles` options: "Mireille: knight; Théo:
knave". `slot` options: carrier names plus the unknown option.

## Knobs and traps

`meta.traps` lists the traps whose naive reader gets a definite, different answer in that
rendering, computed over the premises shown in it (fair: `premises`; stress: the stress premise set
including distractors). A reader whose premise set is inconsistent gets no definite answer and does
not fire (except as stated for knights). For `must` a reader's answer is the option it finds
entailed when there is exactly one, and "several" (a wrong answer) when more than one.
`meta.control` is true when none fires; a control then carries `shape:<trap>` tags for the traps
whose reader applied (the rendering has the trap's shape).

| Trap | Kinds | Naive reader |
|---|---|---|
| `illicit_conversion` | categorical | also accepts the converse of every "all" and "some ... not" premise (All A are B -> All B are A) |
| `some_vs_all` | categorical | reads "some" premises as "all" and "some ... not" as "no" |
| `affirming_the_consequent` | propositional | reads every top-level "if A, then B" premise as "A if and only if B" (covers affirming the consequent and denying the antecedent) |
| `distractor_premise` | entailment kinds, stress | conflates each lookalike term or atom in a distractor with its twin ("drivers based in Laval" read as "drivers based in Lévis") |
| `distractor_premise` | `ordering`, stress | applies the other dock's constraints to the lookalike carriers' twins at this dock |
| `distractor_premise` | `knights`, stress | trusts the visitor's remark; fires iff the remark is false under the solution |

All these readers only add or strengthen premises, so for `follows` a trap can fire only when the
gold is `false`, and for `slot` the dock reader can fire only when the gold is `unknown_id`. Fair
`knights` and `ordering` renderings are always controls.

Difficulty: start at 2; +1 for 3 premises (entailment kinds), for 3 islanders, or for 5
carriers; +1 in stress; +1 when a trap fires; -1 for a fair 2-premise `follows` case with no trap;
clamped to 1-5.

## Sampling and balance (informative)

Labels are fixed first with `balanced_slot` (one salt each): kind and noul truth jointly (10
slots: each block of 10 worlds holds every kind twice, and both `follows` kinds once true and once
false); whether to aim for a trap (3 of 4); whether to aim for a distractor trap (1 of 2); 2 or 3
premises; the `must` system; and, per kind occurrence, the number of islanders or carriers and the
gold's rank in the sorted option ids. The premises are then sampled around the fixed label: for
`follows`, premise sets are drawn until one has a claim with the required truth value (among
claims relating `S` and `P`, or literals, conditionals and disjunctions over two atoms), preferring
claims a naive reader gets wrong when aiming for a trap and, for true claims, claims that need more
than one premise and are not vacuously true. `must` draws a gold statement that needs more than
one premise and three non-entailed statements (including ones a naive reader would accept, when
aiming for a trap). `knights` fixes the solution, then draws statements that are true for knights
and false for knaves until the solution is unique. `ordering` fixes the gold option, builds a
target order with that carrier in `slot` (or any order for the unknown option), always includes 1-2
gate constraints, and adds true constraints until the slot is determined (then drops redundant
ones) or, for the unknown option, adds 3-5 constraints that keep it undetermined. Retries only
resample premises, never the label.
