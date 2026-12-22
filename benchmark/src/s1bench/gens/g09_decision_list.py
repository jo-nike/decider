"""G09 decision_list: first-match policy precedence with overrides and dated amendments.

A world is an ordered list of rules (conditions -> outcome) over one case record. The gold is
the outcome of the first rule, in evaluation order, whose conditions all hold; a rule that says
"notwithstanding Rule k" is evaluated immediately before Rule k, and an amendment replaces its
rule's conditions and outcome from its effective date (inclusive), judged against the case date.
The full specification is ``specs/families/decision_list.md``.

Construction is pattern-driven (control, later-specific rule, pending amendment, negated
condition, distractor, override) and checked: every world is solved and also evaluated by one
"naive reader" per trap; a trap is recorded only when its naive reader gets a different answer,
and a control is a world where every naive reader agrees with the gold.
"""

from __future__ import annotations

import datetime as dt
import math
import random
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered
from s1bench.schema import Answer, Format, Regime

TRAPS = ("later_more_specific_rule", "amendment_not_yet_effective", "negated_condition", "distractor_rule")
PATTERNS = (
    "control",
    "later_specific",
    "amendment",
    "negated",
    "control",
    "distractor",
    "override",
    "combo",
)
PHI = (math.sqrt(5) - 1) / 2
OPS = (">=", ">", "<=", "<")
NICE_DAYS = (3, 5, 7, 10, 14, 15, 21, 28, 30, 45, 60, 90)

# --------------------------------------------------------------------------------------------
# Themes: vocabulary only; solve never reads a theme.
# --------------------------------------------------------------------------------------------

