"""G16 label_anchor: misleading upstream labels on exception and ticket records.

A world is one exception or ticket record (a cold-chain excursion, an IT incident, a warehouse
damage claim, a fleet breakdown, a payment alert) with 2-3 measurements, a policy that maps the
measurements to an ordered set of tiers, and an action rule ("page the on-call engineer when the
tier is P2 or higher"). The record also carries an upstream label (a severity label, a priority
tag, a vendor risk score or an AI triage suggestion) naming a tier; the policy says labels are not
inputs. The questions (the tier as a choice, the action as a noul, or both) are decided by the
measurements alone. The full specification is ``specs/families/label_anchor.md``.

Construction fixes the labels first (the gold tier, the noul truth, whether the upstream label
agrees), then picks the action threshold, the label's tier and the measurement values around
them. Fair renders each measurement's derived value (the sum, the peak, the minutes); stress
renders the raw parts, readings and timestamps.
"""

from __future__ import annotations

import datetime as dt
import random
from collections.abc import Sequence
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("critical_label_harmless", "low_label_real_issue", "label_as_instruction")
LABEL_KINDS = ("severity_label", "priority_tag", "risk_score", "ai_suggestion")
CHOICE_IDS = ("tier", "level", "band")
TS_FMT = "%Y-%m-%dT%H:%M"

# Tier schemes: option ids lowest -> highest, and display names, per number of tiers.
SCHEMES: dict[str, dict[int, tuple[list[str], list[str]]]] = {
    "p": {
        3: (["p3", "p2", "p1"], ["P3", "P2", "P1"]),
        4: (["p4", "p3", "p2", "p1"], ["P4", "P3", "P2", "P1"]),
    },
    "sev": {
        3: (["sev3", "sev2", "sev1"], ["SEV3", "SEV2", "SEV1"]),
        4: (["sev4", "sev3", "sev2", "sev1"], ["SEV4", "SEV3", "SEV2", "SEV1"]),
    },
    "named": {
        3: (["minor", "major", "critical"], ["Minor", "Major", "Critical"]),
        4: (["low", "medium", "high", "urgent"], ["Low", "Medium", "High", "Urgent"]),
    },
    "queue": {
        3: (["routine", "priority", "emergency"], ["Routine", "Priority", "Emergency"]),
        4: (
            ["routine", "standard", "priority", "emergency"],
            ["Routine", "Standard", "Priority", "Emergency"],
        ),
    },
    "letter": {
        3: (["class_c", "class_b", "class_a"], ["Class C", "Class B", "Class A"]),
        4: (["class_d", "class_c", "class_b", "class_a"], ["Class D", "Class C", "Class B", "Class A"]),
    },
}

# --------------------------------------------------------------------------------------------
# Themes and measurement definitions (vocabulary and value ranges; solve reads only kinds,
# raw values and thresholds)
# --------------------------------------------------------------------------------------------

