"""G14 negation: polarity, attribution, modality and quantifier scope in operational reports.

A world is a report made of statements ("slots"), each about one fact (an injury, damage, a delay,
a delivery, an approval, ...) for one subject, phrased through one cue: a plain assertion or
denial, a confirmation, "ruled out", a hedge, a claim someone else made (endorsed, quoted or shown
wrong), "no longer", a past state, "failed to", "never", "without", "unless", or a negated or
exceptive quantifier over a group that contains the subject, optionally wrapped in one or two
"it is not true that ..." negations. Decoy slots make statements about a lookalike subject
(trailer 5370 next to trailer 5307) for an asked fact. Each question asks "Does the report state
that X?", which is true only when the report itself asserts X as a fact that currently holds. The
state carries only that definition, never a per-cue reading rule. The full specification is
``specs/families/negation.md``.

Construction fixes the labels first (how many questions, how many of them true), then picks a
trap pattern and builds cue forms around the fixed labels. Traps are computed per rendering from
the forms actually rendered: fair resolves nested negation (two outer negations, "did not fail
to") but keeps single negations; stress renders the world's raw form with noise.
"""

from __future__ import annotations

import random
import re
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = (
    "denial_cue",
    "not_ruled_out",
    "no_longer",
    "attribution",
    "quantifier_scope",
    "double_negative",
    "lookalike",
)
PATTERNS = (
    "control",
    "control",
    "control",
    "control",
    "denial_cue",
    "not_ruled_out",
    "no_longer",
    "attribution",
    "quantifier_scope",
    "double_negative",
    "lookalike",
    "mixed",
    "mixed",
)

# --------------------------------------------------------------------------------------------
# Cue semantics (shared by solve, the trap readers and rendering)
# --------------------------------------------------------------------------------------------

# cue -> (frame, flag). Asserted iff the resolved pair is (fact, True) or (confirmed, True).
CUES: dict[str, tuple[str, bool]] = {
    "plain_pos": ("fact", True),
    "plain_neg": ("fact", False),
    "confirmed": ("confirmed", True),
    "unconfirmed": ("confirmed", False),
    "ruled_out": ("ruled_out", True),
    "not_ruled_out": ("ruled_out", False),
    "denies": ("denial", False),
    "no_longer": ("fact", False),
    "earlier": ("past", True),
    "still": ("fact", True),
    "no_change": ("fact", True),
    "failed_to": ("fact", False),
    "did_not_fail": ("fact", True),
    "never": ("fact", False),
    "without": ("fact", False),
    "unless": ("conditional", False),
    "hedged": ("hedge", True),
    "no_report": ("claim", False),
    "reported": ("claim", True),
    "endorsed": ("fact", True),
    "overruled_claim": ("fact", False),
    "refuted_denial": ("fact", True),
    "none_of": ("fact", False),
    "all_of": ("fact", True),
    "not_all": ("open", False),
    "all_except": ("fact", False),
    "none_except": ("fact", True),
    "none_left_un": ("fact", True),
}
WRAPPABLE = ("plain_pos", "plain_neg", "confirmed", "unconfirmed", "ruled_out", "not_ruled_out")
QUANTIFIER_CUES = ("none_of", "all_of", "not_all", "all_except", "none_except", "none_left_un")
DENIAL_CUES = ("denies", "ruled_out", "failed_to", "without", "never", "no_change")
HEDGE_CUES = ("not_ruled_out", "unconfirmed", "unless", "hedged", "no_report")
LAPSED_CUES = ("no_longer", "earlier")
ATTRIBUTION_CUES = ("reported", "overruled_claim", "refuted_denial")
QUANTIFIER_TRAP_CUES = ("none_of", "not_all", "all_except", "none_except", "none_left_un")
ALL_KINDS = ("event", "state", "action")
# Which fact kinds each cue fits (fact kinds: event, state, action).
CUE_KINDS: dict[str, tuple[str, ...]] = {cue: ALL_KINDS for cue in CUES}
CUE_KINDS.update(
    {
        "ruled_out": ("event", "state"),
        "not_ruled_out": ("event", "state"),
        "no_longer": ("state",),
        "earlier": ("state",),
        "still": ("state",),
        "no_change": ("state",),
        "failed_to": ("action",),
        "did_not_fail": ("action",),
        "never": ("action",),
        "without": ("event",),
        "unless": ("state", "action"),
        "none_left_un": ("action",),
    }
)


def resolve(cue: str, wraps: int) -> tuple[str, bool]:
    """(frame, flag) after ``wraps`` outer negations; each negation flips the flag."""
    frame, flag = CUES[cue]
    if wraps % 2 == 1:
        flag = not flag
    return frame, flag


def asserted(cue: str, wraps: int) -> bool:
    return resolve(cue, wraps) in (("fact", True), ("confirmed", True))


def fair_form(cue: str, wraps: int) -> tuple[str, int]:
    """The form fair renders: two outer negations cancelled, 'did not fail to' affirmed."""
    if cue == "did_not_fail":
        return "plain_pos", 0
    if wraps == 2:
        return cue, 0
    return cue, wraps


