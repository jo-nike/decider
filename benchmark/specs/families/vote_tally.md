# G36 `vote_tally`: motions and ranked-ballot elections under stated rules

Domain `documents_policy`, category `G36_vote_tally`, default 250 cases (125 worlds, fair then
stress). Generator `src/s1bench/gens/g36_vote_tally.py`, version 1.

Two kinds of world, told apart by `kind`.

## World schema: `kind == "motion"`

| Field | Type | Meaning |
|---|---|---|
| `body`, `motion` | str | *render only* |
| `members` | int | all members of the body |
| `present` | int | members present; every member present votes yes, no or abstains, so `present == yes + no + abstain` |
| `yes`, `no`, `abstain` | int | the votes |
| `quorum` | `{num, den, strict}` | quorum is met iff `present > num/den * members` when `strict`, `present >= num/den * members` otherwise |
| `threshold` | `{base, num, den, strict}` | `base` is `"cast"` (yes + no; abstentions are not votes cast), `"present"` or `"members"` |
| `ask` | list | `["passes"]` or `["quorum", "passes"]` |

Gold (use exact fractions, never floats):

- `quorum` (noul): the quorum test above.
- `passes` (noul): `true` iff quorum is met **and** `yes > num/den * B` when `threshold.strict`
  (`yes >= num/den * B` otherwise), where `B` is the base count named by `threshold.base`.

## World schema: `kind == "irv"`

| Field | Type | Meaning |
|---|---|---|
| `body`, `office` | str | *render only* |
| `candidates` | list of 3-4 str | candidate ids |
| `ballots` | list | groups `{count, ranking}`: `count` identical ballots, each ranking some or all candidates, first choice first |
| `ask` | list | `["winner"]` or `["winner", "lead"]` |

Gold, instant runoff: all candidates start in the race. Repeat: each ballot counts for the
highest-ranked candidate on it who is still in the race; a ballot that ranks no remaining
candidate does not count in that round. If a candidate has strictly more than half of the ballots
counting in that round, that candidate wins. Otherwise eliminate the candidate with the fewest
ballots in that round and count again. Worlds are built so that no elimination ever involves a
tie for last, the first round has a single leader, and it takes at least two rounds.

- `winner` (choice over the candidate ids): the instant-runoff winner.
- `lead` (noul): `true` iff the candidate with the most ballots in the first round is the winner.

## Constraints written into cases

Motion with both questions: `implies(passes is true, quorum is true)`. IRV with both: for each
candidate, `implies(winner is <c>, lead is <c is the first-round leader>)`.

## Renderings

Both regimes state the rules. **fair** precomputes, for motions, the fraction of the members,
the number of votes cast and the fraction of the threshold base; for IRV, the first-round totals
and the majority needed in round one. **stress** gives raw counts (prose, JSON, email, chat) or
raw ballot groups.

## Traps

Motion: `abstentions_counted_as_cast` (stress only), `exactly_the_fraction_is_enough` (strict
"more than" read as "at least"), `quorum_ignored`. IRV: `first_round_leader` (the first-round
leader is taken as the winner).