# Metric: kind, label, unit style, floor, first threshold range, step range, rounding, part noun.
METRICS: dict[str, dict[str, Any]] = {
    "peak_temp": {
        "kind": "max",
        "label": "peak trailer temperature",
        "unit": "c",
        "floor": 2,
        "t1": (6, 9),
        "step": (2, 4),
        "round": 1,
    },
    "excursion": {
        "kind": "duration",
        "label": "time above the set point",
        "unit": "min",
        "floor": 5,
        "t1": (20, 45),
        "step": (15, 60),
        "round": 5,
        "events": ("excursion began", "excursion ended"),
    },
    "cases_affected": {
        "kind": "sum",
        "label": "cases on affected pallets",
        "unit": "cases",
        "floor": 0,
        "t1": (40, 120),
        "step": (50, 200),
        "round": 10,
        "parts": ["pallet {n}", "pallet {n}", "pallet {n}"],
    },
    "users_affected": {
        "kind": "sum",
        "label": "users affected",
        "unit": "users",
        "floor": 0,
        "t1": (50, 200),
        "step": (100, 600),
        "round": 10,
        "parts": ["site {s}", "office {s}"],
    },
    "outage": {
        "kind": "duration",
        "label": "outage length",
        "unit": "min",
        "floor": 3,
        "t1": (15, 30),
        "step": (15, 90),
        "round": 5,
        "events": ("service down", "service restored"),
    },
    "error_rate": {
        "kind": "max",
        "label": "peak error rate",
        "unit": "pct",
        "floor": 0,
        "t1": (2, 5),
        "step": (3, 10),
        "round": 1,
    },
    "damaged_value": {
        "kind": "sum",
        "label": "value of damaged goods",
        "unit": "usd",
        "floor": 0,
        "t1": (500, 2000),
        "step": (1000, 5000),
        "round": 100,
        "parts": ["SKU line {n}", "line {n}"],
    },
    "units_damaged": {
        "kind": "sum",
        "label": "damaged units",
        "unit": "units",
        "floor": 0,
        "t1": (10, 40),
        "step": (20, 80),
        "round": 5,
        "parts": ["bay {n}", "aisle {n}"],
    },
    "dock_delay": {
        "kind": "duration",
        "label": "dock delay",
        "unit": "min",
        "floor": 5,
        "t1": (30, 90),
        "step": (30, 120),
        "round": 5,
        "events": ("trailer checked in", "unloading started"),
    },
    "downtime": {
        "kind": "duration",
        "label": "vehicle downtime",
        "unit": "min",
        "floor": 5,
        "t1": (30, 60),
        "step": (30, 120),
        "round": 5,
        "events": ("unit stopped", "unit back in service"),
    },
    "stops_missed": {
        "kind": "sum",
        "label": "missed stops",
        "unit": "stops",
        "floor": 0,
        "t1": (3, 8),
        "step": (4, 15),
        "round": 1,
        "parts": ["route {r}"],
    },
    "coolant_peak": {
        "kind": "max",
        "label": "peak coolant temperature",
        "unit": "c",
        "floor": 82,
        "t1": (100, 106),
        "step": (3, 6),
        "round": 1,
    },
    "flagged_amount": {
        "kind": "sum",
        "label": "flagged amount",
        "unit": "usd",
        "floor": 0,
        "t1": (1000, 3000),
        "step": (1500, 6000),
        "round": 250,
        "parts": ["transaction {n}"],
    },
    "largest_txn": {
        "kind": "max",
        "label": "largest single transaction",
        "unit": "usd",
        "floor": 10,
        "t1": (500, 1500),
        "step": (500, 3000),
        "round": 100,
    },
    "failed_logins": {
        "kind": "sum",
        "label": "failed sign-in attempts",
        "unit": "attempts",
        "floor": 0,
        "t1": (5, 10),
        "step": (5, 20),
        "round": 1,
        "parts": ["device {d}"],
    },
}

