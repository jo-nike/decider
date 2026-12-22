"""Independent solver for the `rate_limit` family, written from specs/families/rate_limit.md only."""

from __future__ import annotations


def _fixed_window(times: list[int], limit: int, window: int) -> list[bool]:
    allowed_in: dict[int, int] = {}
    out = []
    for t in times:
        w = t // window
        ok = allowed_in.get(w, 0) < limit
        if ok:
            allowed_in[w] = allowed_in.get(w, 0) + 1
        out.append(ok)
    return out


def _sliding_window(times: list[int], limit: int, window: int) -> list[bool]:
    allowed_times: list[int] = []
    out = []
    for t in times:
        recent = sum(1 for earlier in allowed_times if earlier > t - window)
        ok = recent < limit
        if ok:
            allowed_times.append(t)
        out.append(ok)
    return out


def _token_bucket(times: list[int], capacity: int, refill_every: int) -> list[bool]:
    tokens = capacity
    previous = 0
    out = []
    for t in times:
        # refills at positive multiples of refill_every in (previous, t]
        added = t // refill_every - previous // refill_every
        tokens = min(capacity, tokens + added)
        previous = t
        ok = tokens >= 1
        if ok:
            tokens -= 1
        out.append(ok)
    return out


def _decisions(policy: dict, times: list[int]) -> list[bool]:
    kind = policy["kind"]
    if kind == "fixed_window":
        return _fixed_window(times, policy["limit"], policy["window"])
    if kind == "sliding_window":
        return _sliding_window(times, policy["limit"], policy["window"])
    if kind == "token_bucket":
        return _token_bucket(times, policy["capacity"], policy["refill_every"])
    raise ValueError(f"unknown policy kind {kind!r}")


def solve(world: dict) -> dict:
    allowed = _decisions(world["policy"], world["requests"])
    out: dict = {}
    if "ok" in world["ask"]:
        out["ok"] = allowed[world["probe"] - 1]
    if "rejected" in world["ask"]:
        rejected = allowed.count(False)
        matches = [oid for oid, n in world["rejected_options"].items() if n == rejected]
        assert len(matches) == 1, f"expected exactly one option for {rejected}, got {matches}"
        out["rejected"] = matches[0]
    return out
