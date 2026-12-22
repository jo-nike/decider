"""Independent solver for the `vote_tally` family, written from specs/families/vote_tally.md only."""

from __future__ import annotations


def _reaches(count: int, rule: dict, base: int) -> bool:
    """count > num/den * base (strict) or >=, in exact integer arithmetic (den > 0)."""
    lhs = count * rule["den"]
    rhs = rule["num"] * base
    return lhs > rhs if rule["strict"] else lhs >= rhs


def _motion(world: dict) -> dict:
    quorum = _reaches(world["present"], world["quorum"], world["members"])
    threshold = world["threshold"]
    base = threshold["base"]
    if base == "cast":
        b = world["yes"] + world["no"]
    elif base == "present":
        b = world["present"]
    elif base == "members":
        b = world["members"]
    else:
        raise ValueError(f"unknown base {base!r}")
    return {"quorum": quorum, "passes": quorum and _reaches(world["yes"], threshold, b)}


def _tally(ballots: list[dict], remaining: list[str]) -> dict[str, int]:
    totals = dict.fromkeys(remaining, 0)
    for group in ballots:
        for cand in group["ranking"]:
            if cand in totals:
                totals[cand] += group["count"]
                break
    return totals


def _irv(world: dict) -> dict:
    ballots = world["ballots"]
    remaining = list(world["candidates"])
    first = _tally(ballots, remaining)
    top = max(first.values())
    leaders = [c for c, n in first.items() if n == top]
    assert len(leaders) == 1, f"first round has no single leader: {first}"
    while True:
        totals = _tally(ballots, remaining)
        counting = sum(totals.values())
        winners = [c for c, n in totals.items() if 2 * n > counting]
        if winners:
            winner = winners[0]
            break
        low = min(totals.values())
        last = [c for c, n in totals.items() if n == low]
        assert len(last) == 1, f"tie for last: {totals}"
        remaining.remove(last[0])
    return {"winner": winner, "lead": winner == leaders[0]}


def solve(world: dict) -> dict:
    kind = world["kind"]
    if kind == "motion":
        full = _motion(world)
    elif kind == "irv":
        full = _irv(world)
    else:
        raise ValueError(f"unknown kind {kind!r}")
    return {qid: full[qid] for qid in world["ask"]}