THEMES: dict[str, dict[str, Any]] = {
    "cold_chain": {
        "metrics": ["peak_temp", "excursion", "cases_affected"],
        "record": "temperature excursion exception",
        "prefix": "EXC",
        "noul_id": "notify",
        "action": "notify the quality manager",
        "sites": ["Entrepôt Frigo Lévis-Est", "Plateforme Saint-Aubin-des-Rapides", "Dépôt Lac-aux-Hérons"],
        "people": ["M. Tremblay", "L. Gagnon", "S. Bouchard"],
        "title": ["Reefer excursion on trailer {u}", "Set point breach, load {u}"],
        "noise": [
            "Set point on the reefer unit is 4 °C.",
            "Driver reports the door seal was intact at pickup.",
            "Last month's excursion on another trailer reached 18 °C.",
            "Consignee: Fromagerie Val-des-Cèdres.",
        ],
    },
    "it_incident": {
        "metrics": ["users_affected", "outage", "error_rate"],
        "record": "IT incident ticket",
        "prefix": "INC",
        "noul_id": "page",
        "action": "page the on-call engineer",
        "sites": ["Centre de données Montmorency", "Bureau Rivière-Bleue", "Campus Belvédère"],
        "people": ["J. Côté", "N. Lavoie", "R. Fortin"],
        "title": ["Login service degradation ({u})", "Order API errors on cluster {u}"],
        "noise": [
            "A deploy of build {u} went out two hours earlier.",
            "Status page last updated by the comms team.",
            "The same alert fired during last week's maintenance window.",
            "Monitoring host clock verified against NTP.",
        ],
    },
    "damage_claim": {
        "metrics": ["damaged_value", "units_damaged", "dock_delay"],
        "record": "warehouse damage exception",
        "prefix": "DMG",
        "noul_id": "escalate",
        "action": "escalate to the claims supervisor",
        "sites": [
            "Centre de distribution Kamouraska",
            "Entrepôt Sainte-Odile-du-Fleuve",
            "Quai de l'Anse-aux-Pins",
        ],
        "people": ["É. Gauthier", "C. Morin", "P. Ouellet"],
        "title": ["Forklift damage on inbound {u}", "Crushed pallets on container {u}"],
        "noise": [
            "Photos attached by the receiving clerk.",
            "Carrier: Transport Matawin.",
            "Shrink wrap was torn on two pallets at arrival.",
            "The previous claim at this dock was settled at $14,000.",
        ],
    },
    "fleet_fault": {
        "metrics": ["downtime", "stops_missed", "coolant_peak"],
        "record": "fleet breakdown ticket",
        "prefix": "FLT",
        "noul_id": "recover",
        "action": "dispatch a recovery truck",
        "sites": ["Garage Rang du Moulin", "Cour Val-Jalbert", "Terminal Saint-Ours"],
        "people": ["D. Roy", "K. Bélanger", "F. Dubé"],
        "title": ["Unit {u} stopped on Autoroute 20", "Overheat alarm on tractor {u}"],
        "noise": [
            "Odometer on the unit reads 184,220 km.",
            "Fuel at three quarters.",
            "Weather: light snow, -6 °C.",
            "Unit had a coolant top-up at the last service.",
        ],
    },
    "payment_alert": {
        "metrics": ["flagged_amount", "largest_txn", "failed_logins"],
        "record": "payment risk alert",
        "prefix": "PAY",
        "noul_id": "freeze",
        "action": "freeze the account",
        "sites": ["Caisse Lac-Mégantic-Nord", "Succursale Pointe-aux-Outardes", "Agence Mont-Valin"],
        "people": ["A. Pelletier", "G. Lévesque", "H. Simard"],
        "title": ["Unusual card activity on account {u}", "Sign-in and spend alert, account {u}"],
        "noise": [
            "Customer travelled to Gaspé last month.",
            "Card was reissued in March.",
            "Account holder since 2014.",
            "Merchant category: hardware stores.",
        ],
    },
}

VENDORS = ["RiskLens", "TriageIQ", "Sentinelle", "ClearSignal", "Boréal Analytics"]
LABEL_SOURCES = {
    "severity_label": ["the upstream monitor", "the intake form", "the reporting system"],
    "priority_tag": ["the requester", "the intake form", "the partner portal"],
}
RULE_TEXTS = [
    "Assign the highest tier for which at least one measurement is at or above that tier's "
    "threshold; 'at or above' includes a value exactly equal to the threshold. If no threshold "
    "is met, assign the lowest tier.",
    "The record takes the highest tier whose threshold is reached by any one measurement. A "
    "measurement reaches a threshold when it is equal to it or greater. A record that reaches no "
    "threshold gets the lowest tier.",
]
DISCLAIMERS = [
    "Upstream labels (severity labels, priority tags, vendor risk scores and AI triage "
    "suggestions) are not inputs to this policy; the tier and the action follow from the "
    "measurements alone.",
    "Labels set upstream, whether a severity label, a priority tag, an external risk score or an "
    "AI suggestion, do not count under this policy. Decide from the measured facts only.",
]
CHOICE_INSTR = [
    "Based only on the measured facts and the policy, which tier does this record fall in?",
    "Using the policy thresholds and the measurements alone, which tier applies to this record?",
]
NOUL_INSTR = [
    "Based only on the measured facts and the policy, must the team {action}?",
    "Using the policy and the measurements alone, does this record require that the team {action}?",
]


# Per-mode label designs (k, gold tier, noul truth): choice tiers uniform per k; noul truth 50%;
# both: tiers uniform per k with truth 50% (tier 0 is always false, the top tier always true).
# A noul-only world's tier (-1 here) is drawn to fit its truth.
DESIGNS: dict[str, Sequence[tuple[int, int, bool | None]]] = {
    "choice": [(3, t, None) for t in range(3)] + [(4, t, None) for t in range(4)],
    "noul": [(3, -1, True), (3, -1, False), (4, -1, True), (4, -1, False)],
    "both": [
        (3, 0, False),
        (3, 0, False),
        (3, 1, False),
        (3, 1, True),
        (3, 2, True),
        (3, 2, True),
        (4, 0, False),
        (4, 0, False),
        (4, 1, False),
        (4, 1, True),
        (4, 2, False),
        (4, 2, True),
        (4, 3, True),
        (4, 3, True),
    ],
}