def rendered_form(slot: dict[str, Any], regime: str) -> tuple[str, int]:
    if regime == "fair":
        return fair_form(slot["cue"], slot["wraps"])
    return slot["cue"], slot["wraps"]


def fired_traps(cue: str, wraps: int) -> list[str]:
    """Traps whose naive reader gets the question on this rendered (asked) form wrong."""
    gold = asserted(cue, wraps)
    out: list[str] = []
    if wraps == 0 and cue in DENIAL_CUES:
        out.append("denial_cue")  # keyword reader flips the cue's polarity
    if wraps == 0 and cue in HEDGE_CUES:
        out.append("not_ruled_out")  # a left-open or conditional fact read as asserted
    if wraps == 0 and cue in LAPSED_CUES:
        out.append("no_longer")  # a former state read as current
    if wraps == 0 and cue in ATTRIBUTION_CUES:
        out.append("attribution")  # takes someone else's claim at face value
    if wraps == 0 and cue in QUANTIFIER_TRAP_CUES:
        out.append("quantifier_scope")  # reads the bare quantifier word or the bare predicate
    if wraps > 0 or cue == "did_not_fail":
        any_negation_reader = False
        inner_reader = asserted(cue, 0)
        if any_negation_reader != gold or inner_reader != gold:
            out.append("double_negative")
    return out


def shape_of(cue: str, wraps: int) -> str | None:
    """The trap a form imitates, whether or not it fires."""
    if wraps > 0 or cue == "did_not_fail":
        return "double_negative"
    if cue in DENIAL_CUES:
        return "denial_cue"
    if cue in HEDGE_CUES:
        return "not_ruled_out"
    if cue in LAPSED_CUES:
        return "no_longer"
    if cue in ATTRIBUTION_CUES or cue == "endorsed":
        return "attribution"
    if cue in QUANTIFIER_CUES:
        return "quantifier_scope"
    return None


# Construction pools: (cue, wraps) by required truth.
CONTROL_FORMS = {
    True: [("plain_pos", 0), ("confirmed", 0), ("still", 0), ("all_of", 0), ("endorsed", 0)],
    False: [("plain_neg", 0)],
}
STRESS_CONTROL_FALSE = [("plain_neg", 2)]  # a cancelling double negation: shape only
TRAP_FORMS: dict[str, dict[bool, list[tuple[str, int]]]] = {
    "denial_cue": {
        True: [("no_change", 0)],
        False: [("denies", 0), ("ruled_out", 0), ("failed_to", 0), ("without", 0), ("never", 0)],
    },
    "not_ruled_out": {
        True: [],
        False: [("not_ruled_out", 0), ("unconfirmed", 0), ("unless", 0), ("hedged", 0), ("no_report", 0)],
    },
    "no_longer": {True: [], False: [("no_longer", 0), ("earlier", 0)]},
    "attribution": {True: [("refuted_denial", 0)], False: [("reported", 0), ("overruled_claim", 0)]},
    "quantifier_scope": {
        True: [("none_except", 0), ("none_left_un", 0)],
        False: [("none_of", 0), ("not_all", 0), ("all_except", 0)],
    },
    "double_negative": {
        True: [("plain_neg", 1), ("plain_pos", 2), ("unconfirmed", 1), ("confirmed", 2), ("did_not_fail", 0)],
        False: [("plain_pos", 1), ("confirmed", 1)],
    },
}
FILLER_FORMS = [(cue, 0) for cue in CUES] + [("plain_neg", 1), ("plain_pos", 1), ("ruled_out", 1)]

# --------------------------------------------------------------------------------------------
# Facts: vocabulary; solve reads only slot cues, wraps and decoy flags.
# --------------------------------------------------------------------------------------------

