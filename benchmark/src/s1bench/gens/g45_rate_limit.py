"""G45 `rate_limit`: which requests does a rate limiter let through?

A world is one client's request times (seconds after a reference instant) and one limiter
policy: ``fixed_window`` (N per W-second window, windows aligned on multiples of W),
``sliding_window`` (N allowed in the W seconds up to and including the request) or
``token_bucket`` (capacity C, one token added every r seconds). Rejected requests never count
against the limit. The gold is whether a numbered request is allowed (noul ``ok``) and how many
requests are rejected in all (choice ``rejected``). The full specification is
``specs/families/rate_limit.md``.

Fair renderings precompute each request's offset in seconds, its window and the refills since
the previous request; stress renderings give clock times.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import control_fields, letter_ids, md_table, numeric_options, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("policy_confused", "rejected_requests_counted", "edge_inclusive")
CLIENTS = ["key-7f3a", "partner-nordet", "mobile-app", "batch-export", "kiosk-14", "crawler-b2"]
APIS = ["quotes API", "tracking API", "search API", "upload API", "pricing API"]


def decide(world: dict[str, Any], mode: str = "") -> list[bool]:
    """Allowed (True) or rejected (False) for each request, in order."""
    policy, times = world["policy"], world["requests"]
    kind = policy["kind"]
    if mode == "policy_confused":
        kind = {
            "fixed_window": "sliding_window",
            "sliding_window": "fixed_window",
            "token_bucket": "bucket_no_refill",
        }[kind]
    count_rejected = mode == "rejected_requests_counted"
    edge = mode == "edge_inclusive"
    out: list[bool] = []
    if kind in ("fixed_window", "sliding_window"):
        limit, window = policy["limit"], policy["window"]
        counted: list[int] = []  # times of requests that count against the limit
        for t in times:
            if kind == "fixed_window":
                w = (t - 1) // window if edge and t > 0 else t // window
                used = sum(((c - 1) // window if edge and c > 0 else c // window) == w for c in counted)
            else:
                used = sum((c >= t - window) if edge else (c > t - window) for c in counted)
            ok = used < limit
            out.append(ok)
            if ok or count_rejected:
                counted.append(t)
        return out
    capacity, every = policy["capacity"], policy["refill_every"]
    tokens, last = capacity, 0
    for t in times:
        if kind != "bucket_no_refill":
            gained = (
                (t - 1) // every - (last - 1) // every if edge and last > 0 else t // every - last // every
            )
            tokens = min(capacity, tokens + gained)
        last = t
        ok = tokens >= 1
        out.append(ok)
        if ok or count_rejected:
            tokens -= 1
    return out


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    allowed = decide(world, mode)
    out: dict[str, Any] = {}
    if "ok" in world["ask"]:
        out["ok"] = allowed[world["probe"] - 1]
    if "rejected" in world["ask"]:
        out["rejected"] = allowed.count(False)
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    return [t for t in TRAPS if _answers(world, t) != truth]


def _rules(policy: dict[str, Any]) -> str:
    tail = " A rejected request does not count against the limit and uses nothing up. Requests are handled in the order listed."
    if policy["kind"] == "fixed_window":
        n, w = policy["limit"], policy["window"]
        return (
            f"Fixed-window limiter: time is cut into windows of {w} seconds starting at second 0 "
            f"(0 to {w - 1}, {w} to {2 * w - 1}, and so on). A request is allowed if fewer than {n} requests "
            f"have already been allowed in its own window; otherwise it is rejected." + tail
        )
    if policy["kind"] == "sliding_window":
        n, w = policy["limit"], policy["window"]
        return (
            f"Sliding-window limiter: a request at second t is allowed if fewer than {n} requests were "
            f"allowed at seconds later than t - {w} (a request exactly {w} seconds earlier no longer counts); "
            "otherwise it is rejected." + tail
        )
    c, r = policy["capacity"], policy["refill_every"]
    return (
        f"Token-bucket limiter: the bucket holds at most {c} tokens and is full at second 0. One token is "
        f"added at every multiple of {r} seconds (second {r}, {2 * r}, {3 * r}, ...), unless the bucket is "
        "full; a token added at the same second as a request is added first. A request is allowed if the "
        "bucket holds at least one token, and then takes one; otherwise it is rejected." + tail
    )


def _clock(base: int, t: int) -> str:
    s = base + t
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class RateLimitGenerator(Generator):
    spec = FamilySpec(
        code="G45",
        name="rate_limit",
        version=1,
        domain="ops_security",
        title="Rate limiters: fixed window, sliding window and token bucket",
        skills=("event_simulation", "window_boundaries", "state_tracking"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random, kind: str) -> dict[str, Any]:
        if kind == "token_bucket":
            policy: dict[str, Any] = {
                "kind": kind,
                "capacity": rng.randint(2, 5),
                "refill_every": rng.choice([5, 10, 15, 20, 30]),
            }
            unit = policy["refill_every"]
        else:
            policy = {"kind": kind, "limit": rng.randint(2, 5), "window": rng.choice([10, 20, 30, 60])}
            unit = policy["window"]
        times, t = [], rng.randint(0, unit // 2)
        for _ in range(rng.randint(8, 16)):
            times.append(t)
            roll = rng.random()
            if roll < 0.2:
                t += 0 if rng.random() < 0.4 else 1
            elif roll < 0.45:  # land exactly on a window or refill edge
                t = (t // unit + 1) * unit - rng.choice([0, 0, 1])
            else:
                t += rng.randint(1, max(2, unit // 2))
        return {
            "client": rng.choice(CLIENTS),
            "api": rng.choice(APIS),
            "origin_clock": rng.randrange(6, 22) * 3600 + rng.choice([0, 900, 1800, 2700]),
            "policy": policy,
            "requests": times,
        }

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_ok = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["ok"], ["rejected"], ["ok", "rejected"], ["ok", "rejected"])[
            balanced_slot(name, index, 4, salt="ask")
        ]
        kind = ("fixed_window", "sliding_window", "token_bucket")[balanced_slot(name, index, 3, salt="kind")]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(6000):
            world = self._draw(rng, kind)
            allowed = decide(world)
            n_rejected = allowed.count(False)
            if not 1 <= n_rejected <= len(allowed) - 3:
                continue
            naive = [decide(world, t) for t in TRAPS]
            pool = [i + 1 for i, a in enumerate(allowed) if a == want_ok and i > 0]
            baits = [i for i in pool if any(nv[i - 1] != want_ok for nv in naive)]
            if not pool:
                continue
            world["ask"] = ask
            world["probe"] = rng.choice(baits or pool) if "ok" in ask else None
            world["rejected_options"] = None
            if "rejected" in ask:
                others = numeric_options(
                    rng, n_rejected, [nv.count(False) for nv in naive], rng.choice([4, 5]), hi=len(allowed)
                )
                ids = letter_ids(rng, len(others) + 1)
                world["rejected_options"] = place(
                    rng, n_rejected, others, ids, target_rank(name, index, len(ids))
                )
            if attempt < 4500 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        answers = _answers(world)
        if "rejected" in answers:
            answers["rejected"] = next(
                oid for oid, v in world["rejected_options"].items() if v == answers["rejected"]
            )
        return answers

    def explain(self, world: dict[str, Any]) -> str | None:
        allowed = decide(world)
        marks = " ".join(f"{t}{'+' if a else 'x'}" for t, a in zip(world["requests"], allowed, strict=True))
        fired = fired_traps(world, "stress")
        return f"{world['policy']['kind']}: {marks} ({allowed.count(False)} rejected)" + (
            f"; traps: {', '.join(fired)}" if fired else ""
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        questions: dict[str, Any] = {}
        if "ok" in world["ask"]:
            questions["ok"] = {
                "type": "noul",
                "instructions": f"Does the limiter allow request number {world['probe']}?",
            }
        if "rejected" in world["ask"]:
            questions["rejected"] = {
                "type": "choice",
                "instructions": "How many of the listed requests does the limiter reject in total?",
                "criteria": {oid: f"{v} rejected" for oid, v in sorted(world["rejected_options"].items())},
            }
        return questions

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        policy, times, base = world["policy"], world["requests"], world["origin_clock"]
        rules = _rules(policy)
        head = f"Client {world['client']} calling the {world['api']}."
        fmt: Format
        state: Any
        if regime == "fair":
            rows = []
            for i, t in enumerate(times):
                row: dict[str, Any] = {"request": i + 1, "second": t}
                if policy["kind"] == "fixed_window":
                    w = t // policy["window"]
                    row["window"] = f"{w * policy['window']} to {(w + 1) * policy['window'] - 1}"
                elif policy["kind"] == "sliding_window":
                    row["counts_allowed_requests_later_than_second"] = t - policy["window"]
                else:
                    prev = times[i - 1] if i else 0
                    row["tokens_added_since_previous_request"] = (
                        t // policy["refill_every"] - prev // policy["refill_every"]
                    )
                rows.append(row)
            fmt = rng.choice(["table", "json"])
            if fmt == "json":
                state = {"traffic": head, "limiter": rules, "requests_with_precomputed_columns": rows}
            else:
                note = (
                    "For request 1 the last column counts tokens added since second 0 (the bucket cannot exceed its capacity)."
                    if policy["kind"] == "token_bucket"
                    else "The last column is precomputed."
                )
                state = "\n".join(
                    [
                        f"{head} Times are in seconds after the reference instant. {rules}",
                        note,
                        "",
                        md_table([k.replace("_", " ") for k in rows[0]], [list(r.values()) for r in rows]),
                    ]
                )
        else:
            origin = f"Second 0 is {_clock(base, 0)}."
            stamps = [_clock(base, t) for t in times]
            fmt = rng.choice(["log", "table", "json"])
            if fmt == "json":
                state = {
                    "traffic": head,
                    "limiter": rules,
                    "time_reference": origin,
                    "requests": [{"n": i + 1, "at": s} for i, s in enumerate(stamps)],
                }
            elif fmt == "table":
                state = "\n".join(
                    [
                        f"{head} {rules} {origin}",
                        "",
                        md_table(["request", "received at"], [[i + 1, s] for i, s in enumerate(stamps)]),
                    ]
                )
            else:
                state = "\n".join(
                    [f"# {head}", f"# {rules}", f"# {origin}"]
                    + [
                        f"{s} req={i + 1:02d} client={world['client']} GET /v1/{world['api'].split()[0]}"
                        for i, s in enumerate(stamps)
                    ]
                )
        traps, control, tags = control_fields(fired_traps(world, regime), ["edge_inclusive"])
        difficulty = 2 + (regime == "stress") + (policy["kind"] != "fixed_window") + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=[*tags, f"policy:{policy['kind']}"],
        )


GENERATOR = RateLimitGenerator()
