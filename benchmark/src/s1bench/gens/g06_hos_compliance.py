"""G06 `hos_compliance`: hours-of-service rules stated in the state versus a driver's duty log.

Each world holds a fictional rule set (driving limit per shift, an on-duty window, a break after
N hours of driving, an off-duty reset, a multi-day cycle cap), the on-duty time already spent in
the cycle, and a duty log of status changes (off duty, sleeper berth, driving, on duty not
driving) over 1-3 calendar days that ends "now". The questions: does the log comply, which rule is
broken first, and may the driver start a 2-hour leg now. Gold rules are in
``specs/families/hos_compliance.md``.

Labels are fixed first with :func:`balanced_slot` (a 16-slot joint cycle over the first violation
and the leg answer, a 5-slot cycle over the gold's sorted option rank, a 4-slot cycle over the
question set, a 5-slot cycle over the scenario design); the log is then built around them.
"""

from __future__ import annotations

import math
import random
from datetime import datetime, timedelta
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

# --------------------------------------------------------------------------------------------
# Constants and vocabulary
# --------------------------------------------------------------------------------------------

ISO = "%Y-%m-%dT%H:%M"
EPOCH = datetime(2026, 1, 1)  # a midnight, so minute % 1440 == 0 is a local midnight
REST = ("off", "sleeper")
RULES = ("drive", "window", "break", "cycle")  # also the tie-break order
TRAPS = ("reset_clears_clock", "window_counts_on_duty", "short_break_does_not_count", "midnight_crossing")
LEG_MIN = 120

# (first violation, leg gold): 8 compliant (5 leg-true), 2 per shift rule, 2 cycle (leg always false)
LABELS: list[tuple[str, bool]] = [
    *[("none", True)] * 5,
    *[("none", False)] * 3,
    ("drive", True),
    ("drive", False),
    ("window", True),
    ("window", False),
    ("break", True),
    ("break", False),
    ("cycle", False),
    ("cycle", False),
]
# questions asked: (audit, rule, leg)
ASKS: list[tuple[bool, bool, bool]] = [
    (True, True, True),
    (True, False, True),
    (False, True, True),
    (False, True, False),
]
DESIGNS = ("control", "control", "reset", "midnight", "mixed")

MAX_DRIVE = (600, 660, 720)
WINDOWS = (840, 900, 960)
BREAK_AFTER = (300, 360, 420, 480)
BREAK_MIN = (30, 45)
RESETS = (480, 600, 660)
CYCLES = ((3600, 7), (4200, 7), (4200, 8), (4800, 8))

ID_SETS: list[dict[str, str]] = [
    {"drive": "drive", "window": "window", "break": "break", "cycle": "cycle"},
    {"drive": "drive_limit", "window": "duty_window", "break": "rest_break", "cycle": "cycle_cap"},
    {"drive": "driving", "window": "window", "break": "pause", "cycle": "cumulative"},
]
NONE_IDS = ("none", "all_clear", "within_limits", "no_breach", "clean", "unbroken", "nothing", "nil")
LETTER_SETS = ("ABCDE", "PQRST", "VWXYZ", "FGHJK")

CARRIERS = [
    "Transports Boréal",
    "Camionnage Fleurdelys",
    "Linéaire Express",
    "Trans-Laurentides Fret",
    "Groupe Routier Mauricie",
    "Fret Nordet",
    "Messagerie Outaouais",
    "Transport Cap-Diamant",
    "Logistique Haute-Côte",
    "Routiers du Saguenay",
]
FIRST_NAMES = [
    "Émile",
    "Josée",
    "Karim",
    "Nadia",
    "Luc",
    "Sophie",
    "Mathis",
    "Chantal",
    "Yannick",
    "Ariane",
    "Rémi",
    "Mélodie",
]
LAST_NAMES = [
    "Gagnon",
    "Bouchard",
    "Lavoie",
    "Côté",
    "Pelletier",
    "Bergeron",
    "Morin",
    "Ouellet",
    "Fortin",
    "Gauthier",
    "Nadeau",
    "Leblanc",
]
TOWNS = [
    "Laval",
    "Boucherville",
    "Drummondville",
    "Victoriaville",
    "Lévis",
    "Québec",
    "Montmagny",
    "Rivière-du-Loup",
    "Rimouski",
    "Trois-Rivières",
    "Shawinigan",
    "Sherbrooke",
    "Granby",
    "Saint-Hyacinthe",
    "Saint-Jérôme",
    "Mont-Laurier",
    "Gatineau",
    "Saguenay",
    "Alma",
    "Baie-Comeau",
    "Edmundston",
    "Joliette",
    "Sorel-Tracy",
    "Thetford Mines",
    "Saint-Georges",
    "Matane",
]
RULE_SET_NAMES = [
    "Corridor Nord duty policy (fictional), rev. {n}",
    "{carrier} hours-of-service policy HOS-{n}",
    "Règlement fictif sur les heures de conduite, version {n}",
    "Fleet duty rules, schedule {n} (fictional)",
]
DUTY_NOTES = [
    "loading at shipper",
    "unloading at consignee",
    "fuel and inspection",
    "trailer swap",
    "scale check",
]
WAIT_NOTES = ["waiting at dock", "waiting for load", "detained at consignee", "loading at shipper"]
SHORT_NOTES = ["coffee stop", "quick break", "stretch break", "meal stop"]
QUAL_NOTES = ["meal break", "rest area break", "off duty at truck stop", "break"]
RESET_NOTES = ["off duty, motel", "off duty at home terminal", "off duty, truck stop"]

Seg = list[Any]  # [status, minutes]


# --------------------------------------------------------------------------------------------
# Time and text helpers
# --------------------------------------------------------------------------------------------


def _mins(text: str) -> int:
    """Local wall time -> minutes since EPOCH (a midnight)."""
    return int((datetime.strptime(text, ISO) - EPOCH).total_seconds()) // 60


def _iso(m: int) -> str:
    return (EPOCH + timedelta(minutes=m)).strftime(ISO)


def _dt(m: int) -> datetime:
    return EPOCH + timedelta(minutes=m)


def _hm(m: int) -> str:
    """Duration text: '11 h 30 min', '11 h', '45 min'."""
    h, mm = divmod(abs(m), 60)
    sign = "-" if m < 0 else ""
    if h and mm:
        return f"{sign}{h} h {mm} min"
    if h:
        return f"{sign}{h} h"
    return f"{sign}{mm} min"


def _when(m: int) -> str:
    """Fair timestamp: 'Tue Apr 14 05:10'."""
    dt = _dt(m)
    return f"{dt:%a} {dt:%b} {dt.day} {dt:%H:%M}"


def _clock(m: int, h12: bool) -> str:
    dt = _dt(m)
    if not h12:
        return f"{dt:%H:%M}"
    hour = dt.hour % 12 or 12
    return f"{hour}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def _day(m: int) -> str:
    dt = _dt(m)
    return f"{dt:%a} {dt:%b} {dt.day}"