THEMES: dict[str, dict[str, Any]] = {
    "returns": {
        "orgs": ["Boutique Laurentide", "Maison Chaudière", "Comptoir Saguenay", "Atelier Mauricie"],
        "doc": "Returns desk policy",
        "entity": "return request",
        "id_fmt": "RMA-{:05d}",
        "case_label": "submitted",
        "categories": ["apparel", "electronics", "furniture", "toys", "books", "outdoor", "kitchenware"],
        "flags": {
            "opened": ("the item has been opened", "the item has not been opened", "item opened"),
            "member": (
                "the customer is a loyalty member",
                "the customer is not a loyalty member",
                "loyalty member",
            ),
            "final_sale": (
                "the item was sold as final sale",
                "the item was not sold as final sale",
                "final sale",
            ),
            "receipt": ("a receipt is provided", "no receipt is provided", "receipt provided"),
        },
        "numbers": {
            "order_total": {"label": "order total", "unit": "$", "lo": 15, "hi": 1400, "parts": "line items"},
            "weight": {"label": "parcel weight", "unit": "kg", "lo": 2, "hi": 90, "parts": "boxes"},
        },
        "dates": {"delivered": ("delivery", "delivery date"), "purchased": ("purchase", "purchase date")},
        "outcomes": {
            "refund": "Full refund to the original payment method",
            "exchange": "Exchange for the same or a similar item",
            "store_credit": "Store credit for the item value",
            "deny": "Return refused",
            "manual_review": "Sent to a supervisor for review",
            "repair": "Sent for repair under warranty",
        },
        "noise": {"channel": ["web", "counter", "phone"], "agent": ["M. Tremblay", "L. Gagnon", "S. Roy"]},
    },
    "claims": {
        "orgs": ["Transports Boréal", "Messageries Kamouraska", "Fret Côte-Nord", "Camionnage Rivière-Bleue"],
        "doc": "Freight damage claims procedure",
        "entity": "damage claim",
        "id_fmt": "CLM-{:06d}",
        "case_label": "filed",
        "categories": ["parcel", "pallet", "refrigerated", "oversize", "hazmat", "bulk"],
        "flags": {
            "signed_clean": (
                "the delivery receipt was signed without exceptions",
                "the delivery receipt was signed with exceptions",
                "receipt signed clean",
            ),
            "photos": ("photos are attached", "no photos are attached", "photos attached"),
            "insured": (
                "declared-value coverage was purchased",
                "declared-value coverage was not purchased",
                "declared-value coverage",
            ),
            "repeat": (
                "the claimant filed another claim in the past year",
                "the claimant filed no other claim in the past year",
                "other claim in past year",
            ),
        },
        "numbers": {
            "claimed": {
                "label": "claimed amount",
                "unit": "$",
                "lo": 40,
                "hi": 6000,
                "parts": "damaged items",
            },
            "weight": {"label": "shipment weight", "unit": "kg", "lo": 5, "hi": 1800, "parts": "pieces"},
        },
        "dates": {"delivered": ("delivery", "delivery date"), "shipped": ("pickup", "pickup date")},
        "outcomes": {
            "pay_full": "Pay the claim in full",
            "pay_partial": "Pay the depreciated value",
            "deny": "Decline the claim",
            "inspect": "Send an inspector before deciding",
            "escalate": "Escalate to the claims manager",
            "subrogate": "Pay and recover from the subcontractor",
        },
        "noise": {
            "terminal": ["Terminal Sept-Îles", "Terminal Lévis", "Terminal Matane"],
            "lane": ["L-14", "L-22", "L-37"],
        },
    },
    "permits": {
        "orgs": [
            "Ville de Saint-Aubin-des-Rapides",
            "Municipalité de Lac-aux-Hérons",
            "Ville de Sainte-Odile-du-Fleuve",
            "Municipalité de Val-des-Cèdres",
        ],
        "doc": "Building permit triage grid",
        "entity": "permit application",
        "id_fmt": "PC-2026-{:04d}",
        "case_label": "reviewed",
        "categories": [
            "residential",
            "commercial",
            "heritage",
            "industrial",
            "agricultural",
            "institutional",
        ],
        "flags": {
            "flood_zone": ("the lot is in a flood zone", "the lot is not in a flood zone", "flood zone"),
            "variance": ("a minor variance was granted", "no minor variance was granted", "minor variance"),
            "owner_occupied": (
                "the owner occupies the building",
                "the owner does not occupy the building",
                "owner-occupied",
            ),
            "violation": (
                "the lot has an open violation notice",
                "the lot has no open violation notice",
                "open violation notice",
            ),
        },
        "numbers": {
            "floor_area": {"label": "floor area", "unit": "m²", "lo": 12, "hi": 2400, "parts": "work zones"},
            "cost": {"label": "estimated cost", "unit": "$", "lo": 1000, "hi": 250000, "parts": "cost items"},
        },
        "dates": {
            "filed": ("filing", "filing date"),
            "inspected": ("the last inspection", "last inspection date"),
        },
        "outcomes": {
            "approve": "Issue the permit",
            "approve_conditions": "Issue the permit with conditions",
            "refer_committee": "Refer to the planning committee",
            "reject": "Refuse the application",
            "request_info": "Ask the applicant for more documents",
            "site_visit": "Schedule a site visit first",
        },
        "noise": {
            "district": ["Secteur Nord", "Vieux-Port", "Les Plateaux"],
            "officer": ["J. Bouchard", "A. Pelletier"],
        },
    },
    "disputes": {
        "orgs": [
            "Caisse des Hautes-Terres",
            "Banque Riviera-Nord",
            "Coopérative Anse-aux-Pins",
            "Caisse du Mont-Valin",
        ],
        "doc": "Card dispute handling rules",
        "entity": "card dispute",
        "id_fmt": "DSP-{:06d}",
        "case_label": "opened",
        "categories": ["online", "in_store", "atm", "recurring", "travel", "contactless"],
        "flags": {
            "card_present": ("the card was present", "the card was not present", "card present"),
            "reported_lost": (
                "the card was reported lost or stolen",
                "the card was not reported lost or stolen",
                "reported lost or stolen",
            ),
            "merchant_contacted": (
                "the cardholder contacted the merchant first",
                "the cardholder did not contact the merchant first",
                "merchant contacted",
            ),
            "chip": ("the chip was read", "the chip was not read", "chip read"),
        },
        "numbers": {
            "amount": {"label": "disputed amount", "unit": "$", "lo": 5, "hi": 4800, "parts": "charges"},
        },
        "dates": {
            "transaction": ("the transaction", "transaction date"),
            "statement": ("the statement date", "statement date"),
        },
        "outcomes": {
            "provisional_credit": "Credit the cardholder provisionally",
            "chargeback": "File a chargeback with the network",
            "deny": "Decline the dispute",
            "investigate": "Open a fraud investigation",
            "contact_merchant": "Ask the cardholder to contact the merchant",
            "close_no_action": "Close without action",
        },
        "noise": {
            "branch": ["Succursale Chicoutimi", "Succursale Rimouski", "Succursale Gaspé"],
            "queue": ["Q2", "Q5", "Q7"],
        },
    },
    "fares": {
        "orgs": ["Réseau Trans-Laurentien", "Navette Bas-Fleuve", "Ligne Matawin", "Autocars Haut-Richelieu"],
        "doc": "Fare refund rules",
        "entity": "fare refund request",
        "id_fmt": "TR-{:05d}",
        "case_label": "received",
        "categories": ["monthly_pass", "single_ride", "student", "senior", "airport_shuttle", "weekend_pass"],
        "flags": {
            "registered": (
                "the fare card is registered",
                "the fare card is not registered",
                "card registered",
            ),
            "prior_refund": (
                "a refund was already issued this month",
                "no refund was issued this month",
                "refund already issued this month",
            ),
            "weather": (
                "a weather advisory was in effect",
                "no weather advisory was in effect",
                "weather advisory",
            ),
            "connection_missed": ("a connection was missed", "no connection was missed", "connection missed"),
        },
        "numbers": {
            "delay": {"label": "total delay", "unit": "min", "lo": 1, "hi": 240, "parts": "segment delays"},
            "fare": {"label": "fare paid", "unit": "$", "lo": 3, "hi": 180, "parts": "fares"},
        },
        "dates": {"trip": ("the trip", "trip date"), "card_issued": ("card issue", "card issue date")},
        "outcomes": {
            "full_refund": "Refund the full fare",
            "half_refund": "Refund half the fare",
            "credit": "Load a credit on the fare card",
            "deny": "Refuse the refund",
            "review": "Send to customer relations",
            "voucher": "Mail a single-ride voucher",
        },
        "noise": {
            "station": ["Station Belvédère", "Station Pointe-Claire Est", "Gare Montmorency"],
            "route": ["21", "47", "112"],
        },
    },
}

