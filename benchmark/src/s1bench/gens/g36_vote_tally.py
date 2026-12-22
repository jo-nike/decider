"""G36 `vote_tally`: does a motion pass, and who wins a ranked-ballot election, under stated rules?

Two kinds of world. ``motion``: a body with M members, the members present, their yes / no /
abstain votes, a quorum rule and a passing threshold whose base is the votes cast (abstentions
excluded), the members present or all members; gold ``quorum`` and ``passes`` (noul). ``irv``:
3-4 candidates and ballot groups with (possibly partial) rankings, counted by instant runoff;
gold ``winner`` (choice) and ``lead`` (noul: does the first-round leader win?). The full
specification is ``specs/families/vote_tally.md``.

Fair renderings precompute the bases, the fractions and the first-round totals; stress renderings
give raw counts and ballots.
"""

from __future__ import annotations

import random
from fractions import Fraction
from typing import Any

from s1bench.gens._common import TOWNS, control_fields, md_table, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = (
    "abstentions_counted_as_cast",
    "exactly_the_fraction_is_enough",
    "quorum_ignored",
    "first_round_leader",
)
BODIES = ["housing co-op board", "parent council", "curling club assembly", "union local executive", "condo owners' meeting", "food bank board"]  # fmt: skip
MOTIONS = ["raise the annual dues", "replace the roof this year", "hire a part-time coordinator", "amend bylaw 7", "sell the old van", "move the meeting night"]  # fmt: skip
CANDIDATES = {
    "arsenault": "Arsenault", "bouchard": "Bouchard", "cote": "Côté", "dufour": "Dufour", "gagnon": "Gagnon",
    "lavoie": "Lavoie", "morin": "Morin", "pelletier": "Pelletier", "roy": "Roy", "tremblay": "Tremblay",
}  # fmt: skip
FRACTION_WORDS = {(1, 2): "half", (2, 3): "two thirds", (1, 3): "one third", (3, 4): "three quarters", (3, 5): "three fifths"}  # fmt: skip
BASE_WORDS = {"cast": "the votes cast (yes plus no; abstentions are not votes cast)", "present": "the members present", "members": "all members of the body"}  # fmt: skip


# ---- gold: motion ----------------------------------------------------------------------------


def _meets(count: int, rule: dict[str, Any], base: int, mode: str = "") -> bool:
    bar = Fraction(rule["num"], rule["den"]) * base
    if rule["strict"] and mode != "exactly_the_fraction_is_enough":
        return count > bar
    return count >= bar


def motion_result(world: dict[str, Any], mode: str = "") -> tuple[bool, bool]:
    """(quorum met, motion passes)."""
    quorum = _meets(world["present"], world["quorum"], world["members"], mode)
    cast = world["yes"] + world["no"] + (world["abstain"] if mode == "abstentions_counted_as_cast" else 0)
    base = {"cast": cast, "present": world["present"], "members": world["members"]}[
        world["threshold"]["base"]
    ]
    enough = _meets(world["yes"], world["threshold"], base, mode)
    return quorum, enough and (quorum or mode == "quorum_ignored")


# ---- gold: instant runoff --------------------------------------------------------------------


def irv_rounds(world: dict[str, Any]) -> list[dict[str, int]]:
    """Tally per round among the candidates still in the race; the last round has a majority winner."""
    alive = list(world["candidates"])
    rounds = []
    while True:
        tally = dict.fromkeys(alive, 0)
        for ballot in world["ballots"]:
            choice = next((c for c in ballot["ranking"] if c in tally), None)
            if choice is not None:
                tally[choice] += ballot["count"]
        rounds.append(tally)
        counting = sum(tally.values())
        leader = max(tally, key=lambda c: tally[c])
        if 2 * tally[leader] > counting or len(alive) == 1:
            return rounds
        alive.remove(min(tally, key=lambda c: tally[c]))


def irv_clean(world: dict[str, Any]) -> bool:
    """No tie for last place in any round that eliminates, and no tie for first in round one."""
    rounds = irv_rounds(world)
    first = sorted(rounds[0].values())
    if first[-1] == first[-2]:
        return False
    for tally in rounds[:-1]:
        low = sorted(tally.values())
        if low[0] == low[1]:
            return False
    last = rounds[-1]
    return 2 * max(last.values()) > sum(last.values())


def irv_winner(world: dict[str, Any]) -> str:
    last = irv_rounds(world)[-1]
    return max(last, key=lambda c: last[c])


