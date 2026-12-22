"""Independent solver for the `negation` family, written from specs/families/negation.md only."""

from __future__ import annotations

# Step 1: cue id -> (frame, flag).
_CUES = {
    "plain_pos": ("fact", True),
    "plain_neg": ("fact", False),
    "confirmed": ("confirmed", True),
    "unconfirmed": ("confirmed", False),
    "ruled_out": ("ruled_out", True),
    "not_ruled_out": ("ruled_out", False),
    "denies": ("denial", False),
    "no_longer": ("fact", False),
    "earlier": ("past", True),
    "still": ("fact", True),
    "no_change": ("fact", True),
    "failed_to": ("fact", False),
    "did_not_fail": ("fact", True),
    "never": ("fact", False),
    "without": ("fact", False),
    "unless": ("conditional", False),
    "hedged": ("hedge", True),
    "no_report": ("claim", False),
    "reported": ("claim", True),
    "endorsed": ("fact", True),
    "overruled_claim": ("fact", False),
    "refuted_denial": ("fact", True),
    "none_of": ("fact", False),
    "all_of": ("fact", True),
    "not_all": ("open", False),
    "all_except": ("fact", False),
    "none_except": ("fact", True),
    "none_left_un": ("fact", True),
}

# Step 3: the only asserted resolved pairs.
_ASSERTED = {("fact", True), ("confirmed", True)}


def _asserted(slot: dict) -> bool:
    frame, flag = _CUES[slot["cue"]]
    # Step 2: each outer negation flips the flag, frame unchanged.
    if slot.get("wraps", 0) % 2:
        flag = not flag
    return (frame, flag) in _ASSERTED


def solve(world: dict) -> dict:
    by_fact = {slot["fact"]: slot for slot in world["slots"] if not slot.get("decoy", False)}
    return {f: f in by_fact and _asserted(by_fact[f]) for f in world["ask"]}
