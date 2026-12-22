"""G20 `needle`: long-context needle decisions in padded ops chatter.

A world is an operations channel log (warehouse lots, yard trailers, pallets or delivery routes)
padded with generated chatter to a target length in Clef tokens. One structured list of
**relevant events** carries every message that bears on the asked attribute of the target entity:
plain statements about the target, about three lookalike ids (lot 4417 vs 4471, 4418) and about the
target's id in another context (another site's lot 4417, or lot 4417 on an earlier date), plus
follow-ups that cite an earlier message by id only: corrections (which state a new value without
naming the entity), retractions (which withdraw the cited message, and may themselves be
retracted) and confirmations. A follow-up whose cited message is about another site or date says
so in its own text, in the past tense, so it reads as amending that record. The gold is the value of the latest assignment that is still in force
and binds, through its citation chain, to the target id in this site's log. The full specification
is ``specs/families/needle.md``.

Labels are fixed first (noul truth, or the gold's position in Clef's sorted option order) with
:func:`balanced_slot`, then the pattern (seven controls, ten trap patterns) is built around them.
The padding is generated from ``world["pad_seed"]`` so the fair and stress renderings share every
relevant message and the header, and differ only in how much chatter surrounds them. The padding
is about the needle's own topic: neutral mentions of the target and lookalike ids, the asked
attribute of other entities (also from other sites and dates), corrections and retractions of
those, and chatter about the attribute itself.
"""

from __future__ import annotations

import datetime as dt
import random
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import FAIR_MAX_TOKENS, Answer, Format, Regime
from s1bench.tokens import CLEF_MAX_TOKENS, count_clef, count_text, load_tokenizer

TRAPS = (
    "lookalike_id",
    "other_context",
    "unresolved_reference",
    "later_retraction",
    "retraction_chain",
    "misbound_reference",
    "superseded_message",
)
DEPTHS = (10, 50, 90)
OPTION_COUNTS = (3, 4, 6)  # all divide 12, so a 12-slot position draw is exactly uniform per k
STYLES: tuple[str, ...] = ("log", "messages", "table", "prose", "email")

# Seventeen patterns: seven controls (each imitating a trap shape, or plain) and ten trap patterns.
# The builders are in NeedleGenerator._build; the shape of each control is recorded as a tag.
CONTROL_SHAPES: dict[str, str | None] = {
    "ctl_plain": None,
    "ctl_lookalike": "lookalike_id",
    "ctl_context": "other_context",
    "ctl_confirm": "unresolved_reference",
    "ctl_stale_retraction": "later_retraction",
    "ctl_chain": "retraction_chain",
    "ctl_misbound": "misbound_reference",
}
TRAP_PATTERNS = (
    "lookalike",
    "context",
    "amend",
    "retract_restore",
    "chain_restore",
    "chain_amend",
    "amend_retracted",
    "misbound",
    "amend_lookalike",
    "context_amend",
)
PATTERNS: tuple[str, ...] = (*CONTROL_SHAPES, *TRAP_PATTERNS)

SHIFT_START_MIN = 6 * 60  # 06:00
SHIFT_SPAN_MIN = 15 * 60  # the log covers 06:00 to 21:00
MSG_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

# --------------------------------------------------------------------------------------------
# Vocabulary (render only; solve never reads it)
# --------------------------------------------------------------------------------------------

SITES = [
    "Entrepôt Lévis-Est",
    "Centre de tri Rimouski",
    "Plateforme Drummondville",
    "Entrepôt Saint-Hyacinthe",
    "Quai Trois-Rivières Nord",
    "Centre Beauport",
    "Entrepôt Val-Bélair",
    "Plateforme Chicoutimi",
    "Centre de distribution Granby",
    "Entrepôt Mont-Laurier",
]
CHANNELS = ["#ops-floor", "#quai-nord", "#yard-ops", "#qa-desk", "#dispatch", "#plancher", "#shift-lead"]
PEOPLE = [
    ("R. Dupont", "QA"),
    ("M. Gagnon", "receiving"),
    ("S. Tremblay", "yard"),
    ("A. Lavoie", "dispatch"),
    ("J. Côté", "shipping"),
    ("C. Pelletier", "inventory"),
    ("É. Morin", "maintenance"),
    ("L. Fortin", "shift lead"),
    ("P. Gauthier", "QA"),
    ("N. Bouchard", "yard"),
    ("V. Girard", "receiving"),
    ("K. Roy", "dispatch"),
    ("D. Bergeron", "shipping"),
    ("F. Caron", "inventory"),
]
CARRIERS = [
    "Transports Boréal",
    "Camionnage Fleurdelys",
    "Linéaire Express",
    "Trans-Laurentides Fret",
    "Groupe Routier Mauricie",
    "Messagerie Charlevoix",
    "Fret Gaspésie",
]
HUBS = {
    "lvs": "Lévis",
    "rim": "Rimouski",
    "sag": "Saguenay",
    "tro": "Trois-Rivières",
    "she": "Sherbrooke",
    "gat": "Gatineau",
    "dru": "Drummondville",
    "gby": "Granby",
    "jol": "Joliette",
    "vic": "Victoriaville",
    "sgy": "Saint-Georges",
    "mat": "Matane",
}
DRIVERS = {
    "bouchard": "Martine Bouchard",
    "gagnon": "Luc Gagnon",
    "lavoie": "Annie Lavoie",
    "cote": "Hugo Côté",
    "pelletier": "Josée Pelletier",
    "morin": "Samuel Morin",
    "fortin": "Karine Fortin",
    "gauthier": "Marc Gauthier",
    "girard": "Nadia Girard",
    "caron": "Olivier Caron",
    "leblanc": "Sophie Leblanc",
    "simard": "Éric Simard",
}