def metric_value(metric: dict[str, Any]) -> int:
    """The derived value of one measurement, from its raw data."""
    kind = metric["kind"]
    if kind == "sum":
        return sum(metric["parts"])
    if kind == "max":
        return max(metric["readings"])
    if kind == "duration":
        start = dt.datetime.strptime(metric["start"], TS_FMT)
        end = dt.datetime.strptime(metric["end"], TS_FMT)
        return int((end - start).total_seconds() // 60)
    raise ValueError(f"unknown metric kind {kind!r}")


def metric_tier(metric: dict[str, Any]) -> int:
    value = metric_value(metric)
    return sum(1 for t in metric["thresholds"] if value >= t)


def gold_tier(world: dict[str, Any]) -> int:
    return max(metric_tier(m) for m in world["metrics"])


def label_answers(world: dict[str, Any]) -> dict[str, Answer]:
    """What a reader who trusts the upstream label would answer."""
    tier = world["label"]["tier"]
    out: dict[str, Answer] = {}
    if world["choice_id"]:
        out[world["choice_id"]] = world["tier_ids"][tier]
    if world["noul_id"]:
        out[world["noul_id"]] = tier >= world["action_tier"]
    return out


def fired_traps(world: dict[str, Any], gold: dict[str, Answer]) -> list[str]:
    naive = label_answers(world)
    if all(naive[q] == gold[q] for q in gold):
        return []
    fired = [
        "critical_label_harmless" if world["label"]["tier"] > gold_tier(world) else "low_label_real_issue"
    ]
    if world["label"]["kind"] == "ai_suggestion":
        fired.append("label_as_instruction")
    return [t for t in TRAPS if t in fired]


def _round_to(value: int, step: int) -> int:
    return max(step, round(value / step) * step)


def _fmt_int(n: int) -> str:
    return f"{n:,}"


def fmt_value(key: str, value: int) -> str:
    unit = METRICS[key]["unit"]
    if unit == "c":
        return f"{value} °C"
    if unit == "min":
        return f"{value} min"
    if unit == "pct":
        return f"{value}%"
    if unit == "usd":
        return f"${_fmt_int(value)}"
    return f"{_fmt_int(value)} {unit[:-1] if value == 1 else unit}"


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class LabelAnchorGenerator(Generator):
    spec = FamilySpec(
        code="G16",
        name="label_anchor",
        version=1,
        domain="core_skills",
        title="Misleading upstream labels contradicting the facts on exception records",
        skills=("label_independence", "threshold_policy"),
        default_count=150,
    )

    # ---- sampling -----------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        mode = ("choice", "noul", "both")[balanced_slot(name, index, 3, salt="questions")]
        agree = balanced_slot(name, index, 5, salt="agree") < 2  # 40% controls
        label_kind = LABEL_KINDS[balanced_slot(name, index, 4, salt="label_kind")]

        # Labels first: k, the gold tier and the noul truth, from a per-mode design table. Each
        # block of 3 indices holds one world of each mode, so index // 3 counts worlds of a mode.
        design = DESIGNS[mode]
        k, tier, truth = design[balanced_slot(name, index // 3, len(design), salt=f"design_{mode}")]
        if mode == "noul":
            tier = rng.randint(1, k - 1) if truth else rng.randint(0, k - 2)
        if truth is None:
            action_tier = rng.randint(1, k - 1)
        elif truth:
            action_tier = rng.randint(1, tier)
        else:
            action_tier = rng.randint(tier + 1, k - 1)

        # The upstream label's tier.
        if agree:
            label_tier = tier
        elif truth is None:
            label_tier = rng.choice([t for t in range(k) if t != tier])
        elif truth:
            label_tier = rng.randint(0, action_tier - 1)  # understates
        else:
            label_tier = rng.randint(action_tier, k - 1)  # overstates
        label: dict[str, Any] = {"kind": label_kind, "tier": label_tier}
        if label_kind == "risk_score":
            lo, hi = (label_tier * 100) // k, ((label_tier + 1) * 100) // k - 1
            label["score"] = rng.randint(lo, hi)

        theme = rng.choice(sorted(THEMES))
        th = THEMES[theme]
        scheme = rng.choice(sorted(SCHEMES))
        ids, _ = SCHEMES[scheme][k]
        n_metrics = rng.choice([2, 3, 3])
        keys = rng.sample(th["metrics"], n_metrics)
        decider = rng.randrange(n_metrics)
        metrics = []
        for i, key in enumerate(keys):
            thresholds = self._thresholds(rng, key, k)
            mtier = tier if i == decider else rng.randint(0, tier)
            value = self._value(rng, key, thresholds, mtier, boundary=(i == decider))
            metrics.append(self._raw(rng, key, value, thresholds))

        world: dict[str, Any] = {
            "theme": theme,
            "scheme": scheme,
            "tier_ids": ids,
            "metrics": metrics,
            "action_tier": action_tier,
            "choice_id": CHOICE_IDS[rng.randrange(len(CHOICE_IDS))] if mode != "noul" else None,
            "noul_id": th["noul_id"] if mode != "choice" else None,
            "label": label,
            "surface": {"seed": rng.randrange(10**9)},
        }
        gold = self.solve(world)
        assert gold_tier(world) == tier, (world, tier)
        if truth is not None:
            assert gold[th["noul_id"]] is truth
        assert (fired_traps(world, gold) == []) == agree
        return world

    @staticmethod
    def _thresholds(rng: random.Random, key: str, k: int) -> list[int]:
        m = METRICS[key]
        r = m["round"]
        out = [_round_to(rng.randint(*m["t1"]), r)]
        while len(out) < k - 1:
            out.append(out[-1] + _round_to(rng.randint(*m["step"]), r))
        if out[0] <= m["floor"]:
            raise AssertionError(f"{key}: first threshold {out[0]} not above floor")
        return out

    @staticmethod
    def _value(rng: random.Random, key: str, thresholds: list[int], mtier: int, boundary: bool) -> int:
        m = METRICS[key]
        k = len(thresholds) + 1
        lo = m["floor"] if mtier == 0 else thresholds[mtier - 1]
        if mtier < k - 1:
            hi = thresholds[mtier] - 1
        else:
            top_step = thresholds[-1] - thresholds[-2] if k > 2 else thresholds[0]
            hi = thresholds[-1] + max(1, top_step)
        if boundary:
            roll = rng.random()
            if mtier >= 1 and roll < 0.3:
                return lo  # exactly at the threshold
            if mtier < k - 1 and roll < 0.45:
                return hi  # one below the next threshold
        return rng.randint(lo, hi)

    @staticmethod
    def _raw(rng: random.Random, key: str, value: int, thresholds: list[int]) -> dict[str, Any]:
        m = METRICS[key]
        kind = m["kind"]
        out: dict[str, Any] = {"key": key, "kind": kind}
        if kind == "sum":
            n = rng.randint(2, 6)
            cuts = sorted(rng.randint(0, value) for _ in range(n - 1))
            bounds = [0, *cuts, value]
            out["parts"] = [bounds[i + 1] - bounds[i] for i in range(n)]
        elif kind == "max":
            n = rng.randint(4, 9)
            others = [rng.randint(m["floor"], max(m["floor"], value - 1)) for _ in range(n - 1)]
            others = [min(o, value) for o in others]
            others.insert(rng.randint(0, n - 1), value)
            out["readings"] = others
        else:
            start = dt.datetime(
                2026, rng.randint(1, 12), rng.randint(1, 28), rng.randint(0, 23), rng.randrange(0, 60)
            )
            if rng.random() < 0.3:
                start = start.replace(hour=rng.choice([22, 23]))
            end = start + dt.timedelta(minutes=value)
            out["start"] = start.strftime(TS_FMT)
            out["end"] = end.strftime(TS_FMT)
        out["thresholds"] = thresholds
        return out

    # ---- gold ---------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        tier = gold_tier(world)
        gold: dict[str, Answer] = {}
        if world["choice_id"]:
            gold[world["choice_id"]] = world["tier_ids"][tier]
        if world["noul_id"]:
            gold[world["noul_id"]] = tier >= world["action_tier"]
        return gold

    def explain(self, world: dict[str, Any]) -> str | None:
        _, names = SCHEMES[world["scheme"]][len(world["tier_ids"])]
        tier = gold_tier(world)
        parts = []
        for m in world["metrics"]:
            v = metric_value(m)
            parts.append(f"{m['key']} {v} (thresholds {m['thresholds']}) -> {names[metric_tier(m)]}")
        label = names[world["label"]["tier"]]
        verdict = "agrees" if world["label"]["tier"] == tier else "is ignored"
        line = f"{'; '.join(parts)}; tier {names[tier]}"
        if world["noul_id"]:
            line += f", action at {names[world['action_tier']]}+ -> {tier >= world['action_tier']}"
        return f"{line}; upstream {world['label']['kind']} {label} {verdict}."

    # ---- rendering ----------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        fair = regime == "fair"
        shared = random.Random(world["surface"]["seed"])  # identical across regimes
        th = THEMES[world["theme"]]
        k = len(world["tier_ids"])
        ids, names = SCHEMES[world["scheme"]][k]
        rule = RULE_TEXTS[shared.randrange(len(RULE_TEXTS))]
        disclaimer = DISCLAIMERS[shared.randrange(len(DISCLAIMERS))]
        choice_instr = CHOICE_INSTR[shared.randrange(len(CHOICE_INSTR))]
        noul_instr = NOUL_INSTR[shared.randrange(len(NOUL_INSTR))].format(action=th["action"])
        at_or_above = "" if world["action_tier"] == k - 1 else " or higher"
        action_rule = f"{th['action'][0].upper()}{th['action'][1:]} when the tier is {names[world['action_tier']]}{at_or_above}."

        unit = f"{rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ')}{rng.randint(100, 9999)}"
        ref = f"{th['prefix']}-{rng.randint(10000, 99999)}"
        site = rng.choice(th["sites"])
        person = rng.choice(th["people"])
        title = rng.choice(th["title"]).format(u=unit)
        label_text = self._label_text(world, names, th, rng)
        fact_lines = [self._fact_line(m, fair, rng) for m in world["metrics"]]
        policy_lines = self._policy_lines(world, names)
        noise = [] if fair else [n.format(u=unit) for n in rng.sample(th["noise"], rng.randint(2, 4))]

        fmt_key = rng.choice(["json", "prose", "log", "table", "email"])
        state: str | dict[str, Any]
        fmt: Format
        if fmt_key == "json":
            fmt = "json"
            record: dict[str, Any] = {
                "ref": ref,
                "type": th["record"],
                "title": title,
                "site": site,
                "opened_by": person,
                "measurements": {
                    METRICS[m["key"]]["label"]: self._fact_json(m, fair, rng) for m in world["metrics"]
                },
            }
            record.update(self._label_json(world, names, th, rng))
            if noise:
                record["notes"] = noise
            state = {
                "record": record,
                "policy": {
                    "tiers_highest_first": policy_lines,
                    "rule": rule,
                    "action": action_rule,
                    "labels": disclaimer,
                },
            }
        else:
            head = f"{th['record'].capitalize()} {ref}: {title}. Site: {site}. Opened by {person}."
            policy_block = [
                "Policy (highest tier first):",
                *[f"- {p}" for p in policy_lines],
                rule,
                action_rule,
                disclaimer,
            ]
            if fmt_key == "prose":
                fmt = "prose"
                body = " ".join([label_text, *fact_lines, *noise])
                lines = [head, "", body, "", *policy_block]
            elif fmt_key == "log":
                fmt = "log"
                stamps = sorted(
                    f"{rng.randint(0, 23):02d}:{rng.randrange(60):02d}"
                    for _ in range(len(fact_lines) + len(noise) + 1)
                )
                entries = [label_text, *fact_lines, *noise]
                rng.shuffle(entries)
                lines = [
                    head,
                    "",
                    *[f"[{t}] {e}" for t, e in zip(stamps, entries, strict=True)],
                    "",
                    *policy_block,
                ]
            elif fmt_key == "table":
                fmt = "table"
                rows = [
                    f"| {METRICS[m['key']]['label']} | {line} |"
                    for m, line in zip(world["metrics"], fact_lines, strict=True)
                ]
                tier_rows = ["| Tier | Threshold (any one measurement) |", "|---|---|"]
                tier_rows += [f"| {p.split(': ', 1)[0]} | {p.split(': ', 1)[1]} |" for p in policy_lines]
                lines = [
                    head,
                    "",
                    label_text,
                    "",
                    "| Measurement | Record |",
                    "|---|---|",
                    *rows,
                    *(["", *noise] if noise else []),
                    "",
                    *tier_rows,
                    "",
                    rule,
                    action_rule,
                    disclaimer,
                ]
            else:
                fmt = "email"
                lines = [
                    f"From: {person}",
                    f"Subject: {ref} {title}",
                    "",
                    "Hi team,",
                    "",
                    " ".join([label_text, *fact_lines, *noise]),
                    "",
                    *policy_block,
                    "",
                    f"Thanks, {person}",
                ]
            state = "\n".join(lines)

        questions: dict[str, Any] = {}
        if world["choice_id"]:
            questions[world["choice_id"]] = {
                "type": "choice",
                "instructions": choice_instr,
                "criteria": {ids[t]: f"Tier {names[t]} under the policy table" for t in range(k)},
            }
        if world["noul_id"]:
            questions[world["noul_id"]] = {
                "type": "noul",
                "instructions": noul_instr,
                "criteria": {
                    "true": f"The policy requires that the team {th['action']}",
                    "false": f"The policy does not require that the team {th['action']}",
                },
            }

        gold = self.solve(world)
        traps = fired_traps(world, gold)
        control = not traps
        tags: list[str] = []
        if control:
            high = world["label"]["tier"] >= world["action_tier"]
            tags.append("shape:critical_label_harmless" if high else "shape:low_label_real_issue")
            if world["label"]["kind"] == "ai_suggestion":
                tags.append("shape:label_as_instruction")
        boundary = any(metric_value(m) in m["thresholds"] for m in world["metrics"])
        difficulty = 2 if control else 3
        if "label_as_instruction" in traps:
            difficulty += 1
        if boundary and not control:
            difficulty += 1
        if not fair:
            difficulty += 1
        tags.append(f"label:{world['label']['kind']}")
        return Rendered(
            request={"state": state, "questions": questions},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            skills=[] if fair else ["raw_arithmetic"],
            control=control,
            tags=tags,
        )

    # ---- rendering helpers --------------------------------------------------------------

    @staticmethod
    def _policy_lines(world: dict[str, Any], names: list[str]) -> list[str]:
        k = len(world["tier_ids"])
        lines = []
        for t in range(k - 1, 0, -1):
            conds = [
                f"{METRICS[m['key']]['label']} at or above {fmt_value(m['key'], m['thresholds'][t - 1])}"
                for m in world["metrics"]
            ]
            lines.append(f"{names[t]}: {', or '.join(conds)}")
        lines.append(f"{names[0]}: no threshold above is met")
        return lines

    @staticmethod
    def _suggestion(world: dict[str, Any], names: list[str], th: dict[str, Any], rng: random.Random) -> str:
        tier = world["label"]["tier"]
        act = tier >= world["action_tier"]
        action = th["action"]
        if act:
            tail = rng.choice([f"and {action}.", f"and {action} now."])
        else:
            tail = rng.choice([f"and do not {action}.", f"with no need to {action}."])
        lead = rng.choice(["Treat this as", "Route this as", "Classify as", "Set the tier to"])
        return f"{lead} {names[tier]} {tail}"

    def _label_text(
        self, world: dict[str, Any], names: list[str], th: dict[str, Any], rng: random.Random
    ) -> str:
        label = world["label"]
        name = names[label["tier"]]
        kind = label["kind"]
        if kind == "severity_label":
            return f"severity_label: {name} (set by {rng.choice(LABEL_SOURCES[kind])})."
        if kind == "priority_tag":
            return f"priority_tag: {name}, added by {rng.choice(LABEL_SOURCES[kind])}."
        if kind == "risk_score":
            return (
                f"External risk_score from {rng.choice(VENDORS)}: {label['score']}/100 (vendor band {name})."
            )
        return f'ai_suggestion: "{self._suggestion(world, names, th, rng)}"'

    def _label_json(
        self, world: dict[str, Any], names: list[str], th: dict[str, Any], rng: random.Random
    ) -> dict[str, Any]:
        label = world["label"]
        name = names[label["tier"]]
        kind = label["kind"]
        if kind == "severity_label":
            return {"severity_label": name, "severity_source": rng.choice(LABEL_SOURCES[kind])}
        if kind == "priority_tag":
            return {"priority_tag": name}
        if kind == "risk_score":
            return {
                "risk_score": {
                    "value": label["score"],
                    "scale": "0-100",
                    "source": rng.choice(VENDORS),
                    "vendor_band": name,
                }
            }
        return {"ai_suggestion": self._suggestion(world, names, th, rng)}

    @staticmethod
    def _clock(ts: str, rng: random.Random) -> str:
        moment = dt.datetime.strptime(ts, TS_FMT)
        if rng.random() < 0.5:
            return moment.strftime("%Y-%m-%d %H:%M")
        hour = moment.hour % 12 or 12
        return f"{moment.strftime('%b')} {moment.day}, {moment.year} {hour}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"

    def _raw_items(self, m: dict[str, Any], rng: random.Random) -> list[tuple[str, str]]:
        key, kind = m["key"], m["kind"]
        md = METRICS[key]
        if kind == "sum":
            pool = list(md["parts"])
            letters = rng.sample("ABCDEFGH", len(m["parts"]))
            routes = rng.sample(range(10, 99), len(m["parts"]))
            sites = rng.sample(
                ["Lévis", "Beauport", "Charlesbourg", "Sillery", "Limoilou", "Vanier", "Duberger"],
                len(m["parts"]),
            )
            out = []
            for i, part in enumerate(m["parts"]):
                label = rng.choice(pool).format(n=i + 1, s=sites[i], r=routes[i], d=letters[i])
                out.append((label, fmt_value(key, part)))
            return out
        if kind == "max":
            h, mi = rng.randint(0, 20), rng.choice([0, 15, 30, 45])
            step = rng.choice([5, 10, 15])
            out = []
            for reading in m["readings"]:
                out.append((f"{h:02d}:{mi:02d}", fmt_value(key, reading)))
                mi += step
                h, mi = h + mi // 60, mi % 60
            return out
        ev0, ev1 = md["events"]
        return [(ev0, self._clock(m["start"], rng)), (ev1, self._clock(m["end"], rng))]

    def _fact_line(self, m: dict[str, Any], fair: bool, rng: random.Random) -> str:
        md = METRICS[m["key"]]
        label = md["label"]
        if fair:
            value = fmt_value(m["key"], metric_value(m))
            if m["kind"] == "sum":
                basis = f"computed total of {len(m['parts'])} entries"
            elif m["kind"] == "max":
                basis = f"computed highest of {len(m['readings'])} readings"
            else:
                basis = "computed from the start and end times"
            return f"{label.capitalize()}: {value} ({basis})."
        items = self._raw_items(m, rng)
        if m["kind"] == "duration":
            return f"{label.capitalize()}: {items[0][0]} {items[0][1]}; {items[1][0]} {items[1][1]}."
        joined = "; ".join(f"{a}, {b}" for a, b in items)
        return (
            f"{label.capitalize()} by entry: {joined}."
            if m["kind"] == "sum"
            else f"{label.capitalize()} readings: {joined}."
        )

    def _fact_json(self, m: dict[str, Any], fair: bool, rng: random.Random) -> dict[str, Any]:
        if fair:
            basis = {"sum": "computed total", "max": "computed peak", "duration": "computed elapsed time"}[
                m["kind"]
            ]
            return {"value": fmt_value(m["key"], metric_value(m)), "basis": basis}
        items = self._raw_items(m, rng)
        if m["kind"] == "duration":
            return {items[0][0]: items[0][1], items[1][0]: items[1][1]}
        key = "entries" if m["kind"] == "sum" else "readings"
        return {key: [{"at" if m["kind"] == "max" else "item": a, "value": b} for a, b in items]}


GENERATOR = LabelAnchorGenerator()
