"""G01 `cutoff`: linehaul ETA versus an inbound or sort cutoff at a last-mile station.

A linehaul truck heads for a Montreal-area parcel station. The station's sort has an inbound
cutoff (the sort start, the last moment a linehaul can feed it) and a sort cutoff (the end of
sorting). The world holds both cutoffs, the truck's arrival (a scheduled time plus a delay, or an
explicit ETA) in its own time zone, a dock buffer, and optionally a later sort. Gold rules are in
``specs/families/cutoff.md``.

Label balance comes from a 12-slot cycle over ``index`` (noul 6/6, outcome 2/2/2 over the plan
slots, score levels rotated per slot); see ``SLOTS``.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered
from s1bench.schema import Answer, Format, Regime

# --------------------------------------------------------------------------------------------
# Vocabulary (fictional network, stations and carriers; real Québec and Canadian place names)
# --------------------------------------------------------------------------------------------

NETWORKS = ["Colis Rive-Nord", "Réseau Fleuve Colis", "Messagerie Trois-Rives", "Colipont", "Fret Urbain MTL"]
STATIONS = [
    ("LVO", "Laval-Ouest"),
    ("TRB", "Terrebonne Nord"),
    ("BRS", "Brossard Sud"),
    ("STE", "Saint-Eustache"),
    ("BCV", "Boucherville"),
    ("MRB", "Mirabel"),
    ("LGE", "Longueuil Est"),
    ("PCL", "Pointe-Claire"),
    ("CHG", "Châteauguay"),
    ("RPG", "Repentigny"),
    ("BLV", "Blainville"),
    ("VDR", "Vaudreuil"),
    ("SJR", "Saint-Jérôme"),
    ("SJL", "Sainte-Julie"),
    ("LPR", "La Prairie"),
    ("CDC", "Candiac"),
    ("MSC", "Mascouche"),
    ("VRN", "Varennes"),
    ("ANJ", "Anjou"),
    ("LCH", "Lachine"),
]
CARRIERS = [
    "Transports Boréal",
    "Camionnage Fleurdelys",
    "Linéaire Express",
    "Trans-Laurentides Fret",
    "Groupe Routier Mauricie",
    "Messagerie Outaouais",
    "Remorquage Cap-Rouge",
    "Fret Nordet",
]
# zone -> (summer offset, winter offset) in minutes east of UTC
ZONES = {"Eastern": (-240, -300), "Central": (-300, -360), "Atlantic": (-180, -240)}
ABBR = {
    ("Eastern", -240): "EDT",
    ("Eastern", -300): "EST",
    ("Central", -300): "CDT",
    ("Central", -360): "CST",
    ("Atlantic", -180): "ADT",
    ("Atlantic", -240): "AST",
}
HUBS = {
    "Central": [("WPG", "Winnipeg"), ("BDN", "Brandon"), ("KNR", "Kenora")],
    "Atlantic": [("MCT", "Moncton"), ("HFX", "Halifax"), ("FRD", "Fredericton"), ("EDM", "Edmundston")],
    "Eastern": [("OTT", "Ottawa"), ("KGS", "Kingston"), ("QBC", "Québec City"), ("SHB", "Sherbrooke")],
}
OPTION_ID_SETS: list[tuple[str, str, str] | None] = [
    ("makes_sort", "next_sort", "misses_day"),
    ("this_sort", "later_sort", "next_day"),
    ("first_sort", "second_sort", "neither"),
    None,  # opaque letters, randomly assigned
]
OUTCOMES = ("makes_sort", "next_sort", "misses_day")
BANDS = [(-10_000, -31), (-30, 0), (1, 30), (31, 90), (91, 10_000)]  # margin ranges per score level
TRAPS = ("inbound_vs_sort_cutoff", "midnight_wrap", "timezone_mismatch", "distractor_time", "dock_buffer")

# (plan question asked, outcome, asked cutoff, miss gold, allowed score levels)
SLOTS: list[tuple[bool, str | None, str, bool, tuple[int, ...]]] = [
    (True, "makes_sort", "inbound", False, (0, 1)),
    (True, "makes_sort", "sort", False, (0,)),
    (True, "next_sort", "inbound", True, (2, 3, 4)),
    (True, "next_sort", "sort", False, (1,)),
    (True, "misses_day", "inbound", True, (4,)),
    (True, "misses_day", "sort", True, (3, 4)),
    (False, None, "inbound", True, (2, 3, 4)),
    (False, None, "inbound", False, (0, 1)),
    (False, None, "sort", True, (2, 3, 4)),
    (False, None, "sort", False, (0, 1)),
    (False, None, "inbound", True, (2, 3, 4)),
    (False, None, "sort", False, (0, 1)),
]

ISO = "%Y-%m-%dT%H:%M"


# --------------------------------------------------------------------------------------------
# Time helpers
# --------------------------------------------------------------------------------------------


def _parse(local: str) -> datetime:
    return datetime.strptime(local, ISO)


def _utc(local: str, offset: int) -> datetime:
    """Local wall time with an offset in minutes east of UTC -> naive UTC."""
    return _parse(local) - timedelta(minutes=offset)


def _minutes(a: datetime, b: datetime) -> int:
    """a - b in whole minutes."""
    return int((a - b).total_seconds() // 60)


def _offset_text(offset: int) -> str:
    sign = "-" if offset < 0 else "+"
    return f"{sign}{abs(offset) // 60:02d}:{abs(offset) % 60:02d}"


def _hm(dt: datetime) -> str:
    return f"{dt:%H:%M}"


def _h12(dt: datetime, dotted: bool = False) -> str:
    hour = dt.hour % 12 or 12
    suffix = ("a.m." if dt.hour < 12 else "p.m.") if dotted else ("AM" if dt.hour < 12 else "PM")
    return f"{hour}:{dt.minute:02d} {suffix}"


def _day(dt: datetime) -> str:
    return f"{dt:%a} {dt:%b} {dt.day}"


def _fmt_raw(dt: datetime, offset: int, zone: str, style: str) -> str:
    """A raw stress timestamp in one of several formats; every one carries date and zone."""
    abbr = ABBR[(zone, offset)]
    if style == "iso":
        return f"{dt:%Y-%m-%dT%H:%M}{_offset_text(offset)}"
    if style == "24h":
        return f"{dt:%Y-%m-%d} {_hm(dt)} {abbr}"
    if style == "12h":
        return f"{_h12(dt)} {abbr}, {_day(dt)}"
    if style == "12h_dot":
        return f"{_day(dt)}, {_h12(dt, dotted=True)} {abbr}"
    # "utc": explicit offset
    return f"{dt.day} {dt:%b %Y} {_hm(dt)} (UTC{_offset_text(offset)})"


RAW_STYLES = ("iso", "24h", "12h", "12h_dot", "utc")


def _station_text(dt: datetime) -> str:
    """Fair rendering: station-local wall time with its date."""
    return f"{_hm(dt)} on {_day(dt)}"


def _sort_label(hour: int) -> str:
    if hour >= 21 or hour < 2:
        return "night sort"
    if hour < 6:
        return "pre-dawn sort"
    if hour < 11:
        return "morning sort"
    if hour < 15:
        return "midday sort"
    return "twilight sort"


# --------------------------------------------------------------------------------------------
# Gold
# --------------------------------------------------------------------------------------------


def _numbers(world: dict[str, Any]) -> dict[str, Any]:
    """Shared arithmetic for solve, render and explain."""
    arrival = world["arrival"]
    arrive_utc = _utc(arrival["time"], arrival["utc_offset_min"]) + timedelta(minutes=arrival["delay_min"])
    ready_utc = arrive_utc + timedelta(minutes=world["buffer_min"])
    sorts = world["sorts"]
    starts = [_utc(s["start"], s["utc_offset_min"]) for s in sorts]
    ends = [_utc(s["end"], s["utc_offset_min"]) for s in sorts]
    cutoff = starts[0] if world["asked"] == "inbound" else ends[0]
    other = ends[0] if world["asked"] == "inbound" else starts[0]
    return {
        "arrive_utc": arrive_utc,
        "ready_utc": ready_utc,
        "starts": starts,
        "ends": ends,
        "cutoff": cutoff,
        "other": other,
        "margin": _minutes(ready_utc, cutoff),
        "margin_other": _minutes(ready_utc, other),
    }


def _level(margin: int) -> int:
    for level, (lo, hi) in enumerate(BANDS):
        if lo <= margin <= hi:
            return level
    raise AssertionError(margin)


def _outcome(world: dict[str, Any], nums: dict[str, Any]) -> str:
    ready = nums["ready_utc"]
    if ready <= nums["starts"][0]:
        return "makes_sort"
    if len(nums["starts"]) > 1 and ready <= nums["starts"][1]:
        return "next_sort"
    return "misses_day"


def _traps(world: dict[str, Any]) -> dict[str, bool]:
    """Which naive readings flip the miss answer (stress view)."""
    nums = _numbers(world)
    miss = nums["margin"] > 0
    st_off = world["station"]["utc_offset_min"]
    cutoff_local = nums["cutoff"] + timedelta(minutes=st_off)
    ready_local = nums["ready_utc"] + timedelta(minutes=st_off)
    arrival = world["arrival"]
    fired: dict[str, bool] = dict.fromkeys(TRAPS, False)
    fired["inbound_vs_sort_cutoff"] = (nums["margin_other"] > 0) != miss
    # midnight: compare times of day only
    tod_ready = ready_local.hour * 60 + ready_local.minute
    tod_cut = cutoff_local.hour * 60 + cutoff_local.minute
    fired["midnight_wrap"] = (tod_ready > tod_cut) != miss
    # timezone: read the arrival's wall clock as station time
    if arrival["utc_offset_min"] != st_off:
        naive = (
            _parse(arrival["time"])
            - timedelta(minutes=st_off)
            + timedelta(minutes=arrival["delay_min"] + world["buffer_min"])
        )
        fired["timezone_mismatch"] = (naive > nums["cutoff"]) != miss
    # distractor: another station's cutoff, or the scheduled time without its delay
    flips = False
    dis = world.get("distractor")
    if dis:
        flips |= (nums["ready_utc"] > _utc(dis["time"], dis["utc_offset_min"])) != miss
    if arrival["delay_min"] != 0:
        sched_ready = nums["ready_utc"] - timedelta(minutes=arrival["delay_min"])
        flips |= (sched_ready > nums["cutoff"]) != miss
    fired["distractor_time"] = flips
    if world["buffer_min"]:
        fired["dock_buffer"] = (nums["arrive_utc"] > nums["cutoff"]) != miss
    return fired


def _fair_traps(world: dict[str, Any]) -> dict[str, bool]:
    """In fair, margins are precomputed in station time with the buffer; two traps survive."""
    nums = _numbers(world)
    miss = nums["margin"] > 0
    fired: dict[str, bool] = dict.fromkeys(TRAPS, False)
    fired["inbound_vs_sort_cutoff"] = (nums["margin_other"] > 0) != miss
    dis = world.get("distractor")
    if dis:
        fired["distractor_time"] = (nums["ready_utc"] > _utc(dis["time"], dis["utc_offset_min"])) != miss
    return fired


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class CutoffGenerator(Generator):
    spec = FamilySpec(
        code="G01",
        name="cutoff",
        version=3,
        domain="transportation",
        title="Linehaul ETA versus inbound or sort cutoff",
        skills=("time_arithmetic", "cutoff_check"),
        default_count=180,
    )

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        slot_no = index % len(SLOTS)
        cycle = index // len(SLOTS)
        plan, outcome, asked, miss, levels = SLOTS[slot_no]
        band_asked = (slot_no + cycle) % 2 == 0
        level = levels[(cycle // 2) % len(levels)]
        control_intent = rng.random() < 0.4
        world: dict[str, Any] = {}
        for _attempt in range(60):
            world = self._draw(rng, plan, outcome, asked, level, control_intent, band_asked)
            nums = _numbers(world)
            assert (nums["margin"] > 0) == miss and _level(nums["margin"]) == level
            if plan:
                assert _outcome(world, nums) == outcome
            if not control_intent or not any(_traps(world).values()):
                break
        return world

    def _draw(
        self,
        rng: random.Random,
        plan: bool,
        outcome: str | None,
        asked: str,
        level: int,
        control: bool,
        band_asked: bool,
    ) -> dict[str, Any]:
        season = rng.choice(["summer", "winter"])
        si = 0 if season == "summer" else 1
        st_off = ZONES["Eastern"][si]
        code, name = rng.choice(STATIONS)
        station = {
            "code": f"{code}{rng.randint(1, 9)}",
            "name": name,
            "zone": "Eastern",
            "utc_offset_min": st_off,
        }
        hub_zone = rng.choice(["Central", "Atlantic", "Atlantic", "Central", "Eastern"])
        hub_code, hub_name = rng.choice(HUBS[hub_zone])
        hub = {"code": hub_code, "name": hub_name, "zone": hub_zone, "utc_offset_min": ZONES[hub_zone][si]}

        # margin vs the asked cutoff, skewed toward the edge nearest zero
        lo, hi = BANDS[level]
        lo, hi = max(lo, -180), min(hi, 180)
        if plan and outcome == "makes_sort" and asked == "sort":
            hi = min(hi, -60)
        if plan and outcome == "misses_day" and asked == "inbound":
            lo = max(lo, 91)
        if plan and outcome == "misses_day" and asked == "sort":
            lo = max(lo, 31)
        span = int((hi - lo + 1) * rng.random() ** 1.3)
        span = min(span, hi - lo)
        margin = hi - span if hi <= 0 else lo + span

        # sort geometry (minutes): S1 length L1, gap G before S2
        l1, gap = self._geometry(rng, plan, outcome, asked, margin)
        has_s2 = plan or rng.random() < 0.4
        kind = rng.choices(["night", "morning", "twilight"], weights=[5, 3, 2])[0]
        start_min = {
            "night": rng.randrange(21 * 60 + 30, 25 * 60 + 5, 5),
            "morning": rng.randrange(4 * 60 + 30, 8 * 60 + 5, 5),
            "twilight": rng.randrange(16 * 60, 19 * 60 + 5, 5),
        }[kind]
        if season == "summer":
            base = datetime(2026, 5, 4) + timedelta(days=rng.randrange(0, 140))
        else:
            base = datetime(2026, 12, 1) + timedelta(days=rng.randrange(0, 75))
        s1_start = base + timedelta(minutes=start_min)
        s1_end = s1_start + timedelta(minutes=l1)
        label1 = _sort_label(s1_start.hour)
        sorts = [
            {
                "label": label1,
                "start": f"{s1_start:{ISO}}",
                "end": f"{s1_end:{ISO}}",
                "utc_offset_min": st_off,
            }
        ]
        if has_s2:
            s2_start = s1_end + timedelta(minutes=gap)
            s2_end = s2_start + timedelta(minutes=rng.randrange(60, 205, 5))
            label2 = _sort_label(s2_start.hour)
            if label2 == label1:
                label2 = f"second {label1}"
            sorts.append(
                {
                    "label": label2,
                    "start": f"{s2_start:{ISO}}",
                    "end": f"{s2_end:{ISO}}",
                    "utc_offset_min": st_off,
                }
            )

        cutoff_local = s1_start if asked == "inbound" else s1_end
        ready_local = cutoff_local + timedelta(minutes=margin)
        buffer = 0 if rng.random() < 0.4 else rng.choice([10, 15, 20, 30])
        if control and rng.random() < 0.5:
            buffer = 0
        arrive_station = ready_local - timedelta(minutes=buffer)
        use_hub_zone = hub_zone != "Eastern" and not control and rng.random() < 0.65
        arr_zone = hub_zone if use_hub_zone else "Eastern"
        arr_off = hub["utc_offset_min"] if use_hub_zone else st_off
        arrive_local = arrive_station + timedelta(minutes=arr_off - st_off)
        if rng.random() < 0.4:
            arrival = {"kind": "eta", "time": f"{arrive_local:{ISO}}", "delay_min": 0}
        else:
            roll = rng.random()
            delay = rng.randint(-15, -1) if roll < 0.1 else 0 if roll < 0.2 else rng.randint(5, 240)
            sched = arrive_local - timedelta(minutes=delay)
            arrival = {"kind": "scheduled", "time": f"{sched:{ISO}}", "delay_min": delay}
        arrival.update({"zone": arr_zone, "utc_offset_min": arr_off})

        distractor = None
        if not control and rng.random() < 0.45:
            other_code, other_name = rng.choice([s for s in STATIONS if s[1] != name])
            dt = ready_local + timedelta(minutes=rng.randrange(-40, 45, 5))
            dt = dt.replace(minute=dt.minute - dt.minute % 5)
            distractor = {
                "station_code": f"{other_code}{rng.randint(1, 9)}",
                "station_name": other_name,
                "kind": "sort" if asked == "inbound" else "inbound",
                "time": f"{dt:{ISO}}",
                "utc_offset_min": st_off,
            }

        option_ids = None
        if plan:
            id_set = rng.choice(OPTION_ID_SETS)
            if id_set is None:
                letters = rng.choice([["A", "B", "C"], ["P", "Q", "R"], ["X", "Y", "Z"]])
                rng.shuffle(letters)
                id_set = (letters[0], letters[1], letters[2])
            option_ids = dict(zip(OUTCOMES, id_set, strict=True))

        departed = _parse(arrival["time"]) - timedelta(minutes=rng.randrange(360, 1500, 5))
        return {
            "network": rng.choice(NETWORKS),
            "season": season,
            "station": station,
            "hub": hub,
            "truck": {
                "id": f"LH-{rng.randint(1000, 9899)}",
                "carrier": rng.choice(CARRIERS),
                "trailer": f"{rng.choice('BCFKMRTV')}{rng.randint(10000, 99999)}",
                "door": rng.randint(3, 48),
                "parcels": rng.randint(400, 3200),
                "departed": f"{departed:{ISO}}",
            },
            "asked": asked,
            "buffer_min": buffer,
            "sorts": sorts,
            "arrival": arrival,
            "distractor": distractor,
            "ask": {"outcome": plan, "band": band_asked},
            "option_ids": option_ids,
            "q_style": rng.randrange(3),
        }

    @staticmethod
    def _geometry(
        rng: random.Random, plan: bool, outcome: str | None, asked: str, margin: int
    ) -> tuple[int, int]:
        """S1 length and the gap to S2 (minutes, multiples of 5) satisfying the slot's outcome."""
        l1_lo, l1_hi, g_lo, g_hi = 60, 240, 30, 240
        if plan and outcome == "makes_sort" and asked == "sort":
            l1_hi = min(l1_hi, -margin - (-margin) % 5)  # L1 <= -margin
        if plan and outcome == "next_sort" and asked == "sort":
            l1_lo = max(l1_lo, -margin + 1)  # L1 > -margin
            l1_lo += (-l1_lo) % 5
        if plan and outcome == "misses_day" and asked == "sort":
            g_hi = min(g_hi, margin - 1)  # G < margin
            g_hi -= g_hi % 5
        if plan and outcome == "misses_day" and asked == "inbound":
            l1_hi = min(l1_hi, margin - 1 - g_lo)
            l1_hi -= l1_hi % 5
        l1 = rng.randrange(l1_lo, l1_hi + 1, 5)
        if plan and outcome == "misses_day" and asked == "inbound":
            g_hi = min(g_hi, margin - 1 - l1)  # L1 + G < margin
            g_hi -= g_hi % 5
        if plan and outcome == "next_sort" and asked == "inbound":
            g_lo = max(g_lo, margin - l1)  # L1 + G >= margin
            g_lo += (-g_lo) % 5
        gap = rng.randrange(g_lo, g_hi + 1, 5)
        return l1, gap

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        nums = _numbers(world)
        gold: dict[str, Answer] = {"miss": nums["margin"] > 0}
        if world["ask"]["outcome"]:
            gold["outcome"] = world["option_ids"][_outcome(world, nums)]
        if world["ask"]["band"]:
            gold["band"] = _level(nums["margin"])
        return gold

    def explain(self, world: dict[str, Any]) -> str | None:
        nums = _numbers(world)
        off = world["station"]["utc_offset_min"]
        ready = nums["ready_utc"] + timedelta(minutes=off)
        cut = nums["cutoff"] + timedelta(minutes=off)
        text = (
            f"Ready (arrival + {world['buffer_min']} min buffer) {ready:%m-%d %H:%M} station time vs "
            f"{world['asked']} cutoff {cut:%m-%d %H:%M}: margin {nums['margin']:+d} min, "
            f"miss={nums['margin'] > 0}"
        )
        if world["ask"]["outcome"]:
            text += f"; outcome {_outcome(world, nums)}"
        fired = [t for t, f in _traps(world).items() if f]
        return text + (f"; stress traps: {', '.join(fired)}" if fired else "; control")

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        truck = world["truck"]["id"]
        code = world["station"]["code"]
        s1 = world["sorts"][0]["label"]
        cut = "inbound cutoff" if world["asked"] == "inbound" else "sort cutoff"
        style = world["q_style"]
        miss_text = [
            f"Will linehaul {truck} miss the {cut} for the {s1} at station {code}?",
            f"Does truck {truck} miss the {cut} of the {s1} at {code}?",
            f"Is {truck} too late for the {cut} of the {s1} at station {code}?",
        ][style]
        questions: dict[str, Any] = {"miss": {"type": "noul", "instructions": miss_text}}
        if style != 1:
            questions["miss"]["criteria"] = {
                "true": f"Ready after the {cut} of the {s1}",
                "false": f"Ready at or before the {cut} of the {s1}",
            }
        if world["ask"]["outcome"]:
            s2 = world["sorts"][1]["label"]
            ids = world["option_ids"]
            descriptions = {
                "makes_sort": f"Meets the {s1} inbound cutoff and feeds the {s1}",
                "next_sort": f"Misses the {s1} inbound cutoff but meets the {s2} inbound cutoff; feeds the {s2}",
                "misses_day": f"Misses the inbound cutoffs of both the {s1} and the {s2}; rolls to the next day",
            }
            questions["outcome"] = {
                "type": "choice",
                "instructions": [
                    f"Which sort does the freight on {truck} feed at {code}?",
                    f"Where does linehaul {truck}'s freight end up at station {code}?",
                    f"Which outcome applies to truck {truck} at {code}?",
                ][style],
                "criteria": {ids[o]: descriptions[o] for o in sorted(OUTCOMES, key=lambda o: ids[o])},
            }
        if world["ask"]["band"]:
            questions["band"] = {
                "type": "score",
                "instructions": f"How far from the {cut} of the {s1} is {truck} ready (arrival plus any dock buffer)?",
                "criteria": [
                    f"More than 30 minutes before the {cut}",
                    f"0 to 30 minutes before the {cut} (exactly at it counts here)",
                    f"1 to 30 minutes after the {cut}",
                    f"31 to 90 minutes after the {cut}",
                    f"More than 90 minutes after the {cut}",
                ],
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if world["ask"]["band"]:
            out.append({"kind": "equiv", "a": {"q": "miss", "is": True}, "b": {"q": "band", "ge": 2}})
        if world["ask"]["outcome"]:
            makes = world["option_ids"]["makes_sort"]
            if world["asked"] == "inbound":
                out.append(
                    {"kind": "equiv", "a": {"q": "miss", "is": False}, "b": {"q": "outcome", "is": makes}}
                )
            else:
                out.append(
                    {"kind": "implies", "a": {"q": "outcome", "is": makes}, "b": {"q": "miss", "is": False}}
                )
        return out

    def _policy(self, world: dict[str, Any]) -> str:
        buf = world["buffer_min"]
        text = (
            "The inbound cutoff is the sort start, the last moment a linehaul can feed that sort; "
            "the sort cutoff is the end of sorting. "
        )
        if buf:
            text += (
                f"A truck meets a cutoff when its arrival plus the {buf}-minute dock buffer is at or before "
                "the cutoff. "
            )
        else:
            text += "A truck meets a cutoff when it arrives at or before the cutoff (no dock buffer). "
        if world["ask"]["outcome"]:
            text += (
                "Freight that misses a sort's inbound cutoff feeds the next listed sort if it meets that "
                "sort's inbound cutoff; otherwise it rolls to the next day."
            )
        return text.strip()

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        if regime == "fair":
            state, fmt = self._render_fair(world, rng)
            fired = _fair_traps(world)
        else:
            state, fmt = self._render_stress(world, rng)
            fired = _traps(world)
        traps = [t for t in TRAPS if fired[t]]
        margin = abs(_numbers(world)["margin"])
        difficulty = 1 + (margin <= 60) + (margin <= 15) + min(2, len(traps))
        tags = ["midnight"] if world["sorts"][0]["start"][:10] != world["sorts"][0]["end"][:10] else []
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=not traps,
            constraints=self._constraints(world),
            tags=tags,
        )

    # fair -----------------------------------------------------------------------------------

    def _fair_facts(self, world: dict[str, Any]) -> dict[str, Any]:
        nums = _numbers(world)
        off = world["station"]["utc_offset_min"]
        abbr = ABBR[("Eastern", off)]

        def local(dt: datetime) -> datetime:
            return dt + timedelta(minutes=off)

        def rel(m: int, what: str) -> str:
            if m == 0:
                return f"ready exactly at the {what}"
            return f"ready {abs(m)} minutes {'after' if m > 0 else 'before'} the {what}"

        sorts = []
        for i, s in enumerate(world["sorts"]):
            m_in = _minutes(nums["ready_utc"], nums["starts"][i])
            m_end = _minutes(nums["ready_utc"], nums["ends"][i])
            sorts.append(
                {
                    "label": s["label"],
                    "inbound": _station_text(local(nums["starts"][i])),
                    "sort": _station_text(local(nums["ends"][i])),
                    "rel_inbound": rel(m_in, "inbound cutoff"),
                    "rel_sort": rel(m_end, "sort cutoff"),
                }
            )
        return {
            "abbr": abbr,
            "arrive": _station_text(local(nums["arrive_utc"])),
            "ready": _station_text(local(nums["ready_utc"])),
            "sorts": sorts,
        }

    def _render_fair(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        f = self._fair_facts(world)
        st, truck, hub = world["station"], world["truck"], world["hub"]
        buf = world["buffer_min"]
        dis = world["distractor"]
        dis_text = None
        if dis:
            dt = _parse(dis["time"])
            kind = "inbound cutoff" if dis["kind"] == "inbound" else "sort cutoff"
            dis_text = f"Station {dis['station_code']} ({dis['station_name']}), a different station, has its {kind} at {_station_text(dt)}."
        fmt: Format = rng.choice(["prose", "json", "table"])
        ready_note = f"arrival plus the {buf}-minute dock buffer" if buf else "arrival, no dock buffer"
        if fmt == "json":
            state: dict[str, Any] = {
                "network": world["network"],
                "policy": self._policy(world),
                "station": {"code": st["code"], "name": st["name"], "times": f"station time ({f['abbr']})"},
                "linehaul": {
                    "truck": truck["id"],
                    "carrier": truck["carrier"],
                    "origin": f"{hub['name']} hub",
                    "arrival_station_time": f["arrive"],
                    "ready_time": f["ready"],
                    "ready_basis": ready_note,
                },
                "sorts": [
                    {
                        "name": s["label"],
                        "inbound_cutoff": s["inbound"],
                        "sort_cutoff": s["sort"],
                        "vs_inbound_cutoff": s["rel_inbound"],
                        "vs_sort_cutoff": s["rel_sort"],
                    }
                    for s in f["sorts"]
                ],
            }
            if dis_text:
                state["other_stations"] = [dis_text]
            return state, fmt
        if fmt == "table":
            lines = [
                f"{world['network']} | station {st['code']} ({st['name']}) | all times station time ({f['abbr']})",
                self._policy(world),
                "",
                f"Linehaul {truck['id']} ({truck['carrier']}, from {hub['name']}): arrives {f['arrive']}; "
                f"ready {f['ready']} ({ready_note}).",
                "",
                "| sort | inbound cutoff | sort cutoff | truck vs inbound cutoff | truck vs sort cutoff |",
                "|---|---|---|---|---|",
            ]
            for s in f["sorts"]:
                lines.append(
                    f"| {s['label']} | {s['inbound']} | {s['sort']} | {s['rel_inbound']} | {s['rel_sort']} |"
                )
            if dis_text:
                lines += ["", dis_text]
            return "\n".join(lines).strip(), fmt
        s1 = f["sorts"][0]
        opener = rng.choice(
            [
                f"{world['network']} dispatch note for station {st['code']} ({st['name']}).",
                f"Station {st['code']} ({st['name']}), {world['network']} network.",
                f"Inbound board, {st['name']} station ({st['code']}).",
            ]
        )
        parts = [
            opener,
            f"All times are station time ({f['abbr']}).",
            self._policy(world),
            f"The {s1['label']} has its inbound cutoff at {s1['inbound']} and its sort cutoff at {s1['sort']}.",
        ]
        if len(f["sorts"]) > 1:
            s2 = f["sorts"][1]
            parts.append(
                f"The next sort, the {s2['label']}, has its inbound cutoff at {s2['inbound']} and its sort cutoff at {s2['sort']}."
            )
        parts.append(
            f"Linehaul {truck['id']} ({truck['carrier']}) from the {hub['name']} hub arrives at {f['arrive']}, "
            f"so it is ready at {f['ready']} ({ready_note})."
        )
        parts.append(f"Precomputed: it is {s1['rel_inbound']} and {s1['rel_sort']} of the {s1['label']}.")
        if len(f["sorts"]) > 1:
            s2 = f["sorts"][1]
            parts.append(f"For the {s2['label']} it is {s2['rel_inbound']}.")
        if dis_text:
            parts.insert(rng.randrange(3, len(parts)), dis_text)
        return " ".join(parts), "prose"

    # stress ---------------------------------------------------------------------------------

    def _render_stress(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        st, truck, hub, arrival = world["station"], world["truck"], world["hub"], world["arrival"]
        buf = world["buffer_min"]

        def raw(local: str, offset: int, zone: str) -> str:
            return _fmt_raw(_parse(local), offset, zone, rng.choice(RAW_STYLES))

        sort_rows = [
            {
                "name": s["label"],
                "start": raw(s["start"], s["utc_offset_min"], "Eastern"),
                "end": raw(s["end"], s["utc_offset_min"], "Eastern"),
            }
            for s in world["sorts"]
        ]
        arr_time = raw(arrival["time"], arrival["utc_offset_min"], arrival["zone"])
        departed = raw(truck["departed"], hub["utc_offset_min"], hub["zone"])
        delay = arrival["delay_min"]
        if arrival["kind"] == "eta":
            arr_text = f"ETA at station: {arr_time}"
        elif delay > 0:
            arr_text = f"scheduled arrival {arr_time}, running {delay} min late"
        elif delay < 0:
            arr_text = f"scheduled arrival {arr_time}, running {-delay} min ahead of schedule"
        else:
            arr_text = f"scheduled arrival {arr_time}, on schedule"
        dis = world["distractor"]
        dis_text = None
        if dis:
            kind = "inbound cutoff" if dis["kind"] == "inbound" else "sort cutoff"
            dis_text = f"station {dis['station_code']} ({dis['station_name']}) {kind}: {raw(dis['time'], dis['utc_offset_min'], 'Eastern')}"
        fmt: Format = rng.choice(["json", "log", "email", "table"])
        policy = self._policy(world)
        if fmt == "json":
            state: dict[str, Any] = {
                "network": world["network"],
                "policy": policy,
                "station": {"code": st["code"], "name": st["name"]},
                "sorts": [
                    {"name": r["name"], "sort_start": r["start"], "sort_end": r["end"]} for r in sort_rows
                ],
                "linehaul": {
                    "truck": truck["id"],
                    "carrier": truck["carrier"],
                    "trailer": truck["trailer"],
                    "origin_hub": f"{hub['name']} ({hub['code']})",
                    "departed_hub": departed,
                    "assigned_door": truck["door"],
                    "parcels": truck["parcels"],
                },
                "dock_buffer_min": buf,
            }
            if arrival["kind"] == "eta":
                state["linehaul"]["eta"] = arr_time
            else:
                state["linehaul"]["scheduled_arrival"] = arr_time
                state["linehaul"]["delay_min"] = delay
            if dis_text:
                state["notes"] = [dis_text]
            return state, fmt
        if fmt == "log":
            lines = [f"# {world['network']} / station {st['code']} {st['name']}", f"# {policy}"]
            for r in sort_rows:
                lines.append(f"[sched] {r['name']}: sort start {r['start']} | sort end {r['end']}")
            lines.append(f"[{hub['code']}] {truck['id']} trailer {truck['trailer']} departed {departed}")
            lines.append(f"[tms] {truck['id']} ({truck['carrier']}) {arr_text}")
            lines.append(
                f"[dock] door {truck['door']} reserved for {truck['id']}, {truck['parcels']} parcels manifested"
            )
            if dis_text:
                lines.insert(rng.randrange(2, len(lines)), f"[info] {dis_text}")
            return "\n".join(lines), "log"
        if fmt == "table":
            lines = [
                f"{world['network']}: station {st['code']} ({st['name']})",
                policy,
                "",
                "| sort | starts | ends |",
                "|---|---|---|",
            ]
            lines += [f"| {r['name']} | {r['start']} | {r['end']} |" for r in sort_rows]
            lines += [
                "",
                "| truck | carrier | origin | departed | arrival |",
                "|---|---|---|---|---|",
                f"| {truck['id']} | {truck['carrier']} | {hub['name']} | {departed} | {arr_text} |",
            ]
            if dis_text:
                lines += ["", f"Also posted: {dis_text}."]
            return "\n".join(lines), "table"
        greeting = rng.choice(["Hi team,", "Bonjour l'équipe,", "Morning all,", "Heads-up,"])
        sorts_text = " ".join(f"The {r['name']} runs from {r['start']} to {r['end']}." for r in sort_rows)
        body = [
            f"Subject: {truck['id']} into {st['code']}",
            "",
            greeting,
            f"{truck['carrier']} linehaul {truck['id']} (trailer {truck['trailer']}) left {hub['name']} at {departed}; "
            f"{arr_text}. It is booked on door {truck['door']} at {st['name']} ({st['code']}).",
            sorts_text,
        ]
        if dis_text:
            body.append(f"FYI {dis_text}.")
        body += [f"Reminder of the rules: {policy}", "", f"- {world['network']} linehaul desk"]
        return "\n".join(body), "email"


GENERATOR = CutoffGenerator()