# Per theme: question wording, statement pools (plain statements of the attribute), value phrases
# for corrections (which never name the entity), neutral mentions of an id that never bear on
# either attribute, chatter about the attribute itself, and the per-site id sentence.
THEMES: dict[str, dict[str, Any]] = {
    "lot": {
        "word": "lot",
        "ctx": ("site", "date"),
        "per_site": "Lot numbers are assigned per site, so another site can have a lot with the same number.",
        "qids": {"noul": ("hold", "qa"), "choice": ("door", "dock")},
        "noul_q": (
            "As of the end of the log, is lot {id} on QA hold?",
            "Going by the whole channel log, is lot {id} currently on QA hold?",
            "At the end of this log, does lot {id} have a QA hold in force?",
        ),
        "choice_q": (
            "As of the end of the log, which door is lot {id} staged at?",
            "Going by the whole channel log, at which door is lot {id} staged now?",
            "At the end of this log, which staging door holds lot {id}?",
        ),
        "noul_true": (
            "QA placed lot {id} on hold, do not pick.",
            "Lot {id} is on QA hold pending swab results.",
            "Putting lot {id} on QA hold, label mismatch on two cases.",
            "The swab on lot {id} came back borderline, so it is on QA hold until the retest.",
            "Please keep the pickers off lot {id}; it is on QA hold.",
        ),
        "noul_false": (
            "QA cleared lot {id}; it is not on hold.",
            "Lot {id} passed QA, no hold, OK to pick.",
            "Lot {id} is released, no QA hold on it.",
            "The retest on lot {id} came back clean and it is off QA hold, pick away.",
            "Good news on lot {id}: QA released it, nothing is holding it.",
        ),
        "choice_set": (
            "Lot {id} staged at door {v}.",
            "Moving lot {id} to door {v} for the afternoon wave.",
            "Lot {id} is now sitting at door {v}.",
            "Put lot {id} on door {v}, the forklift is already there.",
            "For whoever loads next, lot {id} is staged at door {v}.",
        ),
        "amend_true": ("it is on QA hold", "the QA hold applies to it", "it should read: on hold"),
        "amend_false": (
            "it is not on hold",
            "there is no QA hold on it",
            "it should read: released, no hold",
        ),
        "amend_choice": (
            "make that door {v}",
            "it is at door {v}, not what was posted",
            "the right door is {v}",
        ),
        "past_true": ("it was on QA hold", "the QA hold did apply to it", "it was in fact on QA hold"),
        "past_false": (
            "it was not on hold",
            "there was no QA hold on it",
            "it was in fact released with no hold",
        ),
        "past_choice": ("it was staged at door {v}", "it sat at door {v}", "the right door was {v}"),
        "neutral": (
            "Lot {id} counted, {n} cases on the pallet.",
            "Lot {id} label reprinted at the pack bench.",
            "Supplier called about the paperwork for lot {id}, I said we would email it.",
            "The ASN for lot {id} shows {n} cases, the count matches.",
            "Does anyone have the COA for lot {id}? The supplier says they sent it.",
        ),
        "topic_noul": (
            "The QA hold cage is getting full, we need to clear some space.",
            "Reminder: swab results usually come back around {hh}:{mm}.",
            "QA desk is short one person until {hh}:{mm}, holds may take longer.",
            "Hold tags are out at the QA desk, grab some from receiving.",
        ),
        "topic_choice": (
            "Door {n} leveler is sticking again.",
            "Doors {n} and {m} are free for staging if anyone needs them.",
            "Please do not stage anything in front of door {n}, the plate is cracked.",
            "Door {n} light is out, maintenance knows.",
        ),
    },
    "trailer": {
        "word": "trailer",
        "ctx": ("date",),
        "per_site": None,
        "qids": {"noul": ("gate", "depart"), "choice": ("slot", "spot")},
        "noul_q": (
            "As of the end of the log, is trailer {id} cleared to depart?",
            "Going by the whole channel log, is trailer {id} currently cleared to leave the yard?",
            "At the end of this log, does trailer {id} have departure clearance?",
        ),
        "choice_q": (
            "As of the end of the log, which yard slot is trailer {id} in?",
            "Going by the whole channel log, where in the yard is trailer {id} parked now?",
            "At the end of this log, which yard slot holds trailer {id}?",
        ),
        "noul_true": (
            "Trailer {id}: seal checked, cleared to depart.",
            "Trailer {id} has its paperwork, cleared to leave.",
            "Gate: trailer {id} is cleared for departure.",
            "Bills signed for trailer {id}, so it is cleared to go whenever the driver is ready.",
            "The gate can let trailer {id} out, it is cleared.",
        ),
        "noul_false": (
            "Trailer {id} is not cleared to depart, paperwork missing.",
            "Hold trailer {id} at the gate, not cleared to leave.",
            "Trailer {id} seal mismatch, departure not cleared.",
            "Do not let trailer {id} out yet, it has no departure clearance.",
            "Trailer {id} stays put, the bills are not signed and it is not cleared.",
        ),
        "choice_set": (
            "Trailer {id} parked in yard slot {v}.",
            "Shunted trailer {id} to yard slot {v}.",
            "Trailer {id} is now in yard slot {v}.",
            "Dropped trailer {id} in slot {v}, nose to the fence.",
            "If you are looking for trailer {id}, it is in yard slot {v}.",
        ),
        "amend_true": (
            "it is cleared to depart",
            "departure clearance applies",
            "it should read: cleared to leave",
        ),
        "amend_false": (
            "it is not cleared to depart",
            "there is no departure clearance",
            "it should read: not cleared",
        ),
        "amend_choice": (
            "make that slot {v}",
            "it is in yard slot {v}, not what was posted",
            "it should say slot {v}",
        ),
        "past_true": (
            "it was cleared to depart",
            "departure clearance did apply",
            "it had clearance to leave",
        ),
        "past_false": (
            "it was not cleared to depart",
            "there was no departure clearance",
            "it did not have clearance to leave",
        ),
        "past_choice": ("it was parked in slot {v}", "it sat in yard slot {v}", "the right slot was {v}"),
        "neutral": (
            "Trailer {id} reefer reading logged at {n} percent fuel.",
            "Trailer {id} tires checked on the walk-around.",
            "Trailer {id} had its lights tested, {n} minute job.",
            "Carrier asked for the inspection sheet of trailer {id}, it is in the binder.",
            "Trailer {id} mud flap is loose, noted for the next PM.",
        ),
        "topic_noul": (
            "Gate guard changes at {hh}:{mm}, get your clearances in before that.",
            "Reminder: no trailer leaves without signed bills.",
            "The clearance printer at the gate is slow again.",
            "Departures are backing up at the gate, about {n} trucks waiting.",
        ),
        "topic_choice": (
            "Yard slot {n} has a pothole, avoid it.",
            "Slots {n} to {m} are reserved for the reefer units tonight.",
            "Yard map on the board is out of date, slot {n} is now a drop lane.",
            "Snow pile is blocking yard slot {n}.",
        ),
    },
    "pallet": {
        "word": "pallet",
        "ctx": ("site", "date"),
        "per_site": "Pallet ids are assigned per site, so another site can have a pallet with the same id.",
        "qids": {"noul": ("damage", "flag"), "choice": ("hub", "dest")},
        "noul_q": (
            "As of the end of the log, is pallet {id} flagged as damaged?",
            "Going by the whole channel log, does pallet {id} currently carry a damage flag?",
            "At the end of this log, is pallet {id} marked damaged?",
        ),
        "choice_q": (
            "As of the end of the log, which hub is pallet {id} routed to?",
            "Going by the whole channel log, what is pallet {id}'s destination hub now?",
            "At the end of this log, which destination hub is set for pallet {id}?",
        ),
        "noul_true": (
            "Pallet {id} flagged damaged, crushed corner.",
            "Damage flag on pallet {id}, wrap torn and two cases wet.",
            "Marking pallet {id} as damaged.",
            "Forks went through the bottom deck of pallet {id}, so it is flagged as damaged.",
            "Pallet {id} is damaged, the flag is in the system.",
        ),
        "noul_false": (
            "Pallet {id} inspected, not damaged, no flag.",
            "Pallet {id} is fine, no damage flag on it.",
            "No damage on pallet {id}, nothing flagged.",
            "Looked at pallet {id} under the light, it is not damaged.",
            "Pallet {id} is clean, no damage, ship it.",
        ),
        "choice_set": (
            "Pallet {id} routed to the {v} hub.",
            "Rerouting pallet {id} to {v}.",
            "Pallet {id} destination set to the {v} hub.",
            "Customer wants pallet {id} to go through {v}, routing updated.",
            "Pallet {id} goes to the {v} hub on the next linehaul.",
        ),
        "amend_true": ("it is damaged", "the damage flag applies", "it should read: damaged"),
        "amend_false": ("it is not damaged", "there is no damage flag", "it should read: undamaged, no flag"),
        "amend_choice": ("it goes to {v}", "make that the {v} hub", "the destination is {v}"),
        "past_true": ("it was damaged", "the damage flag did apply", "it was flagged damaged"),
        "past_false": (
            "it was not damaged",
            "there was no damage flag",
            "it carried no damage flag",
        ),
        "past_choice": ("it went to {v}", "it was routed to the {v} hub", "the destination was {v}"),
        "neutral": (
            "Pallet {id} weighed, {n}0 kg.",
            "Pallet {id} label scanned at station {n}.",
            "Pallet {id} has {n} cartons per the manifest.",
            "Customer asked for the tracking number of pallet {id}.",
            "Pallet {id} photo uploaded to the shipment record.",
        ),
        "topic_noul": (
            "Damage claims go to the inventory desk now, not QA.",
            "Bring any pallet with torn wrap to the inspection bay.",
            "Inspection light in bay {n} is flickering.",
            "We have {n} damage claims open this week.",
        ),
        "topic_choice": (
            "The linehaul to {hub} leaves at {hh}:{mm} tonight.",
            "{hub} hub is asking us to consolidate, fewer partial pallets please.",
            "Routing screen froze for a minute, it is back.",
            "Lane {n} is for {hub} freight only after {hh}:{mm}.",
        ),
    },
    "route": {
        "word": "route",
        "ctx": ("site", "date"),
        "per_site": "Route numbers are assigned per depot, so another site can have a route with the same number.",
        "qids": {"noul": ("cancel", "status"), "choice": ("driver", "crew")},
        "noul_q": (
            "As of the end of the log, is route {id} cancelled for today?",
            "Going by the whole channel log, is route {id} currently cancelled today?",
            "At the end of this log, is today's route {id} cancelled?",
        ),
        "choice_q": (
            "As of the end of the log, which driver is assigned to route {id}?",
            "Going by the whole channel log, who is driving route {id} today?",
            "At the end of this log, which driver has route {id}?",
        ),
        "noul_true": (
            "Route {id} is cancelled.",
            "Cancelling route {id}, customer closed.",
            "Route {id} will not run, cancelled.",
            "The only big stop on route {id} closed for inventory, so route {id} is cancelled.",
            "Pull route {id} off the board, it is cancelled.",
        ),
        "noul_false": (
            "Route {id} runs as planned, not cancelled.",
            "Route {id} is on, not cancelled.",
            "Route {id} goes out as scheduled.",
            "Customer confirmed for route {id}, so it runs, no cancellation.",
            "Route {id} is not cancelled, load it as usual.",
        ),
        "choice_set": (
            "Route {id} assigned to driver {v}.",
            "{v} takes route {id}.",
            "Route {id} now goes to {v}.",
            "Swapped the sheet around: {v} is on route {id}.",
            "Keys for route {id} go to {v}, that is the assignment.",
        ),
        "amend_true": ("it is cancelled", "it will not run", "it should read: cancelled"),
        "amend_false": ("it is not cancelled", "it runs as planned", "it should read: running"),
        "amend_choice": ("{v} is driving it", "make that {v}", "it is {v}'s run"),
        "past_true": ("it was cancelled", "it did not run", "it was called off"),
        "past_false": ("it was not cancelled", "it ran as planned", "it went out as scheduled"),
        "past_choice": ("{v} drove it", "it was {v}'s run", "{v} had it"),
        "neutral": (
            "Route {id} has {n} stops on the sheet.",
            "Route {id} manifest printed, {n} pages.",
            "Customer on route {id} asked for a delivery window.",
            "Stop {n} on route {id} has a new dock contact.",
            "Route {id} handheld needs a firmware update.",
        ),
        "topic_noul": (
            "Cancellations need the dispatcher's initials on the board.",
            "Weather service says freezing rain after {hh}:{mm}, watch for cancellations.",
            "Customer service has {n} calls about delivery windows.",
            "Remember to tell the customer when a route changes.",
        ),
        "topic_choice": (
            "{driver} is on break until {hh}:{mm}.",
            "We are short {n} drivers this afternoon.",
            "{driver} asked for a shorter route tomorrow.",
            "Driver sign-in sheet is by the cage.",
        ),
    },
}

