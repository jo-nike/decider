"""G03 `custody_log`: parcel status from an event-sourced scan log with VOID and CORRECT.

A world is one parcel's scan log in a fictional Québec parcel network: scan events (ARRIVE, SORT,
LOAD, OUT_FOR_DELIVERY, DELIVERED, RETURN, EXCEPTION, HOLD) with an id, a timestamp and a station;
VOID lines that cancel an earlier event by id; CORRECT lines that replace one field (location or
type) of an earlier event; and lines of lookalike parcels (other tracking numbers) interleaved.
The gold replays the parcel's remaining scans in timestamp order after applying VOID and CORRECT.
The full specification is ``specs/families/custody_log.md``.

Labels are fixed first with :func:`balanced_slot` (status, which questions are asked, the visited
truth, the scenario), then the log is built around them. Each trap is checked with a "naive
reader" that makes exactly one mistake; a rendering lists the traps whose naive reader changes an
asked answer, and is a control when none does.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

# --------------------------------------------------------------------------------------------
# Vocabulary (fictional carriers and station codes; Québec place names)
# --------------------------------------------------------------------------------------------

CARRIERS = [
    ("Colis Rive-Nord", "CRN"),
    ("Messagerie Trois-Rives", "MTR"),
    ("Colipont", "CLP"),
    ("Réseau Fleuve Colis", "RFC"),
    ("Express Nordet", "EXN"),
    ("Livraison Boréale", "LVB"),
]
STATIONS = [
    ("LVO", "Laval-Ouest"),
    ("TRB", "Terrebonne"),
    ("BRS", "Brossard"),
    ("STE", "Saint-Eustache"),
    ("BCV", "Boucherville"),
    ("MRB", "Mirabel"),
    ("LGE", "Longueuil"),
    ("PCL", "Pointe-Claire"),
    ("CHG", "Châteauguay"),
    ("RPG", "Repentigny"),
    ("BLV", "Blainville"),
    ("VDR", "Vaudreuil"),
    ("SJR", "Saint-Jérôme"),
    ("SHB", "Sherbrooke"),
    ("DRM", "Drummondville"),
    ("TRV", "Trois-Rivières"),
    ("QBC", "Québec Centre"),
    ("LEV", "Lévis"),
    ("GTN", "Gatineau"),
    ("SGY", "Saguenay"),
    ("RMK", "Rimouski"),
    ("GRB", "Granby"),
    ("JLT", "Joliette"),
    ("VCT", "Victoriaville"),
    ("STH", "Saint-Hyacinthe"),
    ("SOR", "Sorel-Tracy"),
]

SCAN_TYPES = ("ARRIVE", "SORT", "LOAD", "OUT_FOR_DELIVERY", "DELIVERED", "RETURN", "EXCEPTION", "HOLD")
STATUS_OF = {
    "ARRIVE": "at_station",
    "SORT": "at_station",
    "LOAD": "on_route",
    "OUT_FOR_DELIVERY": "on_route",
    "DELIVERED": "delivered",
    "RETURN": "returned",
    "HOLD": "held",
    "EXCEPTION": "exception",
}
STATUSES = ("at_station", "on_route", "delivered", "returned", "held", "exception")
STATUS_TEXT = {
    "at_station": "At a station: the latest remaining scan is ARRIVE or SORT",
    "on_route": "On a route: the latest remaining scan is LOAD or OUT_FOR_DELIVERY",
    "delivered": "Delivered: the latest remaining scan is DELIVERED",
    "returned": "Returned to sender: the latest remaining scan is RETURN",
    "held": "Held: the latest remaining scan is HOLD",
    "exception": "Exception: the latest remaining scan is EXCEPTION",
}
ID_SETS: list[dict[str, str] | None] = [
    {s: s for s in STATUSES},
    {
        "at_station": "in_facility",
        "on_route": "in_transit",
        "delivered": "delivered",
        "returned": "sent_back",
        "held": "on_hold",
        "exception": "problem",
    },
    {
        "at_station": "depot",
        "on_route": "vehicle",
        "delivered": "handed_over",
        "returned": "rts",
        "held": "hold",
        "exception": "flagged",
    },
    None,  # opaque letters, randomly assigned
]
TRAPS = ("void_last_event", "correct_changes_location", "out_of_order", "lookalike_tracking_id")
SCENARIOS = ("control", "control", "void", "correct", "out_of_order", "lookalike")
SCENARIO_TRAP = {
    "void": "void_last_event",
    "correct": "correct_changes_location",
    "out_of_order": "out_of_order",
    "lookalike": "lookalike_tracking_id",
}
NOTES = {
    "EXCEPTION": ["address not found", "damaged label", "no one home", "recipient refused", "weather delay"],
    "HOLD": ["customs documents pending", "duties unpaid", "held at customer request", "ID check required"],
    "RETURN": ["return to sender", "undeliverable, returning", "refused, back to shipper"],
    "DELIVERED": ["left at front door", "signed by recipient", "handed to concierge", "left with neighbour"],
}
ISO = "%Y-%m-%dT%H:%M"
EPOCH = datetime(2026, 1, 1)


# --------------------------------------------------------------------------------------------
# Replay (gold and naive readers)
# --------------------------------------------------------------------------------------------


def replay(
    world: dict[str, Any],
    *,
    ignore_void: bool = False,
    ignore_correct: bool = False,
    by_line_order: bool = False,
    include_others: bool = False,
) -> dict[str, Any]:
    """Replay the log. With no flags this is the gold; each flag is one naive reader's mistake."""
    lines = world["events"]
    tid = world["tracking_id"]
    pos = {e["id"]: i for i, e in enumerate(lines)}
    own = [e for e in lines if include_others or e["tracking_id"] == tid]
    scans = {e["id"]: dict(e) for e in own if e["type"] in SCAN_TYPES}
    voided = {e["target"] for e in own if e["type"] == "VOID"} if not ignore_void else set()
    if not ignore_correct:
        corrections = sorted(
            (e for e in own if e["type"] == "CORRECT"), key=lambda e: (e["ts"], pos[e["id"]])
        )
        for c in corrections:
            if c["target"] in scans:
                scans[c["target"]][c["field"]] = c["value"]
    valid = [s for sid, s in scans.items() if sid not in voided]
    if by_line_order:
        valid.sort(key=lambda s: pos[s["id"]])
    else:
        valid.sort(key=lambda s: (s["ts"], pos[s["id"]]))
    last = valid[-1]
    return {
        "last": last,
        "status": STATUS_OF[last["type"]],
        "visited": {s["location"] for s in valid},
    }


