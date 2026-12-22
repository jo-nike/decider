"""G32 `workflow_fsm`: where does an item end up after a sequence of workflow events?

A world is a workflow (states and a transition table), the start state, the policy for an event
that has no transition from the current state (``ignore``: nothing changes; ``halt``: the item
moves to ``suspended`` for good) and the item's events with sequence numbers. The gold is the
final state (choice ``final``) and whether the item was ever in a named state (noul ``reached``).
The full specification is ``specs/families/workflow_fsm.md``.

Fair renderings list the item's own events in sequence order; stress renderings list them in
arrival order (not sequence order), mixed with events of other items.
"""

from __future__ import annotations

import random
from itertools import pairwise
from typing import Any

from s1bench.gens._common import control_fields, md_table, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("event_implies_target", "policy_swapped", "listed_order")
HALT = "suspended"
THEMES: dict[str, dict[str, Any]] = {
    "purchase_order": {
        "prefix": "PO",
        "start": "draft",
        "table": [
            ("draft", "submit", "submitted"), ("submitted", "approve", "approved"), ("submitted", "reject", "draft"),
            ("approved", "place_order", "ordered"), ("ordered", "receive", "received"), ("received", "close", "closed"),
            ("draft", "cancel", "cancelled"), ("submitted", "cancel", "cancelled"), ("approved", "cancel", "cancelled"),
            ("approved", "revise", "draft"), ("closed", "reopen", "received"),
        ],
    },
    "support_ticket": {
        "prefix": "TK",
        "start": "new",
        "table": [
            ("new", "triage", "triaged"), ("triaged", "assign", "in_progress"), ("in_progress", "ask_customer", "waiting"),
            ("waiting", "customer_reply", "in_progress"), ("in_progress", "resolve", "resolved"),
            ("resolved", "reopen", "in_progress"), ("resolved", "confirm", "closed"), ("new", "close", "closed"),
            ("triaged", "close", "closed"), ("waiting", "timeout", "resolved"),
        ],
    },
    "deployment": {
        "prefix": "DEP",
        "start": "queued",
        "table": [
            ("queued", "start", "building"), ("building", "build_ok", "testing"), ("building", "build_fail", "failed"),
            ("testing", "tests_ok", "staging"), ("testing", "tests_fail", "failed"), ("staging", "promote", "live"),
            ("live", "rollback", "rolled_back"), ("failed", "retry", "queued"), ("rolled_back", "retry", "queued"),
            ("staging", "abort", "failed"),
        ],
    },
    "insurance_claim": {
        "prefix": "CL",
        "start": "filed",
        "table": [
            ("filed", "open_review", "under_review"), ("under_review", "request_info", "info_requested"),
            ("info_requested", "info_received", "under_review"), ("under_review", "approve", "approved"),
            ("under_review", "deny", "denied"), ("approved", "pay", "paid"), ("denied", "appeal", "under_review"),
            ("info_requested", "deadline_passed", "denied"),
        ],
    },
    "library_item": {
        "prefix": "LB",
        "start": "available",
        "table": [
            ("available", "reserve", "reserved"), ("reserved", "pick_up", "on_loan"), ("available", "check_out", "on_loan"),
            ("reserved", "cancel", "available"), ("on_loan", "return", "available"), ("on_loan", "due_date_passed", "overdue"),
            ("overdue", "return", "available"), ("overdue", "declare_lost", "withdrawn"),
            ("available", "send_to_repair", "in_repair"), ("in_repair", "repair_done", "available"),
        ],
    },
}  # fmt: skip


def _step(world: dict[str, Any], state: str, event: str, mode: str) -> str:
    for t in world["transitions"]:
        if t["from"] == state and t["event"] == event:
            return t["to"]
    if mode == "event_implies_target" and state != HALT:
        for t in world["transitions"]:
            if t["event"] == event:
                return t["to"]
    policy = world["undefined"]
    if mode == "policy_swapped":
        policy = "halt" if policy == "ignore" else "ignore"
    return HALT if policy == "halt" else state