def _leader(world: dict[str, Any]) -> str:
    first = irv_rounds(world)[0]
    return max(first, key=lambda c: first[c])


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if world["kind"] == "motion":
        quorum, passes = motion_result(world, mode)
        if "quorum" in world["ask"]:
            out["quorum"] = quorum
        if "passes" in world["ask"]:
            out["passes"] = passes
        return out
    winner = _leader(world) if mode == "first_round_leader" else irv_winner(world)
    if "winner" in world["ask"]:
        out["winner"] = winner
    if "lead" in world["ask"]:
        out["lead"] = winner == _leader(world)
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    kinds = TRAPS[:3] if world["kind"] == "motion" else TRAPS[3:]
    modes = [t for t in kinds if not (regime == "fair" and t == "abstentions_counted_as_cast")]
    return [t for t in modes if _answers(world, t) != truth]


def _shapes(world: dict[str, Any]) -> list[str]:
    if world["kind"] == "irv":
        return ["first_round_leader"]
    out = ["quorum_ignored"]
    if world["abstain"] and world["threshold"]["base"] == "cast":
        out.insert(0, "abstentions_counted_as_cast")
    return out


# ---- text ------------------------------------------------------------------------------------


def _bar(rule: dict[str, Any]) -> str:
    word = FRACTION_WORDS[(rule["num"], rule["den"])]
    return f"more than {word} of" if rule["strict"] else f"at least {word} of"


def _motion_rules(world: dict[str, Any]) -> str:
    return (
        f"Quorum: {_bar(world['quorum'])} all members of the body must be present. Without quorum no "
        f"motion can pass. A motion passes when the yes votes are {_bar(world['threshold'])} "
        f"{BASE_WORDS[world['threshold']['base']]}. Every member present votes yes, no or abstains."
    )


IRV_RULES = (
    "Counting rule (instant runoff): each ballot counts for the highest-ranked candidate on it who is "
    "still in the race. A candidate with more than half of the ballots still counting wins. Otherwise "
    "the candidate with the fewest ballots is eliminated and the ballots are counted again. A ballot "
    "that ranks no remaining candidate stops counting."
)


def _dec(value: Fraction) -> str:
    if value.denominator == 1:
        return str(int(value))
    text = f"{float(value):.2f}".rstrip("0")
    return text if 100 % value.denominator == 0 else f"about {text}"