def _answers(world: dict[str, Any], result: dict[str, Any]) -> dict[str, Answer]:
    out: dict[str, Answer] = {"where": world["option_ids"][result["status"]]}
    if world["ask"]["delivered"]:
        out["delivered"] = result["status"] == "delivered"
    if world["ask"]["visited"]:
        out["visited"] = world["visited_station"] in result["visited"]
    return out


NAIVE = {
    "void_last_event": {"ignore_void": True},
    "correct_changes_location": {"ignore_correct": True},
    "out_of_order": {"by_line_order": True},
    "lookalike_tracking_id": {"include_others": True},
}


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    """Traps whose naive reader changes an asked answer. Fair renders only the parcel's lines in
    timestamp order, so the line-order and lookalike readers cannot go wrong there."""
    gold = _answers(world, replay(world))
    out = []
    for trap in TRAPS:
        if regime == "fair" and trap in ("out_of_order", "lookalike_tracking_id"):
            continue
        if _answers(world, replay(world, **NAIVE[trap])) != gold:
            out.append(trap)
    return out


# --------------------------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------------------------


def _ts(minute: int) -> str:
    return f"{EPOCH + timedelta(minutes=minute):{ISO}}"


def _minute(ts: str) -> int:
    return int((datetime.strptime(ts, ISO) - EPOCH).total_seconds() // 60)


def _event(eid: str, tid: str, minute: int, etype: str, **kw: Any) -> dict[str, Any]:
    return {
        "id": eid,
        "tracking_id": tid,
        "ts": _ts(minute),
        "type": etype,
        "location": kw.get("location"),
        "route": kw.get("route"),
        "note": kw.get("note"),
        "target": kw.get("target"),
        "field": kw.get("field"),
        "value": kw.get("value"),
    }


def _lookalike_id(rng: random.Random, tid: str, taken: set[str]) -> str:
    """Another tracking number one transposition or one digit away from ``tid``."""
    digits = [i for i, ch in enumerate(tid) if ch.isdigit()]
    for _ in range(100):
        chars = list(tid)
        if rng.random() < 0.6:
            i = rng.choice(digits[:-1])
            if i + 1 not in digits or chars[i] == chars[i + 1]:
                continue
            chars[i], chars[i + 1] = chars[i + 1], chars[i]
        else:
            i = rng.choice(digits)
            chars[i] = rng.choice([d for d in "0123456789" if d != chars[i]])
        cand = "".join(chars)
        if cand not in taken:
            return cand
    raise AssertionError("no lookalike id")


class _Clock:
    """Hands out distinct minutes."""

    def __init__(self) -> None:
        self.used: set[int] = set()

    def take(self, minute: int, step: int = 1) -> int:
        while minute in self.used:
            minute += step
        self.used.add(minute)
        return minute

    def free_between(self, rng: random.Random, lo: int, hi: int) -> int:
        """A free minute in [lo, hi] (inclusive)."""
        choices = [m for m in range(lo, hi + 1) if m not in self.used]
        minute = rng.choice(choices)
        self.used.add(minute)
        return minute


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class CustodyLogGenerator(Generator):
    spec = FamilySpec(
        code="G03",
        name="custody_log",
        version=1,
        domain="transportation",
        title="Parcel status from an event-sourced scan log",
        skills=("event_replay", "log_reading"),
        default_count=180,
    )

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        status = STATUSES[balanced_slot(name, index, 6, salt="status")]
        scenario = SCENARIOS[balanced_slot(name, index, 6, salt="scenario")]
        ask_visited = balanced_slot(name, index, 3, salt="ask_visited") != 0
        visited_truth = balanced_slot(name, index, 2, salt="visited_truth") == 0
        ask_delivered = status == "delivered" or balanced_slot(name, index, 5, salt="ask_delivered") == 0
        id_set = ID_SETS[balanced_slot(name, index, len(ID_SETS), salt="id_set")]
        if id_set is None:
            letters = rng.choice([list("ABCDEF"), list("PQRSTU"), list("KLMNOP")])
            rng.shuffle(letters)
            id_set = dict(zip(STATUSES, letters, strict=True))
        labels = {
            "status": status,
            "scenario": scenario,
            "ask": {"delivered": ask_delivered, "visited": ask_visited},
            "visited_truth": visited_truth if ask_visited else None,
            "option_ids": dict(id_set),
        }
        for _attempt in range(80):
            world = self._draw(rng, labels)
            if self._accept(world, labels):
                return world
        raise AssertionError(f"custody_log: no world for index {index} ({labels})")

    @staticmethod
    def _accept(world: dict[str, Any], labels: dict[str, Any]) -> bool:
        result = replay(world)
        if result["status"] != labels["status"]:
            return False
        if (
            labels["visited_truth"] is not None
            and (world["visited_station"] in result["visited"]) != (labels["visited_truth"])
        ):
            return False
        stress = fired_traps(world, "stress")
        if labels["scenario"] == "control":
            return not stress
        return SCENARIO_TRAP[labels["scenario"]] in stress

    def _path(self, rng: random.Random, status: str, stations: list[str]) -> list[tuple[str, str]]:
        """The parcel's true scan sequence (type, station) ending in ``status``."""
        n = len(stations)

        def seq(k: int) -> list[tuple[str, str]]:
            s = stations[k]
            last_type = "OUT_FOR_DELIVERY" if k == n - 1 else "LOAD"
            return [("ARRIVE", s), ("SORT", s), (last_type, s)]

        def prefix(k: int) -> list[tuple[str, str]]:
            out: list[tuple[str, str]] = []
            for j in range(k):
                out += seq(j)
            return out

        full = prefix(n)
        dest = stations[-1]
        if status == "delivered":
            tail = (
                [("EXCEPTION", dest), ("ARRIVE", dest), ("OUT_FOR_DELIVERY", dest)]
                if rng.random() < 0.3
                else []
            )
            return full + tail + [("DELIVERED", dest)]
        if status == "returned":
            tail = [("EXCEPTION", dest)] if rng.random() < 0.6 else []
            return full + tail + [("RETURN", dest)]
        k = rng.randint(1, n - 1)
        partial = seq(k)[: rng.randint(1, 2)]  # ARRIVE, or ARRIVE + SORT
        if status == "at_station":
            return prefix(k) + partial
        if status == "on_route":
            if rng.random() < 0.5:
                return full
            k = rng.randint(0, n - 2)
            return prefix(k + 1)
        if status == "held":
            return prefix(k) + partial + [("HOLD", stations[k])]
        # exception
        if rng.random() < 0.5:
            return [*full, ("EXCEPTION", dest)]
        return prefix(k) + partial + [("EXCEPTION", stations[k])]

    def _draw(self, rng: random.Random, labels: dict[str, Any]) -> dict[str, Any]:
        status = labels["status"]
        scenario = labels["scenario"]
        ask = labels["ask"]
        carrier, prefix = rng.choice(CARRIERS)
        tid = f"{prefix}{rng.randint(10**9, 10**10 - 1)}" + ("QC" if rng.random() < 0.5 else "")
        codes = {code: f"{code}{rng.randint(1, 9)}" for code, _ in STATIONS}
        names = {codes[code]: nm for code, nm in STATIONS}
        pool = list(names)
        rng.shuffle(pool)
        n_hops = rng.randint(2, 4)
        path_stations, rest = pool[:n_hops], pool[n_hops:]
        steps = self._path(rng, status, path_stations)

        clock = _Clock()
        id_fmt = rng.choice(["E{:05d}", "SCN{:05d}", "EV-{:05d}"])
        id_pool = rng.sample(range(10000, 99999), 90)
        next_id = iter(id_pool)

        def new_id() -> str:
            return id_fmt.format(next(next_id))

        routes = [f"R-{rng.randint(100, 899)}" for _ in steps]
        t = clock.take(rng.randrange(60 * 24 * 30, 60 * 24 * 330) + rng.randint(5 * 60, 20 * 60))
        scans: list[dict[str, Any]] = []
        prev_type = None
        for i, (etype, loc) in enumerate(steps):
            if i:
                if etype == "ARRIVE" and prev_type == "LOAD":
                    gap = rng.randint(90, 540)
                elif etype == "ARRIVE":
                    gap = rng.randint(60, 300)
                elif etype in ("DELIVERED", "EXCEPTION") and prev_type == "OUT_FOR_DELIVERY":
                    gap = rng.randint(30, 360)
                else:
                    gap = rng.randint(12, 150)
                t = clock.take(t + gap)
            note = rng.choice(NOTES[etype]) if etype in NOTES else None
            route = routes[i] if etype in ("LOAD", "OUT_FOR_DELIVERY") else None
            scans.append(_event(new_id(), tid, t, etype, location=loc, route=route, note=note))
            prev_type = etype
        t_first, t_last = _minute(scans[0]["ts"]), _minute(scans[-1]["ts"])
        true_last = scans[-1]

        # visited station: fixed truth, chosen before any trap so traps can aim at it
        visited_station = None
        if ask["visited"]:
            if labels["visited_truth"]:
                visited_station = rng.choice(sorted({s["location"] for s in scans}))
            else:
                visited_station = rest.pop()
        aim_x = visited_station is not None and not labels["visited_truth"]

        # mechanism modes
        primary = scenario if scenario != "control" else None
        modes = {"void": "none", "correct": "none", "out_of_order": "shape", "lookalike": "shape"}
        if primary is None:
            modes["void"] = rng.choice(["none", "shape", "shape"])
            modes["correct"] = rng.choice(["none", "shape"])
        else:
            modes[primary] = "trap"
            others = [m for m in ("void", "correct", "out_of_order", "lookalike") if m != primary]
            if rng.random() < 0.3:
                modes[rng.choice(others)] = "trap"
            for m in ("void", "correct"):
                if modes[m] == "none" and rng.random() < 0.35:
                    modes[m] = "shape"

        extra: list[dict[str, Any]] = []
        other_status = [ty for ty in SCAN_TYPES if STATUS_OF[ty] != status]

        # VOID
        if modes["void"] == "trap":
            bogus_type = rng.choice(other_status)
            loc = visited_station if aim_x and rng.random() < 0.5 else true_last["location"]
            tb = clock.free_between(rng, t_last + 5, t_last + 300)
            note = rng.choice(NOTES[bogus_type]) if bogus_type in NOTES else None
            route = f"R-{rng.randint(100, 899)}" if bogus_type in ("LOAD", "OUT_FOR_DELIVERY") else None
            bogus = _event(new_id(), tid, tb, bogus_type, location=loc, route=route, note=note)
            tv = clock.free_between(rng, tb + 3, tb + 240)
            extra += [bogus, _event(new_id(), tid, tv, "VOID", target=bogus["id"], note="mis-scan")]
        elif modes["void"] == "shape" and len(scans) >= 3:
            i = rng.randrange(0, len(scans) - 1)
            orig = scans[i]
            lo, hi = _minute(orig["ts"]) + 1, _minute(scans[i + 1]["ts"]) - 1
            td = clock.free_between(rng, lo, hi)
            dup = _event(new_id(), tid, td, orig["type"], location=orig["location"], route=orig["route"])
            tv = clock.free_between(rng, td + 2, td + 400)
            extra += [dup, _event(new_id(), tid, tv, "VOID", target=dup["id"], note="duplicate scan")]

        # CORRECT (the stored value in the scan is the wrong one; CORRECT restores the truth)
        if modes["correct"] == "trap":
            if aim_x and rng.random() < 0.5:
                target = rng.choice(scans[:-1])
                truth = target["location"]
                target["location"] = visited_station
                field, value = "location", truth
            else:
                target = true_last
                wrong = rng.choice(other_status)
                truth = target["type"]
                target["type"] = wrong
                target["note"] = rng.choice(NOTES[wrong]) if wrong in NOTES else None
                field, value = "type", truth
            tc = clock.free_between(rng, _minute(target["ts"]) + 4, _minute(target["ts"]) + 420)
            extra.append(_event(new_id(), tid, tc, "CORRECT", target=target["id"], field=field, value=value))
        elif modes["correct"] == "shape":
            target = rng.choice(scans[:-1])
            wrong = rng.choice(rest)
            truth = target["location"]
            target["location"] = wrong
            tc = clock.free_between(rng, _minute(target["ts"]) + 4, _minute(target["ts"]) + 420)
            extra.append(
                _event(new_id(), tid, tc, "CORRECT", target=target["id"], field="location", value=truth)
            )

        parcel_lines = scans + extra

        # lookalike parcels
        n_parcel = len(parcel_lines)
        total = rng.randint(max(15, n_parcel + 3), 40)
        n_look = total - n_parcel
        taken = {tid}
        look_ids = []
        for _ in range(rng.choice([1, 2, 2, 3])):
            look_ids.append(_lookalike_id(rng, tid, taken))
            taken.add(look_ids[-1])
        look_stations = [s for s in pool if s != visited_station or not aim_x]
        look_lines: list[dict[str, Any]] = []
        trap_look = None
        if modes["lookalike"] == "trap":
            ltype = rng.choice(other_status)
            loc = visited_station if aim_x and rng.random() < 0.5 else rng.choice(look_stations)
            tl = clock.free_between(rng, t_last + 1, t_last + 480)
            trap_look = _event(
                new_id(), look_ids[0], tl, ltype, location=loc, note=NOTES.get(ltype, [None])[0]
            )
            n_look -= 1
        cycle = ["ARRIVE", "SORT", "LOAD"]
        window_lo = max(0, t_first - 600)
        for k in range(n_look):
            lid = look_ids[k % len(look_ids)]
            count = sum(1 for e in look_lines if e["tracking_id"] == lid)
            if count % 3 == 0:
                station = rng.choice(look_stations)
            else:
                station = next(e["location"] for e in reversed(look_lines) if e["tracking_id"] == lid)
            etype = cycle[count % 3]
            tm = clock.free_between(rng, window_lo, t_last - 1)
            route = f"R-{rng.randint(100, 899)}" if etype == "LOAD" else None
            look_lines.append(_event(new_id(), lid, tm, etype, location=station, route=route))
        # each lookalike's own scans read in time order follow its cycle
        for lid in look_ids:
            mine = [e for e in look_lines if e["tracking_id"] == lid]
            times = sorted(e["ts"] for e in mine)
            for e, ts in zip(mine, times, strict=True):
                e["ts"] = ts
        if trap_look is not None:
            look_lines.append(trap_look)

        # stress line order: sorted, then perturbed; then the out_of_order mode is enforced
        lines = sorted(parcel_lines + look_lines, key=lambda e: e["ts"])
        for _ in range(rng.randint(len(lines) // 4, len(lines) // 2 + 1)):
            item = lines.pop(rng.randrange(len(lines)))
            lines.insert(rng.randrange(len(lines) + 1), item)
        world: dict[str, Any] = {
            "carrier": carrier,
            "tracking_id": tid,
            "stations": {code: names[code] for code in sorted(names)},
            "events": lines,
            "ask": dict(ask),
            "visited_station": visited_station,
            "option_ids": dict(labels["option_ids"]),
            "scenario": scenario,
            "style": {"q": rng.randrange(3), "rules": rng.randrange(3), "ts": rng.randrange(4)},
        }
        self._fix_order(rng, world, status, modes["out_of_order"] == "trap")
        used = {e["location"] for e in world["events"] if e["location"]}
        if visited_station:
            used.add(visited_station)
        world["stations"] = {code: names[code] for code in sorted(used)}
        return world

    @staticmethod
    def _fix_order(rng: random.Random, world: dict[str, Any], status: str, trap: bool) -> None:
        """Make the last-listed remaining scan of the parcel agree (shape) or disagree (trap) with
        the true status."""
        lines = world["events"]
        result = replay(world)
        tid = world["tracking_id"]
        voided = {e["target"] for e in lines if e["type"] == "VOID" and e["tracking_id"] == tid}
        valid = [
            e for e in lines if e["tracking_id"] == tid and e["type"] in SCAN_TYPES and e["id"] not in voided
        ]
        corrected = {e["target"]: e for e in lines if e["type"] == "CORRECT" and e["tracking_id"] == tid}

        def status_of(e: dict[str, Any]) -> str:
            c = corrected.get(e["id"])
            etype = c["value"] if c is not None and c["field"] == "type" else e["type"]
            return STATUS_OF[etype]

        last_listed = valid[-1]
        if trap:
            if status_of(last_listed) != status:
                return
            choices = [e for e in valid if status_of(e) != status]
            mover = rng.choice(choices)
        else:
            if status_of(last_listed) == status:
                return
            mover = result["last"]
            mover = next(e for e in lines if e["id"] == mover["id"])
        lines.remove(mover)
        anchor = max(i for i, e in enumerate(lines) if e["id"] in {v["id"] for v in valid})
        lines.insert(rng.randint(anchor + 1, len(lines)), mover)

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _answers(world, replay(world))

    def explain(self, world: dict[str, Any]) -> str | None:
        result = replay(world)
        last = result["last"]
        text = f"Latest remaining scan {last['id']} {last['type']} at {last['location']} {last['ts']} -> {result['status']}"
        if world["ask"]["visited"]:
            x = world["visited_station"]
            text += f"; visited {x}: {x in result['visited']}"
        fired = fired_traps(world, "stress")
        return text + (f"; stress traps: {', '.join(fired)}" if fired else "; control")

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        tid = world["tracking_id"]
        q = world["style"]["q"]
        ids = world["option_ids"]
        questions: dict[str, Any] = {
            "where": {
                "type": "choice",
                "instructions": [
                    f"What is the current status of parcel {tid}?",
                    f"Based on the scan log, where does parcel {tid} stand now?",
                    f"Which status applies to tracking number {tid} at the end of this log?",
                ][q],
                "criteria": {ids[s]: STATUS_TEXT[s] for s in sorted(STATUSES, key=lambda s: ids[s])},
            }
        }
        if world["ask"]["delivered"]:
            questions["delivered"] = {
                "type": "noul",
                "instructions": [
                    f"Has parcel {tid} been delivered?",
                    f"Is tracking number {tid} delivered according to this log?",
                    f"Does the log show parcel {tid} as delivered?",
                ][q],
                "criteria": {
                    "true": "Its current status is delivered",
                    "false": "Its current status is anything other than delivered",
                },
            }
        if world["ask"]["visited"]:
            code = world["visited_station"]
            name = world["stations"][code]
            questions["visited"] = {
                "type": "noul",
                "instructions": [
                    f"Did parcel {tid} pass through {name} ({code})?",
                    f"Has parcel {tid} passed through station {code} ({name})?",
                    f"Did {tid} go through the {name} station ({code})?",
                ][q],
                "criteria": {
                    "true": f"A remaining scan of this parcel, after VOID and CORRECT, is at {code}",
                    "false": f"No remaining scan of this parcel, after VOID and CORRECT, is at {code}",
                },
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if not world["ask"]["delivered"]:
            return []
        did = world["option_ids"]["delivered"]
        return [{"kind": "equiv", "a": {"q": "delivered", "is": True}, "b": {"q": "where", "is": did}}]

    def _rules(self, world: dict[str, Any]) -> str:
        tid = world["tracking_id"]
        mapping = (
            "ARRIVE or SORT = at a station; LOAD or OUT_FOR_DELIVERY = on a route; DELIVERED = delivered; "
            "RETURN = returned to sender; HOLD = held; EXCEPTION = exception."
        )
        templates = [
            (
                f"Rules: only lines for tracking number {tid} count; other tracking numbers are other parcels. "
                "A VOID line cancels the event whose id it names. A CORRECT line replaces one field of the event "
                "it names with the new value. Order events by timestamp, not by line position. The status is set "
                f"by the latest remaining scan: {mapping} A parcel passed through a station when any remaining "
                "scan, after corrections, is at that station."
            ),
            (
                f"How to read this log: ignore every line whose tracking number is not exactly {tid}. VOID removes "
                "the referenced event; CORRECT overwrites one field (location or type) of the referenced event. "
                "Timestamps decide the order of events; lines may be listed out of order. Current status comes "
                f"from the remaining scan with the latest timestamp: {mapping} Passing through a station means a "
                "remaining, corrected scan at that station."
            ),
            (
                f"Status policy for {tid}: drop events cancelled by a VOID, apply each CORRECT to the event it "
                "references, and skip lines of other tracking numbers. Then take the remaining scans in timestamp "
                f"order (line order is irrelevant); the last one gives the status. {mapping} The parcel visited a "
                "station if a remaining scan (with corrections applied) carries that station's code."
            ),
        ]
        return templates[world["style"]["rules"]]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        if regime == "fair":
            state, fmt, n_lines = self._render_fair(world, rng)
        else:
            state, fmt, n_lines = self._render_stress(world, rng)
        traps = fired_traps(world, regime)
        tags: list[str] = []
        if not traps:
            present = []
            types = {e["type"] for e in world["events"] if e["tracking_id"] == world["tracking_id"]}
            if "VOID" in types:
                present.append("void_last_event")
            if "CORRECT" in types:
                present.append("correct_changes_location")
            if regime == "stress":
                present += ["out_of_order", "lookalike_tracking_id"]
            tags = [f"shape:{t}" for t in present]
        difficulty = 1 + (n_lines >= 12) + (n_lines >= 25) + min(2, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=not traps,
            tags=tags,
            constraints=self._constraints(world),
        )

    # fair -----------------------------------------------------------------------------------

    @staticmethod
    def _fair_ts(ts: str) -> str:
        return ts.replace("T", " ")

    def _fair_detail(self, world: dict[str, Any], e: dict[str, Any], by_id: dict[str, Any]) -> str:
        """The detail column; VOID and CORRECT lines carry their precomputed target description."""
        if e["type"] in ("VOID", "CORRECT") and e["target"] not in by_id:
            return f"names {e['target']}, which is not a scan of this parcel"
        if e["type"] == "VOID":
            t = by_id[e["target"]]
            return f"cancels {t['id']} (the {t['type']} scan at {t['location']}, {self._fair_ts(t['ts'])})"
        if e["type"] == "CORRECT":
            t = by_id[e["target"]]
            old = t[e["field"]]
            return (
                f"corrects {t['id']} (the {t['type']} scan of {self._fair_ts(t['ts'])}): "
                f"{e['field']} {old} -> {e['value']}"
            )
        bits = []
        if e["route"]:
            bits.append(f"route {e['route']}")
        if e["note"]:
            bits.append(e["note"])
        return "; ".join(bits)

    def _render_fair(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format, int]:
        tid = world["tracking_id"]
        stations = world["stations"]
        pos = {e["id"]: i for i, e in enumerate(world["events"])}
        own = sorted(
            (e for e in world["events"] if e["tracking_id"] == tid), key=lambda e: (e["ts"], pos[e["id"]])
        )
        by_id = {e["id"]: e for e in own}
        rules = self._rules(world)
        header = (
            f"Scan history for {tid} ({world['carrier']}), this parcel only, sorted by timestamp, local time."
        )

        def where(e: dict[str, Any]) -> str:
            loc = e["location"]
            return f"{loc} ({stations[loc]})" if loc else ""

        fmt: Format = rng.choice(["log", "table", "json", "prose"])
        if fmt == "json":
            events = []
            for e in own:
                row: dict[str, Any] = {"id": e["id"], "time": self._fair_ts(e["ts"]), "event": e["type"]}
                if e["location"]:
                    row["station"] = where(e)
                detail = self._fair_detail(world, e, by_id)
                if detail:
                    row["detail"] = detail
                events.append(row)
            state: Any = {
                "carrier": world["carrier"],
                "tracking_number": tid,
                "rules": rules,
                "log_order": "sorted by timestamp, this parcel only",
                "events": events,
            }
        elif fmt == "table":
            lines = [
                header,
                rules,
                "",
                "| time | event id | event | station | detail |",
                "|---|---|---|---|---|",
            ]
            for e in own:
                lines.append(
                    f"| {self._fair_ts(e['ts'])} | {e['id']} | {e['type']} | {where(e)} | "
                    f"{self._fair_detail(world, e, by_id)} |"
                )
            state = "\n".join(lines)
        elif fmt == "log":
            lines = [f"# {header}", f"# {rules}"]
            for e in own:
                parts = [self._fair_ts(e["ts"]), e["id"], e["type"]]
                if e["location"]:
                    parts.append(where(e))
                detail = self._fair_detail(world, e, by_id)
                if detail:
                    parts.append(detail)
                lines.append(" | ".join(parts))
            state = "\n".join(lines)
        else:
            opener = rng.choice(
                [
                    f"Trace request for parcel {tid} with {world['carrier']}.",
                    f"Customer asked about {tid}; here is what {world['carrier']} scanned, in timestamp order.",
                    f"{world['carrier']} tracking summary for {tid}, oldest first.",
                ]
            )
            sentences = [opener, rules]
            for e in own:
                detail = self._fair_detail(world, e, by_id)
                if e["type"] in ("VOID", "CORRECT"):
                    sentences.append(
                        f"At {self._fair_ts(e['ts'])}, line {e['id']} is a {e['type']} that {detail}."
                    )
                else:
                    extra = f" ({detail})" if detail else ""
                    sentences.append(
                        f"At {self._fair_ts(e['ts'])}, event {e['id']}: {e['type']} at {where(e)}{extra}."
                    )
            state = " ".join(sentences)
        return state, fmt, len(own)

    # stress ---------------------------------------------------------------------------------

    def _stress_ts(self, ts: str, style: int, rng: random.Random) -> str:
        dt = datetime.strptime(ts, ISO)
        if style == 0:
            return ts
        if style == 1:
            return f"{dt:%Y-%m-%d %H:%M}"
        hour = dt.hour % 12 or 12
        h12 = f"{hour}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"
        if style == 2:
            return f"{dt:%b} {dt.day}, {dt.year} {h12}"
        # mixed: ISO or 12-hour per line
        return ts if rng.random() < 0.5 else f"{dt.day} {dt:%b} {dt.year} {h12}"

    def _stress_detail(self, e: dict[str, Any]) -> str:
        if e["type"] == "VOID":
            return f"ref={e['target']}"
        if e["type"] == "CORRECT":
            return f"ref={e['target']} set {e['field']}={e['value']}"
        bits = []
        if e["route"]:
            bits.append(f"route={e['route']}")
        if e["note"]:
            bits.append(f'note="{e["note"]}"')
        return " ".join(bits)

    def _render_stress(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format, int]:
        tid = world["tracking_id"]
        style = world["style"]["ts"]
        rules = self._rules(world)
        lines_in = world["events"]
        directory = ", ".join(f"{c} {n}" for c, n in world["stations"].items())
        fmt: Format = rng.choice(["log", "table", "json"])
        if fmt == "json":
            rows = []
            for e in lines_in:
                row: dict[str, Any] = {
                    "evt": e["id"],
                    "trk": e["tracking_id"],
                    "at": self._stress_ts(e["ts"], style, rng),
                    "code": e["type"],
                }
                if e["location"]:
                    row["loc"] = e["location"]
                if e["route"]:
                    row["route"] = e["route"]
                if e["note"]:
                    row["note"] = e["note"]
                if e["target"]:
                    row["ref"] = e["target"]
                if e["field"]:
                    row["set"] = {e["field"]: e["value"]}
                rows.append(row)
            state: Any = {
                "carrier": world["carrier"],
                "query": f"status of {tid}",
                "rules": rules,
                "stations": directory,
                "export": rows,
            }
        elif fmt == "table":
            lines = [
                f"{world['carrier']} scan export (unsorted). Query: {tid}.",
                rules,
                f"Stations: {directory}.",
                "",
                "| when | evt | tracking | code | loc | info |",
                "|---|---|---|---|---|---|",
            ]
            for e in lines_in:
                lines.append(
                    f"| {self._stress_ts(e['ts'], style, rng)} | {e['id']} | {e['tracking_id']} | {e['type']} | "
                    f"{e['location'] or ''} | {self._stress_detail(e)} |"
                )
            state = "\n".join(lines)
        else:
            lines = [
                f"# {world['carrier']} handheld sync dump; query {tid}",
                f"# {rules}",
                f"# stations: {directory}",
            ]
            for e in lines_in:
                loc = f" loc={e['location']}" if e["location"] else ""
                detail = self._stress_detail(e)
                lines.append(
                    f"{self._stress_ts(e['ts'], style, rng)} {e['id']} trk={e['tracking_id']} {e['type']}{loc}"
                    + (f" {detail}" if detail else "")
                )
            state = "\n".join(lines)
        return state, fmt, len(lines_in)


GENERATOR = CustodyLogGenerator()
