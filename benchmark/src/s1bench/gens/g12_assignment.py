"""G12 assignment: unique-solution one-to-one assignment puzzles, checked by brute force.

A world is 3-6 items (trailers, drivers, technicians) assigned one-to-one to as many ordered
slots (dock doors, routes in departure order, days) under 3-8 constraints: an allowed slot set
(must), a forbidden slot set (must not), a capability check (the slot's rating is at least the
item's need), adjacency, non-adjacency and ordering. Every slot is used exactly once. The gold is
the only assignment that satisfies every constraint, found by enumerating all permutations;
every item is asked as one choice question, so the golds of one case are jointly all-different
and cover every slot once (gold positions in Clef's sorted option order are uniform by
construction). The full specification is ``specs/families/assignment.md``.

Traps are computed, not just intended: three naive readers each pick, per item, the earliest slot
left in a candidate set that is too large (own constraints only; every constraint except the
relations between items; one round of deduction). A trap is recorded only when its reader gets an
item wrong, and a control is a world where all three are right.
"""

from __future__ import annotations

import itertools
import random
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("obvious_slot_ruled_out", "indirect_constraint", "chain_deduction")
PATTERNS = ("control", "obvious", "indirect", "chain", "control", "combo", "chain", "control")
UNARY = ("in", "not_in", "fits")
BINARY = ("adjacent", "not_adjacent", "before")
# Item counts per pattern: an indirect-only puzzle is rare at 6 items, a chain impossible at 3.
SIZES: dict[str, tuple[int, ...]] = {"indirect": (3, 4, 5), "chain": (4, 5, 6)}
MAX_CONSTRAINTS = 8
MIN_CONSTRAINTS = 3

# Candidate kind weights per pattern (sampling only; the gold never depends on them).
KIND_WEIGHTS: dict[str, dict[str, int]] = {
    "obvious": {"in": 2, "not_in": 4, "fits": 4, "adjacent": 0, "not_adjacent": 0, "before": 0},
    "indirect": {"in": 1, "not_in": 2, "fits": 2, "adjacent": 3, "not_adjacent": 2, "before": 4},
    "chain": {"in": 2, "not_in": 4, "fits": 4, "adjacent": 1, "not_adjacent": 1, "before": 1},
    "combo": {"in": 1, "not_in": 3, "fits": 3, "adjacent": 2, "not_adjacent": 2, "before": 3},
    "decoy": {"in": 1, "not_in": 2, "fits": 2, "adjacent": 2, "not_adjacent": 2, "before": 2},
}

ASCII_NAMES = (
    "Mireille",
    "Gaston",
    "Rosalie",
    "Thibault",
    "Ginette",
    "Armand",
    "Solange",
    "Lucien",
    "Huguette",
    "Normand",
    "Colette",
    "Fernand",
    "Odile",
    "Sylvain",
    "Maryse",
    "Rodrigue",
    "Nicole",
    "Benoit",
)
WEEKDAYS = (
    ("mon", "Monday"),
    ("tue", "Tuesday"),
    ("wed", "Wednesday"),
    ("thu", "Thursday"),
    ("fri", "Friday"),
    ("sat", "Saturday"),
    ("sun", "Sunday"),
)

# Vocabulary per theme; solve never reads a theme. `step` is the unit grid of ratings and needs.
THEMES: dict[str, dict[str, Any]] = {
    "docks": {
        "item": "trailer",
        "items": "trailers",
        "slot": "door",
        "slots": "doors",
        "rating_range": (380, 440, 1),  # door clearance, cm
        "need_step": 1,  # trailer height, cm
        "sites": [
            "Entrepôt Saint-Jérôme",
            "Centre de tri Lévis-Est",
            "Quai Rivière-Ouelle",
            "Terminal Val-des-Sources",
            "Plateforme Mont-Laurier",
        ],
        "prefixes": ["TR", "RM", "QT", "LV", "SG"],
    },
    "routes": {
        "item": "driver",
        "items": "drivers",
        "slot": "route",
        "slots": "routes",
        "rating_range": (20000, 40000, 500),  # bridge weight limit on the route, kg
        "need_step": 50,  # gross weight of the driver's truck, kg
        "sites": [
            "Transport Kamouraska",
            "Messageries Beauce-Nord",
            "Livraisons Haute-Côte",
            "Camionnage Lotbinière",
            "Distribution Témiscouata",
        ],
    },
    "shifts": {
        "item": "technician",
        "items": "technicians",
        "slot": "day",
        "slots": "days",
        "rating_range": (360, 630, 15),  # bay hours open that day, minutes
        "need_step": 15,  # length of the technician's job, minutes
        "sites": [
            "Garage municipal de Sainte-Agathe",
            "Atelier ferroviaire Charny",
            "Hangar Rouyn-Ouest",
            "Centre d'entretien Matane",
            "Atelier régional Nicolet",
        ],
    },
}

