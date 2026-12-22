"""Independent solver for the `glob_match` family, written from specs/families/glob_match.md only."""

from __future__ import annotations


def _tokens(pattern: str) -> list[str]:
    """Left to right; two adjacent stars always form one `**` token."""
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append("**")
            i += 2
        else:
            out.append(pattern[i])
            i += 1
    return out


def _matches(pattern: str, path: str) -> bool:
    tokens = _tokens(pattern)
    # reach = set of path offsets the tokens consumed so far can end at.
    reach = {0}
    for tok in tokens:
        nxt: set[int] = set()
        for pos in reach:
            if tok == "**":
                nxt.update(range(pos, len(path) + 1))
            elif tok == "*":
                end = pos
                nxt.add(end)
                while end < len(path) and path[end] != "/":
                    end += 1
                    nxt.add(end)
            elif tok == "?":
                if pos < len(path) and path[pos] != "/":
                    nxt.add(pos + 1)
            elif pos < len(path) and path[pos] == tok:
                nxt.add(pos + 1)
        reach = nxt
        if not reach:
            return False
    return len(path) in reach


def solve(world: dict) -> dict:
    rules = world["rules"]
    path = world["path"]
    out: dict = {}
    for qid in world["ask"]:
        if qid == "hit":
            out["hit"] = _matches(rules[world["probe"] - 1]["pattern"], path)
        elif qid == "owner":
            owners = [r["owner"] for r in rules if _matches(r["pattern"], path)]
            if not owners:
                out["owner"] = world["default"]
            elif world["precedence"] == "first":
                out["owner"] = owners[0]
            elif world["precedence"] == "last":
                out["owner"] = owners[-1]
            else:
                raise ValueError(f"unknown precedence {world['precedence']!r}")
        else:
            raise ValueError(f"unknown question {qid!r}")
    return out