# --------------------------------------------------------------------------------------------
# Semantics (shared by solve and the naive readers)
# --------------------------------------------------------------------------------------------


def _days_since(world: dict[str, Any], field: str) -> int:
    case = dt.date.fromisoformat(world["case_date"])
    return (case - dt.date.fromisoformat(world["record"]["dates"][field])).days


def _compare(value: int, op: str, threshold: int) -> bool:
    if op == ">=":
        return value >= threshold
    if op == ">":
        return value > threshold
    if op == "<=":
        return value <= threshold
    if op == "<":
        return value < threshold
    raise ValueError(op)


def _holds(world: dict[str, Any], atom: dict[str, Any], drop_neg: bool = False) -> bool:
    record = world["record"]
    kind = atom["kind"]
    if kind == "category":
        inside = record["category"] in atom["values"]
        return inside if (atom["op"] == "in" or drop_neg) else not inside
    if kind == "flag":
        want = True if drop_neg else atom["value"]
        return record["flags"][atom["field"]] == want
    if kind == "number":
        return _compare(record["numbers"][atom["field"]]["value"], atom["op"], atom["value"])
    if kind == "days":
        return _compare(_days_since(world, atom["field"]), atom["op"], atom["value"])
    raise ValueError(kind)


def _in_force(world: dict[str, Any], amendment: dict[str, Any]) -> bool:
    return amendment["effective"] <= world["case_date"]  # ISO dates compare as strings


def _version(world: dict[str, Any], rule: dict[str, Any], apply_all: bool = False) -> tuple[list[Any], str]:
    amendment = rule.get("amendment")
    if amendment and (apply_all or _in_force(world, amendment)):
        return amendment["when"], amendment["then"]
    return rule["when"], rule["then"]


def _order(world: dict[str, Any], ignore_overrides: bool = False) -> list[dict[str, Any]]:
    rules = world["rules"]
    if ignore_overrides:
        return list(rules)
    order = [r for r in rules if r.get("overrides") is None]
    for rule in rules:
        target = rule.get("overrides")
        if target is None:
            continue
        at = next(i for i, r in enumerate(order) if r["no"] == target)
        order.insert(at, rule)
    return order


def _matches(
    world: dict[str, Any], rule: dict[str, Any], *, apply_all: bool = False, drop_neg: bool = False
) -> bool:
    when, _ = _version(world, rule, apply_all)
    return all(_holds(world, atom, drop_neg) for atom in when)


def _first_match(
    world: dict[str, Any], *, apply_all: bool = False, drop_neg: bool = False, ignore_overrides: bool = False
) -> tuple[str, int | None]:
    for rule in _order(world, ignore_overrides):
        if _matches(world, rule, apply_all=apply_all, drop_neg=drop_neg):
            return _version(world, rule, apply_all)[1], rule["no"]
    return world["default"], None


def _naive(world: dict[str, Any]) -> dict[str, list[tuple[str, int | None]]]:
    """What each trap's naive reader concludes (outcome, deciding rule)."""
    gold, decider = _first_match(world)
    order = _order(world)
    after: list[dict[str, Any]] = []
    if decider is not None:
        at = next(i for i, r in enumerate(order) if r["no"] == decider)
        size = len(_version(world, order[at])[0])
        after = [r for r in order[at + 1 :] if _matches(world, r) and len(_version(world, r)[0]) > size]
    spec_pick: tuple[str, int | None] = (gold, decider)
    if after:
        top = max(len(_version(world, r)[0]) for r in after)
        chosen = [r for r in after if len(_version(world, r)[0]) == top][-1]
        spec_pick = (_version(world, chosen)[1], chosen["no"])
    matching = [r for r in world["rules"] if _matches(world, r)]
    last_pick: tuple[str, int | None] = (
        (_version(world, matching[-1])[1], matching[-1]["no"]) if matching else (world["default"], None)
    )
    return {
        "later_more_specific_rule": [spec_pick],
        "amendment_not_yet_effective": [_first_match(world, apply_all=True)],
        "negated_condition": [_first_match(world, drop_neg=True)],
        "distractor_rule": [last_pick, _first_match(world, ignore_overrides=True)],
    }


def _fired(world: dict[str, Any]) -> tuple[list[str], list[int]]:
    """Traps whose naive reader reaches a different outcome, and the rules those readers pick."""
    gold, decider = _first_match(world)
    fired: list[str] = []
    picks: list[int] = []
    for trap, readings in _naive(world).items():
        wrong = [rule for outcome, rule in readings if outcome != gold]
        if wrong:
            fired.append(trap)
            picks.extend(r for r in wrong if r is not None and r != decider)
    return fired, picks


# --------------------------------------------------------------------------------------------
# Construction helpers
# --------------------------------------------------------------------------------------------


class _Retry(Exception):
    """The random draw cannot satisfy the requested shape; the caller starts the world again."""


