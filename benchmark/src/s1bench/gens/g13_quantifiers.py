"""G13 `quantifiers`: does a quantified rule trigger over a set of readings?

A world is a set of 4-15 named items (probes, tires, stops, nodes...) with one numeric reading
each, a per-item condition (``value > threshold``, ``>=``, ``<`` or ``<=``) and a quantifier over
the items that qualify: all, any, none, not all, at least k, more than k, at most k, fewer than k
or exactly k. The gold is whether the rule triggers (noul ``rule``) and, in some worlds, how many
items qualify (choice ``count``). The full specification is ``specs/families/quantifiers.md``.

Labels are fixed first with :func:`balanced_slot` (rule truth, count option position, number of
count options), then the qualifying count and ``k`` are drawn to match, then the readings are
built around them. Traps are not intended but measured: each rendering runs one naive reader
per trap and records the trap only when that reader gets an answer wrong.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("more_than_vs_at_least", "none_vs_not_all", "exactly_k_off_by_one", "value_equals_threshold")
QUANTS = ("all", "any", "none", "not_all", "at_least", "more_than", "at_most", "fewer_than", "exactly")
COUNTED = ("at_least", "more_than", "at_most", "fewer_than")
WITH_K = (*COUNTED, "exactly")
STRICT_SWAP = {
    "at_least": "more_than",
    "more_than": "at_least",
    "at_most": "fewer_than",
    "fewer_than": "at_most",
}
CMP_FLIP = {"gt": "ge", "ge": "gt", "lt": "le", "le": "lt"}
LETTER_SETS = ("ABCDE", "PQRST", "KLMNO", "VWXYZ", "FGHJK")

# --------------------------------------------------------------------------------------------
# Themes: vocabulary and number ranges only; solve never reads a theme.
# --------------------------------------------------------------------------------------------

QC_PLACES = [
    "Rimouski",
    "Lévis",
    "Drummondville",
    "Saint-Hyacinthe",
    "Granby",
    "Victoriaville",
    "Joliette",
    "Shawinigan",
    "Rivière-du-Loup",
    "Magog",
    "Sorel-Tracy",
    "Alma",
    "Baie-Comeau",
    "Val-d'Or",
    "Thetford Mines",
    "Saint-Georges",
    "Matane",
    "Rouyn-Noranda",
    "Montmagny",
    "La Tuque",
    "Mont-Laurier",
    "Cowansville",
    "Gaspé",
    "Roberval",
    "Sept-Îles",
]
SITES = [
    "Entrepôt Fleuve-Est",
    "Centre Chaudière",
    "Dépôt Laurentien",
    "Plateforme Bas-Saint-Laurent",
    "Atelier Mauricie Nord",
    "Terminal Lanaudière",
    "Centre Estrie-Sud",
    "Dépôt Haute-Côte",
]
TIRE_POSITIONS = [
    f"axle {axle} {side} {pos}"
    for axle in (1, 2, 3, 4, 5)
    for side in ("left", "right")
    for pos in (("steer",) if axle == 1 else ("inner", "outer"))
]


def _numbered(prefixes: list[str], fmt: str) -> Callable[[random.Random, int], list[str]]:
    def make(rng: random.Random, n: int) -> list[str]:
        prefix = rng.choice(prefixes)
        nums = rng.sample(range(1, 60), n)
        return [fmt.format(p=prefix, n=x) for x in nums]

    return make


def _picked(pool: list[str], fmt: str = "{}") -> Callable[[random.Random, int], list[str]]:
    def make(rng: random.Random, n: int) -> list[str]:
        return [fmt.format(x) for x in rng.sample(pool, n)]

    return make


THEMES: dict[str, dict[str, Any]] = {
    "cold_room": {
        "item": "probe",
        "items": "probes",
        "measure": "temperature",
        "unit": " °C",
        "dec": 1,
        "thr": (-220, -120),
        "span": 70,
        "floor": -400,
        "ceil": 100,
        "key": "temp_c",
        "rule": "cold-room alarm rule",
        "action": "raise the cold-room alarm",
        "names": _numbered(["CR", "FZ", "CH"], "{p}-{n:02d}"),
    },
    "turbidity": {
        "item": "sample",
        "items": "samples",
        "measure": "turbidity",
        "unit": " NTU",
        "dec": 1,
        "thr": (10, 50),
        "span": 40,
        "floor": 1,
        "ceil": 999,
        "key": "ntu",
        "rule": "boil-water advisory rule",
        "action": "issue a boil-water advisory",
        "names": _picked(QC_PLACES, "{} intake"),
    },
    "late_stops": {
        "item": "stop",
        "items": "stops",
        "measure": "delay",
        "unit": " min",
        "dec": 0,
        "thr": (10, 30),
        "span": 25,
        "floor": 0,
        "ceil": 999,
        "key": "late_min",
        "rule": "route review rule",
        "action": "send the route for review",
        "names": _picked(QC_PLACES, "{} stop"),
    },
    "tires": {
        "item": "tire",
        "items": "tires",
        "measure": "pressure",
        "unit": " psi",
        "dec": 0,
        "thr": (90, 105),
        "span": 20,
        "floor": 60,
        "ceil": 130,
        "key": "psi",
        "rule": "pre-trip tire rule",
        "action": "pull the trailer from service",
        "names": _picked(TIRE_POSITIONS),
    },
    "latency": {
        "item": "node",
        "items": "nodes",
        "measure": "p95 latency",
        "unit": " ms",
        "dec": 0,
        "thr": (150, 400),
        "span": 120,
        "floor": 5,
        "ceil": 2000,
        "key": "p95_ms",
        "rule": "latency paging rule",
        "action": "page the on-call engineer",
        "names": _numbered(["mtl", "qc", "lev", "she"], "{p}-node-{n:02d}"),
    },
    "scanners": {
        "item": "scanner",
        "items": "scanners",
        "measure": "battery charge",
        "unit": "%",
        "dec": 0,
        "thr": (15, 40),
        "span": 14,
        "floor": 0,
        "ceil": 100,
        "key": "charge_pct",
        "rule": "battery swap rule",
        "action": "schedule a battery swap for the shift",
        "names": _numbered(["HH", "RF", "SC"], "{p}-{n:03d}"),
    },
    "vibration": {
        "item": "bearing",
        "items": "bearings",
        "measure": "vibration",
        "unit": " mm/s",
        "dec": 1,
        "thr": (45, 110),
        "span": 35,
        "floor": 2,
        "ceil": 400,
        "key": "mm_s",
        "rule": "conveyor shutdown rule",
        "action": "stop the conveyor for inspection",
        "names": _numbered(["C1", "C2", "C3", "C4"], "{p} bearing {n}"),
    },
    "noise": {
        "item": "monitor",
        "items": "monitors",
        "measure": "noise level",
        "unit": " dBA",
        "dec": 0,
        "thr": (55, 75),
        "span": 15,
        "floor": 30,
        "ceil": 120,
        "key": "dba",
        "rule": "night-work noise rule",
        "action": "halt night work at the yard",
        "names": _picked(QC_PLACES, "{} monitor"),
    },
}
THEME_KEYS = tuple(THEMES)

CMP_PHRASES = {
    "gt": ["above {t}", "higher than {t}", "over {t}"],
    "ge": ["at or above {t}", "of {t} or higher", "of at least {t}"],
    "lt": ["below {t}", "lower than {t}", "under {t}"],
    "le": ["at or below {t}", "of {t} or lower", "of at most {t}"],
}
CMP_SYMBOL = {"gt": ">", "ge": ">=", "lt": "<", "le": "<="}

# --------------------------------------------------------------------------------------------
# Gold
# --------------------------------------------------------------------------------------------


def _qualifies(value: float, cmp: str, threshold: float) -> bool:
    if cmp == "gt":
        return value > threshold
    if cmp == "ge":
        return value >= threshold
    if cmp == "lt":
        return value < threshold
    return value <= threshold


def _count(items: list[dict[str, Any]], cmp: str, threshold: float) -> int:
    return sum(_qualifies(item["value"], cmp, threshold) for item in items)


def _holds(quant: str, k: int | None, c: int, n: int) -> bool:
    if quant == "all":
        return c == n
    if quant == "any":
        return c >= 1
    if quant == "none":
        return c == 0
    if quant == "not_all":
        return c < n
    assert k is not None
    if quant == "at_least":
        return c >= k
    if quant == "more_than":
        return c > k
    if quant == "at_most":
        return c <= k
    if quant == "fewer_than":
        return c < k
    return c == k  # exactly


def _naive_quant(quant: str) -> str | None:
    """The quantifier a naive reader substitutes (its trap), or None."""
    if quant in STRICT_SWAP:
        return STRICT_SWAP[quant]
    if quant == "none":
        return "not_all"
    if quant == "not_all":
        return "none"
    if quant == "exactly":
        return "at_least"
    return None


QUANT_TRAP = {
    **dict.fromkeys(COUNTED, "more_than_vs_at_least"),
    "none": "none_vs_not_all",
    "not_all": "none_vs_not_all",
    "exactly": "exactly_k_off_by_one",
}


def _fired(world: dict[str, Any], regime: str) -> list[str]:
    """Traps whose naive reader gets an answer wrong in this rendering."""
    items, cmp, thr, quant, k = world["items"], world["cmp"], world["threshold"], world["quant"], world["k"]
    n = len(items)
    c = _count(items, cmp, thr)
    truth = _holds(quant, k, c, n)
    fired: set[str] = set()
    naive = _naive_quant(quant)
    if naive is not None and _holds(naive, k, c, n) != truth:
        fired.add(QUANT_TRAP[quant])
    if regime == "stress":
        c_flip = _count(items, CMP_FLIP[cmp], thr)
        if c_flip != c and (world["ask_count"] or _holds(quant, k, c_flip, n) != truth):
            fired.add("value_equals_threshold")
    return [t for t in TRAPS if t in fired]


def _shapes(world: dict[str, Any], regime: str) -> list[str]:
    """Traps whose shape the rendering carries (used as shape:<trap> tags on controls)."""
    out = []
    if world["quant"] in QUANT_TRAP:
        out.append(QUANT_TRAP[world["quant"]])
    if regime == "stress" and any(item["value"] == world["threshold"] for item in world["items"]):
        out.append("value_equals_threshold")
    return [t for t in TRAPS if t in out]


# --------------------------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------------------------


def _num(value: float, dec: int) -> str:
    return f"{value:.{dec}f}"


def _with_unit(value: float, world: dict[str, Any]) -> str:
    theme = THEMES[world["theme"]]
    return f"{_num(value, world['decimals'])}{theme['unit']}"


def _subject(world: dict[str, Any], style: int) -> tuple[str, bool]:
    """Quantified subject and whether its verb is plural."""
    theme = THEMES[world["theme"]]
    item, items, k, n = theme["item"], theme["items"], world["k"], len(world["items"])
    q = world["quant"]

    def kn(word: str) -> tuple[str, bool]:
        return (f"{word} {k} {item if k == 1 else items}", k != 1)

    table: dict[str, list[tuple[str, bool]]] = {
        "all": [(f"every {item}", False), (f"all {n} {items}", True)],
        "any": [(f"any {item}", False), (f"at least one {item}", False)],
        "none": [(f"no {item}", False), (f"none of the {n} {items}", False)],
        "not_all": [(f"not every {item}", False), (f"not all {n} {items}", True)],
        "at_least": [kn("at least"), (f"{k} or more {items}", True) if k != 1 else kn("at least")],
        "more_than": [kn("more than"), kn("more than")],
        "at_most": [kn("at most"), (f"{k} or fewer {items}", True) if k != 1 else kn("at most")],
        "fewer_than": [kn("fewer than"), kn("fewer than")],
        "exactly": [kn("exactly"), kn("exactly")],
    }
    return table[q][style % 2]


def _condition(world: dict[str, Any], style: int) -> str:
    theme = THEMES[world["theme"]]
    phrase = CMP_PHRASES[world["cmp"]][style % 3].format(t=_with_unit(world["threshold"], world))
    return f"a {theme['measure']} {phrase}"


def _rule_text(world: dict[str, Any]) -> str:
    theme = THEMES[world["theme"]]
    style = world["rule_style"]
    subject, plural = _subject(world, style)
    have = "have" if plural else "has"
    cond = _condition(world, style)
    action = theme["action"]
    templates = [
        f"{action[0].upper()}{action[1:]} if {subject} {have} {cond}.",
        f"The {theme['rule']} triggers when {subject} {have} {cond}; it then requires staff to {action}.",
        f"Policy: when {subject} {have} {cond}, {action}.",
    ]
    return templates[style % 3]


def _boundary_text(world: dict[str, Any]) -> str:
    theme = THEMES[world["theme"]]
    t = _with_unit(world["threshold"], world)
    counts = world["cmp"] in ("ge", "le")
    return (
        f"A {theme['item']} whose {theme['measure']} is exactly {t} "
        f"{'meets' if counts else 'does not meet'} the condition. "
        f"Only the {len(world['items'])} {theme['items']} listed count."
    )


def _count_label(count: int, world: dict[str, Any]) -> str:
    theme = THEMES[world["theme"]]
    return f"{count} {theme['item'] if count == 1 else theme['items']}"


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class QuantifiersGenerator(Generator):
    spec = FamilySpec(
        code="G13",
        name="quantifiers",
        version=1,
        domain="core_skills",
        title="Quantifier evaluation over sets of readings",
        skills=("quantifiers", "counting", "threshold_comparison"),
        default_count=150,
    )

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        truth = balanced_slot(name, index, 2, salt="truth") == 0
        quant = QUANTS[balanced_slot(name, index, len(QUANTS), salt="quant")]
        want_bait = balanced_slot(name, index, 4, salt="bait") < 3
        eq_mode = balanced_slot(name, index, 3, salt="eq")  # 0 none, 1 try to flip, 2 try not to flip
        ask_count = balanced_slot(name, index, 5, salt="ask") < 2
        n_opts = 4 + balanced_slot(name, index, 2, salt="nopts")
        rank = balanced_slot(name, index, 20, salt="pos") % n_opts

        theme_key = rng.choice(THEME_KEYS)
        theme = THEMES[theme_key]
        n = rng.randint(4, 15)

        # 1. qualifying count c (and k) consistent with the fixed truth
        pairs: list[tuple[int | None, int]] = []
        for k in range(2 if quant == "fewer_than" else 1, n) if quant in WITH_K else [None]:
            for c in range(n + 1):
                if _holds(quant, k, c, n) == truth:
                    pairs.append((k, c))
        naive = _naive_quant(quant)

        def bait(pair: tuple[int | None, int]) -> bool:
            return naive is not None and _holds(naive, pair[0], pair[1], n) != truth

        baited = [p for p in pairs if bait(p)]
        plain = [p for p in pairs if not bait(p)]
        pool = baited if (want_bait and baited) or not plain else plain
        weights = [1.0 / (1 + abs(c - k)) ** 2 if k is not None else 1.0 for k, c in pool]
        k, c = rng.choices(pool, weights=weights)[0]

        # 2. comparison, threshold, values exactly at the threshold
        cmp = rng.choice(("gt", "ge", "lt", "le"))
        strict = cmp in ("gt", "lt")
        room = (n - c) if strict else c  # equal values sit among non-qualifiers when strict
        e = 0
        if eq_mode and room:
            options = list(range(1, min(3, room) + 1))
            rng.shuffle(options)

            def flips(x: int) -> bool:
                c_flip = c + x if strict else c - x
                return _holds(quant, k, c_flip, n) != truth

            wanted = [x for x in options if flips(x) == (eq_mode == 1)]
            e = wanted[0] if wanted else options[0]

        dec = theme["dec"]
        thr_u = rng.randint(*theme["thr"])
        lo_room, hi_room = thr_u - theme["floor"], theme["ceil"] - thr_u
        flags = [True] * c + [False] * (n - c)
        equal = [False] * n
        eq_slots = [i for i in range(n) if flags[i] != strict]
        for i in rng.sample(eq_slots, e):
            equal[i] = True
        values_u: list[int] = []
        for qual, eq in zip(flags, equal, strict=True):
            if eq:
                values_u.append(thr_u)
                continue
            above = qual == (cmp in ("gt", "ge"))
            dmax = max(1, min(theme["span"], hi_room if above else lo_room))
            d = 1 if rng.random() < 0.15 else rng.randint(1, dmax)
            values_u.append(thr_u + d if above else thr_u - d)
        order = list(range(n))
        rng.shuffle(order)

        def conv(u: int) -> float:
            return u if dec == 0 else round(u / 10, 1)

        names = theme["names"](rng, n)
        items = [{"name": names[j], "value": conv(values_u[i])} for j, i in enumerate(order)]

        # 3. count options: a window of consecutive counts, letters assigned so the gold sits at `rank`
        count_options: dict[str, int] | None = None
        if ask_count:
            start = rng.randint(max(0, c - n_opts + 1), min(c, n + 1 - n_opts))
            counts = list(range(start, start + n_opts))
            letters = sorted(rng.choice(LETTER_SETS)[:n_opts])
            others = [x for x in counts if x != c]
            rng.shuffle(others)
            others.insert(rank, c)
            count_options = dict(zip(letters, others, strict=True))

        return {
            "theme": theme_key,
            "site": rng.choice(SITES),
            "items": items,
            "decimals": dec,
            "threshold": conv(thr_u),
            "cmp": cmp,
            "quant": quant,
            "k": k,
            "ask_count": ask_count,
            "count_options": count_options,
            "q_style": rng.randrange(3),
            "rule_style": rng.randrange(6),
        }

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        items = world["items"]
        c = _count(items, world["cmp"], world["threshold"])
        gold: dict[str, Answer] = {"rule": _holds(world["quant"], world["k"], c, len(items))}
        if world["ask_count"]:
            gold["count"] = next(oid for oid, cnt in world["count_options"].items() if cnt == c)
        return gold

    def explain(self, world: dict[str, Any]) -> str | None:
        items = world["items"]
        n = len(items)
        c = _count(items, world["cmp"], world["threshold"])
        eq = sum(item["value"] == world["threshold"] for item in items)
        k = f" {world['k']}" if world["k"] is not None else ""
        truth = _holds(world["quant"], world["k"], c, n)
        fired = _fired(world, "stress")
        return (
            f"{c} of {n} values {CMP_SYMBOL[world['cmp']]} {world['threshold']} ({eq} exactly at it); "
            f"{world['quant']}{k} -> rule {truth}"
            + (f"; stress traps: {', '.join(fired)}" if fired else "; control")
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        theme = THEMES[world["theme"]]
        style = world["q_style"]
        rule_q = [
            f"Under the stated rule, does the {theme['rule']} trigger for these readings?",
            f"Do these readings require staff to {theme['action']} under the rule?",
            f"Is the condition of the {theme['rule']} met by the listed {theme['items']}?",
        ][style]
        questions: dict[str, Any] = {
            "rule": {
                "type": "noul",
                "instructions": rule_q,
                "criteria": {
                    "true": f"The rule's condition holds, so staff must {theme['action']}",
                    "false": "The rule's condition does not hold",
                },
            }
        }
        if world["ask_count"]:
            cond = _condition(world, 0)
            questions["count"] = {
                "type": "choice",
                "instructions": f"How many of the listed {theme['items']} have {cond}?",
                "criteria": {
                    oid: _count_label(cnt, world) for oid, cnt in sorted(world["count_options"].items())
                },
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if not world["ask_count"]:
            return []
        n = len(world["items"])
        return [
            {
                "kind": "implies",
                "a": {"q": "count", "is": oid},
                "b": {"q": "rule", "is": _holds(world["quant"], world["k"], cnt, n)},
            }
            for oid, cnt in sorted(world["count_options"].items())
        ]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        if regime == "fair":
            state, fmt = self._render_fair(world, rng)
        else:
            state, fmt = self._render_stress(world, rng)
        traps = _fired(world, regime)
        control = not traps
        tags = [f"shape:{t}" for t in _shapes(world, regime)] if control else []
        difficulty = (
            1
            + (world["quant"] not in ("all", "any"))
            + (regime == "stress" and len(world["items"]) >= 10)
            + min(2, len(traps))
        )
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

    def _render_fair(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        theme = THEMES[world["theme"]]
        cmp, thr = world["cmp"], world["threshold"]
        sym = CMP_SYMBOL[cmp]
        t = _with_unit(thr, world)
        rows = []
        for item in world["items"]:
            ok = _qualifies(item["value"], cmp, thr)
            v = _with_unit(item["value"], world)
            if item["value"] == thr:
                note = f"equal to {t}: {'meets' if ok else 'does not meet'} the condition"
            else:
                note = f"{v} {sym} {t} is {'true' if ok else 'false'}: {'meets' if ok else 'does not meet'} the condition"
            rows.append((item["name"], v, ok, note))
        header = f"{world['site']}: {theme['rule']}."
        rule = _rule_text(world)
        boundary = _boundary_text(world)
        fmt: Format = rng.choice(["prose", "json", "table"])
        if fmt == "json":
            state = {
                "site": world["site"],
                "rule": rule,
                "boundary": boundary,
                theme["items"]: [
                    {
                        "name": name,
                        theme["measure"].replace(" ", "_"): v,
                        "meets_condition": ok,
                        "check": note,
                    }
                    for name, v, ok, note in rows
                ],
            }
            return state, fmt
        if fmt == "table":
            lines = [
                header,
                f"Rule: {rule}",
                boundary,
                "",
                f"| {theme['item']} | {theme['measure']} | meets condition | check |",
                "|---|---|---|---|",
            ]
            lines += [f"| {name} | {v} | {'yes' if ok else 'no'} | {note} |" for name, v, ok, note in rows]
            return "\n".join(lines), fmt
        opener = rng.choice(
            [
                f"Readings review at {world['site']}.",
                f"{world['site']}, {theme['rule']} check.",
                f"Shift report from {world['site']}.",
            ]
        )
        parts = [opener, rule, boundary, f"Per-{theme['item']} checks (precomputed):"]
        parts += [f"{name}: {note}." for name, _v, _ok, note in rows]
        return " ".join(parts), "prose"

    # stress ---------------------------------------------------------------------------------

    def _render_stress(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        theme = THEMES[world["theme"]]
        dec = world["decimals"]
        rule = _rule_text(world)
        boundary = _boundary_text(world)
        unit = theme["unit"].strip()
        day = rng.randint(1, 28)
        month = rng.randint(1, 12)
        hour, minute = rng.randint(0, 22), rng.randint(0, 50)
        stamps = []
        for _ in world["items"]:
            minute += rng.randint(0, 3)
            hour, minute = hour + minute // 60, minute % 60
            stamps.append(f"2026-{month:02d}-{day:02d}T{hour % 24:02d}:{minute:02d}")
        fmt: Format = rng.choice(["json", "log", "table", "prose"])
        key = theme["key"]
        if fmt == "json":
            state = {
                "site": world["site"],
                "policy": {"rule": rule, "boundary": boundary},
                "readings": [
                    {"name": item["name"], key: item["value"], "at": stamp}
                    for item, stamp in zip(world["items"], stamps, strict=True)
                ],
            }
            return state, fmt
        if fmt == "log":
            lines = [f"# {world['site']} / {theme['rule']}", f"# {rule}", f"# {boundary}"]
            lines += [
                f"{stamp} {item['name'].replace(' ', '_')} {key}={_num(item['value'], dec)}"
                for item, stamp in zip(world["items"], stamps, strict=True)
            ]
            return "\n".join(lines), fmt
        if fmt == "table":
            lines = [
                f"{world['site']}: {theme['rule']}",
                rule,
                boundary,
                "",
                f"| {theme['item']} | time | {theme['measure']} ({unit}) |",
                "|---|---|---|",
            ]
            lines += [
                f"| {item['name']} | {stamp[11:]} | {_num(item['value'], dec)} |"
                for item, stamp in zip(world["items"], stamps, strict=True)
            ]
            return "\n".join(lines), fmt
        readings = "; ".join(f"{item['name']} {_with_unit(item['value'], world)}" for item in world["items"])
        body = rng.choice(
            [
                f"Morning round at {world['site']} is in. {readings}. Reminder of the rule: {rule} {boundary}",
                f"From the {world['site']} floor lead: {rule} {boundary} Latest {theme['measure']} readings: {readings}.",
            ]
        )
        return body, "prose"


GENERATOR = QuantifiersGenerator()