DATE_FRAMES = (
    "From the {d} handover notes: {s}",
    "Looking back at {d} for the audit, the sheet that day said: {s}",
    "{d} recap for the weekly report: {s}",
    "About the claim from {d}, the record from that day: {s}",
)
SITE_FRAMES = (
    "Relay from {site}, their channel this morning: {s}",
    "Over at {site}: {s}",
    "The {site} shift lead passed this on about their floor: {s}",
)
PREFIXES = ("", "", "Quick update: ", "Back from the floor. ", "FYI: ", "Per the call with receiving: ")
SUFFIXES = ("", "", " Thanks.", " Ping me if that changes.", " Board updated.", " Logged in the WMS too.")
AMEND_FRAMES = (
    "Correction to {ref}: {vp}.",
    "{ref} had it wrong; {vp}.",
    "Fixing {ref}: {vp}.",
    "Re {ref}, scratch that, {vp}.",
    "Update on {ref}: {vp}.",
)
RETRACT_FRAMES = (
    "Retracting {ref}, sent in error.",
    "Please disregard {ref}, it went out before anyone checked.",
    "Ignore {ref}, wrong thread.",
    "{ref} should not have gone out, please ignore it.",
    "Withdrawing {ref}.",
)
RETRACT_RETRACTION_FRAMES = (
    "Ignore {ref}; the message it withdrew was right after all.",
    "{ref} was itself a mistake, disregard that retraction.",
    "Cancel {ref}, the original was fine.",
)
CONFIRM_FRAMES = (
    "Re {ref}: confirmed.",
    "Double-checked {ref}, that is right.",
    "{ref} stands, no change.",
    "Seconding {ref}, saw it myself.",
)
# Follow-ups whose cited message (followed through its citations) is about another site or an
# earlier date: they say so in their own text ({label}, {when}) and state values in the past tense,
# so they read as amending that record, never as news about this site today.
CTX_LABELS = {
    "date": ("the record from {d}", "the {d} entry", "the note about {d}"),
    "site": ("the relay from {site}", "the {site} relay", "the note passed on from {site}"),
}
CTX_WHEN = {"date": ("that day", "on {d}"), "site": ("on their floor", "at {site}")}
CTX_AMEND_FRAMES = (
    "Correction to {ref} ({label}): {vp} {when}.",
    "{ref}, {label}, had it wrong; {vp} {when}.",
    "Fixing {ref}, {label}: {vp} {when}.",
    "Re {ref}, {label}: going back over it, {vp} {when}.",
)
CTX_RETRACT_FRAMES = (
    "Retracting {ref} ({label}), it was quoted in error.",
    "Please disregard {ref}, {label}; that quote was wrong.",
    "{ref} ({label}) should not have gone out, please ignore it.",
    "Withdrawing {ref}, {label}; it misstated what happened {when}.",
)
CTX_RETRACT_RETRACTION_FRAMES = (
    "Ignore {ref}; {label}, which it withdrew, was right after all.",
    "{ref} was itself a mistake; {label} stood as written.",
)
CTX_CONFIRM_FRAMES = (
    "Re {ref} ({label}): confirmed, that was right {when}.",
    "Double-checked {ref}, {label}: it was accurate {when}.",
    "{ref} ({label}) stands, that is how it was {when}.",
)