class _Atoms:
    """Draws condition atoms with a chosen truth value against the world's record."""

    def __init__(self, world: dict[str, Any], theme: dict[str, Any], rng: random.Random):
        self.world, self.theme, self.rng = world, theme, rng
        self.record = world["record"]

    def fields(self) -> list[tuple[str, str]]:
        out = [("category", "category")]
        out += [("flag", f) for f in self.record["flags"]]
        out += [("number", f) for f in self.record["numbers"]]
        out += [("days", f) for f in self.record["dates"]]
        return out

    def make(
        self,
        want: bool,
        used: set[str],
        negated: bool | None = None,
        kinds: tuple[str, ...] | None = None,
        boundary_p: float = 0.15,
    ) -> dict[str, Any]:
        """An atom on an unused field that evaluates to ``want``.

        ``negated`` True forces a negated form (``not_in`` or a flag required False), False forbids
        one, None leaves it to chance.
        """
        flags = self.record["flags"]
        options = [(k, f) for k, f in self.fields() if f not in used and (kinds is None or k in kinds)]
        if negated is True:
            options = [
                (k, f) for k, f in options if k == "category" or (k == "flag" and flags[f] is (not want))
            ]
        elif negated is False:
            options = [(k, f) for k, f in options if k != "flag" or flags[f] is want]
        if not options:
            raise _Retry
        kind, field = self.rng.choice(options)
        used.add(field)
        if kind == "category":
            return self._category(want, negated)
        if kind == "flag":
            return {"kind": "flag", "field": field, "value": flags[field] if want else not flags[field]}
        if kind == "number":
            value = self.record["numbers"][field]["value"]
            return {"kind": "number", "field": field, **self._threshold(value, want, boundary_p, nice=False)}
        value = _days_since(self.world, field)
        return {"kind": "days", "field": field, **self._threshold(value, want, boundary_p, nice=True)}

    def _category(self, want: bool, negated: bool | None) -> dict[str, Any]:
        rng = self.rng
        cats = self.theme["categories"]
        cat = self.record["category"]
        op = rng.choice(["in", "in", "not_in"]) if negated is None else ("not_in" if negated else "in")
        others = [c for c in cats if c != cat]
        extra = rng.sample(others, rng.choice([1, 1, 2]))
        include = (op == "in") == want
        values = [cat, *extra[:-1]] if include else extra
        return {"kind": "category", "op": op, "values": sorted(values, key=cats.index)}

    def _threshold(self, value: int, want: bool, boundary_p: float, nice: bool) -> dict[str, Any]:
        rng = self.rng
        if value >= 1 and rng.random() < boundary_p:
            op = rng.choice([">=", "<="]) if want else rng.choice([">", "<"])
            return {"op": op, "value": value}
        for _ in range(20):
            op = rng.choice(OPS)
            above = (op in (">=", ">")) != want  # the threshold must sit above the value
            if nice:
                pool = [t for t in NICE_DAYS if (t > value if above else t < value)]
                if pool:
                    return {"op": op, "value": rng.choice(pool)}
            delta = rng.randint(1, max(1, value // 2))
            t = value + delta if above else value - delta
            step = 50 if t >= 1000 else 10 if t >= 100 else 5 if t >= 20 else 1
            rounded = round(t / step) * step
            if rounded >= 1 and (rounded > value if above else rounded < value):
                t = rounded
            if t >= 1 and _compare(value, op, t) == want:
                return {"op": op, "value": t}
        raise _Retry


def _split(total: int, rng: random.Random) -> list[int]:
    """``total`` as 2-5 positive parts (fewer when the total is tiny)."""
    k = min(rng.randint(2, 5), total)
    if k < 2:
        return [total]
    cuts = sorted(rng.sample(range(1, total), k - 1))
    return [b - a for a, b in zip([0, *cuts], [*cuts, total], strict=True)]


def _record(theme: dict[str, Any], rng: random.Random, case_date: dt.date) -> dict[str, Any]:
    names = list(theme["flags"])
    chosen = sorted(rng.sample(names, 3), key=names.index)
    flags = {k: rng.random() < 0.5 for k in chosen}
    if all(flags.values()) or not any(flags.values()):
        flags[chosen[rng.randrange(3)]] ^= True
    numbers = {}
    for key, spec in theme["numbers"].items():
        value = rng.randint(spec["lo"], spec["hi"])
        numbers[key] = {"value": value, "parts": _split(value, rng)}
    first_key, second_key = list(theme["dates"])
    first = case_date - dt.timedelta(days=rng.randint(0, 100))
    second = first - dt.timedelta(days=rng.randint(1, 60))
    digits = int(theme["id_fmt"].split("{:0")[1][0])
    return {
        "id": theme["id_fmt"].format(rng.randint(10 ** (digits - 1), 10**digits - 1)),
        "category": rng.choice(theme["categories"]),
        "flags": flags,
        "numbers": numbers,
        "dates": {first_key: first.isoformat(), second_key: second.isoformat()},
    }


def _rule(when: list[dict[str, Any]], then: str) -> dict[str, Any]:
    return {"no": 0, "when": when, "then": then, "overrides": None, "amendment": None}


WANTED = {
    "later_specific": "later_more_specific_rule",
    "amendment": "amendment_not_yet_effective",
    "negated": "negated_condition",
    "distractor": "distractor_rule",
    "override": "distractor_rule",
}

# --------------------------------------------------------------------------------------------
# Rendering helpers
# --------------------------------------------------------------------------------------------

MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _fmt_date(iso: str, style: str) -> str:
    d = dt.date.fromisoformat(iso)
    if style == "long":
        return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"
    if style == "dmy":
        return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
    if style == "slash":
        return f"{d.year}/{d.month:02d}/{d.day:02d}"
    return iso


def _fmt_num(value: int, unit: str) -> str:
    return f"${value:,}" if unit == "$" else f"{value:,} {unit}"


def _cat(c: str) -> str:
    return c.replace("_", " ")


def _either(values: list[str], word: str) -> str:
    names = [_cat(v) for v in values]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" {word} " + names[-1]


class _Surface:
    """Phrasing for one rendering; ``rng`` is the regime's, so fair and stress differ in wording."""

    def __init__(self, world: dict[str, Any], regime: Regime, rng: random.Random):
        self.world, self.regime, self.rng = world, regime, rng
        self.theme = THEMES[world["theme"]]
        self.style = rng.randrange(3)
        self.weeks = regime == "stress"

    def atom(self, atom: dict[str, Any]) -> str:
        rng, theme = self.rng, self.theme
        kind = atom["kind"]
        if kind == "category":
            if atom["op"] == "in":
                return f"the category is {_either(atom['values'], 'or')}"
            if len(atom["values"]) == 1:
                return rng.choice(["the category is not ", "the category is other than "]) + _cat(
                    atom["values"][0]
                )
            return f"the category is neither {_cat(atom['values'][0])} nor {_cat(atom['values'][1])}"
        if kind == "flag":
            positive, negative, _ = theme["flags"][atom["field"]]
            return positive if atom["value"] else negative
        op, t = atom["op"], atom["value"]
        if kind == "number":
            spec = theme["numbers"][atom["field"]]
            v = _fmt_num(t, spec["unit"])
            words = {
                ">=": [f"at least {v}", f"{v} or more"],
                ">": [f"more than {v}", f"above {v}"],
                "<=": [f"at most {v}", f"no more than {v}"],
                "<": [f"less than {v}", f"below {v}"],
            }[op]
            return f"the {spec['label']} is {rng.choice(words)}"
        since = theme["dates"][atom["field"]][0]
        amount = f"{t} days" if t != 1 else "1 day"
        if self.weeks and t % 7 == 0 and t >= 14 and rng.random() < 0.6:
            amount = f"{t // 7} weeks"
        verb = "has" if amount == "1 day" else "have"
        lead = {
            ">=": ["at least"],
            ">": ["more than"],
            "<=": ["at most", "no more than"],
            "<": ["fewer than", "less than"],
        }[op]
        return f"{rng.choice(lead)} {amount} {verb} passed since {since}"

    def conds(self, when: list[dict[str, Any]]) -> str:
        return " and ".join(self.atom(a) for a in when)

    def body(self, when: list[dict[str, Any]], then: str) -> str:
        c = self.conds(when)
        if self.style == 0:
            return f"If {c}, the outcome is `{then}`."
        if self.style == 1:
            return f"When {c}: `{then}`."
        return f"{c[0].upper()}{c[1:]} → `{then}`."

    def rule(self, rule: dict[str, Any]) -> str:
        text = self.body(rule["when"], rule["then"])
        if rule.get("overrides") is not None:
            text = f"Notwithstanding Rule {rule['overrides']}, {text[0].lower()}{text[1:]}"
        return text


class DecisionListGenerator(Generator):
    spec = FamilySpec(
        code="G09",
        name="decision_list",
        version=1,
        domain="core_skills",
        title="First-match policy precedence with overrides and dated amendments",
        skills=("rule_precedence", "condition_matching"),
        default_count=150,
    )

    # ---- sampling -----------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        pattern = PATTERNS[(index + index // 8) % 8]  # shifted per block of 8: patterns mix parities
        has_noul = index % 3 != 0
        noul_truth = index % 6 in (1, 4)  # one odd, one even: truth independent of parity
        frac = (index * PHI) % 1.0  # low-discrepancy gold position over the sorted outcomes
        for _ in range(500):
            try:
                world = self._build(rng, pattern, frac, has_noul, noul_truth)
            except _Retry:
                continue
            if world is not None:
                return world
        raise RuntimeError(f"decision_list: could not build world {index} ({pattern})")

    def _build(
        self, rng: random.Random, pattern: str, frac: float, has_noul: bool, noul_truth: bool
    ) -> dict[str, Any] | None:
        theme_key = rng.choice(sorted(THEMES))
        theme = THEMES[theme_key]
        case_date = dt.date(2026, 1, 5) + dt.timedelta(days=rng.randint(0, 340))
        outcomes = sorted(rng.sample(sorted(theme["outcomes"]), rng.randint(3, len(theme["outcomes"]))))
        gold = outcomes[int(frac * len(outcomes))]
        others = [o for o in outcomes if o != gold]
        world: dict[str, Any] = {
            "theme": theme_key,
            "case_date": case_date.isoformat(),
            "record": _record(theme, rng, case_date),
            "outcomes": outcomes,
            "default": rng.choice(outcomes),
            "rules": [],
            "ask_rule": None,
            "surface": {"seed": rng.randrange(10**9)},
        }
        atoms = _Atoms(world, theme, rng)
        neg_ok = pattern in ("negated", "combo")

        def true_atoms(n: int) -> list[dict[str, Any]]:
            used: set[str] = set()
            return [atoms.make(True, used, negated=None if neg_ok else False) for _ in range(n)]

        def filler(then: str | None = None) -> dict[str, Any]:
            """A rule that does not match (at least one false atom, never a negated false one
            outside the negation patterns, so dropping negations cannot make it match)."""
            k = rng.choice([1, 2, 2, 3])
            truths = [rng.random() < 0.5 for _ in range(k)]
            truths[rng.randrange(k)] = False
            used: set[str] = set()
            when = [atoms.make(w, used, negated=None if (w or neg_ok) else False) for w in truths]
            return _rule(when, then or rng.choice(outcomes))

        decider: dict[str, Any] | None
        if pattern == "control" and not noul_truth and rng.random() < 0.3:
            world["default"] = gold  # no rule matches; the default decides
            decider = None
        else:
            decider = _rule(true_atoms(rng.choice([2, 3] if pattern == "distractor" else [1, 2, 2, 3])), gold)

        pre: list[dict[str, Any]] = []  # listed before the decider; none may match
        post: list[dict[str, Any]] = []  # listed after the decider
        mid: list[dict[str, Any]] = []  # between an override's target and the deciding override
        links: list[tuple[dict[str, Any], dict[str, Any]]] = []  # (override, target)
        jump_target: dict[str, Any] | None = None  # target of a deciding override
        tail: list[dict[str, Any]] = []  # appended after post (late overrides)

        steps = [pattern] if decider is not None else []
        if pattern == "combo":
            steps = rng.sample(["later_specific", "amendment", "negated", "distractor"], 2)
        for step in steps:
            assert decider is not None
            if step == "later_specific":
                used = {a.get("field", "category") for a in decider["when"]}
                extra = atoms.make(True, used, negated=None if neg_ok else False)
                post.insert(rng.randint(0, len(post)), _rule([*decider["when"], extra], rng.choice(others)))
            elif step == "amendment":
                eff = (case_date + dt.timedelta(days=rng.choice([1, 1, 2, 3, 5, 9, 14, 21, 30]))).isoformat()
                if rng.random() < 0.5:
                    r = filler()
                    r["amendment"] = {
                        "effective": eff,
                        "when": true_atoms(rng.choice([1, 2])),
                        "then": rng.choice(others),
                    }
                    pre.append(r)
                else:
                    when = decider["when"] if rng.random() < 0.5 else true_atoms(rng.choice([1, 2]))
                    decider["amendment"] = {"effective": eff, "when": when, "then": rng.choice(others)}
            elif step == "negated":
                used: set[str] = set()
                when = [atoms.make(False, used, negated=True)]
                when += [atoms.make(True, used) for _ in range(rng.choice([0, 1, 1, 2]))]
                rng.shuffle(when)
                pre.append(_rule(when, rng.choice(others)))
            elif step == "distractor":
                used = set()
                when = [atoms.make(True, used, negated=False, kinds=("category",))]
                post.insert(rng.randint(0, len(post)), _rule(when, rng.choice(others)))
            elif step == "override":
                if rng.random() < 0.6:
                    # the override decides: it jumps ahead of an earlier rule that also matches
                    jump_target = _rule(true_atoms(rng.choice([1, 2])), rng.choice(others))
                    links.append((decider, jump_target))
                else:
                    # the override matches, but its target sits after the deciding rule
                    target = filler()
                    late = _rule(true_atoms(rng.choice([1, 2])), rng.choice(others))
                    post.append(target)
                    tail.append(late)
                    links.append((late, target))
            elif step == "control":
                self._benign(rng, world, decider, pre, post, tail, links, atoms, filler, gold, case_date)

        n_rules = rng.randint(3, 15)
        count = len(pre) + len(post) + len(tail) + (decider is not None) + (jump_target is not None)
        for _ in range(max(0, n_rules - count)):
            where = rng.choice(["pre", "pre", "post", "mid"] if jump_target is not None else ["pre", "post"])
            {"pre": pre, "post": post, "mid": mid}[where].append(filler())
        rng.shuffle(pre)

        listing: list[dict[str, Any]] = list(pre)
        if jump_target is not None:
            listing += [jump_target, *mid]
        if decider is not None:
            listing.append(decider)
        listing += post + tail
        if not 3 <= len(listing) <= 15:
            return None
        for no, r in enumerate(listing, start=1):
            r["no"] = no
        for override, target in links:
            if target["no"] >= override["no"] or target.get("overrides") is not None:
                return None
            override["overrides"] = target["no"]
        world["rules"] = listing

        got, deciding = _first_match(world)
        if got != gold:
            return None
        fired, picks = _fired(world)
        if pattern == "control":
            if fired:
                return None
        elif any(WANTED[s] not in fired for s in steps):
            return None
        if has_noul:
            if noul_truth:
                if deciding is None:
                    return None
                world["ask_rule"] = deciding
            else:
                candidates = sorted(set(picks)) or [r["no"] for r in listing if r["no"] != deciding]
                world["ask_rule"] = rng.choice(candidates)
        return world

    @staticmethod
    def _benign(
        rng: random.Random,
        world: dict[str, Any],
        decider: dict[str, Any] | None,
        pre: list[dict[str, Any]],
        post: list[dict[str, Any]],
        tail: list[dict[str, Any]],
        links: list[tuple[dict[str, Any], dict[str, Any]]],
        atoms: _Atoms,
        filler: Any,
        gold: str,
        case_date: dt.date,
    ) -> None:
        """Trap-shaped features under which the plain first-match reading stays right."""
        if decider is None:
            return
        kind = rng.choice(["specific_same", "amend_in_force", "amend_pending_idle", "override_idle", "none"])
        if kind == "specific_same":
            used = {a.get("field", "category") for a in decider["when"]}
            post.append(_rule([*decider["when"], atoms.make(True, used, negated=False)], gold))
        elif kind == "amend_in_force":
            # an amendment already in effect turns an earlier rule off
            eff = case_date - dt.timedelta(days=rng.choice([0, 0, 1, 4, 12, 40]))
            r = filler()
            used: set[str] = set()
            when = [atoms.make(False, used, negated=False), atoms.make(True, used, negated=False)]
            r["amendment"] = {"effective": eff.isoformat(), "when": when, "then": r["then"]}
            pre.append(r)
        elif kind == "amend_pending_idle":
            # a pending amendment to a later rule that would not match anyway
            eff = case_date + dt.timedelta(days=rng.choice([1, 6, 20]))
            r = filler()
            used = set()
            r["amendment"] = {
                "effective": eff.isoformat(),
                "when": [atoms.make(False, used, negated=False)],
                "then": rng.choice(world["outcomes"]),
            }
            post.append(r)
        elif kind == "override_idle":
            # an override whose own conditions fail
            target, idle = filler(), filler()
            post.append(target)
            tail.append(idle)
            links.append((idle, target))

    # ---- gold ---------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        outcome, deciding = _first_match(world)
        gold: dict[str, Answer] = {"result": outcome}
        if world.get("ask_rule") is not None:
            gold["decider"] = deciding == world["ask_rule"]
        return gold

    def explain(self, world: dict[str, Any]) -> str | None:
        outcome, deciding = _first_match(world)
        fired, picks = _fired(world)
        head = (
            f"Rule {deciding} is the first match in evaluation order and gives {outcome}"
            if deciding is not None
            else f"No rule matches, so the default {outcome} applies"
        )
        if not fired:
            return head + "; the plain first-match reading is right (control)."
        lure = f" (lure: Rule {picks[0]})" if picks else ""
        return f"{head}; traps: {', '.join(fired)}{lure}."

    # ---- rendering ----------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        theme = THEMES[world["theme"]]
        shared = random.Random(world["surface"]["seed"])  # identical across regimes
        org = shared.choice(theme["orgs"])
        version = f"v{shared.randint(2, 9)}.{shared.randint(0, 9)}"
        q_style = shared.randrange(3)
        noise = {k: shared.choice(v) for k, v in theme["noise"].items()}
        record = world["record"]
        rid, entity, case_label = record["id"], theme["entity"], theme["case_label"]

        surf = _Surface(world, regime, rng)
        fmt: Format = rng.choice(["prose", "json", "table", "log"])
        fair = regime == "fair"
        date_style = "iso" if fair else rng.choice(["iso", "long", "dmy", "slash"])

        precedence = rng.choice(
            [
                "Rules are checked in the order listed and the first rule whose conditions all hold "
                "decides; later rules are not consulted, even more specific ones.",
                "Work down the list: the first rule whose every condition is met sets the outcome, and "
                "nothing listed after it applies.",
                "Precedence is first match: apply the earliest rule whose conditions are all satisfied "
                "and ignore every rule after it.",
            ]
        )
        precedence += (
            " A rule that begins 'Notwithstanding Rule k' is checked immediately before Rule k."
            f" An amendment replaces its rule's conditions and outcome for any {entity} {case_label} on or"
            f" after its effective date. Day counts are calendar days from the event date to the date"
            f" the {entity} was {case_label}. If no rule applies, the outcome is `{world['default']}`."
        )

        rules = [{"no": r["no"], "text": surf.rule(r)} for r in world["rules"]]
        amendments = []
        for r in world["rules"]:
            a = r.get("amendment")
            if not a:
                continue
            text = surf.body(a["when"], a["then"])
            if r.get("overrides") is not None:
                text = f"Notwithstanding Rule {r['overrides']}, {text[0].lower()}{text[1:]}"
            item: dict[str, Any] = {
                "rule": r["no"],
                "effective": _fmt_date(a["effective"], date_style),
                "text": text,
                "iso": a["effective"],
            }
            if fair:
                gap = (dt.date.fromisoformat(world["case_date"]) - dt.date.fromisoformat(a["effective"])).days
                if gap >= 0:
                    status = f"yes (effective {gap} days before this {entity} was {case_label})"
                    if gap == 0:
                        status = f"yes (effective the same day this {entity} was {case_label})"
                else:
                    status = f"no (takes effect {-gap} days after this {entity} was {case_label})"
                item["in_effect"] = status
            amendments.append(item)
        if not fair:
            amendments.sort(key=lambda x: (x.pop("iso"), x["rule"]))  # a log runs by date
        else:
            for a in amendments:
                del a["iso"]

        facts = self._facts(world, fair, date_style, noise)
        state: str | dict[str, Any]
        title = f"{org}: {theme['doc']} ({version})"
        if fmt == "json":
            policy: dict[str, Any] = {
                "title": title,
                "precedence": precedence,
                "rules": [f"Rule {r['no']}: {r['text']}" for r in rules],
            }
            if amendments:
                policy["amendments"] = [
                    {k: v for k, v in a.items() if k != "rule"} | {"rule": f"Rule {a['rule']}"}
                    for a in amendments
                ]
            state = {"policy": policy, entity.replace(" ", "_"): {label: value for label, value in facts}}
        else:
            lines = [title, "", precedence, ""]
            if fmt == "table":
                lines += ["| Rule | Condition and outcome |", "|---|---|"]
                lines += [f"| {r['no']} | {r['text']} |" for r in rules]
            else:
                lines += [f"Rule {r['no']}. {r['text']}" for r in rules]
            if amendments:
                lines += ["", "Amendments:" if fair else "Amendment log:"]
                for a in amendments:
                    line = f"- {a['effective']}: Rule {a['rule']} is replaced by: {a['text']}"
                    if fair:
                        line += f" In effect for this {entity}: {a['in_effect']}."
                    lines.append(line)
            lines += ["", f"{entity.capitalize()} {rid}:"]
            if fmt == "table":
                lines += ["| Field | Value |", "|---|---|"] + [f"| {k} | {v} |" for k, v in facts]
            elif fmt == "log":
                clock = f"{rng.randint(7, 17):02d}:{rng.randint(0, 59):02d}"
                stamp = world["case_date"] if fair else _fmt_date(world["case_date"], date_style)
                lines += [f"[{stamp} {clock}] {rid} {k.replace(' ', '_')}={v}" for k, v in facts]
            else:
                lines += [f"- {k}: {v}" for k, v in facts]
            state = "\n".join(lines)

        result_text = [
            f"Which outcome does the policy assign to {entity} {rid}?",
            f"Applying the rules as written, what outcome should {entity} {rid} receive?",
            f"Under this policy, what is the outcome for {entity} {rid}?",
        ][q_style]
        questions: dict[str, Any] = {
            "result": {
                "type": "choice",
                "instructions": result_text,
                "criteria": {o: theme["outcomes"][o] for o in world["outcomes"]},
            }
        }
        constraints: list[dict[str, Any]] = []
        k = world.get("ask_rule")
        if k is not None:
            questions["decider"] = {
                "type": "noul",
                "instructions": f"Is Rule {k} the rule that decides the outcome for {entity} {rid}?",
                "criteria": {
                    "true": f"Rule {k} decides the outcome",
                    "false": "Another rule or the default decides",
                },
            }
            ask = world["rules"][k - 1]
            constraints.append(
                {
                    "kind": "implies",
                    "a": {"q": "decider", "is": True},
                    "b": {"q": "result", "is": _version(world, ask)[1]},
                }
            )

        fired, _ = _fired(world)
        _, deciding = _first_match(world)
        if fired:
            difficulty = 3 if len(fired) == 1 else 4
        else:
            difficulty = 1 if deciding is not None and deciding <= 2 and len(world["rules"]) <= 5 else 2
        if not fair:
            difficulty = min(5, difficulty + 1)
        tags = []
        if any(r.get("overrides") is not None for r in world["rules"]):
            tags.append("override")
        if amendments:
            tags.append("amendment")
        if deciding is None:
            tags.append("default_outcome")
        skills = [] if fair else ["date_arithmetic", "summation"]
        return Rendered(
            request={"state": state, "questions": questions},
            format=fmt,
            difficulty=difficulty,
            traps=fired,
            skills=skills,
            control=not fired,
            tags=tags,
            constraints=constraints,
        )

    @staticmethod
    def _facts(
        world: dict[str, Any], fair: bool, date_style: str, noise: dict[str, str]
    ) -> list[tuple[str, Any]]:
        theme = THEMES[world["theme"]]
        record = world["record"]
        facts: list[tuple[str, Any]] = [("category", _cat(record["category"]))]
        for key, value in record["flags"].items():
            facts.append((theme["flags"][key][2], "yes" if value else "no"))
        for key, num in record["numbers"].items():
            spec = theme["numbers"][key]
            if fair:
                facts.append((spec["label"], _fmt_num(num["value"], spec["unit"])))
            else:
                parts = ", ".join(_fmt_num(p, spec["unit"]) for p in num["parts"])
                facts.append((f"{spec['parts']} (together the {spec['label']})", parts))
        for key, iso in record["dates"].items():
            since, label = theme["dates"][key]
            if fair:
                facts.append((f"days since {since}", _days_since(world, key)))
            else:
                facts.append((label, _fmt_date(iso, date_style)))
        if not fair:
            facts.append((f"date {theme['case_label']}", _fmt_date(world["case_date"], date_style)))
        facts += list(noise.items())
        return facts


GENERATOR = DecisionListGenerator()