FACTS: dict[str, dict[str, Any]] = {
    "injury": {
        "kind": "event",
        "pairs": [
            ("the driver", "the relief driver"),
            ("the deckhand", "the deck officer"),
            ("the forklift operator", "the reach truck operator"),
            ("the conductor", "the assistant conductor"),
        ],
        "pred": "was injured",
        "npred": "was not injured",
        "pl": "were injured",
        "noun": "injury to {s}",
        "group": "the crew on shift",
        "aside": ["who had just started the shift", "who was working the east side"],
        "without": [
            "the unloading was finished without injury to {s}",
            "the shift ended without injury to {s}",
        ],
    },
    "damage": {
        "kind": "event",
        "pairs": [
            ("the pallet of glassware", "the pallet of stemware"),
            ("the reefer unit on trailer 12", "the reefer unit on trailer 21"),
            ("the crated engine", "the crated gearbox"),
            ("the cargo in bay 2", "the cargo in bay 7"),
        ],
        "pred": "was damaged",
        "npred": "was not damaged",
        "pl": "were damaged",
        "noun": "damage to {s}",
        "group": "the items unloaded today",
        "aside": ["which came in on the morning run", "which was due out tonight"],
        "without": ["{s} was unloaded without damage", "{s} reached the dock without damage"],
    },
    "spill": {
        "kind": "event",
        "pairs": [("diesel", "biodiesel"), ("hydraulic fluid", "brake fluid"), ("glycol", "methanol")],
        "pred": "was spilled",
        "npred": "was not spilled",
        "pl": "were spilled",
        "noun": "a spill of {s}",
        "group": "the fluids handled during the transfer",
        "aside": ["which was being transferred at the time", "which we had just topped up"],
        "without": [
            "the transfer was completed without spilling {s}",
            "the hose was swapped without spilling {s}",
        ],
    },
    "collision": {
        "kind": "event",
        "pairs": [
            ("the yard tractor", "the yard truck"),
            ("the shunt truck", "the shunt locomotive"),
            ("the reach stacker", "the empty-container handler"),
        ],
        "pred": "struck the canopy post",
        "npred": "did not strike the canopy post",
        "pl": "struck the canopy post",
        "noun": "contact between {s} and the canopy post",
        "group": "the vehicles working the yard",
        "aside": ["which was on its last run of the shift", "which had just been refuelled"],
        "without": [
            "{s} cleared the canopy without striking its post",
            "{s} backed in without striking the canopy post",
        ],
    },
    "delay": {
        "kind": "state",
        "pairs": [
            ("the 14:10 ferry", "the 14:40 ferry"),
            ("the northbound train", "the southbound train"),
            ("the Gaspé linehaul", "the Gatineau linehaul"),
            ("container MSKU 448812", "container MSKU 448821"),
        ],
        "pred": "is delayed",
        "npred": "is not delayed",
        "pl": "are delayed",
        "past": "was delayed",
        "future": "be delayed",
        "noun": "a delay to {s}",
        "group": "the departures on this afternoon's board",
        "aside": ["which several customers asked about", "which carries the Rimouski freight"],
        "no_longer": ["{s} is no longer delayed", "{s} has made up the lost time and is back on schedule"],
        "still": ["{s} is still delayed", "{s} remains delayed"],
        "no_change": [
            "there is no change in the delay to {s}; it is still running late",
            "nothing has changed for {s}: it remains delayed",
        ],
    },
    "hold": {
        "kind": "state",
        "pairs": [
            ("trailer 5307", "trailer 5370"),
            ("the Chicoutimi pallet load", "the Chibougamau pallet load"),
            ("lot 22-B", "lot 22-D"),
            ("the bonded shipment", "the bonded reefer shipment"),
        ],
        "pred": "is on hold",
        "npred": "is not on hold",
        "pl": "are on hold",
        "past": "was on hold",
        "future": "be put on hold",
        "noun": "a hold on {s}",
        "group": "the loads in the bonded area",
        "aside": ["which came in from Rimouski overnight", "which the night crew moved twice"],
        "no_longer": ["{s} is no longer on hold", "the hold on {s} was lifted at {t}"],
        "still": ["{s} is still on hold", "{s} remains on hold"],
        "no_change": [
            "there is no change in the hold on {s}; it remains in place",
            "nothing has changed for {s}: it remains on hold",
        ],
    },
    "closure": {
        "kind": "state",
        "pairs": [
            ("the Lévis ramp", "the Lauzon ramp"),
            ("dock 4", "dock 14"),
            ("the Rang Saint-Joseph crossing", "the Rang Saint-Jean crossing"),
            ("the north access road", "the north service road"),
        ],
        "pred": "is closed",
        "npred": "is not closed",
        "pl": "are closed",
        "past": "was closed",
        "future": "be closed tonight",
        "noun": "a closure of {s}",
        "group": "the access points on the east side",
        "aside": ["which the snowplough crews use", "which was resurfaced last month"],
        "no_longer": ["{s} is no longer closed", "{s} reopened at {t}"],
        "still": ["{s} is still closed", "{s} remains closed"],
        "no_change": [
            "there is no change in the closure of {s}; it remains closed",
            "nothing has changed at {s} since the last bulletin: it remains closed",
        ],
    },
    "outage": {
        "kind": "state",
        "pairs": [
            ("the scanner at door 3", "the scanner at door 8"),
            ("gantry crane 2", "gantry crane 3"),
            ("the weigh scale", "the axle scale"),
        ],
        "pred": "is out of service",
        "npred": "is not out of service",
        "pl": "are out of service",
        "past": "was out of service",
        "future": "be taken out of service",
        "noun": "an outage of {s}",
        "group": "the machines on the north apron",
        "aside": ["which was serviced last week", "which the night crew relies on"],
        "no_longer": ["{s} is no longer out of service", "{s} was put back into service at {t}"],
        "still": ["{s} is still out of service", "{s} remains out of service"],
        "no_change": [
            "there is no change in the outage of {s}; it is still out of service",
            "nothing has changed for {s}: it remains out of service",
        ],
    },
    "delivery": {
        "kind": "action",
        "pairs": [
            ("parcel 4471", "parcel 4417"),
            ("the Rimouski order", "the Rivière-du-Loup order"),
            ("the medical cooler", "the medical cabinet"),
            ("the pallet for Baie-Comeau", "the pallet for Baie-Saint-Paul"),
        ],
        "pred": "was delivered",
        "npred": "was not delivered",
        "pl": "were delivered",
        "future": "be delivered by {t}",
        "noun": "",
        "un": "undelivered",
        "group": "the consignments on route 12",
        "aside": ["which left the dock this morning", "which the customer has called about twice"],
        "verb": "deliver",
        "agents": ["the courier", "the driver on route 12", "the night crew"],
        "never": ["{s} was never delivered", "at no point was {s} delivered"],
    },
    "approval": {
        "kind": "action",
        "pairs": [
            ("the overtime request", "the overtime report"),
            ("the detour plan", "the detour map"),
            ("the load plan for trailer 88", "the load plan for trailer 58"),
            ("the refund claim", "the refund request"),
        ],
        "pred": "was approved",
        "npred": "was not approved",
        "pl": "were approved",
        "future": "be approved by {t}",
        "noun": "",
        "un": "unapproved",
        "group": "the items on today's approval list",
        "aside": ["which was filed this morning", "which the client has been waiting on"],
        "verb": "approve",
        "agents": ["the dispatcher", "the terminal manager", "the duty supervisor"],
        "never": ["{s} was never approved", "at no point was {s} approved"],
    },
    "signature": {
        "kind": "action",
        "pairs": [
            ("the bill of lading", "the master bill of lading"),
            ("the handover sheet", "the handover checklist"),
            ("the dangerous goods declaration", "the dangerous goods manifest"),
        ],
        "pred": "was signed",
        "npred": "was not signed",
        "pl": "were signed",
        "future": "be signed by {t}",
        "noun": "",
        "un": "unsigned",
        "group": "the documents in the handover packet",
        "aside": ["which was handed over at the gate", "which runs to three pages"],
        "verb": "sign",
        "agents": ["the operator", "the consignee", "the relief driver"],
        "never": ["{s} was never signed", "at no point was {s} signed"],
    },
    "inspection": {
        "kind": "action",
        "pairs": [
            ("the brake system", "the brake line"),
            ("the trailer seal", "the container seal"),
            ("the load restraint", "the load bar"),
            ("the coupling", "the coupling cable"),
        ],
        "pred": "was inspected",
        "npred": "was not inspected",
        "pl": "were inspected",
        "future": "be inspected by {t}",
        "noun": "",
        "un": "uninspected",
        "group": "the items on the pre-departure checklist",
        "aside": ["which was replaced last month", "which was adjusted on Monday"],
        "verb": "inspect",
        "agents": ["the yard mechanic", "the inspector", "the outbound checker"],
        "never": ["{s} was never inspected", "at no point was {s} inspected"],
    },
}