def trace(world: dict[str, Any], mode: str = "") -> list[str]:
    """States the item is in, from the start state to the final one."""
    events = world["events"] if mode == "listed_order" else sorted(world["events"], key=lambda e: e["seq"])
    states = [world["start"]]
    for event in events:
        states.append(_step(world, states[-1], event["event"], mode))
    return states


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    states = trace(world, mode)
    out: dict[str, Any] = {}
    if "final" in world["ask"]:
        out["final"] = states[-1]
    if "reached" in world["ask"]:
        out["reached"] = world["probe"] in states
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = [t for t in TRAPS if not (regime == "fair" and t == "listed_order")]
    return [t for t in modes if _answers(world, t) != truth]


def _shapes(world: dict[str, Any]) -> list[str]:
    states = trace(world)
    return ["policy_swapped"] if any(a == b or b == HALT for a, b in pairwise(states)) else []


def _all_states(world: dict[str, Any]) -> list[str]:
    extra = [HALT] if world["undefined"] == "halt" else []
    return sorted({*world["states"], *extra})


def _rules(world: dict[str, Any]) -> str:
    item = world["item"]
    if world["undefined"] == "ignore":
        policy = (
            "An event with no transition from the item's current state is ignored: the state does not change."
        )
    else:
        policy = (
            f"An event with no transition from the item's current state is an error: the item moves to "
            f"'{HALT}' and stays there, whatever events follow."
        )
    return (
        f"{item} starts in state '{world['start']}'. Events apply in ascending order of their sequence "
        f"number (seq), whatever order they are listed in, and each event concerns only the item named "
        f"with it. A transition applies only from the exact state shown for it. {policy}"
    )