def _spare(limit_minus_used: int) -> str:
    if limit_minus_used > 0:
        return f"{_hm(limit_minus_used)} to spare"
    if limit_minus_used == 0:
        return "exactly at the limit"
    return f"{_hm(-limit_minus_used)} over"


def _left(rem: int) -> str:
    if rem > 0:
        return _hm(rem)
    if rem == 0:
        return "0 min"
    return f"none (already {_hm(-rem)} past the limit)"


# --------------------------------------------------------------------------------------------
# Gold: minute-exact simulation, done per interval
# --------------------------------------------------------------------------------------------


def _intervals(world: dict[str, Any]) -> list[tuple[int, int, str]]:
    entries = world["entries"]
    starts = [_mins(e["start"]) for e in entries]
    ends = [*starts[1:], _mins(world["now"])]
    return [(a, e, entry["status"]) for a, e, entry in zip(starts, ends, entries, strict=True)]


def _split_midnights(ivs: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    for a, e, s in ivs:
        cur = a
        while (cur // 1440 + 1) * 1440 < e:
            cut = (cur // 1440 + 1) * 1440
            out.append((cur, cut, s))
            cur = cut
        out.append((cur, e, s))
    return out


def _simulate(
    world: dict[str, Any],
    *,
    no_reset: bool = False,
    no_window: bool = False,
    any_break: bool = False,
    midnight: bool = False,
) -> dict[str, Any]:
    """Run the duty log (plus the asked leg) through the rules. The flags are the naive readers."""
    ru = world["rules"]
    d_max, w_max, b_after = ru["max_drive_min"], ru["window_min"], ru["break_after_min"]
    b_min, r_min, c_max = ru["break_min"], ru["reset_min"], ru["cycle_cap_min"]
    prior = sum(day["on_duty_min"] for day in world["prior_days"])
    now = _mins(world["now"])
    ivs = [*_intervals(world), (now, now + world["leg_min"], "leg")]
    if midnight:
        ivs = _split_midnights(ivs)
    active, start, drive, since, cycle, rest = False, 0, 0, 0, prior, r_min
    last_work_end = 0
    first: dict[str, int | None] = dict.fromkeys(RULES)
    shifts: list[dict[str, Any]] = []
    rems: dict[str, int] | None = None
    reset_at_now = False
    leg_ok = True

    def close() -> None:
        if shifts and shifts[-1]["end"] is None:
            shifts[-1]["end"] = last_work_end

    for a, e, s in ivs:
        if s == "leg" and rems is None:
            rems = {
                "drive": d_max - drive,
                "window": w_max - (now - start) if active else w_max,
                "break": b_after - since,
                "cycle": c_max - cycle,
            }
            reset_at_now = not active and bool(shifts)
        if midnight and a % 1440 == 0:
            close()
            active, drive, since = False, 0, 0
        if s in REST:
            rest += e - a
            if any_break or rest >= b_min:
                since = 0
            if not no_reset and rest >= r_min:
                if active:
                    close()
                    shifts[-1]["reset"] = True
                active, drive, since = False, 0, 0
            continue
        rest = 0
        if not active:
            active, start = True, a
            if s != "leg":
                shifts.append(
                    {
                        "start": a,
                        "end": None,
                        "reset": False,
                        "drive": 0,
                        "max_run": 0,
                        "last_drive_end": None,
                        "viol": {},
                    }
                )
        if s == "on_duty":
            cycle += e - a
            last_work_end = e
            continue
        cands = {
            "drive": a + max(0, d_max - drive),
            "window": None if no_window else max(a, start + w_max),
            "break": a + max(0, b_after - since),
            "cycle": a + max(0, c_max - cycle),
        }
        found = {rule: m for rule, m in cands.items() if m is not None and m < e}
        drive += e - a
        since += e - a
        cycle += e - a
        if s == "leg":
            leg_ok = leg_ok and not found
            continue
        last_work_end = e
        shift = shifts[-1]
        for rule, m in found.items():
            if first[rule] is None:
                first[rule] = m
            shift["viol"].setdefault(rule, m)
        shift["drive"] = drive
        shift["max_run"] = max(shift["max_run"], since)
        shift["last_drive_end"] = e
    assert rems is not None
    return {
        "first": first,
        "shifts": shifts,
        "leg_ok": leg_ok,
        "rems": rems,
        "reset_at_now": reset_at_now,
        "prior": prior,
        "cycle_at_now": c_max - rems["cycle"],
    }


def _first_rule(first: dict[str, int | None]) -> str:
    found = [(m, RULES.index(rule), rule) for rule, m in first.items() if m is not None]
    return min(found)[2] if found else "none"


def _answers(world: dict[str, Any], **flags: bool) -> dict[str, Answer]:
    sim = _simulate(world, **flags)
    first = _first_rule(sim["first"])
    out: dict[str, Answer] = {}
    ask = world["ask"]
    if ask["audit"]:
        out["audit"] = first == "none"
    if ask["rule"]:
        out["rule"] = world["option_ids"][first]
    if ask["leg"]:
        out["leg"] = sim["leg_ok"]
    return out


NAIVE: dict[str, dict[str, bool]] = {
    "reset_clears_clock": {"no_reset": True},
    "window_counts_on_duty": {"no_window": True},
    "short_break_does_not_count": {"any_break": True},
    "midnight_crossing": {"midnight": True},
}


def _flips(world: dict[str, Any]) -> dict[str, bool]:
    """Which naive readers get at least one asked answer wrong."""
    gold = _answers(world)
    return {trap: _answers(world, **flags) != gold for trap, flags in NAIVE.items()}


def _shapes(world: dict[str, Any]) -> list[str]:
    """Trap-shaped features present in the log (the bait), whether or not they flip an answer."""
    ru = world["rules"]
    ivs = _intervals(world)
    out: set[str] = set()
    started = False
    run = 0
    for i, (a, e, s) in enumerate(ivs):
        if s in REST:
            run += e - a
            nxt = ivs[i + 1][2] if i + 1 < len(ivs) else None
            if nxt in REST:
                continue
            if run >= ru["reset_min"] and started:
                out.add("reset_clears_clock")
            elif started and run < ru["break_min"]:
                out.add("short_break_does_not_count")
            elif started and run >= 120:
                out.add("window_counts_on_duty")
            run = 0
            continue
        run = 0
        started = True
        if s == "on_duty" and e - a >= 60:
            out.add("window_counts_on_duty")
    if _mins(world["entries"][0]["start"]) // 1440 != (_mins(world["now"]) - 1) // 1440:
        out.add("midnight_crossing")
    return [t for t in TRAPS if t in out]


# --------------------------------------------------------------------------------------------
# Log construction
# --------------------------------------------------------------------------------------------


def _compose(rng: random.Random, total: int, his: list[int], lo: int, step: int = 5) -> list[int]:
    """Split ``total`` into len(his) parts, part i in [lo, his[i]]."""
    n = len(his)
    assert n * lo <= total <= sum(his), (total, his, lo)
    parts = [lo] * n
    rem = total - n * lo
    while rem >= step:
        room = [i for i in range(n) if parts[i] + step <= his[i]]
        if not room:
            break
        chunk = step * rng.randint(1, max(1, min(rem // step, 12)))
        i = rng.choice(room)
        add = min(chunk, his[i] - parts[i])
        add -= add % step if add >= step else 0
        parts[i] += add
        rem -= add
    for i in rng.sample(range(n), n):
        add = min(rem, his[i] - parts[i])
        parts[i] += add
        rem -= add
    assert rem == 0
    return parts


def _blocks(rng: random.Random, total: int, b_after: int, last_max: int | None = None) -> list[int]:
    """Driving per block (between qualifying breaks), each at most ``b_after``."""
    last_cap = b_after if last_max is None else last_max
    nb = max(1, math.ceil((total - last_cap) / b_after) + 1) if total > last_cap else 1
    if rng.random() < 0.3 and total >= (nb + 1) * 60:
        nb += 1
    his = [b_after] * (nb - 1) + [last_cap]
    lo = min(45, total // nb)
    if last_cap < lo:
        lo = last_cap
    return _compose(rng, total, his, lo)


def _intra(rng: random.Random, ru: dict[str, int], short: bool, long: bool, force_short: bool = False) -> Seg:
    if force_short or (short and rng.random() < 0.6):
        return ["off", rng.randrange(10, ru["break_min"] - 4, 5)]
    if long and rng.random() < 0.5:
        return ["on_duty", rng.randrange(60, 181, 5)]
    return ["on_duty", rng.randrange(15, 46, 5)]


def _rest(rng: random.Random, total: int) -> list[Seg]:
    if total >= 90 and rng.random() < 0.4:
        x = rng.randrange(15, total - 14, 5) if total >= 30 else total // 2
        return [["off", x], ["sleeper", total - x]]
    return [[rng.choice(["off", "off", "sleeper"]) if total >= 60 else "off", total]]


def _qual(rng: random.Random, ru: dict[str, int], long: bool) -> list[Seg]:
    b_min, r_min = ru["break_min"], ru["reset_min"]
    roll = rng.random()
    if long and roll < 0.5:
        q = rng.randrange(120, min(r_min - 30, 300) + 1, 5)
    elif roll < 0.75:
        q = b_min + rng.randrange(0, 46, 5)
    else:
        q = b_min
    return _rest(rng, q)


def _reset(rng: random.Random, ru: dict[str, int]) -> list[Seg]:
    r_min = ru["reset_min"]
    q = r_min if rng.random() < 0.2 else r_min + rng.randrange(5, 181, 5)
    return _rest(rng, q)


def _block(
    rng: random.Random,
    ru: dict[str, int],
    drive: int,
    short: bool,
    long: bool,
    force_short: bool,
    run_lo: int,
) -> list[Seg]:
    max_runs = max(1, min(3, drive // run_lo))
    n = min(rng.choice([1, 2, 2, 3]), max_runs)
    if force_short:
        n = max(2, n)
    lo = min(run_lo, drive // n)
    runs = _compose(rng, drive, [ru["break_after_min"] if force_short else drive] * n, lo)
    segs: list[Seg] = []
    for i, r in enumerate(runs):
        if i:
            segs.append(_intra(rng, ru, short, long, force_short))
        segs.append(["driving", r])
    return segs


def _shift(
    rng: random.Random,
    ru: dict[str, int],
    blocks: list[int],
    short: bool,
    long: bool,
    short_block: int | None = None,
    run_lo: int = 30,
    lean: bool = False,
) -> list[Seg]:
    """One shift: pre-trip, then driving blocks separated by qualifying breaks. ``lean`` packs it
    as tightly as possible (one run per block, breaks of exactly the minimum)."""
    if lean:
        segs = [["on_duty", 10]]
        for j, bd in enumerate(blocks):
            if j:
                segs.append(["off", ru["break_min"]])
            if short_block == j:
                segs += _block(rng, ru, bd, short, False, True, run_lo)
            else:
                segs.append(["driving", bd])
        return segs
    segs = [["on_duty", rng.randrange(10, 31, 5)]]
    for j, bd in enumerate(blocks):
        if j:
            segs += _qual(rng, ru, long)
        forced = short_block == j
        segs += _block(rng, ru, bd, short, long, forced, run_lo if forced else 30)
    return segs


def _elapsed_last_drive(segs: list[Seg]) -> int:
    total, last = 0, 0
    for status, minutes in segs:
        total += minutes
        if status == "driving":
            last = total
    return last


def _pad_before_drives(rng: random.Random, segs: list[Seg], pad: int, skip_last: bool = False) -> list[Seg]:
    """Insert on-duty time (waiting, loading) right before driving segments."""
    drive_idx = [i for i, (status, _m) in enumerate(segs) if status == "driving"]
    if skip_last and len(drive_idx) > 1:
        drive_idx = drive_idx[:-1]
    elif skip_last:
        drive_idx = []
    if not drive_idx or pad <= 0:
        return segs
    chunks: list[int] = []
    left = pad
    while left > 0:
        c = min(left, rng.randrange(60, 241, 5)) if left > 240 else left
        chunks.append(c)
        left -= c
    out = [list(s) for s in segs]
    for c in chunks:
        i = rng.choice(drive_idx)
        out[i:i] = [["on_duty", c]]
        drive_idx = [j + 1 if j >= i else j for j in drive_idx]
    return out


def _tail(rng: random.Random, ru: dict[str, int], kind: str) -> list[Seg]:
    if kind == "drive":
        return []
    if kind == "duty":
        return [["on_duty", rng.randrange(10, 41, 5)]]
    if kind == "short":
        return [["off", rng.randrange(10, ru["break_min"] - 4, 5)]]
    q = rng.randrange(ru["break_min"], min(ru["reset_min"] - 1, ru["break_min"] + 90) + 1, 5)
    return _rest(rng, q)


def _small_over(rng: random.Random, hi: int = 60) -> int:
    return 1 + int((hi - 1) * rng.random() ** 2)


class _Build:
    """Shift builders. Each returns segments for one shift (no reset after it)."""

    def __init__(self, rng: random.Random, ru: dict[str, int], short: bool, long: bool) -> None:
        self.rng, self.ru, self.short, self.long = rng, ru, short, long

    @property
    def tails(self) -> list[str]:
        return ["drive", "duty", "qual", "short"] if self.short else ["drive", "duty", "qual"]

    def ok_closed(self) -> list[Seg]:
        rng, ru = self.rng, self.ru
        d_max, w_max, b_after = ru["max_drive_min"], ru["window_min"], ru["break_after_min"]
        for attempt in range(40):
            long = self.long and attempt < 15
            exact = rng.choice(["drive", "break", "window", None, None, None, None])
            total = d_max if exact == "drive" else rng.randrange(max(180, d_max - 360), d_max + 1, 5)
            blocks = _blocks(rng, total, b_after)
            if exact == "break" and total >= b_after:
                rest_total = total - b_after
                blocks = [b_after] if rest_total == 0 else [*_blocks(rng, rest_total, b_after), b_after]
                rng.shuffle(blocks)
            segs = _shift(rng, ru, blocks, self.short, long, lean=attempt >= 20)
            elapsed = _elapsed_last_drive(segs)
            if exact == "window" and elapsed <= w_max:
                segs = _pad_before_drives(rng, segs, w_max - elapsed)
                elapsed = _elapsed_last_drive(segs)
            if elapsed <= w_max:
                return [*segs, ["on_duty", rng.randrange(10, 31, 5)]]
        raise AssertionError("ok_closed")

    def violation(self, rule: str, last_block: bool = False) -> list[Seg]:
        """A shift whose first broken rule is ``rule``. ``last_block`` puts a break violation in the
        final block, so the shift is still in breach at its end."""
        rng, ru = self.rng, self.ru
        d_max, w_max, b_after = ru["max_drive_min"], ru["window_min"], ru["break_after_min"]
        for attempt in range(40):
            long = self.long and attempt < 15
            if rule == "drive":
                blocks = _blocks(rng, d_max + _small_over(rng), b_after)
                segs = _shift(rng, ru, blocks, self.short, long, lean=attempt >= 20)
                if _elapsed_last_drive(segs) <= w_max:
                    return segs
            elif rule == "break":
                over = _small_over(rng)
                room = d_max - b_after - over
                others = (
                    _blocks(rng, rng.randrange(45, room + 1, 5), b_after)
                    if room >= 45 and rng.random() < 0.7
                    else []
                )
                pos = len(others) if last_block else rng.randrange(len(others) + 1)
                blocks = [*others[:pos], b_after + over, *others[pos:]]
                short_block = pos if self.short else None
                segs = _shift(
                    rng,
                    ru,
                    blocks,
                    self.short,
                    long,
                    short_block=short_block,
                    run_lo=max(30, over + 1),
                    lean=attempt >= 20,
                )
                if _elapsed_last_drive(segs) <= w_max:
                    return segs
            else:  # window
                total = rng.randrange(max(180, d_max - 240), d_max - 30 + 1, 5)
                segs = _shift(rng, ru, _blocks(rng, total, b_after), self.short, True)
                last_run = segs[max(i for i, s in enumerate(segs) if s[0] == "driving")][1]
                over = rng.randint(1, max(1, min(90, last_run - 1)))
                pad = w_max + over - _elapsed_last_drive(segs)
                if pad > 0 and last_run > over:
                    return _pad_before_drives(rng, segs, pad, skip_last=False)
        raise AssertionError(f"violation {rule}")

    def open_shift(self, need: str, rem: int, control: bool) -> list[Seg]:
        """An open shift ending now. need: free (all remaining >= leg) or drive/break/window (rem left)."""
        rng, ru = self.rng, self.ru
        d_max, w_max, b_after = ru["max_drive_min"], ru["window_min"], ru["break_after_min"]
        tails = ["drive", "duty", "qual"] if control else self.tails
        for attempt in range(40):
            long = self.long and attempt < 20
            if need == "free":
                total = (
                    d_max - LEG_MIN
                    if rng.random() < 0.15
                    else rng.randrange(max(120, d_max - 480), d_max - LEG_MIN + 1, 5)
                )
                tail = rng.choice(tails)
                last_max = None if tail == "qual" else b_after - LEG_MIN
                if last_max is not None and total - last_max >= 45 and rng.random() < 0.15:
                    blocks = [*_blocks(rng, total - last_max, b_after), last_max]
                else:
                    blocks = _blocks(rng, total, b_after, last_max)
                segs = _shift(rng, ru, blocks, self.short, long, lean=attempt >= 25) + _tail(rng, ru, tail)
                if sum(s[1] for s in segs) <= w_max - LEG_MIN:
                    return segs
            elif need == "drive":
                blocks = _blocks(rng, d_max - rem, b_after)
                segs = _shift(rng, ru, blocks, self.short, long, lean=attempt >= 25)
                if _elapsed_last_drive(segs) <= w_max:
                    return segs + _tail(rng, ru, rng.choice(tails))
            elif need == "break":
                last = b_after - rem
                room = d_max - last - LEG_MIN
                others = (
                    _blocks(rng, rng.randrange(45, room + 1, 5), b_after)
                    if room >= 45 and rng.random() < 0.7
                    else []
                )
                segs = _shift(rng, ru, [*others, last], self.short, long, lean=attempt >= 25)
                tail = rng.choice([t for t in tails if t != "qual"])
                segs += _tail(rng, ru, tail)
                if _elapsed_last_drive(segs) <= (w_max - LEG_MIN if attempt < 20 else w_max):
                    return segs
            else:  # window
                total = rng.randrange(max(120, d_max - 480), d_max - LEG_MIN + 1, 5)
                tail = rng.choice(tails)
                last_max = None if tail == "qual" else b_after - LEG_MIN
                segs = _shift(
                    rng, ru, _blocks(rng, total, b_after, last_max), self.short, long, lean=attempt >= 25
                )
                tail_segs = _tail(rng, ru, tail)
                pad = w_max - rem - sum(s[1] for s in segs) - sum(s[1] for s in tail_segs)
                if pad >= 0:
                    return _pad_before_drives(rng, segs, pad) + tail_segs
        raise AssertionError(f"open {need}")

    def open_violation(self, rule: str, control: bool) -> list[Seg]:
        segs = self.violation(rule, last_block=True)
        tails = ["drive", "duty"] if control else self.tails
        if rule == "break":
            tails = [t for t in tails if t != "qual"]
        return segs + _tail(self.rng, self.ru, self.rng.choice(tails))


def _merge(segs: list[Seg]) -> list[Seg]:
    out: list[Seg] = []
    for status, minutes in segs:
        if minutes <= 0:
            continue
        if out and out[-1][0] == status:
            out[-1][1] += minutes
        else:
            out.append([status, minutes])
    return out


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


def _choose_ids(rng: random.Random, gold: str, rank: int) -> dict[str, str]:
    """Option ids for the five outcomes with the gold option at sorted position ``rank``."""
    combos: list[dict[str, str]] = []
    for id_set in ID_SETS:
        for none_id in NONE_IDS:
            if none_id in id_set.values():
                continue
            ids = {"none": none_id, **id_set}
            if sorted(ids.values()).index(ids[gold]) == rank:
                combos.append(ids)
    if combos and rng.random() < 0.8:
        return rng.choice(combos)
    letters = list(rng.choice(LETTER_SETS))
    order = [o for o in ("none", *RULES) if o != gold]
    rng.shuffle(order)
    order.insert(rank, gold)
    return {outcome: letters[i] for i, outcome in enumerate(order)}


class HosComplianceGenerator(Generator):
    spec = FamilySpec(
        code="G06",
        name="hos_compliance",
        version=1,
        domain="transportation",
        title="Hours-of-service compliance from a duty log",
        skills=("rule_application", "time_arithmetic"),
        default_count=180,
    )

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        first, leg = LABELS[balanced_slot(name, index, len(LABELS), salt="label")]
        rank = balanced_slot(name, index, 5, salt="rank")
        audit, rule_q, leg_q = ASKS[balanced_slot(name, index, len(ASKS), salt="ask")]
        design = DESIGNS[balanced_slot(name, index, len(DESIGNS), salt="design")]
        if design == "control" and (first == "window" or (first in ("drive", "break") and leg)):
            design = rng.choice(["reset", "midnight", "mixed"])
        for _attempt in range(80):
            world = self._draw(rng, first, leg, design)
            if world is None:
                continue
            world["ask"] = {"audit": audit, "rule": rule_q, "leg": leg_q}
            world["option_ids"] = _choose_ids(rng, first, rank)
            world["q_style"] = rng.randrange(3)
            sim = _simulate(world)
            assert _first_rule(sim["first"]) == first and sim["leg_ok"] == leg, (index, first, leg, design)
            return world
        raise AssertionError(f"hos_compliance: no world for index {index}")

    def _draw(self, rng: random.Random, first: str, leg: bool, design: str) -> dict[str, Any] | None:
        d_max = rng.choice(MAX_DRIVE)
        w_max = rng.choice([w for w in WINDOWS if w - d_max >= 180])
        cap, cycle_days = rng.choice(CYCLES)
        ru = {
            "max_drive_min": d_max,
            "window_min": w_max,
            "break_after_min": rng.choice(BREAK_AFTER),
            "break_min": rng.choice(BREAK_MIN),
            "reset_min": rng.choice(RESETS),
            "cycle_cap_min": cap,
            "cycle_days": cycle_days,
        }
        control = design == "control"
        short = design == "mixed" or (design in ("reset", "midnight") and rng.random() < 0.35)
        long = design == "mixed" or (rng.random() < (0.4 if control else 0.35))
        build = _Build(rng, ru, short, long)
        n = 1 if control else rng.choice([2, 2, 3]) if design == "reset" else rng.choice([1, 2])

        # plan: shifts (segments, closed?) and whether the log ends at the end of a reset
        shifts: list[tuple[list[Seg], bool]] = []
        trailing = False
        reason = None
        crit = n - 1  # the shift a midnight should cross
        if first in ("drive", "window", "break"):
            if not leg:
                shifts = [(build.ok_closed(), True) for _ in range(n - 1)]
                shifts.append((build.open_violation(first, control), False))
            else:
                v = n - 1 if (n == 1 or rng.random() < 0.4) else rng.randrange(n - 1)
                crit = v
                for i in range(n):
                    if i == v:
                        shifts.append((build.violation(first), True))
                    elif i < n - 1:
                        shifts.append((build.ok_closed(), True))
                    elif rng.random() < 0.6:
                        shifts.append((build.open_shift("free", 0, control), False))
                    else:
                        shifts.append((build.ok_closed(), True))
                trailing = shifts[-1][1]
        else:
            shifts = [(build.ok_closed(), True) for _ in range(n - 1)]
            if first == "none" and not leg:
                reason = rng.choice(
                    ["drive", "break", "cycle"] if control else ["drive", "break", "window", "cycle"]
                )
            if reason in ("drive", "break", "window"):
                rem = 0 if rng.random() < 0.2 else rng.randint(1, LEG_MIN - 1)
                shifts.append((build.open_shift(reason, rem, control), False))
            elif not control and rng.random() < 0.35:
                shifts.append((build.ok_closed(), True))
                trailing = True
            else:
                shifts.append((build.open_shift("free", 0, control), False))

        # lay the segments out
        lead_max = 120 if control else 300
        segs: list[Seg] = []
        if rng.random() < 0.6:
            segs += _rest(rng, rng.randrange(15, lead_max + 1, 5))
        bounds: list[tuple[int, int]] = []
        for i, (body, closed) in enumerate(shifts):
            begin = sum(s[1] for s in segs)
            segs += body
            bounds.append((begin, sum(s[1] for s in segs)))
            if closed and (i < len(shifts) - 1 or trailing):
                segs += _reset(rng, ru)
        segs = _merge(segs)
        total = sum(s[1] for s in segs)
        if total >= 4320 - 60:
            return None

        # place on the calendar (no daylight-saving change: April 6 .. October 26)
        day0 = _mins("2026-04-06T00:00") + 1440 * rng.randrange(0, 200)
        if control:
            hi = 1440 - LEG_MIN - total
            if hi < 0:
                return None
            offset = rng.randrange(0, hi + 1)
        elif design == "midnight":
            lo_b, hi_b = bounds[crit]
            if hi_b - lo_b < 120:
                return None
            point = rng.randrange(lo_b + 60, hi_b - 30)
            offset = (-point) % 1440
            if offset + total >= 4320:
                return None
        else:
            offset = rng.randrange(0, min(1439, 4320 - 1 - total) + 1)
        offset -= offset % 5 if design != "midnight" else 0
        t0 = day0 + offset

        towns = rng.sample(TOWNS, 8)
        town_i = 0
        entries: list[dict[str, Any]] = []
        t = t0
        for i, (status, minutes) in enumerate(segs):
            prev = segs[i - 1][0] if i else None
            nxt = segs[i + 1][0] if i + 1 < len(segs) else None
            entries.append(
                {
                    "start": _iso(t),
                    "status": status,
                    "place": towns[town_i % len(towns)],
                    "note": self._note(rng, ru, segs, i, prev, nxt),
                }
            )
            if status == "driving":
                town_i += 1
                entries[-1]["note"] = f"driving to {towns[town_i % len(towns)]}"
            t += minutes
        now = t

        world: dict[str, Any] = {
            "carrier": rng.choice(CARRIERS),
            "driver": f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}",
            "unit": f"T-{rng.randint(1000, 9899)}",
            "rule_set": "",
            "design": design,
            "rules": ru,
            "prior_days": [],
            "entries": entries,
            "now": _iso(now),
            "leg_min": LEG_MIN,
        }
        world["rule_set"] = rng.choice(RULE_SET_NAMES).format(n=rng.randint(2, 9), carrier=world["carrier"])

        # prior on-duty time in the cycle, from the label
        log_days = (now - 1) // 1440 - t0 // 1440 + 1
        n_prior = cycle_days - log_days
        world["prior_days"] = [
            {"date": _iso((t0 // 1440 - n_prior + k) * 1440)[:10], "on_duty_min": 0} for k in range(n_prior)
        ]
        work = sum(m for st, m in segs if st not in REST)
        if first == "cycle":
            drives = [
                (_mins(e["start"]), _mins(entries[i + 1]["start"]) if i + 1 < len(entries) else now)
                for i, e in enumerate(entries)
                if e["status"] == "driving"
            ]
            late = [d for d in drives if d[0] >= t0 + bounds[-1][0]]
            a, e = rng.choice(late if late and rng.random() < 0.7 else drives)
            m_star = rng.randrange(a, e)
            done = sum(
                min(e2, m_star) - a2 for (a2, e2, st) in _intervals(world) if st not in REST and a2 < m_star
            )
            prior = cap - done
        else:
            cyc_rem = (
                rng.randint(0, LEG_MIN - 1)
                if reason == "cycle"
                else (LEG_MIN if rng.random() < 0.1 else rng.randrange(LEG_MIN, 1500))
            )
            prior = cap - work - cyc_rem
        if prior < 0 or prior > n_prior * 960:
            return None
        values = _compose(rng, prior, [960] * n_prior, 0, step=15)
        rng.shuffle(values)
        for day, value in zip(world["prior_days"], values, strict=True):
            day["on_duty_min"] = value
        return world

    @staticmethod
    def _note(
        rng: random.Random, ru: dict[str, int], segs: list[Seg], i: int, prev: str | None, nxt: str | None
    ) -> str:
        status, minutes = segs[i]

        def rest_run(k: int) -> int:
            if k < 0 or k >= len(segs) or segs[k][0] not in REST:
                return 0
            lo, hi = k, k
            while lo > 0 and segs[lo - 1][0] in REST:
                lo -= 1
            while hi + 1 < len(segs) and segs[hi + 1][0] in REST:
                hi += 1
            return sum(seg[1] for seg in segs[lo : hi + 1])

        if status == "on_duty":
            if all(seg[0] in REST for seg in segs[:i]) or rest_run(i - 1) >= ru["reset_min"]:
                return "pre-trip inspection"
            if nxt is not None and rest_run(i + 1) >= ru["reset_min"]:
                return "post-trip inspection"
            return rng.choice(WAIT_NOTES if minutes >= 60 else DUTY_NOTES)
        if status in REST:
            run = rest_run(i)
            if status == "sleeper":
                return "sleeper berth"
            if prev is None or run >= ru["reset_min"]:
                return rng.choice(RESET_NOTES) if prev is not None else "off duty"
            return rng.choice(SHORT_NOTES if run < ru["break_min"] else QUAL_NOTES)
        return "driving"

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _answers(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        sim = _simulate(world)
        first = _first_rule(sim["first"])
        if first == "none":
            text = "No rule broken"
        else:
            m = sim["first"][first]
            assert m is not None
            text = f"First broken: {first} at {_when(m)}"
        rems = sim["rems"]
        tight = min(rems, key=lambda r: rems[r])
        text += (
            f"; at now {_when(_mins(world['now']))} least time left is {tight} {rems[tight]} min "
            f"vs leg {world['leg_min']} -> leg={sim['leg_ok']}"
        )
        fired = [t for t, f in _flips(world).items() if f]
        return text + (f"; stress traps: {', '.join(fired)}" if fired else "; control")

    # ---------------------------------------------------------------- rendering

    def _rules_lines(self, world: dict[str, Any], style: int) -> list[str]:
        ru = world["rules"]
        d, w, ba, bm, r, c = (
            _hm(ru["max_drive_min"]),
            _hm(ru["window_min"]),
            _hm(ru["break_after_min"]),
            _hm(ru["break_min"]),
            _hm(ru["reset_min"]),
            _hm(ru["cycle_cap_min"]),
        )
        days = ru["cycle_days"]
        if style == 0:
            lines = [
                f"Driving limit: at most {d} of driving per shift; driving exactly {d} is allowed.",
                f"Duty window: no driving once {w} have passed since the shift began. The shift begins at the first on-duty or driving minute after a reset; the window counts all time after that (driving, on-duty work and breaks alike) and only a reset ends it. On-duty work without driving is allowed after the window closes.",
                f"Break: no driving once {ba} of driving has built up since the last qualifying break (or since the shift began). A qualifying break is at least {bm} in a row off duty and/or in the sleeper berth; shorter stops and on-duty time do not count.",
                f"Reset: at least {r} in a row off duty and/or in the sleeper berth is a reset. It ends the shift and clears the driving, window and break clocks.",
                f"Cycle ({c} in {days} days): no driving once on-duty time in the cycle (driving plus on duty not driving) reaches {c}. The cycle total is the prior on-duty time listed plus all driving and on-duty time in this log; a reset does not clear it.",
            ]
        elif style == 1:
            lines = [
                f"A driver may drive for {d} in a shift and no more (exactly {d} is fine).",
                f"Driving must stop {w} after the shift starts. The shift starts with the first on-duty or driving entry after a reset, and the clock keeps running through on-duty work, breaks and everything else until the next reset; on-duty work that is not driving may continue after that point.",
                f"After {ba} of driving the driver must take a break of at least {bm} in a row (off duty or sleeper berth) before driving again; exactly {ba} then a break is fine. Stops shorter than {bm}, and on-duty time, are not breaks.",
                f"A rest of {r} or more in a row (off duty and/or sleeper berth) is a reset: the shift ends and the driving, window and break clocks go back to zero.",
                f"The {days}-day cycle allows {c} on duty: driving is not allowed once the cycle total (prior on-duty time plus every driving and on-duty minute in this log) reaches {c}. Resets do not touch the cycle total.",
            ]
        else:
            lines = [
                f"MAX DRIVING PER SHIFT = {d} (reaching it exactly is compliant).",
                f"DUTY WINDOW = {w} from the shift start (first on-duty or driving minute after a reset). Elapsed time counts everything (driving, on duty, off duty, sleeper) until a reset. Only driving is barred after the window closes.",
                f"BREAK = at least {bm} consecutive off duty or sleeper berth, required once {ba} of driving has accumulated since the last such break or the shift start. On-duty time and rests shorter than {bm} are not breaks.",
                f"RESET = {r} or more consecutive off duty or sleeper berth. Ends the shift; zeroes the driving, window and break clocks.",
                f"CYCLE = {c} on duty per {days} days. Driving is barred once prior on-duty time plus all driving and on-duty time in this log reaches {c}. Resets do not zero it.",
            ]
        lines.append(
            "Conventions: each entry lasts until the next entry starts and the last entry lasts until now; "
            "consecutive off-duty and sleeper-berth entries form one continuous rest; the driver had completed "
            "a reset before the first entry; all times are local and no clock change occurs. A rule is broken at "
            "the first minute of driving it does not allow; if two rules are first broken in the same minute, "
            "the first broken is the one earliest in this order: driving limit, duty window, break, cycle."
        )
        return lines

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        ru = world["rules"]
        style = world["q_style"]
        name = world["driver"]
        ask = world["ask"]
        questions: dict[str, Any] = {}
        if ask["audit"]:
            questions["audit"] = {
                "type": "noul",
                "instructions": [
                    "Does this duty log comply with every hours-of-service rule stated above?",
                    f"Is {name}'s duty log free of any rule violation?",
                    "Does the driver's log follow all of the stated duty rules?",
                ][style],
                "criteria": {
                    "true": "No stated rule is broken at any point in the log",
                    "false": "At least one stated rule is broken somewhere in the log",
                },
            }
        if ask["rule"]:
            ids = world["option_ids"]
            descriptions = {
                "drive": f"The driving limit of {_hm(ru['max_drive_min'])} per shift",
                "window": f"The duty window of {_hm(ru['window_min'])} after the shift start",
                "break": f"The break rule ({_hm(ru['break_min'])} after {_hm(ru['break_after_min'])} of driving)",
                "cycle": f"The cycle limit of {_hm(ru['cycle_cap_min'])} on duty",
                "none": "No rule is broken anywhere in this log",
            }
            questions["rule"] = {
                "type": "choice",
                "instructions": [
                    "Which rule does the driver break first in this log, if any?",
                    f"Which stated rule is the first one {name} breaks, if any?",
                    "Going through the log in time order, which rule is broken first?",
                ][style],
                "criteria": {ids[o]: descriptions[o] for o in sorted(ids, key=lambda o: ids[o])},
            }
        if ask["leg"]:
            questions["leg"] = {
                "type": "noul",
                "instructions": [
                    "Starting now, may the driver drive a 2-hour leg without stopping and without breaking any stated rule?",
                    f"Can {name} legally start a 120-minute driving leg right now and drive it straight through?",
                    "Is a non-stop 2-hour drive beginning now allowed under the stated rules?",
                ][style],
                "criteria": {
                    "true": "Every minute of a 120-minute drive starting now is allowed",
                    "false": "Some minute of a 120-minute drive starting now would break a rule",
                },
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        ask = world["ask"]
        ids = world["option_ids"]
        out: list[dict[str, Any]] = []
        if ask["audit"] and ask["rule"]:
            out.append(
                {"kind": "equiv", "a": {"q": "audit", "is": True}, "b": {"q": "rule", "is": ids["none"]}}
            )
        if ask["rule"] and ask["leg"]:
            out.append(
                {"kind": "implies", "a": {"q": "rule", "is": ids["cycle"]}, "b": {"q": "leg", "is": False}}
            )
        return out

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        flips = _flips(world)
        if regime == "fair":
            state, fmt, baits = self._render_fair(world, rng)
            traps = [t for t in TRAPS if flips[t] and t in baits]
        else:
            state, fmt = self._render_stress(world, rng)
            traps = [t for t in TRAPS if flips[t]]
        control = not traps
        tags = [f"shape:{t}" for t in _shapes(world)] if control else []
        difficulty = 1 + (regime == "stress") + min(2, len(traps)) + (_closest(world) <= 15)
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )

    # fair -----------------------------------------------------------------------------------

    def _fair_facts(self, world: dict[str, Any]) -> dict[str, Any]:
        sim = _simulate(world)
        ru = world["rules"]
        names = {
            "drive": "driving limit",
            "window": "duty window",
            "break": "break rule",
            "cycle": "cycle limit",
        }
        shifts = []
        for i, sh in enumerate(sim["shifts"]):
            if sh["last_drive_end"] is None:
                sh["last_drive_end"] = sh["start"]
            close = sh["start"] + ru["window_min"]
            ended = (
                f"ended by a reset; last work ended {_when(sh['end'])}"
                if sh["reset"]
                else "still open at now"
            )
            broken = "; ".join(
                f"{names[r]} first broken at {_when(m)}"
                for r, m in sorted(sh["viol"].items(), key=lambda kv: kv[1])
            )
            shifts.append(
                {
                    "shift": i + 1,
                    "began": _when(sh["start"]),
                    "status": ended,
                    "driving": f"{_hm(sh['drive'])} (limit {_hm(ru['max_drive_min'])}; {_spare(ru['max_drive_min'] - sh['drive'])})",
                    "longest_driving_without_qualifying_break": f"{_hm(sh['max_run'])} (limit {_hm(ru['break_after_min'])}; {_spare(ru['break_after_min'] - sh['max_run'])})",
                    "window": f"window closed {_when(close)}; last driving ended {_when(sh['last_drive_end'])} ({_spare(close - sh['last_drive_end'])})",
                    "rules_broken": broken or "no rule broken in this shift",
                }
            )
        rems = sim["rems"]
        cyc_first = sim["first"]["cycle"]
        cycle = (
            f"prior on-duty time {_hm(sim['prior'])}; total at now {_hm(sim['cycle_at_now'])} "
            f"(cap {_hm(ru['cycle_cap_min'])}; {_spare(ru['cycle_cap_min'] - sim['cycle_at_now'])})"
        )
        if cyc_first is not None:
            cycle += f"; cycle limit first broken at {_when(cyc_first)}"
        now_line = (
            f"driving left this shift {_left(rems['drive'])}; duty window left {_left(rems['window'])}; "
            f"driving left before a break is due {_left(rems['break'])}; cycle time left {_left(rems['cycle'])}"
        )
        if sim["reset_at_now"]:
            now_line = "the current rest is a completed reset, so a new shift would start; " + now_line
        start, now = _mins(world["entries"][0]["start"]), _mins(world["now"])
        days = (now - 1) // 1440 - start // 1440 + 1
        return {
            "sim": sim,
            "shifts": shifts,
            "cycle": cycle,
            "now_line": now_line,
            "days": days,
            "start": start,
            "now": now,
        }

    def _render_fair(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format, set[str]]:
        f = self._fair_facts(world)
        sim = f["sim"]
        rules = self._rules_lines(world, rng.randrange(3))
        span = f"{f['days']} calendar day{'s' if f['days'] > 1 else ''}, {_when(f['start'])} to now ({_when(f['now'])})"
        baits: set[str] = set()
        bait_lines: list[str] = []
        total_drive = sum(e - a for a, e, s in _intervals(world) if s == "driving")
        if (len(sim["shifts"]) > 1 or sim["reset_at_now"]) and rng.random() < 0.5:
            baits.add("reset_clears_clock")
            bait_lines.append(f"ELD summary: total driving across the whole log {_hm(total_drive)}.")
        if f["days"] > 1 and rng.random() < 0.5:
            baits.add("midnight_crossing")
            per_day: dict[int, int] = {}
            for a, e, s in _split_midnights(_intervals(world)):
                if s == "driving":
                    per_day[a // 1440] = per_day.get(a // 1440, 0) + e - a
            bait_lines.append(
                "Driving by calendar day: "
                + "; ".join(f"{_day(d * 1440)} {_hm(m)}" for d, m in sorted(per_day.items()))
                + "."
            )
        head = f"Hours-of-service review: driver {world['driver']}, {world['carrier']}, unit {world['unit']}. Rule set: {world['rule_set']}."
        fmt: Format = rng.choice(["prose", "json", "table"])
        if fmt == "json":
            state: dict[str, Any] = {
                "review": head,
                "rules": rules,
                "log_span": span,
                "shifts": f["shifts"],
                "cycle": f["cycle"],
                "as_of_now": f["now_line"],
            }
            if bait_lines:
                state["eld_summary"] = bait_lines
            return state, fmt, baits
        if fmt == "table":
            lines = [head, "Rules:", *[f"- {r}" for r in rules], "", f"Log span: {span}.", ""]
            lines += [
                "| shift | began | status | driving | longest driving without qualifying break | window | rules broken |",
                "|---|---|---|---|---|---|---|",
            ]
            for s in f["shifts"]:
                lines.append(
                    f"| {s['shift']} | {s['began']} | {s['status']} | {s['driving']} | "
                    f"{s['longest_driving_without_qualifying_break']} | {s['window']} | {s['rules_broken']} |"
                )
            lines += ["", f"Cycle: {f['cycle']}.", f"As of now: {f['now_line']}."]
            if bait_lines:
                lines += ["", *bait_lines]
            return "\n".join(lines), fmt, baits
        parts = [
            head,
            "Rules: " + " ".join(f"({i + 1}) {r}" for i, r in enumerate(rules)),
            f"The log covers {span}.",
        ]
        for s in f["shifts"]:
            parts.append(
                f"Shift {s['shift']} began {s['began']} and is {s['status']}"
                if s["status"].startswith("still")
                else f"Shift {s['shift']} began {s['began']} and was {s['status']}"
            )
            parts[-1] += (
                f". Driving {s['driving']}. Longest driving without a qualifying break "
                f"{s['longest_driving_without_qualifying_break']}. Duty window: {s['window']}. "
                f"Rules broken: {s['rules_broken']}."
            )
        parts.append(f"Cycle: {f['cycle']}.")
        if bait_lines:
            parts.insert(rng.randrange(3, len(parts) + 1), " ".join(bait_lines))
        parts.append(f"As of now: {f['now_line']}.")
        return " ".join(parts), "prose", baits

    # stress ---------------------------------------------------------------------------------

    def _render_stress(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        rules = self._rules_lines(world, rng.randrange(3))
        labels, legend = rng.choice(
            [
                (
                    {"off": "OFF", "sleeper": "SB", "driving": "D", "on_duty": "ON"},
                    "OFF = off duty, SB = sleeper berth, D = driving, ON = on duty (not driving)",
                ),
                (
                    {
                        "off": "off duty",
                        "sleeper": "sleeper berth",
                        "driving": "driving",
                        "on_duty": "on duty (not driving)",
                    },
                    "",
                ),
                (
                    {"off": "Off", "sleeper": "Sleeper", "driving": "Drive", "on_duty": "On-duty"},
                    "On-duty = on duty, not driving; Sleeper = sleeper berth",
                ),
            ]
        )
        h12 = rng.random() < 0.35
        entries = world["entries"]
        now = _mins(world["now"])
        prior_lines = [f"{p['date']}: {_hm(p['on_duty_min'])}" for p in world["prior_days"]]
        now_text = f"{_day(now)} {_clock(now, h12)}"
        head = f"Driver {world['driver']} ({world['carrier']}, unit {world['unit']}). Rule set: {world['rule_set']}."
        fmt: Format = rng.choice(["log", "json", "table", "email"])
        if fmt == "json":
            state: dict[str, Any] = {
                "driver": world["driver"],
                "carrier": world["carrier"],
                "unit": world["unit"],
                "rule_set": world["rule_set"],
                "rules": rules,
                "prior_on_duty_this_cycle": [
                    {"date": p["date"], "on_duty": _hm(p["on_duty_min"])} for p in world["prior_days"]
                ],
                "duty_log": [
                    {
                        "time": f"{e['start'][:10]} {_clock(_mins(e['start']), h12)}",
                        "status": labels[e["status"]],
                        "location": e["place"],
                        "remark": e["note"],
                    }
                    for e in entries
                ],
                "now": f"{world['now'][:10]} {_clock(now, h12)}",
            }
            if legend:
                state["status_legend"] = legend
            return state, fmt
        log_lines: list[str] = []
        current_day = None
        for e in entries:
            m = _mins(e["start"])
            if fmt in ("table",):
                log_lines.append(
                    f"| {_day(m)} | {_clock(m, h12)} | {labels[e['status']]} | {e['place']} | {e['note']} |"
                )
            elif fmt == "email":
                if m // 1440 != current_day:
                    current_day = m // 1440
                    log_lines.append(f"{_day(m)}:")
                log_lines.append(f"  {_clock(m, h12)} {labels[e['status']]} at {e['place']} ({e['note']})")
            else:
                log_lines.append(
                    f"{e['start'][:10]} {_clock(m, h12)}  {labels[e['status']]:<22} {e['place']:<16} {e['note']}"
                )
        prior_text = "On-duty time already in the current cycle, by day: " + "; ".join(prior_lines) + "."
        if fmt == "table":
            lines = [head, "Rules:", *[f"- {r}" for r in rules], "", prior_text, ""]
            if legend:
                lines.append(f"Status codes: {legend}.")
            lines += [
                "| day | time | status | location | remark |",
                "|---|---|---|---|---|",
                *log_lines,
                "",
                f"Now: {now_text}.",
            ]
            return "\n".join(lines), fmt
        if fmt == "email":
            greeting = rng.choice(["Hi compliance desk,", "Bonjour,", "Hello safety team,"])
            lines = [
                f"Subject: duty log check, unit {world['unit']}",
                "",
                greeting,
                f"Please check {world['driver']}'s log ({world['carrier']}) against our {world['rule_set']}:",
                *[f"* {r}" for r in rules],
                "",
                prior_text,
                *([f"Codes: {legend}."] if legend else []),
                "Status changes:",
                *log_lines,
                f"It is now {now_text}.",
                "",
                "- dispatch",
            ]
            return "\n".join(lines), fmt
        lines = [f"# {head}", *[f"# rule: {r}" for r in rules], f"# {prior_text}"]
        if legend:
            lines.append(f"# status codes: {legend}")
        lines += log_lines
        lines.append(f"# now: {world['now'][:10]} {_clock(now, h12)}")
        return "\n".join(lines), "log"


def _closest(world: dict[str, Any]) -> int:
    """Smallest distance (minutes) between a deciding quantity and its threshold."""
    sim = _simulate(world)
    ru = world["rules"]
    gaps = [abs(rem - world["leg_min"]) for rem in sim["rems"].values()]
    for sh in sim["shifts"]:
        gaps.append(abs(ru["max_drive_min"] - sh["drive"]))
        gaps.append(abs(ru["break_after_min"] - sh["max_run"]))
        gaps.append(abs(sh["start"] + ru["window_min"] - sh["last_drive_end"]))
    return min(gaps)


GENERATOR = HosComplianceGenerator()