# --------------------------------------------------------------------------------------------
# Gold: compile constraints to slot positions, enumerate permutations.
# --------------------------------------------------------------------------------------------

Compiled = tuple[str, int, Any]  # ("in", item, frozenset of positions) or (binary kind, a, b)


def _compile(world: dict[str, Any], constraints: list[dict[str, Any]] | None = None) -> list[Compiled]:
    items, slots = world["items"], world["slots"]
    ipos = {it["id"]: k for k, it in enumerate(items)}
    spos = {s["id"]: k for k, s in enumerate(slots)}
    out: list[Compiled] = []
    for c in world["constraints"] if constraints is None else constraints:
        kind = c["kind"]
        if kind == "in":
            out.append(("in", ipos[c["item"]], frozenset(spos[s] for s in c["slots"])))
        elif kind == "not_in":
            banned = {spos[s] for s in c["slots"]}
            out.append(("in", ipos[c["item"]], frozenset(p for p in range(len(slots)) if p not in banned)))
        elif kind == "fits":
            need = items[ipos[c["item"]]]["need"]
            out.append(
                ("in", ipos[c["item"]], frozenset(p for p, s in enumerate(slots) if s["rating"] >= need))
            )
        elif kind in BINARY:
            out.append((kind, ipos[c["a"]], ipos[c["b"]]))
        else:
            raise ValueError(f"unknown constraint kind {kind!r}")
    return out


def _binary_ok(kind: str, pa: int, pb: int) -> bool:
    if kind == "adjacent":
        return abs(pa - pb) == 1
    if kind == "not_adjacent":
        return abs(pa - pb) != 1
    return pa < pb  # before


def _holds(c: Compiled, perm: tuple[int, ...]) -> bool:
    if c[0] == "in":
        return perm[c[1]] in c[2]
    return _binary_ok(c[0], perm[c[1]], perm[c[2]])


def _solutions(n: int, compiled: list[Compiled], binary: bool = True) -> list[tuple[int, ...]]:
    """Every permutation (item k -> slot position perm[k]) that satisfies the constraints."""
    use = [c for c in compiled if binary or c[0] == "in"]
    return [perm for perm in itertools.permutations(range(n)) if all(_holds(c, perm) for c in use)]


def _own(n: int, compiled: list[Compiled]) -> list[set[int]]:
    """Per item, the slot positions its own (single-item) constraints allow."""
    dom = [set(range(n)) for _ in range(n)]
    for c in compiled:
        if c[0] == "in":
            dom[c[1]] &= c[2]
    return dom


def _picks(world: dict[str, Any]) -> dict[str, list[int]]:
    """Earliest-slot pick per item for each naive reader (see the module docstring)."""
    n = len(world["items"])
    compiled = _compile(world)
    own = _own(n, compiled)
    relaxed = _solutions(n, compiled, binary=False)
    one_round: list[int] = []
    singles = {k: next(iter(d)) for k, d in enumerate(own) if len(d) == 1}
    for k in range(n):
        dom = own[k] - {s for j, s in singles.items() if j != k}
        for s in range(n):
            holders = [j for j in range(n) if s in own[j]]
            if holders == [k]:
                dom &= {s}
        for c in compiled:
            if c[0] == "in":
                continue
            kind, a, b = c
            if a == k:
                dom = {s for s in dom if any(t != s and _binary_ok(kind, s, t) for t in own[b])}
            elif b == k:
                dom = {s for s in dom if any(t != s and _binary_ok(kind, t, s) for t in own[a])}
        one_round.append(min(dom))
    return {
        "obvious_slot_ruled_out": [min(d) for d in own],
        "indirect_constraint": [min(p[k] for p in relaxed) for k in range(n)],
        "chain_deduction": one_round,
    }