class WorkflowFsmGenerator(Generator):
    spec = FamilySpec(
        code="G32",
        name="workflow_fsm",
        version=1,
        domain="core_skills",
        title="Workflow state machines: final state after a sequence of events",
        skills=("state_tracking", "rule_application", "event_ordering"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        theme_key = rng.choice(sorted(THEMES))
        theme = THEMES[theme_key]
        table = list(theme["table"])
        for _ in range(rng.choice([0, 0, 1, 2])):
            droppable = [i for i, (a, _e, _b) in enumerate(table) if a != theme["start"]]
            table.pop(rng.choice(droppable))
        transitions = [{"from": a, "event": e, "to": b} for a, e, b in table]
        rng.shuffle(transitions)
        states = sorted({s for a, _e, b in theme["table"] for s in (a, b)})
        all_events = sorted({e for _a, e, _b in theme["table"]})
        world: dict[str, Any] = {
            "theme": theme_key,
            "item": f"{theme['prefix']}-{rng.randint(1000, 9899)}",
            "states": states,
            "start": theme["start"],
            "transitions": transitions,
            "undefined": rng.choice(["ignore", "ignore", "halt"]),
        }
        state, names = theme["start"], []
        for _ in range(rng.randint(5, 12)):
            valid = [t["event"] for t in transitions if t["from"] == state]
            event = rng.choice(valid) if valid and rng.random() < 0.7 else rng.choice(all_events)
            names.append(event)
            state = _step(world, state, event, "")
        # sequence numbers shared with other items' events; arrival order differs from seq order
        n_noise = rng.randint(3, 8)
        seqs = sorted(rng.sample(range(1, 400), len(names) + n_noise))
        own = sorted(rng.sample(range(len(seqs)), len(names)))
        events = [{"seq": seqs[i], "event": name} for i, name in zip(own, names, strict=True)]
        others = [f"{theme['prefix']}-{rng.randint(1000, 9899)}" for _ in range(2)]
        noise = [
            {"seq": seqs[i], "item": rng.choice(others), "event": rng.choice(all_events)}
            for i in range(len(seqs))
            if i not in own
        ]
        for _ in range(rng.choice([1, 2, 3])):  # late arrivals: swap neighbours in the listing
            i = rng.randrange(len(events) - 1)
            events[i], events[i + 1] = events[i + 1], events[i]
        world["events"] = events
        world["noise"] = [n for n in noise if n["item"] != world["item"]]
        return world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_reached = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["final"], ["reached"], ["final", "reached"], ["final", "reached"])[
            balanced_slot(name, index, 4, salt="ask")
        ]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(8000):
            world = self._draw(rng)
            states = trace(world)
            options = _all_states(world)
            if "final" in ask and options.index(states[-1]) != target_rank(name, index, len(options)):
                continue
            pool = [s for s in options if (s in states) == want_reached and s != world["start"]]
            if "reached" in ask and not pool:
                continue
            naive = {s for t in TRAPS for s in trace(world, t)}
            baits = [s for s in pool if (s in naive) != want_reached]
            world["ask"] = ask
            world["probe"] = rng.choice(baits or pool) if "reached" in ask else None
            if attempt < 6000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _answers(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        fired = fired_traps(world, "stress")
        return f"policy {world['undefined']}; path: {' > '.join(trace(world))}" + (
            f"; traps: {', '.join(fired)}" if fired else ""
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        item = world["item"]
        questions: dict[str, Any] = {}
        if "final" in world["ask"]:
            questions["final"] = {
                "type": "choice",
                "instructions": f"In which state is {item} after all of its events have been applied?",
                "criteria": {s: f"State '{s}'" for s in _all_states(world)},
            }
        if "reached" in world["ask"]:
            questions["reached"] = {
                "type": "noul",
                "instructions": f"Was {item} in state '{world['probe']}' at any point, from its start state to its final state?",
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["final", "reached"]:
            return []
        return [
            {"kind": "implies", "a": {"q": "final", "is": world["probe"]}, "b": {"q": "reached", "is": True}}
        ]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        item, rules = world["item"], _rules(world)
        trans = world["transitions"]
        title = world["theme"].replace("_", " ")
        fmt: Format
        state: Any
        if regime == "fair":
            events = sorted(world["events"], key=lambda e: e["seq"])
            by_state = sorted(trans, key=lambda t: (t["from"], t["event"]))
            fmt = rng.choice(["table", "json", "prose"])
            if fmt == "json":
                state = {
                    "workflow": title,
                    "rules": rules,
                    "transitions": [f"{t['from']} --{t['event']}--> {t['to']}" for t in by_state],
                    "events_in_sequence_order": [
                        {"seq": e["seq"], "item": item, "event": e["event"]} for e in events
                    ],
                }
            elif fmt == "table":
                state = "\n".join(
                    [
                        f"Workflow: {title}. {rules}",
                        "",
                        md_table(
                            ["from state", "event", "to state"],
                            [[t["from"], t["event"], t["to"]] for t in by_state],
                        ),
                        "",
                        f"Events for {item}, already in sequence order:",
                        md_table(["seq", "event"], [[e["seq"], e["event"]] for e in events]),
                    ]
                )
            else:
                state = (
                    f"Workflow: {title}. {rules} Transitions: "
                    + "; ".join(f"from '{t['from']}', {t['event']} leads to '{t['to']}'" for t in by_state)
                    + f". Events for {item}, already in sequence order: "
                    + ", ".join(f"{e['event']} (seq {e['seq']})" for e in events)
                    + "."
                )
        else:
            lines = [{"seq": e["seq"], "item": item, "event": e["event"]} for e in world["events"]]
            for noise in world["noise"]:
                lines.insert(rng.randrange(len(lines) + 1), noise)
            fmt = rng.choice(["log", "json", "table"])
            if fmt == "json":
                state = {
                    "workflow": title,
                    "rules": rules,
                    "transitions": [{"from": t["from"], "on": t["event"], "to": t["to"]} for t in trans],
                    "event_feed_in_arrival_order": lines,
                }
            elif fmt == "table":
                state = "\n".join(
                    [
                        f"Workflow: {title}. {rules}",
                        "",
                        md_table(
                            ["event", "from state", "to state"],
                            [[t["event"], t["from"], t["to"]] for t in trans],
                        ),
                        "",
                        "Event feed, in arrival order:",
                        md_table(
                            ["item", "seq", "event"], [[x["item"], x["seq"], x["event"]] for x in lines]
                        ),
                    ]
                )
            else:
                state = "\n".join(
                    [f"# workflow: {title}", f"# {rules}"]
                    + [f"TRANSITION {t['from']} + {t['event']} -> {t['to']}" for t in trans]
                    + ["# event feed, in arrival order"]
                    + [f"EVENT item={x['item']} seq={x['seq']:03d} name={x['event']}" for x in lines]
                )
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world))
        difficulty = 1 + (regime == "stress") + (len(world["events"]) >= 9) + min(2, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=[*tags, f"policy:{world['undefined']}"],
            constraints=self._constraints(world),
        )


GENERATOR = WorkflowFsmGenerator()