FILLER = (
    "Forklift {n} battery swap done, back on the floor.",
    "Reminder: safety huddle at {hh}:{mm} by the break room.",
    "Inbound from {carrier} checked in at gate {g}, {p} pallets.",
    "Aisle {a} sweep finished, two empty totes left at the end cap.",
    "Who has the scanner tagged {t}? It is not on the charger.",
    "Cycle count for zone {z} matches, {p} locations checked.",
    "Wrap machine on line {g} jammed, cleared after {m} minutes.",
    "Cold room reads {c} C, within range.",
    "Printer at pack station {g} is out of labels.",
    "Lunch relief: {person} covering receiving until {hh}:{mm}.",
    "Pick rate this hour: {p} lines, ahead of plan.",
    "{carrier} pickup pushed to {hh}:{mm}, dispatcher called.",
    "Badge reader at the north door is beeping, ticket {t}.",
    "New hire {person} shadowing on the pack line today.",
    "Spill cleaned in aisle {a}, floor dry now.",
    "Overtime sign-up sheet is on the board until {hh}:{mm}.",
    "Can someone bring stretch wrap to station {g}?",
    "Radio channel 2 is noisy, switch to channel {g}.",
)


# --------------------------------------------------------------------------------------------
# Gold and trap readers
# --------------------------------------------------------------------------------------------