def _gold_perm(world: dict[str, Any]) -> tuple[int, ...]:
    sols = _solutions(len(world["items"]), _compile(world))
    if len(sols) != 1:
        raise ValueError(f"assignment world has {len(sols)} solutions, expected exactly 1")
    return sols[0]


def _fired(world: dict[str, Any]) -> list[str]:
    gold = list(_gold_perm(world))
    picks = _picks(world)
    return [t for t in TRAPS if picks[t] != gold]


def _qid(item_id: str) -> str:
    return item_id.lower()


# --------------------------------------------------------------------------------------------
# Construction
# --------------------------------------------------------------------------------------------


class _Builder:
    """Draws constraints that hold under a fixed target assignment."""

    def __init__(self, rng: random.Random, world: dict[str, Any], gold: list[int]):
        self.rng = rng
        self.world = world
        self.gold = gold
        self.n = len(gold)
        self.step = THEMES[world["theme"]]["need_step"]

    def item(self, k: int) -> str:
        return self.world["items"][k]["id"]

    def slot(self, p: int) -> str:
        return self.world["slots"][p]["id"]

    def ratings(self) -> list[int]:
        return [s["rating"] for s in self.world["slots"]]

    def used(self) -> set[tuple[Any, ...]]:
        keys: set[tuple[Any, ...]] = set()
        for c in self.world["constraints"]:
            if c["kind"] in UNARY:
                keys.add(("u", c["kind"], c["item"]))
            else:
                keys.add(("b", *sorted((c["a"], c["b"]))))
        return keys

    def fits_need(self, k: int, floor: int | None = None) -> int | None:
        """A need for item k that the gold slot meets and at least one other slot does not.
        ``floor``: the need must exceed this rating (control staircases)."""
        ratings = self.ratings()
        top = ratings[self.gold[k]]
        lowest = min(ratings)
        cands = sorted({r for r in ratings if lowest < r <= top and (floor is None or r > floor)})
        if not cands:
            return None
        r = self.rng.choice(cands)
        below = max([x for x in ratings if x < r] + [floor if floor is not None else lowest])
        room = (r - below - 1) // self.step  # needs strictly above `below` keep the same fit set
        if room <= 0 or self.rng.random() < 0.4:
            return r  # boundary: the need equals a rating exactly
        return r - self.step * self.rng.randint(1, room)

    def draw(self, kind: str) -> tuple[dict[str, Any], int | None] | None:
        """One constraint of ``kind`` true under the gold, or None. Returns (constraint, need)."""
        rng, n, gold, used = self.rng, self.n, self.gold, self.used()
        if kind in UNARY:
            k = rng.randrange(n)
            if ("u", kind, self.item(k)) in used:
                return None
            others = [p for p in range(n) if p != gold[k]]
            if kind == "in":
                chosen = [gold[k]] if rng.random() < 0.3 else sorted([gold[k], rng.choice(others)])
                return {"kind": "in", "item": self.item(k), "slots": [self.slot(p) for p in chosen]}, None
            if kind == "not_in":
                size = rng.randint(1, min(3, len(others)))
                chosen = sorted(rng.sample(others, size))
                return {"kind": "not_in", "item": self.item(k), "slots": [self.slot(p) for p in chosen]}, None
            if self.world["items"][k]["need"] is not None:
                return None
            need = self.fits_need(k)
            if need is None:
                return None
            return {"kind": "fits", "item": self.item(k)}, need
        a, b = rng.sample(range(n), 2)
        if ("b", *sorted((self.item(a), self.item(b)))) in used:
            return None
        gap = abs(gold[a] - gold[b])
        if kind in ("adjacent", "not_adjacent"):
            kind = "adjacent" if gap == 1 else "not_adjacent"
            return {"kind": kind, "a": self.item(a), "b": self.item(b)}, None
        if gold[a] > gold[b]:
            a, b = b, a
        return {"kind": "before", "a": self.item(a), "b": self.item(b)}, None

    def add(self, constraint: dict[str, Any], need: int | None) -> None:
        if need is not None:
            ipos = {it["id"]: k for k, it in enumerate(self.world["items"])}
            self.world["items"][ipos[constraint["item"]]]["need"] = need
        self.world["constraints"].append(constraint)

    def kind(self, weights: dict[str, int]) -> str:
        kinds = [k for k in (*UNARY, *BINARY) if weights[k] > 0]
        return self.rng.choices(kinds, weights=[weights[k] for k in kinds])[0]

    def greedy(self, weights: dict[str, int]) -> bool:
        """Add constraints that each cut the solution set until one assignment is left."""
        current = list(itertools.permutations(range(self.n)))
        while len(current) > 1:
            if len(self.world["constraints"]) >= MAX_CONSTRAINTS:
                return False
            for _ in range(60):
                drawn = self.draw(self.kind(weights))
                if drawn is None:
                    continue
                constraint, need = drawn
                saved = [it["need"] for it in self.world["items"]]
                self.add(constraint, need)
                (c,) = _compile(self.world, [constraint])
                kept = [p for p in current if _holds(c, p)]
                if len(kept) < len(current):
                    current = kept
                    break
                self.world["constraints"].pop()
                for it, old in zip(self.world["items"], saved, strict=True):
                    it["need"] = old
            else:
                return False
        return True

    def staircase(self) -> bool:
        """Control: each item's own constraints allow no slot before its gold slot."""
        rng, gold, n = self.rng, self.gold, self.n
        ratings = self.ratings()
        for k in rng.sample(range(n), n):
            p = gold[k]
            if p == 0:
                continue
            earlier = list(range(p))
            options = ["in"]
            if len(earlier) <= 3:
                options.append("not_in")
            if ratings[p] > max(ratings[q] for q in earlier):
                options.append("fits")
            choice = rng.choice(options)
            if choice == "in":
                later = list(range(p + 1, n))
                slots = [p] if not later or rng.random() < 0.4 else [p, rng.choice(later)]
                self.add({"kind": "in", "item": self.item(k), "slots": [self.slot(q) for q in slots]}, None)
            elif choice == "not_in":
                self.add(
                    {"kind": "not_in", "item": self.item(k), "slots": [self.slot(q) for q in earlier]}, None
                )
            else:
                need = self.fits_need(k, floor=max(ratings[q] for q in earlier))
                if need is None:
                    return False
                self.add({"kind": "fits", "item": self.item(k)}, need)
        return True

    def ensure_fits(self) -> bool:
        """Every world has at least one capability check (the fair rendering precomputes it)."""
        for _ in range(50):
            if any(c["kind"] == "fits" for c in self.world["constraints"]):
                return True
            if len(self.world["constraints"]) >= MAX_CONSTRAINTS:
                return False
            drawn = self.draw("fits")
            if drawn is not None:
                self.add(*drawn)
        return False

    def decoys(self, minimum: int, extra: int) -> None:
        target = min(MAX_CONSTRAINTS, max(minimum, len(self.world["constraints"]) + extra))
        for _ in range(200):
            if len(self.world["constraints"]) >= target:
                return
            drawn = self.draw(self.kind(KIND_WEIGHTS["decoy"]))
            if drawn is not None:
                self.add(*drawn)