def subjects_of(fact: str) -> list[str]:
    return [s for pair in FACTS[fact]["pairs"] for s in pair]


def lookalike_of(fact: str, subject: str) -> str:
    for a, b in FACTS[fact]["pairs"]:
        if subject == a:
            return b
        if subject == b:
            return a
    raise ValueError(subject)


CONTEXTS: dict[str, dict[str, Any]] = {
    "terminal": {
        "titles": ["Shift report", "Terminal handover note", "End-of-shift summary"],
        "sites": ["Terminal Lévis-Est", "Terminal Saint-Aubin-des-Rapides", "Plateforme Lac-aux-Hérons"],
        "authors": ["M. Tremblay", "L. Gagnon", "S. Bouchard", "A. Pelletier"],
    },
    "road": {
        "titles": ["Incident report", "Road supervisor report", "Linehaul status note"],
        "sites": [
            "Autoroute 20 near Val-des-Cèdres",
            "Route 132 at Sainte-Odile-du-Fleuve",
            "Rang du Moulin",
        ],
        "authors": ["J. Côté", "N. Lavoie", "R. Fortin"],
    },
    "port": {
        "titles": ["Wharf log summary", "Port operations report", "Crossing report"],
        "sites": ["Quai de l'Anse-aux-Pins", "Port de Rivière-Bleue", "Traverse Kamouraska"],
        "authors": ["É. Gauthier", "C. Morin", "P. Ouellet"],
    },
    "rail": {
        "titles": ["Yard report", "Rail operations note", "Interchange summary"],
        "sites": ["Gare de triage Montmorency", "Embranchement Matawin", "Cour Belvédère"],
        "authors": ["D. Roy", "K. Bélanger", "F. Dubé"],
    },
}