class VoteTallyGenerator(Generator):
    spec = FamilySpec(
        code="G36",
        name="vote_tally",
        version=1,
        domain="documents_policy",
        title="Votes under stated rules: quorum, thresholds and instant-runoff counts",
        skills=("threshold_fractions", "rule_application", "multi_round_counting"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw_motion(self, rng: random.Random) -> dict[str, Any]:
        members = rng.randint(9, 30)
        quorum = rng.choice(
            [
                {"num": 1, "den": 2, "strict": True},
                {"num": 1, "den": 2, "strict": False},
                {"num": 2, "den": 3, "strict": False},
                {"num": 1, "den": 3, "strict": False},
            ]
        )
        need = Fraction(quorum["num"], quorum["den"]) * members
        present = max(3, min(members, int(need) + rng.choice([-1, 0, 0, 1, 1, 2, 4])))
        threshold = rng.choice(
            [
                {"base": "cast", "num": 1, "den": 2, "strict": True},
                {"base": "cast", "num": 2, "den": 3, "strict": False},
                {"base": "present", "num": 1, "den": 2, "strict": True},
                {"base": "present", "num": 2, "den": 3, "strict": False},
                {"base": "members", "num": 1, "den": 2, "strict": True},
                {"base": "cast", "num": 3, "den": 5, "strict": False},
                {"base": "cast", "num": 3, "den": 4, "strict": False},
            ]
        )
        abstain = rng.choice([0, 0, 1, 2, 3]) if present > 4 else 0
        cast = present - abstain
        centre = int(
            Fraction(threshold["num"], threshold["den"])
            * {"cast": cast, "present": present, "members": members}[threshold["base"]]
        )
        yes = max(0, min(cast, centre + rng.choice([-1, 0, 0, 1, 1])))
        return {
            "kind": "motion",
            "body": f"{rng.choice(TOWNS)} {rng.choice(BODIES)}",
            "motion": rng.choice(MOTIONS),
            "members": members,
            "present": present,
            "yes": yes,
            "no": cast - yes,
            "abstain": abstain,
            "quorum": quorum,
            "threshold": threshold,
        }

    def _draw_irv(self, rng: random.Random) -> dict[str, Any]:
        candidates = rng.sample(sorted(CANDIDATES), rng.choice([3, 3, 4]))
        ballots, seen = [], set()
        for _ in range(rng.randint(5, 8)):
            ranking = tuple(rng.sample(candidates, rng.randint(1, len(candidates))))
            if ranking in seen:
                continue
            seen.add(ranking)
            ballots.append({"count": rng.randint(2, 19), "ranking": list(ranking)})
        return {
            "kind": "irv",
            "body": f"{rng.choice(TOWNS)} {rng.choice(BODIES)}",
            "office": rng.choice(["chair", "treasurer", "secretary", "delegate"]),
            "candidates": candidates,
            "ballots": ballots,
        }

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        kind = "motion" if balanced_slot(name, index, 5, salt="kind") < 3 else "irv"
        want = balanced_slot(name, index, 2, salt="truth") == 0
        # a passing motion needs quorum; two thirds of the failing ones fail for lack of quorum
        want_quorum = want or balanced_slot(name, index, 3, salt="quorum") == 0
        variant = balanced_slot(name, index, 3, salt="ask")
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(8000):
            if kind == "motion":
                world = self._draw_motion(rng)
                world["ask"] = (["passes"], ["quorum", "passes"], ["quorum", "passes"])[variant]
                quorum, passes = motion_result(world)
                if passes != want or quorum != want_quorum:
                    continue
            else:
                world = self._draw_irv(rng)
                world["ask"] = (["winner"], ["winner", "lead"], ["winner", "lead"])[variant]
                if not irv_clean(world) or len(irv_rounds(world)) < 2:
                    continue
                if (irv_winner(world) == _leader(world)) != want:
                    continue
                order = sorted(world["candidates"])
                if order.index(irv_winner(world)) != target_rank(name, index, len(order)):
                    continue
            if attempt < 6000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _answers(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        fired = fired_traps(world, "stress")
        tail = f"; stress traps: {', '.join(fired)}" if fired else ""
        if world["kind"] == "motion":
            quorum, passes = motion_result(world)
            return (
                f"{world['present']} of {world['members']} present (quorum {'met' if quorum else 'not met'}); "
                f"yes {world['yes']}, no {world['no']}, abstain {world['abstain']}; motion "
                f"{'passes' if passes else 'fails'}{tail}"
            )
        rounds = "; ".join(
            f"round {i + 1}: " + ", ".join(f"{c} {n}" for c, n in t.items())
            for i, t in enumerate(irv_rounds(world))
        )
        return f"{rounds}; winner {irv_winner(world)}{tail}"

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        questions: dict[str, Any] = {}
        if "quorum" in world["ask"]:
            questions["quorum"] = {
                "type": "noul",
                "instructions": "Is the quorum requirement met at this meeting?",
            }
        if "passes" in world["ask"]:
            questions["passes"] = {
                "type": "noul",
                "instructions": f"Under the stated rules, does the motion to {world['motion']} pass?",
            }
        if "winner" in world["ask"]:
            questions["winner"] = {
                "type": "choice",
                "instructions": f"Under the counting rule, which candidate is elected {world['office']}?",
                "criteria": {c: f"Candidate {CANDIDATES[c]}" for c in sorted(world["candidates"])},
            }
        if "lead" in world["ask"]:
            questions["lead"] = {
                "type": "noul",
                "instructions": "Is the candidate with the most first-choice ballots also the candidate who is elected?",
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] == ["quorum", "passes"]:
            return [{"kind": "implies", "a": {"q": "passes", "is": True}, "b": {"q": "quorum", "is": True}}]
        if world["ask"] == ["winner", "lead"]:
            return [
                {
                    "kind": "implies",
                    "a": {"q": "winner", "is": c},
                    "b": {"q": "lead", "is": c == _leader(world)},
                }
                for c in sorted(world["candidates"])
            ]
        return []

    def _render_motion(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> tuple[Any, Format]:
        rules = _motion_rules(world)
        head = f"{world['body']}: motion to {world['motion']}."
        counts = (
            f"The body has {world['members']} members; {world['present']} are present. Votes: "
            f"{world['yes']} yes, {world['no']} no, {world['abstain']} abstaining."
        )
        if regime == "fair":
            cast = world["yes"] + world["no"]
            base = {"cast": cast, "present": world["present"], "members": world["members"]}[
                world["threshold"]["base"]
            ]
            q, t = world["quorum"], world["threshold"]
            facts = [
                f"{FRACTION_WORDS[(q['num'], q['den'])]} of the {world['members']} members is {_dec(Fraction(q['num'], q['den']) * world['members'])}",
                f"votes cast (yes plus no) total {cast}",
                f"{FRACTION_WORDS[(t['num'], t['den'])]} of the threshold base ({base}) is {_dec(Fraction(t['num'], t['den']) * base)}",
            ]
            if rng.random() < 0.5:
                return (
                    {
                        "body": world["body"],
                        "motion": world["motion"],
                        "rules": rules,
                        "members": world["members"],
                        "present": world["present"],
                        "votes": {"yes": world["yes"], "no": world["no"], "abstain": world["abstain"]},
                        "precomputed": facts,
                    },
                    "json",
                )
            return f"{head} {rules} {counts} Precomputed: " + "; ".join(facts) + ".", "prose"
        style = rng.choice(["prose", "json", "email", "messages"])
        if style == "json":
            return (
                {
                    "body": world["body"],
                    "motion": world["motion"],
                    "bylaws": rules,
                    "roll": {"members": world["members"], "present": world["present"]},
                    "votes": {"yes": world["yes"], "no": world["no"], "abstain": world["abstain"]},
                },
                "json",
            )
        if style == "email":
            return (
                f"Subject: minutes, motion to {world['motion']}\n\nMembers,\n\n{counts}\n\n"
                f"For reference, the bylaws say: {rules}\n\nThe secretary",
                "email",
            )
        if style == "messages":
            return (
                [
                    {"role": "system", "content": f"{world['body']}. Bylaws: {rules}"},
                    {
                        "role": "user",
                        "content": f"Roll call done: {world['present']} of our {world['members']} members are here.",
                    },
                    {
                        "role": "user",
                        "content": f"On the motion to {world['motion']}: in favour {world['yes']}, against {world['no']}, abstaining {world['abstain']}.",
                    },
                ],
                "messages",
            )
        return f"{head} {counts} {rules}", "prose"

    def _render_irv(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> tuple[Any, Format]:
        head = f"{world['body']}: election of the {world['office']}."
        ballots = world["ballots"]

        def ranking(b: dict[str, Any]) -> str:
            return " > ".join(CANDIDATES[c] for c in b["ranking"])

        names = ", ".join(CANDIDATES[c] for c in world["candidates"])
        if regime == "fair":
            first = irv_rounds(world)[0]
            total = sum(first.values())
            facts = (
                "Precomputed first-choice totals: "
                + ", ".join(f"{CANDIDATES[c]} {n}" for c, n in first.items())
                + f"; {total} ballots in all, so in the first round more than half means at least {total // 2 + 1} "
                "(in later rounds only the ballots still counting are the base)."
            )
            if rng.random() < 0.5:
                return (
                    "\n".join(
                        [
                            f"{head} Candidates: {names}.",
                            IRV_RULES,
                            "",
                            md_table(
                                ["ballots", "ranking, first choice first"],
                                [[b["count"], ranking(b)] for b in ballots],
                            ),
                            "",
                            facts,
                        ]
                    ),
                    "table",
                )
            return (
                f"{head} Candidates: {names}. {IRV_RULES} Ballots (first choice first): "
                + "; ".join(f"{b['count']} ballots {ranking(b)}" for b in ballots)
                + f". {facts}",
                "prose",
            )
        style = rng.choice(["table", "json", "log"])
        if style == "json":
            return (
                {
                    "election": head,
                    "candidates": [CANDIDATES[c] for c in world["candidates"]],
                    "counting_rule": IRV_RULES,
                    "ballot_groups": [
                        {"ballots": b["count"], "ranking": [CANDIDATES[c] for c in b["ranking"]]}
                        for b in ballots
                    ],
                },
                "json",
            )
        if style == "log":
            return (
                "\n".join(
                    [f"# {head} Candidates: {names}.", f"# {IRV_RULES}"]
                    + [f"BALLOTS n={b['count']:02d} ranking={ranking(b)}" for b in ballots]
                ),
                "log",
            )
        return (
            "\n".join(
                [
                    f"{head} Candidates: {names}.",
                    IRV_RULES,
                    "",
                    md_table(
                        ["ballots", "ranking, first choice first"],
                        [[b["count"], ranking(b)] for b in ballots],
                    ),
                ]
            ),
            "table",
        )

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        if world["kind"] == "motion":
            state, fmt = self._render_motion(world, regime, rng)
            hard = world["threshold"]["base"] != "cast"
        else:
            state, fmt = self._render_irv(world, regime, rng)
            hard = len(world["candidates"]) == 4
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world))
        difficulty = 1 + (regime == "stress") + hard + (world["kind"] == "irv") + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=[*tags, f"kind:{world['kind']}"],
            constraints=self._constraints(world),
        )


GENERATOR = VoteTallyGenerator()