def _slots_for(theme: str, n: int, rng: random.Random) -> list[dict[str, Any]]:
    lo, hi, step = THEMES[theme]["rating_range"]
    ratings = [lo + step * r for r in rng.sample(range((hi - lo) // step + 1), n)]
    if theme == "docks":
        base = rng.choice([1, 11, 21, 31, 41])
        ids = [f"d{base + p}" for p in range(n)]
    elif theme == "routes":
        ids = [f"r{num}" for num in rng.sample(range(10, 90), n)]
    else:
        start = rng.randint(0, 7 - n)
        ids = [WEEKDAYS[start + p][0] for p in range(n)]
    return [{"id": sid, "rating": r} for sid, r in zip(ids, ratings, strict=True)]


def _items_for(theme: str, n: int, rng: random.Random) -> list[dict[str, Any]]:
    if theme == "docks":
        prefix = rng.choice(THEMES["docks"]["prefixes"])
        ids = [f"{prefix}{num:02d}" for num in rng.sample(range(10, 100), n)]
    else:
        ids = rng.sample(ASCII_NAMES, n)
    return [{"id": iid, "need": None} for iid in ids]


# --------------------------------------------------------------------------------------------
# Surface
# --------------------------------------------------------------------------------------------


def _clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h} h" if m == 0 else f"{h} h {m:02d} min"


def _kg(value: int) -> str:
    return f"{value:,} kg"


def _join(words: list[str], conj: str = "or") -> str:
    if len(words) == 1:
        return words[0]
    return ", ".join(words[:-1]) + f" {conj} " + words[-1]


class _Surface:
    def __init__(self, world: dict[str, Any], shared: random.Random):
        self.world = world
        self.theme = THEMES[world["theme"]]
        self.key = world["theme"]
        n = len(world["slots"])
        if self.key == "routes":
            t = shared.randrange(300, 391, 5)
            self.departs = []
            for _ in range(n):
                self.departs.append(t)
                t += shared.choice([15, 20, 25, 30, 35, 40])
        else:
            self.departs = []
        self.opens = [shared.randrange(360, 541, 15) for _ in range(n)] if self.key == "shifts" else []

    def slot_label(self, sid: str) -> str:
        if self.key == "docks":
            return f"door {sid[1:]}"
        if self.key == "routes":
            return f"route {sid[1:]}"
        return dict(WEEKDAYS)[sid]

    def option(self, sid: str) -> str:
        label = self.slot_label(sid)
        return label[0].upper() + label[1:]

    def item_label(self, iid: str) -> str:
        return f"trailer {iid}" if self.key == "docks" else iid

    def item_cap(self, iid: str) -> str:
        label = self.item_label(iid)
        return label[0].upper() + label[1:]

    def slot_list(self, sids: list[str], conj: str = "or") -> str:
        if self.key == "docks":
            nums = [s[1:] for s in sids]
            return ("door " if len(nums) == 1 else "doors ") + _join(nums, conj)
        if self.key == "routes":
            nums = [s[1:] for s in sids]
            return ("route " if len(nums) == 1 else "routes ") + _join(nums, conj)
        return _join([dict(WEEKDAYS)[s] for s in sids], conj)

    def need_raw(self, need: int) -> str:
        if self.key == "docks":
            return f"{need} cm"
        if self.key == "routes":
            return _kg(need)
        return _duration(need)

    def rating_raw(self, p: int, rating: int) -> str:
        if self.key == "docks":
            return f"{rating / 100:.2f} m"
        if self.key == "routes":
            return f"{rating / 1000:.1f} t"
        return f"{_clock(self.opens[p])}-{_clock(self.opens[p] + rating)}"

    def order_rule(self, fair: bool) -> str:
        t, slots = self.theme, self.world["slots"]
        if self.key == "docks":
            first, last = slots[0]["id"][1:], slots[-1]["id"][1:]
            return (
                f"The dock has doors {first} to {last} in a row. Neighbouring doors are consecutive"
                f" numbers (door {int(first) + 1} is next to doors {first} and {int(first) + 2});"
                " 'a lower door' means a lower door number."
            )
        if self.key == "routes" and not fair:
            return (
                f"The {t['slots']} leave at the departure times in the table. 'Leaves earlier' and"
                " 'consecutive departures' follow departure time (consecutive means no other route"
                " leaves between them)."
            )
        if self.key == "routes":
            order = ", ".join(
                f"route {s['id'][1:]} at {_clock(d)}" for s, d in zip(slots, self.departs, strict=True)
            )
            return (
                f"The {t['slots']} leave in this order: {order}. 'Leaves earlier' and 'consecutive"
                " departures' refer to this order only (consecutive means next to each other in it)."
            )
        days = ", ".join(dict(WEEKDAYS)[s["id"]] for s in slots)
        return (
            f"The planning week covers {days}, in that order. 'Earlier' follows that order, and"
            " consecutive days are days next to each other in it."
        )

    def fit_rule(self) -> str:
        if self.key == "docks":
            return (
                "A trailer listed with a height fits a door only if the door clearance is at least the"
                " trailer height (equal clearance is enough)."
            )
        if self.key == "routes":
            return (
                "A driver listed with a truck weight may take a route only if the route's bridge limit is at"
                " least the truck's gross weight (a limit equal to the weight is allowed)."
            )
        return (
            "A technician listed with a job length may work a day only if the bay is open at least that"
            " long that day (opening hours exactly equal to the job length are enough)."
        )

    def bijection_rule(self) -> str:
        t = self.theme
        return (
            f"Each {t['item']} gets exactly one {t['slot']}, no two {t['items']} share a {t['slot']},"
            f" and every {t['slot']} is used."
        )

    def constraint(self, c: dict[str, Any], fair: bool, rng: random.Random) -> str:
        kind = c["kind"]
        key = self.key
        if kind == "in":
            who, sids = self.item_cap(c["item"]), c["slots"]
            if len(sids) == 1:
                return rng.choice(
                    [
                        f"{who} must be on {self.slot_list(sids)}.",
                        f"{who} can only take {self.slot_list(sids)}.",
                    ]
                )
            return rng.choice(
                [
                    f"{who} must be on {self.slot_list(sids)}.",
                    f"{who} is limited to {self.slot_list(sids)}.",
                ]
            )
        if kind == "not_in":
            who, sids = self.item_cap(c["item"]), c["slots"]
            return rng.choice(
                [
                    f"{who} cannot take {self.slot_list(sids)}.",
                    f"{who} must not be on {self.slot_list(sids, 'or')}.",
                ]
            )
        if kind == "fits":
            k = next(i for i, it in enumerate(self.world["items"]) if it["id"] == c["item"])
            need = self.world["items"][k]["need"]
            who = self.item_cap(c["item"])
            if fair:
                ok = [s["id"] for s in self.world["slots"] if s["rating"] >= need]
                lst = self.slot_list(ok, "and")
                if key == "docks":
                    return f"{who} is a high trailer: fit check done, it fits {lst} only."
                if key == "routes":
                    return f"{who} drives a heavy truck: weight check done, it is allowed on {lst} only."
                return f"{who} has a long job: hours check done, it fits on {lst} only."
            if key == "docks":
                return f"{who} is a high trailer ({self.need_raw(need)} tall) and must fit its door."
            if key == "routes":
                return f"{who} drives a heavy truck ({self.need_raw(need)} gross) and must respect the bridge limit."
            return f"{who} has a job that takes {self.need_raw(need)} and must fit within the bay hours of the day."
        a, b = self.item_cap(c["a"]), self.item_label(c["b"])
        noun = {"docks": "doors", "routes": "departures", "shifts": "days"}[key]
        if kind == "adjacent":
            return rng.choice(
                [
                    f"{a} and {b} must be on neighbouring {noun}.",
                    f"{a} must be right next to {b} (consecutive {noun}).",
                ]
            )
        if kind == "not_adjacent":
            return rng.choice(
                [
                    f"{a} and {b} must not be on neighbouring {noun}.",
                    f"Keep {self.item_label(c['a'])} and {b} apart: no consecutive {noun}.",
                ]
            )
        if key == "docks":
            return rng.choice(
                [f"{a} must be at a lower door than {b}.", f"{a} goes on a lower-numbered door than {b}."]
            )
        if key == "routes":
            return rng.choice([f"{a}'s route must leave earlier than {b}'s.", f"{a} must depart before {b}."])
        return rng.choice(
            [f"{a} must be scheduled on an earlier day than {b}.", f"{a} works before {b} in the week."]
        )

    def slot_rows(self, fair: bool, rng: random.Random) -> list[dict[str, str]]:
        """Slot table: departure times for routes; raw ratings only under stress (fair states
        carry the fit checks instead)."""
        rows = []
        for p, s in enumerate(self.world["slots"]):
            row = {self.theme["slot"]: self.option(s["id"])}
            if self.key == "routes":
                row["departs"] = _clock(self.departs[p])
            if not fair:
                label = {"docks": "clearance", "routes": "bridge limit", "shifts": "bay open"}[self.key]
                row[label] = self.rating_raw(p, s["rating"])
            rows.append(row)
        if not fair and self.key == "routes":
            rng.shuffle(rows)  # stress: the departure order must be read off the times
        return rows


class AssignmentGenerator(Generator):
    spec = FamilySpec(
        code="G12",
        name="assignment",
        version=1,
        domain="core_skills",
        title="Unique-solution one-to-one assignment puzzles, checked by brute force",
        skills=("constraint_satisfaction", "elimination"),
        default_count=150,
    )

    # ---- sampling -----------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        pattern = PATTERNS[balanced_slot(self.spec.name, index, len(PATTERNS), salt="pattern")]
        sizes = SIZES.get(pattern, (3, 4, 5, 6))
        n = sizes[balanced_slot(self.spec.name, index, len(sizes), salt=f"size:{pattern}")]
        for attempt in range(3000):
            size = n if attempt < 1000 else sizes[attempt % len(sizes)]  # rare: try the other sizes
            world = self._build(rng, pattern, size)
            if world is not None:
                return world
        raise RuntimeError(f"assignment: could not build world {index} ({pattern}, n={n})")

    def _build(self, rng: random.Random, pattern: str, n: int) -> dict[str, Any] | None:
        theme = rng.choice(sorted(THEMES))
        world: dict[str, Any] = {
            "theme": theme,
            "items": _items_for(theme, n, rng),
            "slots": _slots_for(theme, n, rng),
            "constraints": [],
            "pattern": pattern,
            "surface": {"seed": rng.randrange(10**9)},
        }
        gold = list(range(n))
        rng.shuffle(gold)
        builder = _Builder(rng, world, gold)
        if pattern == "control":
            if not builder.staircase():
                return None
        elif not builder.greedy(KIND_WEIGHTS[pattern]):
            return None
        if not builder.ensure_fits():
            return None
        builder.decoys(MIN_CONSTRAINTS, 1 if rng.random() < 0.3 else 0)
        rng.shuffle(world["constraints"])
        if not MIN_CONSTRAINTS <= len(world["constraints"]) <= MAX_CONSTRAINTS:
            return None
        sols = _solutions(n, _compile(world))
        if sols != [tuple(gold)]:
            return None
        fired = _fired(world)
        ok = {
            "control": not fired,
            "obvious": fired == ["obvious_slot_ruled_out"],
            "indirect": fired == ["obvious_slot_ruled_out", "indirect_constraint"],
            "chain": fired == ["obvious_slot_ruled_out", "chain_deduction"],
            "combo": len(fired) == 3,
        }[pattern]
        return world if ok else None

    # ---- gold ---------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        perm = _gold_perm(world)
        slots = world["slots"]
        return {_qid(it["id"]): slots[perm[k]]["id"] for k, it in enumerate(world["items"])}

    def explain(self, world: dict[str, Any]) -> str | None:
        perm = _gold_perm(world)
        items, slots = world["items"], world["slots"]
        plan = ", ".join(f"{it['id']}->{slots[perm[k]]['id']}" for k, it in enumerate(items))
        fired = _fired(world)
        if not fired:
            return f"Only assignment: {plan}; each item's earliest own-allowed slot is its answer (control)."
        picks = _picks(world)[fired[0]]
        k = next(i for i in range(len(items)) if picks[i] != perm[i])
        lure = f"{items[k]['id']} looks like {slots[picks[k]]['id']} but gets {slots[perm[k]]['id']}"
        return f"Only assignment: {plan}; {lure}; traps: {', '.join(fired)}."

    # ---- rendering ----------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        fair = regime == "fair"
        shared = random.Random(world["surface"]["seed"])  # identical across regimes
        surf = _Surface(world, shared)
        theme = THEMES[world["theme"]]
        site = shared.choice(theme["sites"])
        q_style = shared.randrange(3)
        option_order = list(world["slots"])
        shared.shuffle(option_order)

        fmt: Format = rng.choice(["prose", "json", "table", "log"])
        constraints = list(world["constraints"])
        if not fair:
            rng.shuffle(constraints)
        lines_c = [surf.constraint(c, fair, rng) for c in constraints]
        rules = [surf.bijection_rule(), surf.order_rule(fair)]
        if any(c["kind"] == "fits" for c in world["constraints"]):
            rules.append(surf.fit_rule())
        heading = rng.choice(
            [
                f"{site}: {theme['slot']} plan for {rng.choice(['tomorrow', 'the next cycle', 'this week', 'the morning wave'])}",
                f"{site}: assigning {theme['items']} to {theme['slots']}",
                f"Planning sheet, {site}",
            ]
        )
        item_names = [surf.item_label(it["id"]) for it in world["items"]]
        roster = f"{theme['items'].capitalize()} to place: {', '.join(item_names)}."
        rows = surf.slot_rows(fair, rng)
        needs_rating_table = not fair and any(c["kind"] == "fits" for c in world["constraints"])

        state: str | dict[str, Any]
        if fmt == "json":
            obj: dict[str, Any] = {
                "site": site,
                "rules": rules,
                theme["items"]: item_names,
                "constraints": lines_c,
            }
            if world["theme"] == "routes" or needs_rating_table:
                obj[theme["slots"]] = rows
            state = obj
        else:
            lines = [heading, "", " ".join(rules), "", roster, ""]
            if world["theme"] == "routes" or needs_rating_table:
                cols = list(rows[0])
                if fmt == "table":
                    lines += ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
                    lines += ["| " + " | ".join(r[c] for c in cols) + " |" for r in rows]
                else:
                    lines += [", ".join(f"{c}: {r[c]}" for c in cols) for r in rows]
                lines.append("")
            if fmt == "log":
                clock = shared.randrange(6 * 60, 18 * 60)
                who = rng.choice(["planner", "dispatch", "lead", "coord"])
                for text in lines_c:
                    lines.append(f"[{_clock(clock % (24 * 60))}] {who}: {text}")
                    clock += rng.randint(1, 9)
            elif fmt == "table":
                lines += ["| # | Constraint |", "|---|---|"] + [
                    f"| {i} | {t} |" for i, t in enumerate(lines_c, 1)
                ]
            else:
                lines += ["Constraints:"] + [f"{i}. {t}" for i, t in enumerate(lines_c, 1)]
            state = "\n".join(lines)

        questions: dict[str, Any] = {}
        for it in world["items"]:
            label = surf.item_label(it["id"])
            text = [
                f"Which {theme['slot']} does {label} get?",
                f"In the only plan that meets every constraint, which {theme['slot']} is {label} on?",
                f"Which {theme['slot']} must {label} be assigned to?",
            ][q_style]
            questions[_qid(it["id"])] = {
                "type": "choice",
                "instructions": text,
                "criteria": {s["id"]: surf.option(s["id"]) for s in option_order},
            }
        qids = list(questions)
        mutex = [
            {"kind": "mutex", "a": {"q": qa, "is": s["id"]}, "b": {"q": qb, "is": s["id"]}}
            for qa, qb in itertools.combinations(qids, 2)
            for s in world["slots"]
        ]

        fired = _fired(world)
        n = len(world["items"])
        difficulty = (1 if n <= 4 else 2) if not fired else 2 + len(fired)
        if not fair:
            difficulty = min(5, difficulty + 1)
        tags = ["joint", f"items:{n}"]
        if not fired:
            tags.append("shape:obvious_slot_ruled_out")
            if any(c["kind"] in BINARY for c in world["constraints"]):
                tags.append("shape:indirect_constraint")
        skills = [] if fair else ["unit_conversion"]
        return Rendered(
            request={"state": state, "questions": questions},
            format=fmt,
            difficulty=difficulty,
            traps=fired,
            skills=skills,
            control=not fired,
            tags=tags,
            constraints=mutex,
        )


GENERATOR = AssignmentGenerator()