PARTIES = [
    "the site supervisor",
    "the dispatcher",
    "the shift lead",
    "the carrier's agent",
    "the claims adjuster",
    "the night foreman",
]
CONDITIONS = [
    "the crane stays down",
    "the ferry is cancelled",
    "the weigh station flags it",
    "the consignee refuses it",
    "the storm closes the highway",
    "customs asks for more papers",
]
GOOD_CONDITIONS = [
    "the crane is back up in time",
    "the ferry sails on schedule",
    "customs releases the papers",
    "the relief driver shows up",
]
NOISE = [
    "Radio check completed at the gate.",
    "Weather: light snow, -6 °C, wind 20 km/h from the north-west.",
    "Fuel at three quarters on unit 312.",
    "Odometer on tractor 41 reads 184,220 km.",
    "Next crew change at {t}.",
    "Coffee machine in the drivers' room was refilled.",
    "Visitor badge 17 returned to the front desk.",
    "Yard lights switched on at {t}.",
    "Two empty trailers parked in row C.",
    "Seal numbers logged in the usual binder.",
]
SUBJECT_NOISE = [
    "I took photos of {s} at {t} for the file.",
    "The paperwork for {s} is filed under {ref}.",
    "{S} came up on the {t} call, about scheduling only.",
]
WRAP_PHRASES = [
    ("it is not true that ", ""),
    ("it is not the case that ", ""),
    ("it is false that ", ""),
    ("the claim that ", " is wrong"),
    ("the morning bulletin was wrong when it said that ", ""),
]
LEAD_INS = [
    "for the record, ",
    "following up on the morning call, ",
    "further to the handover, ",
    "please note that ",
]
CONNECTIVES = ["Meanwhile, ", "Separately, ", "On another note, ", "Also, "]
SUFFIXES = [" (photos in the shared folder)", " (details in the binder)"]
# Cues whose sentence is a single report-voice clause: safe to frame with a lead-in or suffix.
FRAMEABLE = (
    "plain_pos",
    "plain_neg",
    "confirmed",
    "unconfirmed",
    "ruled_out",
    "not_ruled_out",
    "still",
    "no_longer",
    "never",
    "failed_to",
    "did_not_fail",
    "without",
    "none_of",
    "all_of",
    "all_except",
    "none_except",
    "none_left_un",
)
# Cues whose sentence repeats the subject or quantifies over a group: no appositive clause.
NO_ASIDE = (*QUANTIFIER_CUES, *ATTRIBUTION_CUES, "endorsed")
DEFINITIONS = [
    "Definition: the report 'states' X only when the report itself asserts X as a fact that currently "
    "holds. Claims made by other people, hedges, conditions, denials and negations of X do not count.",
    "Note on the questions: 'stated' means the report asserts it, in its own voice, as a fact that "
    "currently holds. Claims by others, hedges, conditions, denials and negations do not count.",
]


def _cap(text: str) -> str:
    return text[0].upper() + text[1:]


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class _Retry(Exception):
    """The trap or fact assignment failed for this draw; labels stay fixed and the draw is repeated."""