def _by_msg(world: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {e["msg"]: e for e in world["events"]}


def _binding(world: dict[str, Any], event: dict[str, Any]) -> tuple[str, str]:
    """(entity, ctx) a message is about: its own for a statement, else that of the cited message."""
    by_msg = _by_msg(world)
    while event["kind"] != "set":
        event = by_msg[event["refers_to"]]
    return event["entity"], event["ctx"]


def _withdrawn(world: dict[str, Any], mode: str) -> set[str]:
    """Message ids withdrawn by retractions. ``chain`` (correct): a message is withdrawn when a
    retraction that is itself not withdrawn cites it; ``naive``: any retraction withdraws what it
    cites; ``none``: retractions are ignored."""
    if mode == "none":
        return set()
    retractions = [e for e in world["events"] if e["kind"] == "retract"]
    if mode == "naive":
        return {e["refers_to"] for e in retractions}
    out: set[str] = set()
    for event in sorted(retractions, key=lambda e: -e["pos"]):  # latest first: citations point back
        if event["msg"] not in out:
            out.add(event["refers_to"])
    return out


def _read(
    world: dict[str, Any],
    *,
    entities: set[str] | None = None,
    any_ctx: bool = False,
    follow_ups: bool = True,
    retractions: str = "chain",
    amend_to_target: bool = False,
    first: bool = False,
) -> bool | str | None:
    """The value one reader derives (the gold reader with every default); None if no assignment."""
    ids = entities or {world["target"]}
    withdrawn = _withdrawn(world, retractions if follow_ups else "none")
    found: list[dict[str, Any]] = []
    for event in world["events"]:
        if event["kind"] not in ("set", "amend") or event["msg"] in withdrawn:
            continue
        if event["kind"] == "amend" and not follow_ups:
            continue
        if event["kind"] == "amend" and amend_to_target:
            entity, ctx = world["target"], "here"
        else:
            entity, ctx = _binding(world, event)
        if entity in ids and (any_ctx or ctx == "here"):
            found.append(event)
    if not found:
        return None
    found.sort(key=lambda e: e["pos"])
    return (found[0] if first else found[-1])["value"]


def _gold_value(world: dict[str, Any]) -> bool | str:
    value = _read(world)
    if value is None:
        raise ValueError("needle world has no assignment in force for the target")
    return value


def _traps(world: dict[str, Any]) -> dict[str, bool]:
    """Which naive readers (one per trap, see the spec) answer differently from the gold."""
    gold = _gold_value(world)
    readers: dict[str, bool | str | None] = {
        "lookalike_id": _read(world, entities={world["target"], *world["lookalikes"]}),
        "other_context": _read(world, any_ctx=True),
        "unresolved_reference": _read(world, follow_ups=False),
        "later_retraction": _read(world, retractions="none"),
        "retraction_chain": _read(world, retractions="naive"),
        "misbound_reference": _read(world, amend_to_target=True),
        "superseded_message": _read(world, first=True),
    }
    return {trap: readers[trap] != gold for trap in TRAPS}


# --------------------------------------------------------------------------------------------
# Ids
# --------------------------------------------------------------------------------------------


def _digits(entity_id: str) -> str:
    return "".join(ch for ch in entity_id if ch.isdigit())


def _similar(a: str, b: str) -> bool:
    """Same digits in another order, or one digit changed: too close to pass as unrelated."""
    da, db = _digits(a), _digits(b)
    if len(da) != len(db):
        return False
    return sorted(da) == sorted(db) or sum(x != y for x, y in zip(da, db, strict=True)) <= 1


def _format_id(theme: str, digits: str) -> str:
    if theme == "trailer":
        return f"TR-{digits}"
    if theme == "pallet":
        return f"P-{digits}"
    return digits


def _id_digits(theme: str, rng: random.Random) -> str:
    n = {"lot": 4, "trailer": 4, "pallet": 5, "route": 3}[theme]
    while True:
        digits = str(rng.randint(10 ** (n - 1), 10**n - 1))
        if len(set(digits)) >= 3:  # room for transposed lookalikes
            return digits


def _lookalikes(digits: str, rng: random.Random) -> list[str]:
    """Three lookalike digit strings: an adjacent transposition, then two more variants (other
    transpositions or one-digit changes)."""
    n = len(digits)
    swaps = []
    for i in range(n - 1):
        if digits[i] != digits[i + 1]:
            swaps.append(digits[:i] + digits[i + 1] + digits[i] + digits[i + 2 :])
    swaps = [s for s in swaps if s[0] != "0"]
    first = rng.choice(sorted(set(swaps)))
    others: set[str] = set(swaps) - {first}
    for i in range(1, n):
        for d in "0123456789":
            if d != digits[i]:
                others.add(digits[:i] + d + digits[i + 1 :])
    others -= {digits, first}
    rest = rng.sample(sorted(others), 2)
    return [first, *rest]


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class NeedleGenerator(Generator):
    spec = FamilySpec(
        code="G20",
        name="needle",
        version=3,
        domain="core_skills",
        title="Long-context needle decisions with lookalike ids, cited corrections and retraction chains",
        skills=("long_context_retrieval", "entity_binding"),
        default_count=150,
    )

    # ---- sampling -----------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        kind = "noul" if balanced_slot(name, index, 2, salt="kind") == 0 else "choice"
        pattern = PATTERNS[balanced_slot(name, index, len(PATTERNS), salt="pattern")]
        depth = DEPTHS[balanced_slot(name, index, len(DEPTHS), salt="depth")]
        theme_name = rng.choice(sorted(THEMES))
        theme = THEMES[theme_name]

        digits = _id_digits(theme_name, rng)
        target = _format_id(theme_name, digits)
        lookalikes = [_format_id(theme_name, d) for d in _lookalikes(digits, rng)]

        options: dict[str, str] | None
        if kind == "noul":
            gold: bool | str = balanced_slot(name, index, 2, salt="truth") == 0
            values: list[bool | str] = [True, False]
            options = None
        else:
            k = OPTION_COUNTS[balanced_slot(name, index, len(OPTION_COUNTS), salt="k")]
            options = self._options(theme_name, k, rng)
            ids = sorted(options)
            position = balanced_slot(name, index, 12, salt="position") * k // 12
            gold = ids[position]
            values = list(ids)

        ctx_kind = rng.choice(theme["ctx"])
        events = self._build(pattern, gold, values, target, lookalikes, ctx_kind, depth, rng)

        base_date = dt.date(2026, rng.randint(1, 12), rng.randint(1, 28))
        site = rng.choice(SITES)
        world: dict[str, Any] = {
            "theme": theme_name,
            "site": site,
            "other_site": rng.choice([s for s in SITES if s != site]),
            "channel": rng.choice(CHANNELS),
            "date": base_date.isoformat(),
            "other_date": (base_date - dt.timedelta(days=rng.randint(1, 9))).isoformat(),
            "kind": kind,
            "qid": rng.choice(theme["qids"][kind]),
            "q_style": rng.randrange(3),
            "target": target,
            "lookalikes": lookalikes,
            "options": options,
            "depth": depth,
            "pattern": pattern,
            "events": events,
            "style": rng.choice(STYLES),
            "tokens": {"fair": rng.randint(2500, 7000), "stress": rng.randint(8500, 15000)},
            "pad_seed": rng.randrange(2**31),
            "templates": {e["msg"]: rng.randrange(10**6) for e in events},
            "authors": {e["msg"]: rng.randrange(len(PEOPLE)) for e in events},
        }
        if _gold_value(world) != gold:
            raise AssertionError(f"needle: pattern {pattern} built the wrong gold")
        if (pattern in CONTROL_SHAPES) == any(_traps(world).values()):
            raise AssertionError(f"needle: pattern {pattern} fires the wrong traps")
        return world

    def _build(
        self,
        pattern: str,
        gold: bool | str,
        values: list[bool | str],
        target: str,
        lookalikes: list[str],
        ctx_kind: str,
        depth: int,
        rng: random.Random,
    ) -> list[dict[str, Any]]:
        """The relevant events of one pattern, positioned around the needle at ``depth``."""
        others = [v for v in values if v != gold]
        used: set[str] = set()

        def msg_id() -> str:
            while True:
                mid = "M-" + "".join(rng.choice(MSG_ALPHABET) for _ in range(4))
                if mid not in used:
                    used.add(mid)
                    return mid

        def st(entity: str, value: bool | str, role: str, ctx: str = "here") -> dict[str, Any]:
            return {
                "msg": msg_id(),
                "kind": "set",
                "entity": entity,
                "ctx": ctx,
                "value": value,
                "refers_to": None,
                "role": role,
            }

        def fu(
            kind: str, cited: dict[str, Any], role: str, value: bool | str | None = None
        ) -> dict[str, Any]:
            return {
                "msg": msg_id(),
                "kind": kind,
                "entity": None,
                "ctx": None,
                "value": value,
                "refers_to": cited["msg"],
                "role": role,
            }

        def other() -> bool | str:
            return rng.choice(others)

        def anyv() -> bool | str:
            return rng.choice(values)

        look = lookalikes[0] if rng.random() < 0.5 else rng.choice(lookalikes)
        pre: list[dict[str, Any]] = []
        post: list[dict[str, Any]] = []
        if pattern == "ctl_plain":
            needle = st(target, gold, "needle")
        elif pattern == "ctl_lookalike":
            needle = st(target, gold, "needle")
            post = [st(look, gold, "lookalike")]
        elif pattern == "ctl_context":
            needle = st(target, gold, "needle")
            post = [st(target, gold, "context", ctx_kind)]
        elif pattern == "ctl_confirm":
            needle = st(target, gold, "needle")
            post = [fu("confirm", needle, "confirm")]
        elif pattern == "ctl_stale_retraction":
            early = st(target, anyv(), "earlier")
            needle = st(target, gold, "needle")
            pre = [early]
            post = [fu("retract", early, "retraction")]
        elif pattern == "ctl_chain":
            early = st(target, gold, "earlier")
            needle = st(target, gold, "needle")
            r1 = fu("retract", needle, "retraction")
            pre = [early]
            post = [r1, fu("retract", r1, "retraction")]
        elif pattern == "ctl_misbound":
            needle = st(target, gold, "needle")
            near = st(look, anyv(), "lookalike")
            post = [near, fu("amend", near, "correction", gold)]
        elif pattern == "lookalike":
            needle = st(target, gold, "needle")
            post = [st(look, other(), "lookalike")]
            if rng.random() < 0.5:
                second = rng.choice([x for x in lookalikes if x != look])
                post.insert(0, st(second, anyv(), "lookalike"))
        elif pattern == "context":
            needle = st(target, gold, "needle")
            post = [st(target, other(), "context", ctx_kind)]
        elif pattern == "amend":
            needle = st(target, other(), "needle")
            post = [fu("amend", needle, "correction", gold)]
            if len(others) > 1 and rng.random() < 0.5:  # a correction of the correction
                mid = fu(
                    "amend", needle, "correction", rng.choice([v for v in others if v != needle["value"]])
                )
                post = [mid, fu("amend", mid, "correction", gold)]
        elif pattern == "retract_restore":
            early = st(target, gold, "earlier")
            needle = st(target, other(), "needle")
            pre = [early]
            post = [fu("retract", needle, "retraction")]
        elif pattern == "chain_restore":
            early = st(target, other(), "earlier")
            needle = st(target, gold, "needle")
            r1 = fu("retract", needle, "retraction")
            pre = [early]
            post = [r1, fu("retract", r1, "retraction")]
        elif pattern == "chain_amend":
            needle = st(target, other(), "needle")
            fix = fu("amend", needle, "correction", gold)
            r1 = fu("retract", fix, "retraction")
            post = [fix, r1, fu("retract", r1, "retraction")]
        elif pattern == "amend_retracted":
            needle = st(target, gold, "needle")
            fix = fu("amend", needle, "correction", other())
            post = [fix, fu("retract", fix, "retraction")]
        elif pattern == "misbound":
            needle = st(target, gold, "needle")
            near = st(look, anyv(), "lookalike")
            post = [near, fu("amend", near, "correction", other())]
        elif pattern == "amend_lookalike":
            needle = st(target, other(), "needle")
            post = [fu("amend", needle, "correction", gold), st(look, other(), "lookalike")]
        elif pattern == "context_amend":
            needle = st(target, gold, "needle")
            ctx = st(target, anyv(), "context", ctx_kind)
            post = [ctx, fu("amend", ctx, "correction", other())]
        else:  # pragma: no cover - PATTERNS is closed
            raise ValueError(pattern)

        # Near-identical candidates before the needle: lookalike statements and, sometimes, the
        # target id in the other context. They come before every target statement that matters
        # in a control, so they never make a control's trap fire.
        # At 10% depth there is room for only one, or the needle drifts late in a short fair state.
        if depth == 10:
            extras = [
                rng.choice(
                    [st(rng.choice(lookalikes), anyv(), "lookalike"), st(target, anyv(), "context", ctx_kind)]
                )
            ]
        else:
            extras = [st(rng.choice(lookalikes), anyv(), "lookalike") for _ in range(rng.randint(1, 2))]
            if rng.random() < 0.5:
                extras.append(st(target, anyv(), "context", ctx_kind))

        needle_pos = depth * 10
        n_pre = len(pre) + len(extras)
        pre_slots = sorted(rng.sample(range(max(10, needle_pos - 450), needle_pos - 14, 3), n_pre))
        extra_at = set(rng.sample(range(n_pre), len(extras)))
        pre_iter, extra_iter = iter(pre), iter(extras)
        events: list[dict[str, Any]] = []
        for i, pos in enumerate(pre_slots):
            event = next(extra_iter) if i in extra_at else next(pre_iter)
            events.append({**event, "pos": pos})
        events.append({**needle, "pos": needle_pos})
        post_slots = sorted(rng.sample(range(needle_pos + 15, min(996, needle_pos + 460), 3), len(post)))
        events.extend({**event, "pos": pos} for event, pos in zip(post, post_slots, strict=True))
        keys = ("msg", "pos", "kind", "entity", "ctx", "value", "refers_to", "role")
        return [{k: e[k] for k in keys} for e in sorted(events, key=lambda e: e["pos"])]

    def _options(self, theme: str, k: int, rng: random.Random) -> dict[str, str]:
        if theme == "lot":
            return {f"d{n:02d}": f"Door {n}" for n in rng.sample(range(1, 31), k)}
        if theme == "trailer":
            return {f"y{n:02d}": f"Yard slot {n}" for n in rng.sample(range(1, 61), k)}
        if theme == "pallet":
            return {code: f"{HUBS[code]} hub" for code in rng.sample(sorted(HUBS), k)}
        return {code: DRIVERS[code] for code in rng.sample(sorted(DRIVERS), k)}

    # ---- gold ---------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return {world["qid"]: _gold_value(world)}

    def explain(self, world: dict[str, Any]) -> str | None:
        withdrawn = _withdrawn(world, "chain")
        decisive = [
            e
            for e in world["events"]
            if e["kind"] in ("set", "amend")
            and e["msg"] not in withdrawn
            and _binding(world, e) == (world["target"], "here")
        ]
        last = max(decisive, key=lambda e: e["pos"])
        fired = [t for t, on in _traps(world).items() if on]
        return (
            f"{world['theme']} {world['target']} ({world['pattern']}): the latest assignment in force "
            f"is {last['kind']} {last['msg']} at {last['pos'] / 10:g}% depth (needle at "
            f"{world['depth']}%), value {last['value']!r}; withdrawn: {', '.join(sorted(withdrawn)) or 'none'}; "
            f"traps: {', '.join(fired) or 'none (control)'}"
        )

    # ---- rendering ----------------------------------------------------------------------

    def _value_text(self, world: dict[str, Any], value: bool | str) -> str:
        if world["kind"] == "noul" or world["options"] is None:
            return str(value)
        if world["theme"] in ("lot", "trailer"):
            return str(int(str(value)[1:]))
        if world["theme"] == "pallet":
            return HUBS[str(value)]
        return DRIVERS[str(value)]

    @staticmethod
    def _plain(theme_name: str, kind: str, entity: str, value_text: str | bool, pick: random.Random) -> str:
        """A plain statement of the asked attribute; ``value_text`` is a bool for noul worlds."""
        theme = THEMES[theme_name]
        if kind == "noul":
            pool = theme["noul_true"] if value_text is True else theme["noul_false"]
            return pick.choice(pool).format(id=entity)
        return pick.choice(theme["choice_set"]).format(id=entity, v=value_text)

    @staticmethod
    def _wrap(statement: str, pick: random.Random) -> str:
        return pick.choice(PREFIXES) + statement + pick.choice(SUFFIXES)

    @staticmethod
    def _framed(ctx: str, statement: str, date: str, site: str, pick: random.Random) -> str:
        if ctx == "date":
            return pick.choice(DATE_FRAMES).format(d=date, s=statement)
        return pick.choice(SITE_FRAMES).format(site=site, s=statement)

    @staticmethod
    def _amend_phrase(
        theme_name: str, kind: str, value_text: str | bool, pick: random.Random, past: bool = False
    ) -> str:
        """The value phrase of a correction; ``past`` for one about another site or date."""
        theme = THEMES[theme_name]
        tense = "past" if past else "amend"
        if kind == "noul":
            pool = theme[f"{tense}_true"] if value_text is True else theme[f"{tense}_false"]
            return pick.choice(pool)
        return pick.choice(theme[f"{tense}_choice"]).format(v=value_text)

    @staticmethod
    def _follow_up(
        kind: str,
        ref: str,
        cites_retraction: bool,
        vp: str,
        pick: random.Random,
        ctx: str = "here",
        date: str = "",
        site: str = "",
    ) -> str:
        """A follow-up citing ``ref``; ``ctx`` is the context the cited message binds to. One about
        another site or date names that site or date and (``vp``) uses the past tense."""
        if ctx == "here":
            if kind == "amend":
                return pick.choice(AMEND_FRAMES).format(ref=ref, vp=vp)
            if kind == "confirm":
                return pick.choice(CONFIRM_FRAMES).format(ref=ref)
            pool = RETRACT_FRAMES + RETRACT_RETRACTION_FRAMES if cites_retraction else RETRACT_FRAMES
            return pick.choice(pool).format(ref=ref)
        label = pick.choice(CTX_LABELS[ctx]).format(d=date, site=site)
        when = pick.choice(CTX_WHEN[ctx]).format(d=date, site=site)
        if kind == "amend":
            frames = CTX_AMEND_FRAMES
        elif kind == "confirm":
            frames = CTX_CONFIRM_FRAMES
        elif cites_retraction:
            frames = CTX_RETRACT_FRAMES + CTX_RETRACT_RETRACTION_FRAMES
        else:
            frames = CTX_RETRACT_FRAMES
        return pick.choice(frames).format(ref=ref, label=label, when=when, vp=vp)

    def _event_text(self, world: dict[str, Any], event: dict[str, Any]) -> str:
        pick = random.Random(world["templates"][event["msg"]])
        theme, kind = world["theme"], world["kind"]
        value = event["value"]
        vt: str | bool = (
            value if kind == "noul" else (self._value_text(world, value) if value is not None else "")
        )
        if event["kind"] == "set":
            statement = self._plain(theme, kind, event["entity"], vt, pick)
            if event["ctx"] == "here":
                return self._wrap(statement, pick)
            return self._framed(event["ctx"], statement, world["other_date"], world["other_site"], pick)
        cited = _by_msg(world)[event["refers_to"]]
        ctx = _binding(world, event)[1]
        past = ctx != "here"
        vp = self._amend_phrase(theme, kind, vt, pick, past) if event["kind"] == "amend" else ""
        return self._follow_up(
            event["kind"],
            event["refers_to"],
            cited["kind"] == "retract",
            vp,
            pick,
            ctx,
            world["other_date"],
            world["other_site"],
        )

    def _policy(self, world: dict[str, Any]) -> str:
        per_site = THEMES[world["theme"]]["per_site"]
        text = "Messages are oldest first. Each has an id (M-xxxx); a reply that cites an id refers to that message."
        return f"{text} {per_site}" if per_site else text

    def _question(self, world: dict[str, Any]) -> dict[str, Any]:
        theme = THEMES[world["theme"]]
        if world["kind"] == "noul":
            text = theme["noul_q"][world["q_style"]].format(id=world["target"])
            return {"type": "noul", "instructions": text}
        text = theme["choice_q"][world["q_style"]].format(id=world["target"])
        return {"type": "choice", "instructions": text, "criteria": dict(world["options"])}

    # ---- padding ------------------------------------------------------------------------

    def _filler_value(self, world: dict[str, Any], prng: random.Random) -> str | bool:
        if world["kind"] == "noul":
            return prng.random() < 0.5
        if world["theme"] == "lot":
            return str(prng.randint(1, 30))
        if world["theme"] == "trailer":
            return str(prng.randint(1, 60))
        if world["theme"] == "pallet":
            return HUBS[prng.choice(sorted(HUBS))]
        return DRIVERS[prng.choice(sorted(DRIVERS))]

    def _filler(
        self,
        world: dict[str, Any],
        prng: random.Random,
        cites: dict[str, list[str]],
        ctx_of: dict[str, str],
    ) -> tuple[str, str, str]:
        """One filler text, its citable class (``set``, ``retract`` or ``""``) and the context it
        binds to (``ctx_of`` maps each citable filler message to its own)."""
        theme_name, kind = world["theme"], world["kind"]
        theme = THEMES[theme_name]
        n = prng.randint(2, 40)
        roll = prng.random()
        date, site = world["other_date"], world["other_site"]
        if roll < 0.08:  # the target id, never with either attribute
            return prng.choice(theme["neutral"]).format(id=world["target"], n=n), "", "here"
        if roll < 0.18:  # a lookalike id, never with either attribute
            return prng.choice(theme["neutral"]).format(id=prng.choice(world["lookalikes"]), n=n), "", "here"
        if roll < 0.42:  # the asked attribute of an unrelated entity, here or in another context
            entity = self._other_id(world, prng)
            statement = self._plain(theme_name, kind, entity, self._filler_value(world, prng), prng)
            if prng.random() < 0.8:
                return self._wrap(statement, prng), "set", "here"
            ctx = prng.choice(theme["ctx"])
            return self._framed(ctx, statement, date, site, prng), "set", ctx
        if roll < 0.52 and cites["set"]:  # follow-ups about those unrelated entities
            sub = prng.random()
            if sub < 0.45:
                ref = prng.choice(cites["set"][-30:])
                ctx = ctx_of[ref]
                value = self._filler_value(world, prng)
                vp = self._amend_phrase(theme_name, kind, value, prng, ctx != "here")
                return self._follow_up("amend", ref, False, vp, prng, ctx, date, site), "", ctx
            if sub < 0.65:
                ref = prng.choice(cites["set"][-30:])
                ctx = ctx_of[ref]
                return self._follow_up("confirm", ref, False, "", prng, ctx, date, site), "", ctx
            if sub < 0.85 or not cites["retract"]:
                ref = prng.choice(cites["set"][-30:])
                ctx = ctx_of[ref]
                return self._follow_up("retract", ref, False, "", prng, ctx, date, site), "retract", ctx
            ref = prng.choice(cites["retract"][-10:])
            ctx = ctx_of[ref]
            return self._follow_up("retract", ref, True, "", prng, ctx, date, site), "", ctx
        if roll < 0.64:  # chatter about the attribute itself
            pool = theme["topic_noul"] if kind == "noul" else theme["topic_choice"]
            m = n + prng.randint(1, 9)
            return (
                prng.choice(pool).format(
                    n=n,
                    m=m,
                    hh=f"{prng.randint(7, 20):02d}",
                    mm=prng.choice(["00", "15", "30", "45"]),
                    hub=HUBS[prng.choice(sorted(HUBS))],
                    driver=DRIVERS[prng.choice(sorted(DRIVERS))],
                ),
                "",
                "here",
            )
        return (
            prng.choice(FILLER).format(
                n=prng.randint(1, 24),
                hh=f"{prng.randint(7, 20):02d}",
                mm=prng.choice(["00", "15", "30", "45"]),
                carrier=prng.choice(CARRIERS),
                g=prng.randint(1, 18),
                p=prng.randint(6, 240),
                a=prng.randint(1, 40),
                t=prng.randint(1000, 9999),
                z=prng.choice("ABCDEFGH"),
                m=prng.randint(2, 25),
                c=prng.randint(1, 4),
                person=prng.choice(PEOPLE)[0],
            ),
            "",
            "here",
        )

    def _other_id(self, world: dict[str, Any], prng: random.Random) -> str:
        n = len(_digits(world["target"]))
        while True:
            digits = str(prng.randint(10 ** (n - 1), 10**n - 1))
            candidate = _format_id(world["theme"], digits)
            if not any(_similar(candidate, x) for x in (world["target"], *world["lookalikes"])):
                return candidate

    def _padding(self, world: dict[str, Any], budget: int) -> list[tuple[str, str, str, int]]:
        """Filler messages (id, author, text, tokens) from the world's pad seed, until ``budget``
        tokens. The sequence is a pure function of the seed, so a shorter budget gives a prefix.
        Filler follow-ups cite only earlier filler messages."""
        prng = random.Random(f"needle-pad:{world['pad_seed']}")
        tokenizer = load_tokenizer()
        reserved = {e["msg"] for e in world["events"]}
        cites: dict[str, list[str]] = {"set": [], "retract": []}
        ctx_of: dict[str, str] = {}
        out: list[tuple[str, str, str, int]] = []
        total = 0
        while total < budget:
            batch: list[tuple[str, str, str]] = []
            for _ in range(40):
                while True:
                    mid = "M-" + "".join(prng.choice(MSG_ALPHABET) for _ in range(4))
                    if mid not in reserved:
                        reserved.add(mid)
                        break
                person, team = prng.choice(PEOPLE)
                text, citable, ctx = self._filler(world, prng, cites, ctx_of)
                if citable:
                    cites[citable].append(mid)
                    ctx_of[mid] = ctx
                batch.append((mid, f"{person} ({team})", text))
            lines = [self._line(world["style"], "00:00", m, a, t) for m, a, t in batch]
            encodings = tokenizer.encode_batch(lines, add_special_tokens=False)
            for (mid, author, text), enc in zip(batch, encodings, strict=True):
                if total >= budget:
                    break
                n = len(enc.ids) + 1
                out.append((mid, author, text, n))
                total += n
        return out

    @staticmethod
    def _line(style: str, at: str, mid: str, author: str, text: str) -> str:
        if style == "log":
            return f"{at} [{mid}] {author}: {text}"
        if style == "table":
            return f"| {mid} | {at} | {author} | {text} |"
        if style == "prose":
            return f"At {at}, {author} wrote ({mid}): {text}"
        if style == "email":
            return f"Message-ID: {mid}\nFrom: {author}\nSent: {at}\n{text}"
        return f'{{"at":"{at}","from":"{author}","id":"{mid}","text":"{text}"}}'

    def _layout(
        self, world: dict[str, Any], fillers: list[tuple[str, str, str, int]]
    ) -> list[dict[str, str]]:
        """Interleave fillers and relevant events so each event sits at its depth share of the
        state's tokens (header and relevant events included); times run from 06:00 to 21:00 by
        that share."""
        before, after = self._header_tokens(world)
        events = sorted(world["events"], key=lambda e: e["pos"])
        texts = {e["msg"]: self._event_text(world, e) for e in events}
        sizes = {
            e["msg"]: count_text(
                self._line(world["style"], "00:00", e["msg"], "A. Bcde (team)", texts[e["msg"]])
            )
            + 1
            for e in events
        }
        total = before + sum(f[3] for f in fillers) + sum(sizes.values()) + after
        messages: list[dict[str, str]] = []
        cumulative = 0
        e_index = 0

        def clock(share: float) -> str:
            seconds = round((SHIFT_START_MIN + share * SHIFT_SPAN_MIN) * 60)
            return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"

        def add_events(upto: float) -> None:
            nonlocal e_index, cumulative
            while e_index < len(events) and events[e_index]["pos"] / 1000 <= upto:
                event = events[e_index]
                person, team = PEOPLE[world["authors"][event["msg"]]]
                messages.append(
                    {
                        "at": clock(event["pos"] / 1000),
                        "id": event["msg"],
                        "from": f"{person} ({team})",
                        "text": texts[event["msg"]],
                    }
                )
                cumulative += sizes[event["msg"]]
                e_index += 1

        for mid, author, text, n in fillers:
            share = (before + cumulative) / total
            add_events(share)
            messages.append({"at": clock(share), "id": mid, "from": author, "text": text})
            cumulative += n
        add_events(1.0)
        return messages

    def _header_tokens(self, world: dict[str, Any]) -> tuple[int, int]:
        """Clef tokens of the state outside the messages: (before them, after them)."""
        empty = self._state(world, [])
        if isinstance(empty, str):
            return count_text(empty), 0
        return count_text(empty["about"]) + 4, count_text(empty["policy"]) + 4

    def _state(self, world: dict[str, Any], messages: list[dict[str, str]]) -> Any:
        style = world["style"]
        policy = self._policy(world)
        about = f"{world['channel']} channel export, {world['site']}, {world['date']}, 06:00 to 21:00."
        if style == "messages":
            return {"about": about, "policy": policy, "messages": messages}
        if style == "log":
            head = f"{about}\n{policy}\n\n"
            body = "\n".join(self._line("log", m["at"], m["id"], m["from"], m["text"]) for m in messages)
            return head + body
        if style == "table":
            head = f"{about}\n{policy}\n\n| id | time | from | message |\n|---|---|---|---|\n"
            body = "\n".join(
                self._line("table", m["at"][:5], m["id"], m["from"], m["text"]) for m in messages
            )
            return head + body
        if style == "email":
            head = f"Mail archive of the {about}\n{policy}\n\n"
            body = "\n\n".join(
                self._line("email", m["at"][:5], m["id"], m["from"], m["text"]) for m in messages
            )
            return head + body
        head = f"Shift digest: {about}\n{policy}\n\n"
        body = "\n\n".join(self._line("prose", m["at"][:5], m["id"], m["from"], m["text"]) for m in messages)
        return head + body

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        question = self._question(world)
        cap = FAIR_MAX_TOKENS if regime == "fair" else CLEF_MAX_TOKENS - 64
        budget = int(world["tokens"]["fair" if regime == "fair" else "stress"])
        fillers = self._padding(world, budget)
        while True:
            request = {
                "state": self._state(world, self._layout(world, fillers)),
                "questions": {world["qid"]: question},
            }
            total = count_clef(request).total
            if total <= cap:
                break
            drop = max(1, (total - cap) // 20 + 1)
            fillers = fillers[: len(fillers) - drop]
        traps = _traps(world)
        fired = [t for t in TRAPS if traps[t]]
        tags = [f"depth:{world['depth']}", f"pattern:{world['pattern']}"]
        shape = CONTROL_SHAPES.get(world["pattern"])
        if not fired and shape:
            tags.append(f"shape:{shape}")
        chain = any(e["kind"] in ("amend", "retract") for e in world["events"])
        difficulty = min(5, 1 + (world["depth"] == 50) + min(2, len(fired)) + (regime == "stress") + chain)
        fmt: Format = "json" if world["style"] == "messages" else world["style"]
        return Rendered(
            request=request,
            format=fmt,
            difficulty=difficulty,
            traps=fired,
            control=not fired,
            tags=tags,
            skills=["lookalike_ids"] if traps["lookalike_id"] else [],
        )


GENERATOR = NeedleGenerator()