class NegationGenerator(Generator):
    spec = FamilySpec(
        code="G14",
        name="negation",
        version=2,
        domain="core_skills",
        title="Negation, attribution and quantifier scope in operational reports",
        skills=("negation_scope", "modality"),
        default_count=150,
    )

    # ---- sampling -----------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        n_q = 2 + balanced_slot(name, index, 3, salt="n_questions")
        if n_q == 2:
            n_true = 1
        elif n_q == 3:
            n_true = 1 + balanced_slot(name, index, 2, salt="n_true3")
        else:
            n_true = 1 + balanced_slot(name, index, 3, salt="n_true4")
        pattern = PATTERNS[balanced_slot(name, index, len(PATTERNS), salt="pattern")]
        truths = [True] * n_true + [False] * (n_q - n_true)
        rng.shuffle(truths)  # labels fixed here; everything below is built around them
        for _ in range(200):
            try:
                return self._build(rng, pattern, truths)
            except _Retry:
                continue
        raise RuntimeError(f"negation: could not build world {index} ({pattern})")

    def _build(self, rng: random.Random, pattern: str, truths: list[bool]) -> dict[str, Any]:
        n_q = len(truths)
        forms: list[tuple[str, int] | None] = [None] * n_q
        traps_wanted: list[str] = []
        if pattern == "mixed":
            traps_wanted = rng.sample([t for t in TRAPS if t != "lookalike"], 2)
            if rng.random() < 0.3:
                traps_wanted[1] = "lookalike"
        elif pattern != "control":
            traps_wanted = [pattern]
        free = list(range(n_q))
        decoy_for: dict[int, bool] = {}  # asked index -> truth the decoy's statement must carry
        for trap in traps_wanted:
            if trap == "lookalike":
                if not free:
                    raise _Retry
                j = rng.choice(free)
                free.remove(j)
                forms[j] = rng.choice(
                    [f for f in self._control_pool(truths[j]) if f[0] not in QUANTIFIER_CUES]
                )
                decoy_for[j] = not truths[j]
                continue
            options = [j for j in free if TRAP_FORMS[trap][truths[j]]]
            if not options:
                raise _Retry
            j = rng.choice(options)
            free.remove(j)
            forms[j] = rng.choice(TRAP_FORMS[trap][truths[j]])
        for j in free:
            forms[j] = rng.choice(self._control_pool(truths[j]))
        if not decoy_for and rng.random() < 0.3:  # a lookalike statement that agrees: shape only
            options = [j for j in range(n_q) if (f := forms[j]) is not None and f[0] not in QUANTIFIER_CUES]
            if options:
                j = rng.choice(options)
                decoy_for[j] = truths[j]

        n_fill = rng.randint(1, 3)
        fillers = [rng.choice(FILLER_FORMS) for _ in range(n_fill)]
        if pattern == "control" and not any(shape_of(*f) for f in fillers):
            fillers[0] = rng.choice([f for f in FILLER_FORMS if shape_of(*f)])

        all_forms = [f for f in forms if f is not None] + fillers
        facts = self._assign_facts(rng, all_forms)
        slots: list[dict[str, Any]] = []
        for fact, (cue, wraps) in zip(facts, all_forms, strict=True):
            slots.append(
                {
                    "fact": fact,
                    "subject": rng.choice(subjects_of(fact)),
                    "cue": cue,
                    "wraps": wraps,
                    "decoy": False,
                }
            )
        ask = [s["fact"] for s in slots[:n_q]]
        for j, truth in sorted(decoy_for.items()):
            fact = slots[j]["fact"]
            kind = FACTS[fact]["kind"]
            pool = [
                f
                for f in self._control_pool(truth)
                if f[0] not in QUANTIFIER_CUES and kind in CUE_KINDS[f[0]] and asserted(*f) == truth
            ]
            cue, wraps = rng.choice(pool)
            slots.append(
                {
                    "fact": fact,
                    "subject": lookalike_of(fact, slots[j]["subject"]),
                    "cue": cue,
                    "wraps": wraps,
                    "decoy": True,
                }
            )
        order = list(range(len(slots)))
        rng.shuffle(order)  # asked, decoy and filler statements interleave in the report
        slots = [slots[i] for i in order]
        world = {
            "context": rng.choice(sorted(CONTEXTS)),
            "slots": slots,
            "ask": ask,
            "surface": {"seed": rng.randrange(10**9)},
        }
        gold = self.solve(world)
        assert [gold[q] for q in ask] == truths, (gold, truths)
        return world

    @staticmethod
    def _control_pool(truth: bool) -> list[tuple[str, int]]:
        pool = list(CONTROL_FORMS[truth])
        if not truth:
            pool += STRESS_CONTROL_FALSE
        return pool

    @staticmethod
    def _assign_facts(rng: random.Random, forms: list[tuple[str, int]]) -> list[str]:
        """A distinct fact per form, each of a kind its cue fits (tightest cues first)."""
        names = sorted(FACTS)
        order = sorted(range(len(forms)), key=lambda i: (len(CUE_KINDS[forms[i][0]]), rng.random()))
        chosen: dict[int, str] = {}
        used: set[str] = set()
        for i in order:
            kinds = CUE_KINDS[forms[i][0]]
            pool = [f for f in names if f not in used and FACTS[f]["kind"] in kinds]
            if not pool:
                raise _Retry
            fact = rng.choice(pool)
            used.add(fact)
            chosen[i] = fact
        return [chosen[i] for i in range(len(forms))]

    # ---- gold ---------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        by_fact = {s["fact"]: s for s in world["slots"] if not s.get("decoy", False)}
        gold: dict[str, Answer] = {}
        for fact in world["ask"]:
            slot = by_fact.get(fact)
            gold[fact] = slot is not None and asserted(slot["cue"], slot["wraps"])
        return gold

    def explain(self, world: dict[str, Any]) -> str | None:
        by_fact = {s["fact"]: s for s in world["slots"] if not s.get("decoy", False)}
        parts = []
        for fact in world["ask"]:
            s = by_fact[fact]
            frame, flag = resolve(s["cue"], s["wraps"])
            wraps = f" under {s['wraps']} negation(s)" if s["wraps"] else ""
            verdict = "asserted" if asserted(s["cue"], s["wraps"]) else "not asserted"
            decoys = [d for d in world["slots"] if d.get("decoy") and d["fact"] == fact]
            note = f" (decoy on {decoys[0]['subject']})" if decoys else ""
            parts.append(f"{fact} [{s['subject']}]: {s['cue']}{wraps} -> {frame}={flag}, {verdict}{note}")
        return "; ".join(parts) + "."

    # ---- rendering ----------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        fair = regime == "fair"
        shared = random.Random(world["surface"]["seed"])  # identical across regimes
        ctx = CONTEXTS[world["context"]]
        q_style = shared.randrange(2)
        definition = DEFINITIONS[shared.randrange(len(DEFINITIONS))]

        title = rng.choice(ctx["titles"])
        site = rng.choice(ctx["sites"])
        author = rng.choice(ctx["authors"])
        ref = f"R-{rng.randint(1000, 9999)}"
        fmt_key = rng.choice(["prose", "bullets", "log", "json", "table", "email"])
        narrative = fmt_key in ("prose", "email")

        sentences = [
            self._sentence(slot, *rendered_form(slot, regime), rng, narrative and i > 0)
            for i, slot in enumerate(world["slots"])
        ]
        if not fair:
            extra = [line.replace("{t}", self._clock(rng)) for line in rng.sample(NOISE, rng.randint(2, 6))]
            asked_subjects = [
                s["subject"] for s in world["slots"] if s["fact"] in world["ask"] and not s["decoy"]
            ]
            for subject in rng.sample(asked_subjects, rng.randint(1, min(2, len(asked_subjects)))):
                template = rng.choice(SUBJECT_NOISE)
                extra.append(
                    template.replace("{S}", _cap(subject))
                    .replace("{s}", subject)
                    .replace("{t}", self._clock(rng))
                    .replace("{ref}", f"{ref}-{rng.randint(2, 9)}")
                )
            for line in extra:
                sentences.insert(rng.randint(0, len(sentences)), line)
        times = sorted(self._clock(rng) for _ in sentences)

        state: str | dict[str, Any]
        fmt: Format
        if fmt_key == "json":
            fmt = "json"
            state = {
                "report": {
                    "title": title,
                    "ref": ref,
                    "site": site,
                    "filed_by": author,
                    "entries": [{"time": t, "note": s} for t, s in zip(times, sentences, strict=True)],
                },
                "definition": definition,
            }
        else:
            head = f"{title} {ref}, {site}, filed by {author}."
            if fmt_key == "prose":
                fmt = "prose"
                body = " ".join(sentences) if fair else self._run_on(sentences, rng)
                lines = [head, "", body, "", definition]
            elif fmt_key == "bullets":
                fmt = "prose"
                lines = [head, "", *[f"- {s}" for s in sentences], "", definition]
            elif fmt_key == "log":
                fmt = "log"
                tag = author.split()[-1].upper()
                lines = [
                    head,
                    "",
                    *[f"[{t}] {tag}: {s}" for t, s in zip(times, sentences, strict=True)],
                    "",
                    definition,
                ]
            elif fmt_key == "table":
                fmt = "table"
                rows = [f"| {t} | {s} |" for t, s in zip(times, sentences, strict=True)]
                lines = [head, "", "| Time | Entry |", "|---|---|", *rows, "", definition]
            else:
                fmt = "email"
                lines = [
                    f"From: {author}",
                    f"Subject: {title} {ref} ({site})",
                    "",
                    "Hello team,",
                    "",
                    " ".join(sentences) if fair else self._run_on(sentences, rng),
                    "",
                    f"Regards, {author}",
                    "",
                    definition,
                ]
            state = "\n".join(lines)

        by_fact = {s["fact"]: s for s in world["slots"] if not s["decoy"]}
        questions: dict[str, Any] = {}
        for fact in world["ask"]:
            slot = by_fact[fact]
            clause = f"{slot['subject']} {FACTS[fact]['pred']}"
            text = (
                f"Does the report state that {clause}?"
                if q_style == 0
                else f"Does the report state, as a fact, that {clause}?"
            )
            questions[fact] = {
                "type": "noul",
                "instructions": text,
                "criteria": {
                    "true": "The report itself asserts this as a fact that currently holds",
                    "false": "The report does not assert this as a fact that currently holds",
                },
            }

        fired: set[str] = set()
        shapes: set[str] = set()
        gold = self.solve(world)
        for slot in world["slots"]:
            form = rendered_form(slot, regime)
            if slot["decoy"]:
                shapes.add("lookalike")
                if asserted(*form) != gold[slot["fact"]]:
                    fired.add("lookalike")  # a reader matching the lookalike subject gets it wrong
                continue
            shape = shape_of(*form)
            if shape:
                shapes.add(shape)
            if slot["fact"] in world["ask"]:
                fired.update(fired_traps(*form))
        traps = [t for t in TRAPS if t in fired]
        control = not traps
        tags = [f"shape:{t}" for t in TRAPS if t in shapes] if control else []
        difficulty = (1 if len(world["ask"]) == 2 else 2) if control else (3 if len(traps) == 1 else 4)
        if not fair:
            difficulty = min(5, difficulty + 1)
        skills = [] if fair else ["negation_scope_nested"]
        return Rendered(
            request={"state": state, "questions": questions},
            format=fmt,
            difficulty=difficulty,
            traps=traps,
            skills=skills,
            control=control,
            tags=tags,
        )

    @staticmethod
    def _clock(rng: random.Random) -> str:
        return f"{rng.randint(5, 22):02d}:{rng.choice([0, 5, 10, 12, 18, 20, 25, 30, 35, 40, 45, 48, 50, 55]):02d}"

    @staticmethod
    def _run_on(sentences: list[str], rng: random.Random) -> str:
        """Stress prose: some neighbouring sentences joined with a semicolon."""
        out: list[str] = []
        for s in sentences:
            if out and rng.random() < 0.35 and out[-1].endswith("."):
                joined = s if s.startswith("I ") else s[0].lower() + s[1:]
                out[-1] = out[-1][:-1] + "; " + joined
            else:
                out.append(s)
        return " ".join(out)

    def _core(self, slot: dict[str, Any], cue: str, rng: random.Random) -> str:
        """The statement for one slot, lower-case start, no final full stop."""
        fact = FACTS[slot["fact"]]
        s = slot["subject"]
        if cue not in NO_ASIDE and rng.random() < 0.3:
            s = f"{s}, {rng.choice(fact['aside'])},"  # an embedded clause about the subject
        pred, npred = fact["pred"], fact["npred"]
        pos, neg = f"{s} {pred}", f"{s} {npred}"
        party = rng.choice(PARTIES)
        t = self._clock(rng)
        group = fact["group"]
        if cue == "plain_pos":
            return pos
        if cue == "plain_neg":
            return neg
        if cue == "confirmed":
            return (
                rng.choice(["it is confirmed that ", "I have confirmed that ", "we confirmed on site that "])
                + pos
            )
        if cue == "unconfirmed":
            return rng.choice(["it has not been confirmed that ", "there is no confirmation yet that "]) + pos
        if cue in ("ruled_out", "not_ruled_out"):
            noun = fact["noun"].format(s=s) if fact["noun"] else ""
            if cue == "ruled_out":
                return rng.choice(
                    [f"{noun} has been ruled out", f"we have ruled out {noun}", f"{party} ruled out {noun}"]
                )
            return rng.choice(
                [
                    f"{noun} has not been ruled out",
                    f"we have not ruled out {noun}",
                    f"{party} has not ruled out {noun}",
                ]
            )
        if cue == "denies":
            return rng.choice([f"{party} denies that {pos}", f"{party} flatly denies that {pos}"])
        if cue in ("no_longer", "still", "no_change"):
            return rng.choice(fact[cue]).format(s=s, t=t)
        if cue == "earlier":
            past = fact["past"]
            return rng.choice([f"at the start of the shift, {s} {past}", f"{s} {past} earlier this morning"])
        if cue in ("failed_to", "did_not_fail"):
            agent, verb = rng.choice(fact["agents"]), fact["verb"]
            if cue == "failed_to":
                return rng.choice(
                    [
                        f"{agent} failed to {verb} {s}",
                        f"{agent} did not manage to {verb} {s}",
                        f"{agent} tried to {verb} {s} but could not",
                    ]
                )
            return rng.choice(
                [f"{agent} did not fail to {verb} {s}", f"{agent} did not neglect to {verb} {s}"]
            )
        if cue == "never":
            return rng.choice(fact["never"]).format(s=s)
        if cue == "without":
            return rng.choice(fact["without"]).format(s=s)
        if cue == "unless":
            future = fact["future"].format(t=t)
            if fact["kind"] == "state":
                c = rng.choice(CONDITIONS)
                return rng.choice([f"{s} will {future} unless {c}", f"if {c}, {s} will {future}"])
            c = rng.choice(GOOD_CONDITIONS)
            return rng.choice(
                [f"{s} will {future}, provided {c}", f"{s} will {future} unless {rng.choice(CONDITIONS)}"]
            )
        if cue == "hedged":
            return rng.choice(
                [
                    f"it is possible that {pos}",
                    f"I suspect that {pos}, but I have not been able to check",
                    f"it looks as if {pos}, though nobody has checked yet",
                    f"there is a chance that {pos}",
                ]
            )
        if cue == "no_report":
            return rng.choice(
                [
                    f"nobody has reported that {pos}",
                    f"I have had no word that {pos}",
                    f"nothing in the log says that {pos}",
                ]
            )
        if cue == "reported":
            return rng.choice(
                [
                    f"according to {party}, {pos}",
                    f"{party} told me that {pos}; I have not checked",
                    f"{party} is convinced that {pos}",
                ]
            )
        if cue == "endorsed":
            return rng.choice(
                [
                    f"{party} reported that {pos}, and I verified it on site",
                    f"{party} told me that {pos}, and I have since checked that this is correct",
                ]
            )
        if cue == "overruled_claim":
            return rng.choice(
                [
                    f"{party} said that {pos}, which turned out to be wrong",
                    f"{party} thought that {pos}, but in fact {neg}",
                ]
            )
        if cue == "refuted_denial":
            return rng.choice(
                [
                    f"{party} insisted that {neg}, but that turned out to be wrong",
                    f"{party} told me that {neg}; that is not correct",
                ]
            )
        pl = fact["pl"]
        if cue == "none_of":
            return rng.choice(
                [f"none of {group}, {s} included, {pred}", f"not one of {group}, {s} included, {pred}"]
            )
        if cue == "all_of":
            return rng.choice(
                [f"every one of {group}, {s} included, {pred}", f"all of {group}, {s} among them, {pl}"]
            )
        if cue == "not_all":
            return rng.choice(
                [
                    f"{s} is one of {group}, not all of which {pl}",
                    f"of {group}, which include {s}, not all {pl}",
                ]
            )
        if cue == "all_except":
            return rng.choice(
                [f"all of {group} {pl} except {s}", f"every one of {group} {pred} apart from {s}"]
            )
        if cue == "none_except":
            return rng.choice(
                [f"none of {group} {pred} except {s}", f"apart from {s}, none of {group} {pred}"]
            )
        if cue == "none_left_un":
            un = fact["un"]
            return rng.choice(
                [
                    f"not one of {group}, {s} included, was left {un}",
                    f"none of {group}, {s} included, was left {un}",
                ]
            )
        raise ValueError(cue)

    def _sentence(self, slot: dict[str, Any], cue: str, wraps: int, rng: random.Random, connect: bool) -> str:
        core = self._core(slot, cue, rng)
        for _ in range(wraps):
            pre, post = rng.choice(WRAP_PHRASES)
            core = f"{pre}{core}{post}"
        lead = ""
        if cue in FRAMEABLE and rng.random() < 0.35:
            lead = rng.choice(LEAD_INS)
            if rng.random() < 0.3:
                core += rng.choice(SUFFIXES)
        if connect and lead != "please note that " and rng.random() < 0.35:
            lead = rng.choice(CONNECTIVES) + lead
        core = re.sub(r",(?=\s*[;:(]|$)", "", core)  # an appositive that closed its clause
        return _cap(lead + core) + "."


GENERATOR = NegationGenerator()
