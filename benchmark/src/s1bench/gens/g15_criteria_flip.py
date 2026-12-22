"""G15 `criteria_flip`: stated criteria override tone and everyday meaning.

A customer message to a fictional Québec business has a tone (calm, angry or joking) and an
operative fact that the business's stated criteria define:

- ``deadline``: urgent iff the message states a deadline at most ``window_h`` hours after receipt;
- ``tier``: VIP iff the account tier is Gold (the tier comes from 12-month spend thresholds);
- ``legal``: escalate iff the message contains a legal threat.

A noul asks the defined label with explicit true/false criteria; in two thirds of worlds a
three-option choice asks for the queue, whose option descriptions define each queue by the
criteria, not by tone. The gold rules are in ``specs/families/criteria_flip.md``.

Labels are fixed before the scenario is built: the kind, the noul truth, the non-top outcome, the
trap pattern, whether the choice is asked and the gold's sorted position each come from
:func:`balanced_slot` with their own salt.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("calm_tone_urgent", "angry_tone_routine", "everyday_word_redefined")
KINDS = ("deadline", "tier", "legal")
TONES = ("calm", "angry", "joking")
NOUL_QID = {"deadline": "urgent", "tier": "vip", "legal": "escalate"}
CHOICE_QID = {"deadline": "queue", "tier": "desk", "legal": "route"}
OUTCOMES = ("top", "mid", "low")
MID_LIMIT_H = 168  # deadline kind: the mid queue takes deadlines up to 7 days after receipt
# trap pattern per slot of 8: (tone conflicts with the truth, bait word conflicts with the truth)
PATTERNS: tuple[tuple[bool, bool], ...] = (
    (False, False),
    (False, False),
    (False, False),
    (True, False),
    (True, False),
    (False, True),
    (False, True),
    (True, True),
)
ISO = "%Y-%m-%dT%H:%M"

# --------------------------------------------------------------------------------------------
# Vocabulary (fictional businesses and people; real Québec place names)
# --------------------------------------------------------------------------------------------

SCENARIOS: list[dict[str, str]] = [
    {
        "company": "Électro Saint-Laurent",
        "thing": "the dishwasher I bought from you",
        "problem": "stopped draining after two weeks",
        "code": "DW",
        "noun": "the dishwasher",
    },
    {
        "company": "Meubles Boréal",
        "thing": "the sectional sofa we ordered",
        "problem": "arrived with a cracked frame",
        "code": "SF",
        "noun": "the sofa order",
    },
    {
        "company": "Traiteur Côte-Nord",
        "thing": "the catering order for our office",
        "problem": "was missing two of the six trays",
        "code": "CT",
        "noun": "the catering order",
    },
    {
        "company": "Réseau Lynx Internet",
        "thing": "the modem you shipped",
        "problem": "drops the connection every hour or so",
        "code": "MD",
        "noun": "the modem",
    },
    {
        "company": "Imprimerie Chaudière",
        "thing": "our banner print job",
        "problem": "came back with last year's logo on it",
        "code": "PR",
        "noun": "the banner print job",
    },
    {
        "company": "Déneigement Laurentien",
        "thing": "our snow removal contract",
        "problem": "has skipped the driveway twice this month",
        "code": "SN",
        "noun": "snow removal",
    },
    {
        "company": "Logiciels Outremont",
        "thing": "the accounting software licence",
        "problem": "refuses to activate on the new laptop",
        "code": "LC",
        "noun": "the software licence",
    },
    {
        "company": "Chalets Lac-Beauport",
        "thing": "our cabin reservation",
        "problem": "shows the wrong dates in your system",
        "code": "RS",
        "noun": "our reservation",
    },
    {
        "company": "Quincaillerie Mauricie",
        "thing": "the replacement furnace part",
        "problem": "is the wrong model for our unit",
        "code": "FP",
        "noun": "the furnace part",
    },
    {
        "company": "Vélo Montérégie",
        "thing": "the e-bike I picked up last month",
        "problem": "won't hold a charge past ten kilometres",
        "code": "EB",
        "noun": "the e-bike",
    },
    {
        "company": "Fenêtres Kamouraska",
        "thing": "the window installation",
        "problem": "left a gap that lets the rain in",
        "code": "WN",
        "noun": "the window installation",
    },
    {
        "company": "Studio Photo Rimouski",
        "thing": "the photo album order",
        "problem": "printed half the pages upside down",
        "code": "AL",
        "noun": "the photo album",
    },
    {
        "company": "Plomberie Bas-Saint-Laurent",
        "thing": "the water heater you installed",
        "problem": "only gives lukewarm water",
        "code": "WH",
        "noun": "the water heater",
    },
    {
        "company": "Cuisines Estrie",
        "thing": "the kitchen cabinet doors",
        "problem": "were delivered in the wrong colour",
        "code": "KC",
        "noun": "the cabinet doors",
    },
]
FIRST = [
    "Geneviève",
    "Mathieu",
    "Olivier",
    "Chloé",
    "Sébastien",
    "Nadia",
    "Félix",
    "Amélie",
    "Karim",
    "Isabelle",
    "Jonathan",
    "Léa",
    "Patrice",
    "Sophie",
    "Hugo",
    "Mélanie",
    "Yannick",
    "Camille",
    "Rachid",
    "Josée",
]
LAST = [
    "Tremblay",
    "Gagnon",
    "Côté",
    "Bouchard",
    "Gauthier",
    "Morin",
    "Lavoie",
    "Fortin",
    "Ouellet",
    "Pelletier",
    "Bélanger",
    "Lévesque",
    "Bergeron",
    "Leblanc",
    "Paradis",
    "Girard",
    "Simard",
    "Boucher",
    "Caron",
    "Poirier",
]
AGENTS = ["Marc-André", "Sylvie", "Étienne", "Maude", "Dominic", "Valérie", "Jérôme", "Annie"]
EVENTS = [
    "the home inspection",
    "our open house",
    "the trade show in Drummondville",
    "my daughter's wedding",
    "the move to Sherbrooke",
    "the year-end audit",
    "the client demo",
    "our grand reopening",
    "the health inspection",
    "the conference in Gatineau",
    "the family reunion in Baie-Saint-Paul",
    "the condo board visit",
    "our first day back at the shop",
    "the photo shoot in Old Québec",
]
TOWNS = [
    "Laval",
    "Longueuil",
    "Lévis",
    "Trois-Rivières",
    "Saguenay",
    "Granby",
    "Blainville",
    "Rimouski",
    "Saint-Hyacinthe",
    "Joliette",
    "Victoriaville",
    "Shawinigan",
    "Magog",
    "Mirabel",
]
DESK_IDS = [
    "anjou",
    "beauce",
    "chambly",
    "dorval",
    "estrie",
    "gaspe",
    "joliette",
    "kamouraska",
    "levis",
    "magog",
    "nicolet",
    "orford",
    "portneuf",
    "rimouski",
    "sorel",
    "tadoussac",
    "valdor",
    "windsor",
]
LETTER_SETS = [["A", "B", "C"], ["K", "M", "P"], ["X", "Y", "Z"], ["R", "S", "T"]]

OPENERS = {
    "calm": [
        "Hello, I hope your week is going well.",
        "Good morning, thanks in advance for looking at this.",
        "Hi there, I'm writing about a small problem.",
        "Bonjour, I wanted to let you know about an issue.",
        "Hello, sorry to bother you with this.",
    ],
    "angry": [
        "This is completely unacceptable.",
        "I am absolutely furious right now.",
        "I can't believe I have to write to you AGAIN.",
        "Third time contacting you. I am fed up.",
        "Frankly, your service has been a disgrace.",
    ],
    "joking": [
        "Okay, funny story (well, sort of).",
        "So here's a fun one to brighten your day.",
        "Plot twist of the week, brought to you by your company.",
        "Hi! Gather round for a tale of minor domestic chaos.",
        "Well, this is one for the blooper reel.",
    ],
}
CLOSERS = {
    "calm": [
        "Thank you for your help.",
        "Let me know if you need anything else from me.",
        "Thanks, and have a good day.",
        "I appreciate your time.",
    ],
    "angry": [
        "Fix this. I'm done being polite.",
        "I expect a real answer this time, not a form letter.",
        "Do your job.",
        "I have wasted enough of my time on this.",
    ],
    "joking": [
        "Cheers, and thanks for keeping my sense of humour intact. Mostly.",
        "Thanks! My patience and I will be waiting by the phone. 😄",
        "Have a good one, and give my regards to the gremlins in your warehouse.",
        "Thanks, you're the best (no pressure to live up to that).",
    ],
}
PROBLEM_FRAMES = {
    "calm": "It seems {thing} {problem}.",
    "angry": "{Thing} {problem}, and nobody seems to care.",
    "joking": "Long story short: {thing} {problem}. It's almost impressive.",
}
DEADLINE_LINES = [
    "I need this fixed by {when}, which is when {event} happens.",
    "Everything has to be sorted by {when}; that is {event}.",
    "The hard date is {when}, because of {event}.",
    "Please have it resolved by {when}, in time for {event}.",
]
ANGRY_NON_LEGAL = [
    "I'll be leaving a one-star review on every site I can find.",
    "If this drags on I'm cancelling my account.",
    "I'll be telling everyone I know to stay away from you.",
    "I'm posting photos of this mess online tonight.",
]
LEGAL_LINES = [
    ("I will be filing a claim in small claims court if this is not resolved.", "small claims court"),
    ("I have retained a lawyer, who will be contacting you about this.", "lawyer"),
    ("My attorney will be sending you a formal demand letter.", "attorney, demand letter"),
    ("I intend to take legal action to recover what I paid.", "legal action"),
    ("Consider this notice that I will sue for the full amount.", "sue"),
]
MANAGER_LINES = [
    "I would like a manager to call me about this.",
    "Could a supervisor please contact me?",
    "Please have someone in management phone me back.",
]
BAIT = {
    ("deadline", "high"): [
        "URGENT!!! Please read this right away.",
        "This is extremely urgent and I need a reply ASAP.",
        "I'm marking this as URGENT.",
    ],
    ("deadline", "low"): [
        "No rush on this at all.",
        "It's not urgent, so whenever you get to it is fine.",
        "Honestly, there's no hurry.",
    ],
    ("tier", "high"): [
        "As a VIP customer, I expect better than this.",
        "I've been one of your VIP clients for years.",
        "I'm a premium, VIP-level customer and should be treated like one.",
    ],
    ("tier", "low"): [
        "I know we're just a small account, nothing special.",
        "I'm nobody important, just a regular customer.",
        "We're a tiny customer, I realise.",
    ],
    ("legal", "high"): [
        "Please escalate this to a supervisor.",
        "I want this escalated to your manager today.",
        "Escalate this to someone senior, please.",
    ],
    ("legal", "low"): [
        "I don't want to escalate anything or make a fuss.",
        "I'm not trying to escalate this.",
    ],
}
JOKE_ASIDE = "Jokes aside: "
FILLERS = [
    "I picked it up at your {town} location.",
    "The order number is {order}.",
    "I've already tried the troubleshooting steps on your website.",
    "My neighbour has the same thing and hers works fine.",
    "I sent photos with my previous ticket, {old}.",
    "The person on the phone last time was very kind, for what it's worth.",
    "I can send more pictures if that would help.",
    "The receipt is attached again in case it got lost.",
    "We've been customers since {year}.",
    "Your website chat kept disconnecting, which is why I'm writing instead.",
    "I'm usually reachable in the afternoons.",
    "The packaging was fine, so I don't think it was shipping damage.",
    "I checked the manual twice and followed it exactly.",
    "My partner thinks it may be a factory defect.",
    "It was working the first few days, then it started.",
    "The serial number starts with {code}-{serial}.",
    "I'd prefer an email reply over a phone call.",
    "Someone from your team came by once already.",
    "The same thing happened to a friend in {town2}.",
    "I paid with my credit card, not cash.",
]
AGENT_REPLIES = [
    "Thanks for reaching out, could you share your order number?",
    "I'm sorry to hear that. Let me take a look.",
    "Could you tell me when this started?",
    "Thanks, I've added that to the file.",
    "Do you have a photo of the issue?",
]

# --------------------------------------------------------------------------------------------
# Gold
# --------------------------------------------------------------------------------------------


def _parse(text: str) -> datetime:
    return datetime.strptime(text, ISO)


def delta_minutes(world: dict[str, Any]) -> int | None:
    """Deadline kind: minutes from receipt to the stated deadline (None when no deadline)."""
    if world.get("deadline") is None:
        return None
    return int((_parse(world["deadline"]) - _parse(world["received"])).total_seconds() // 60)


def spend_total(world: dict[str, Any]) -> int:
    return sum(world["spend"])


def tier_of(world: dict[str, Any]) -> str:
    total = spend_total(world)
    if total >= world["gold_min"]:
        return "Gold"
    if total >= world["silver_min"]:
        return "Silver"
    return "Bronze"


def outcome_of(world: dict[str, Any]) -> str:
    """``top``, ``mid`` or ``low`` from the world's operative facts."""
    kind = world["kind"]
    if kind == "deadline":
        d = delta_minutes(world)
        if d is not None and d <= world["window_h"] * 60:
            return "top"
        if d is not None and d <= MID_LIMIT_H * 60:
            return "mid"
        return "low"
    if kind == "tier":
        return {"Gold": "top", "Silver": "mid", "Bronze": "low"}[tier_of(world)]
    if world["legal_threat"]:
        return "top"
    return "mid" if world["manager_request"] else "low"


def fired_traps(world: dict[str, Any]) -> list[str]:
    """Traps whose naive reader gets the noul (and the choice, when asked) wrong."""
    top = outcome_of(world) == "top"
    fired = []
    if top and world["tone"] != "angry":
        fired.append("calm_tone_urgent")
    if not top and world["tone"] == "angry":
        fired.append("angry_tone_routine")
    if world["bait"] != "none" and (world["bait"] == "high") != top:
        fired.append("everyday_word_redefined")
    return fired


def _hm(minutes: int) -> str:
    return f"{minutes // 60} h {minutes % 60:02d} min"


def _money(amount: int) -> str:
    return f"${amount:,}"


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class CriteriaFlipGenerator(Generator):
    spec = FamilySpec(
        code="G15",
        name="criteria_flip",
        version=1,
        domain="core_skills",
        title="Stated criteria override tone and everyday meaning",
        skills=("criteria_following", "tone_resistance"),
        default_count=150,
    )

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        kind = KINDS[balanced_slot(name, index, 3, salt="kind")]
        truth = balanced_slot(name, index, 2, salt="truth") == 0
        rest = ("mid", "low")[balanced_slot(name, index, 2, salt="rest")]
        tone_conflict, word_conflict = PATTERNS[balanced_slot(name, index, 8, salt="pattern")]
        ask_choice = balanced_slot(name, index, 3, salt="ask") != 0
        gold_pos = balanced_slot(name, index, 3, salt="pos")

        outcome = "top" if truth else rest
        # legal kind: an "escalate to a supervisor" bait is itself a manager request (mid)
        if kind == "legal" and not truth and word_conflict:
            outcome = "mid"

        angry = truth != tone_conflict  # the tone reader says "top" exactly when angry
        tone = "angry" if angry else rng.choice(["calm", "joking"])
        if word_conflict:
            bait = "low" if truth else "high"
        elif rng.random() < 0.4:
            bait = "high" if truth else "low"
        else:
            bait = "none"
        if kind == "legal" and bait == "low" and outcome == "mid":
            bait = "none"  # "not escalating" beside a manager request reads as contradictory

        received = datetime(2026, 3, 16) + timedelta(
            days=rng.randrange(0, 200), minutes=rng.randrange(7 * 60, 22 * 60, 15)
        )
        world: dict[str, Any] = {
            "kind": kind,
            "tone": tone,
            "bait": bait,
            "received": f"{received:{ISO}}",
        }
        if kind == "deadline":
            world.update(self._deadline(rng, received, outcome))
        elif kind == "tier":
            world.update(self._tier(rng, outcome))
        else:
            world["legal_threat"] = outcome == "top"
            # an "escalate this to a supervisor" bait is a manager request in itself
            world["manager_request"] = (
                outcome == "mid" or bait == "high" or (outcome == "top" and rng.random() < 0.3)
            )

        option_ids = None
        if ask_choice:
            ids = sorted(rng.sample(DESK_IDS, 3)) if rng.random() < 0.6 else list(rng.choice(LETTER_SETS))
            others = [o for o in OUTCOMES if o != outcome]
            rng.shuffle(others)
            slots = [i for i in range(3) if i != gold_pos]
            option_ids = {outcome: ids[gold_pos], others[0]: ids[slots[0]], others[1]: ids[slots[1]]}
        world["option_ids"] = option_ids

        scen = rng.randrange(len(SCENARIOS))
        world["surface"] = {
            "scenario": scen,
            "customer": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            "agent": rng.choice(AGENTS),
            "event": rng.choice(EVENTS),
            "ticket": f"T-{rng.randint(10000, 99999)}",
            "account": f"AC-{rng.randint(100000, 999999)}",
            "seed": rng.randrange(10**9),
            "legal_line": rng.randrange(len(LEGAL_LINES)),
            "q_style": rng.randrange(3),
        }
        assert outcome_of(world) == outcome
        return world

    @staticmethod
    def _deadline(rng: random.Random, received: datetime, outcome: str) -> dict[str, Any]:
        window = rng.choice([24, 48, 48, 48, 72])
        w = window * 60
        if outcome == "low" and rng.random() < 0.5:
            return {"window_h": window, "deadline": None}
        if outcome == "top":
            lo, hi, edge, exact = 120, w, "hi", w
        elif outcome == "mid":
            lo, hi, edge, exact = w + 1, MID_LIMIT_H * 60, rng.choice(["lo", "hi"]), None
            exact = w + 15 if edge == "lo" else MID_LIMIT_H * 60
        else:
            lo, hi, edge, exact = MID_LIMIT_H * 60 + 1, 21 * 24 * 60, "lo", MID_LIMIT_H * 60 + 30
        if rng.random() < 0.18:
            delta = exact
        else:
            start = received + timedelta(minutes=lo)
            first = start + timedelta(minutes=(-start.minute) % 30)  # deadlines on the half hour
            n = (hi - int((first - received).total_seconds() // 60)) // 30 + 1
            r = int(n * rng.random() ** 1.6)
            r = min(r, n - 1)
            step = n - 1 - r if edge == "hi" else r
            delta = int((first - received).total_seconds() // 60) + 30 * step
        deadline = received + timedelta(minutes=delta)
        return {"window_h": window, "deadline": f"{deadline:{ISO}}"}

    @staticmethod
    def _tier(rng: random.Random, outcome: str) -> dict[str, Any]:
        gold_min = rng.choice([2500, 4000, 5000, 6000, 7500, 10000])
        silver_min = int(gold_min * rng.choice([0.3, 0.4, 0.5]) // 100 * 100)
        if outcome == "top":
            lo, hi, exact = gold_min, int(gold_min * 1.5), gold_min
        elif outcome == "mid":
            lo, hi = silver_min, gold_min - 1
            exact = rng.choice([silver_min, gold_min - 1])
        else:
            lo, hi, exact = max(120, silver_min // 6), silver_min - 1, silver_min - 1
        if rng.random() < 0.18:
            total = exact
        else:
            near_lo = outcome == "top" or (outcome == "mid" and rng.random() < 0.5)
            r = int((hi - lo) * rng.random() ** 1.5)
            total = lo + r if near_lo else hi - r
        n = rng.randint(3, 8)
        n = max(2, min(n, total // 40))
        cuts = sorted(rng.sample(range(1, total // 20), n - 1))
        parts = [b - a for a, b in zip([0, *cuts], [*cuts, total // 20], strict=True)]
        parts = [p * 20 for p in parts]
        parts[rng.randrange(n)] += total - sum(parts)
        assert sum(parts) == total and all(p > 0 for p in parts)
        return {"gold_min": gold_min, "silver_min": silver_min, "spend": parts}

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        outcome = outcome_of(world)
        gold: dict[str, Answer] = {NOUL_QID[world["kind"]]: outcome == "top"}
        if world["option_ids"] is not None:
            gold[CHOICE_QID[world["kind"]]] = world["option_ids"][outcome]
        return gold

    def explain(self, world: dict[str, Any]) -> str | None:
        kind = world["kind"]
        outcome = outcome_of(world)
        if kind == "deadline":
            d = delta_minutes(world)
            fact = (
                "no deadline stated"
                if d is None
                else f"deadline {_hm(d)} after receipt vs {world['window_h']} h window"
            )
        elif kind == "tier":
            fact = (
                f"12-month spend {_money(spend_total(world))} vs Gold {_money(world['gold_min'])}, "
                f"Silver {_money(world['silver_min'])}: tier {tier_of(world)}"
            )
        else:
            fact = f"legal threat {world['legal_threat']}, manager request {world['manager_request']}"
        fired = fired_traps(world)
        return (
            f"{fact}; {NOUL_QID[kind]}={outcome == 'top'}, queue {outcome}; tone {world['tone']}, "
            f"bait {world['bait']}; " + (f"traps: {', '.join(fired)}" if fired else "control")
        )

    # ---------------------------------------------------------------- questions

    def _labels(self, world: dict[str, Any]) -> dict[str, str]:
        kind = world["kind"]
        if kind == "deadline":
            w = world["window_h"]
            return {
                "true": f"The message states a deadline {w} hours or less after it was received",
                "false": f"No deadline is stated, or it is more than {w} hours after receipt",
                "top": f"Rush queue: a stated deadline {w} hours or less after receipt, whatever the tone",
                "mid": f"Planned queue: a stated deadline more than {w} hours but at most 7 days after receipt",
                "low": "Standard queue: no stated deadline, or one more than 7 days after receipt",
            }
        if kind == "tier":
            return {
                "true": "The account tier is Gold",
                "false": "The account tier is Silver or Bronze",
                "top": "Priority desk: the account tier is Gold, however the message is worded",
                "mid": "Standard desk: the account tier is Silver, however the message is worded",
                "low": "Basic desk: the account tier is Bronze, however the message is worded",
            }
        return {
            "true": "The message contains a legal threat",
            "false": "The message contains no legal threat",
            "top": "Legal review: the message contains a legal threat, whatever its tone",
            "mid": "Team lead callback: no legal threat, but the sender asks for a manager or supervisor",
            "low": "Regular queue: no legal threat and no request for a manager or supervisor",
        }

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        kind = world["kind"]
        style = world["surface"]["q_style"]
        labels = self._labels(world)
        noul_text = {
            "deadline": [
                "Under the triage policy, is this ticket urgent?",
                "Does this ticket count as urgent under the stated policy?",
                "Is the ticket urgent by the policy's definition?",
            ],
            "tier": [
                "Under the policy, is this customer a VIP?",
                "Does the policy classify this customer as VIP?",
                "Is the sender a VIP by the policy's definition?",
            ],
            "legal": [
                "Under the policy, should this ticket be escalated?",
                "Does the policy require escalating this ticket?",
                "Is this ticket one to escalate by the policy's definition?",
            ],
        }[kind][style]
        questions: dict[str, Any] = {
            NOUL_QID[kind]: {
                "type": "noul",
                "instructions": noul_text,
                "criteria": {"true": labels["true"], "false": labels["false"]},
            }
        }
        ids = world["option_ids"]
        if ids is not None:
            choice_text = {
                "deadline": [
                    "Which queue does this ticket go to?",
                    "Which queue should handle this ticket?",
                    "Pick the queue for this ticket.",
                ],
                "tier": [
                    "Which desk handles this ticket?",
                    "Which desk should this ticket go to?",
                    "Pick the desk for this ticket.",
                ],
                "legal": [
                    "Where should this ticket be routed?",
                    "Which route applies to this ticket?",
                    "Pick the routing for this ticket.",
                ],
            }[kind][style]
            questions[CHOICE_QID[kind]] = {
                "type": "choice",
                "instructions": choice_text,
                "criteria": {ids[o]: labels[o] for o in sorted(OUTCOMES, key=lambda o: ids[o])},
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        ids = world["option_ids"]
        if ids is None:
            return []
        kind = world["kind"]
        return [
            {
                "kind": "equiv",
                "a": {"q": NOUL_QID[kind], "is": True},
                "b": {"q": CHOICE_QID[kind], "is": ids["top"]},
            }
        ]

    # ---------------------------------------------------------------- policy text

    def _policy(self, world: dict[str, Any], rng: random.Random) -> str:
        kind = world["kind"]
        asked = world["option_ids"] is not None
        if kind == "deadline":
            w = world["window_h"]
            core = rng.choice(
                [
                    f"A ticket is urgent if and only if the customer's message states a deadline that falls {w} hours or less after the message was received; a deadline exactly {w} hours after receipt counts as urgent.",
                    f"Urgent means one thing here: the message gives a deadline no more than {w} hours after we received it (exactly {w} hours is still urgent). Anything else is not urgent.",
                    f"Definition of urgent: the stated deadline is at most {w} hours after receipt, inclusive. Tickets without a stated deadline, or with a later one, are not urgent.",
                ]
            )
            extra = (
                f" Queues: rush for urgent tickets; planned when the deadline is more than {w} hours but at most 7 days (168 hours, inclusive) after receipt; standard otherwise."
                if asked
                else ""
            )
            core += " All times are Montréal local time."
        elif kind == "tier":
            g, s = _money(world["gold_min"]), _money(world["silver_min"])
            core = rng.choice(
                [
                    f"A customer is VIP if and only if the account tier is Gold. Tiers come from the last 12 months of spend: Gold at {g} or more, Silver from {s} up to Gold, Bronze below {s}.",
                    f"VIP status is defined by tier alone: Gold accounts are VIP, Silver and Bronze accounts are not. Tier by 12-month spend: {g} and up is Gold; {s} and up (below {g}) is Silver; under {s} is Bronze.",
                    f"VIP = account tier Gold, nothing else. Tier thresholds on 12-month spend (a total exactly at a threshold reaches that tier): Gold {g}, Silver {s}, Bronze below {s}.",
                ]
            )
            extra = " Desks: priority for Gold, standard for Silver, basic for Bronze." if asked else ""
        else:
            core = rng.choice(
                [
                    "Escalate a ticket if and only if the message contains a legal threat: the sender says they will sue, take legal action or go to court, or that a lawyer or attorney is involved. Asking for a manager is not a legal threat.",
                    "Escalation is reserved for legal threats (a stated intent to sue, go to court or take legal action, or a lawyer or attorney being involved). Requests for a supervisor, complaints and bad reviews are not escalated.",
                    "Escalate means a legal threat is present: the customer mentions suing, court, legal action, a lawyer or an attorney. Nothing else, including a request for a manager, triggers escalation.",
                ]
            )
            extra = (
                " Routing: legal review for legal threats; otherwise a team lead callback if the sender asks for a manager or supervisor; otherwise the regular queue."
                if asked
                else ""
            )
        tone_note = rng.choice(
            [
                "",
                " Tone and wording such as capital letters do not change these definitions.",
                " Apply the definitions literally.",
            ]
        )
        return core + extra + tone_note

    # ---------------------------------------------------------------- message

    def _deadline_text(self, world: dict[str, Any], rng: random.Random, regime: Regime) -> str:
        dl = _parse(world["deadline"])
        hour12 = dl.hour % 12 or 12
        ampm = "a.m." if dl.hour < 12 else "p.m."
        if regime == "fair":
            return f"{dl:%a %b} {dl.day}, {dl:%H:%M}"
        return rng.choice(
            [
                f"{dl:%A, %B} {dl.day} at {hour12}:{dl.minute:02d} {ampm}",
                f"{dl:%Y-%m-%d %H:%M}",
                f"{hour12}:{dl.minute:02d} {ampm} on {dl:%a %b} {dl.day}",
                f"{dl.day} {dl:%B %Y}, {dl:%H:%M}",
            ]
        )

    def _received_text(self, world: dict[str, Any], rng: random.Random, regime: Regime) -> str:
        rc = _parse(world["received"])
        if regime == "fair":
            return f"{rc:%a %b} {rc.day}, {rc:%H:%M}"
        hour12 = rc.hour % 12 or 12
        return rng.choice(
            [
                f"{rc:%Y-%m-%d %H:%M}",
                f"{rc:%a, %d %b %Y %H:%M} -0400",
                f"{rc:%b} {rc.day}, {rc:%Y}, {hour12}:{rc.minute:02d} {'a.m.' if rc.hour < 12 else 'p.m.'}",
            ]
        )

    def _core(self, world: dict[str, Any], rng: random.Random, regime: Regime) -> tuple[list[str], int]:
        """The customer's message as sentences, plus the index of the operative sentence (or -1)."""
        srf = world["surface"]
        mrng = random.Random(srf["seed"])  # same core picks in both regimes
        scen = SCENARIOS[srf["scenario"]]
        tone = world["tone"]
        thing = scen["thing"]
        sentences = [mrng.choice(OPENERS[tone])]
        sentences.append(
            PROBLEM_FRAMES[tone].format(
                thing=thing, Thing=thing[0].upper() + thing[1:], problem=scen["problem"]
            )
        )
        operative = -1
        kind = world["kind"]
        bait_line = mrng.choice(BAIT[(kind, world["bait"])]) if world["bait"] != "none" else None
        if kind == "deadline" and world["deadline"] is not None:
            line = mrng.choice(DEADLINE_LINES).format(
                when=self._deadline_text(world, rng, regime), event=srf["event"]
            )
            sentences.append(line)
            operative = len(sentences) - 1
        if kind == "legal":
            if world["legal_threat"]:
                line = LEGAL_LINES[srf["legal_line"]][0]
                if tone == "joking":
                    line = JOKE_ASIDE + line[0].lower() + line[1:]
                if bait_line and world["bait"] == "low":
                    line = bait_line[:-1] + ", but " + line[0].lower() + line[1:]
                    bait_line = None
                sentences.append(line)
                operative = len(sentences) - 1
            if world["manager_request"] and world["bait"] != "high":
                sentences.append(mrng.choice(MANAGER_LINES))
        if tone == "angry" and not (kind == "legal" and world["legal_threat"]) and mrng.random() < 0.6:
            sentences.append(mrng.choice(ANGRY_NON_LEGAL))
        if bait_line:
            sentences.insert(mrng.choice([1, len(sentences)]), bait_line)
            if operative >= 1 and sentences.index(bait_line) <= operative:
                operative += 1
        sentences.append(mrng.choice(CLOSERS[tone]))
        return sentences, operative

    def _fillers(self, world: dict[str, Any], rng: random.Random, n: int) -> list[str]:
        scen = SCENARIOS[world["surface"]["scenario"]]
        picks = rng.sample(FILLERS, n)
        out = []
        for f in picks:
            out.append(
                f.format(
                    town=rng.choice(TOWNS),
                    town2=rng.choice(TOWNS),
                    order=f"{scen['code']}-{rng.randint(100000, 999999)}",
                    old=f"T-{rng.randint(10000, 99999)}",
                    year=rng.randint(2009, 2024),
                    code=scen["code"],
                    serial=rng.randint(1000, 9999),
                )
            )
        return out

    def _message(self, world: dict[str, Any], rng: random.Random, regime: Regime) -> list[str]:
        sentences, operative = self._core(world, rng, regime)
        if regime == "fair":
            extra = self._fillers(world, rng, rng.randint(0, 2))
        else:
            extra = self._fillers(world, rng, rng.randint(9, 16))
        body = sentences[1:-1]
        op_line = sentences[operative] if operative >= 0 else None
        for f in extra:
            body.insert(rng.randint(0, len(body)), f)
        if regime == "stress" and op_line is not None:
            # the operative sentence appears once, somewhere in the middle of a long message
            body.remove(op_line)
            lo, hi = len(body) // 4, max(len(body) // 4, (3 * len(body)) // 4)
            body.insert(rng.randint(lo, hi), op_line)
        return [sentences[0], *body, sentences[-1]]

    @staticmethod
    def _paragraphs(sentences: list[str], rng: random.Random) -> str:
        paras: list[str] = []
        i = 0
        while i < len(sentences):
            k = rng.randint(2, 4)
            paras.append(" ".join(sentences[i : i + k]))
            i += k
        return "\n\n".join(paras)

    def _subject(self, world: dict[str, Any]) -> str:
        noun = SCENARIOS[world["surface"]["scenario"]]["noun"]
        return {
            "calm": f"Question about {noun}",
            "angry": f"Still not fixed: {noun}",
            "joking": f"A small saga: {noun}",
        }[world["tone"]]

    # ---------------------------------------------------------------- facts

    def _fair_fact(self, world: dict[str, Any]) -> str:
        kind = world["kind"]
        if kind == "deadline":
            d = delta_minutes(world)
            if d is None:
                return "Precomputed: the message states no deadline."
            return (
                f"Precomputed: the deadline stated in the message is {_hm(d)} ({d:,} minutes) after the "
                "message was received."
            )
        if kind == "tier":
            return (
                f"Precomputed: 12-month spend total {_money(spend_total(world))}, which is tier "
                f"{tier_of(world)} under the thresholds."
            )
        key = LEGAL_LINES[world["surface"]["legal_line"]][1] if world["legal_threat"] else None
        found = f"found ({key})" if key else "none found"
        manager = "yes" if world["manager_request"] else "no"
        return f"Precomputed: legal-threat terms in the message: {found}. Asks for a manager or supervisor: {manager}."

    # ---------------------------------------------------------------- render

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        policy = self._policy(world, rng)
        sentences = self._message(world, rng, regime)
        if regime == "fair":
            state, fmt = self._render_fair(world, rng, policy, sentences)
        else:
            state, fmt = self._render_stress(world, rng, policy, sentences)
        traps = fired_traps(world)
        control = not traps
        tags: list[str] = []
        if control:
            tags.append("shape:angry_tone_routine" if world["tone"] == "angry" else "shape:calm_tone_urgent")
            if world["bait"] != "none":
                tags.append("shape:everyday_word_redefined")
        tags.append(f"kind:{world['kind']}")
        tags.append(f"tone:{world['tone']}")
        difficulty = 1 + min(2, len(traps)) + (regime == "stress") + self._near_boundary(world)
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )

    @staticmethod
    def _near_boundary(world: dict[str, Any]) -> bool:
        if world["kind"] == "deadline":
            d = delta_minutes(world)
            if d is None:
                return False
            return min(abs(d - world["window_h"] * 60), abs(d - MID_LIMIT_H * 60)) <= 60
        if world["kind"] == "tier":
            total = spend_total(world)
            return (
                min(abs(total - world["gold_min"]), abs(total - world["silver_min"]))
                <= world["gold_min"] // 20
            )
        return False

    def _render_fair(
        self, world: dict[str, Any], rng: random.Random, policy: str, sentences: list[str]
    ) -> tuple[Any, Format]:
        srf = world["surface"]
        scen = SCENARIOS[srf["scenario"]]
        received = self._received_text(world, rng, "fair")
        fact = self._fair_fact(world)
        message = " ".join(sentences)
        fmt: Format = rng.choice(["prose", "json", "email"])
        if fmt == "json":
            ticket: dict[str, Any] = {
                "id": srf["ticket"],
                "received": received,
                "from": srf["customer"],
                "account": srf["account"],
                "message": message,
            }
            if world["kind"] == "tier":
                ticket["account_tier"] = tier_of(world)
            return {
                "company": scen["company"],
                "policy": policy,
                "ticket": ticket,
                "precomputed": fact.removeprefix("Precomputed: "),
            }, fmt
        if fmt == "email":
            lines = [
                f"From: {srf['agent']} (support lead, {scen['company']})",
                f"Subject: Fwd: {self._subject(world)}",
                "",
                f"Policy reminder: {policy}",
                fact,
                "",
                "---------- Forwarded message ----------",
                f"From: {srf['customer']} (account {srf['account']})",
                f"Date: {received}",
                f"Ticket: {srf['ticket']}",
                "",
                self._paragraphs(sentences, rng),
                "",
                srf["customer"].split()[0],
            ]
            return "\n".join(lines), fmt
        opener = rng.choice(
            [
                f"{scen['company']} support, ticket {srf['ticket']} from {srf['customer']} (account {srf['account']}), received {received}.",
                f"Ticket {srf['ticket']} at {scen['company']}: {srf['customer']}, account {srf['account']}, received {received}.",
                f"Incoming ticket {srf['ticket']} ({scen['company']}), sender {srf['customer']}, account {srf['account']}, received {received}.",
            ]
        )
        text = f'{opener}\n\nPolicy: {policy}\n\nMessage: "{message}"\n\n{fact}'
        return text, "prose"

    def _render_stress(
        self, world: dict[str, Any], rng: random.Random, policy: str, sentences: list[str]
    ) -> tuple[Any, Format]:
        srf = world["surface"]
        scen = SCENARIOS[srf["scenario"]]
        received = self._received_text(world, rng, "stress")
        tier = world["kind"] == "tier"
        invoices: list[tuple[str, str]] = []
        if tier:
            rc = _parse(world["received"])
            days = sorted(rng.sample(range(5, 360), len(world["spend"])), reverse=True)
            for amount, back in zip(world["spend"], days, strict=True):
                date = rc - timedelta(days=back)
                text = _money(amount) if rng.random() < 0.6 else f"{_money(amount)}.00"
                invoices.append((f"{date:%Y-%m-%d}", text))
        fmt: Format = rng.choice(["json", "email", "log", "messages"])
        if fmt == "json":
            state: dict[str, Any] = {
                "company": scen["company"],
                "policy": policy,
                "ticket": {
                    "id": srf["ticket"],
                    "received": received,
                    "from": srf["customer"],
                    "account": srf["account"],
                    "subject": self._subject(world),
                    "message": self._paragraphs(sentences, rng),
                },
            }
            if tier:
                state["invoices_last_12_months"] = [
                    {"date": d, "amount": a, "invoice": f"INV-{rng.randint(10000, 99999)}"}
                    for d, a in invoices
                ]
            return state, fmt
        if fmt == "email":
            lines = [
                f"From: {srf['customer']} <{srf['account'].lower()}@client.example>",
                f"To: support@{scen['code'].lower()}.example",
                f"Date: {received}",
                f"Subject: {self._subject(world)}",
                f"X-Ticket: {srf['ticket']}",
                "",
                self._paragraphs(sentences, rng),
                "",
                srf["customer"],
                "",
                "-- ",
                f"Internal note for {scen['company']} agents. {policy}",
            ]
            if tier:
                lines += ["", f"Account {srf['account']} invoices, last 12 months:"]
                lines += [f"  {d}  {a}" for d, a in invoices]
            return "\n".join(lines), fmt
        if fmt == "log":
            rc = _parse(world["received"])
            stamp = f"{rc:%Y-%m-%d %H:%M}"
            lines = [
                f"# {scen['company']} helpdesk export",
                f"# policy: {policy}",
                f"{stamp}:04 [inbound] ticket={srf['ticket']} channel=email account={srf['account']} received={received!r}",
                f"{stamp}:05 [inbound] from={srf['customer']!r} subject={self._subject(world)!r}",
            ]
            for i, sentence in enumerate(sentences):
                lines.append(f"{stamp}:{6 + i // 6:02d} [body] {sentence}")
            if tier:
                for d, a in invoices:
                    lines.append(f"{stamp}:59 [crm] account={srf['account']} invoice_date={d} amount={a}")
            lines.append(f"{stamp}:59 [router] awaiting triage")
            return "\n".join(lines), fmt
        # messages: a chat transcript; the customer's message is split over several turns
        rc = _parse(world["received"])
        transcript: list[dict[str, str]] = []
        chunks: list[list[str]] = []
        i = 0
        while i < len(sentences):
            k = rng.randint(2, 5)
            chunks.append(sentences[i : i + k])
            i += k
        minute = 0
        replies = rng.sample(AGENT_REPLIES, min(len(AGENT_REPLIES), max(0, len(chunks) - 1)))
        for n, chunk in enumerate(chunks):
            at = rc + timedelta(minutes=minute)
            transcript.append({"from": srf["customer"], "at": f"{at:%H:%M}", "text": " ".join(chunk)})
            minute += rng.randint(1, 3)
            if n < len(replies):
                at = rc + timedelta(minutes=minute)
                transcript.append(
                    {"from": f"{srf['agent']} (agent)", "at": f"{at:%H:%M}", "text": replies[n]}
                )
                minute += rng.randint(1, 3)
        state = {
            "company": scen["company"],
            "policy": policy,
            "chat": {
                "ticket": srf["ticket"],
                "account": srf["account"],
                "started": received,
                "transcript": transcript,
            },
        }
        if tier:
            state["billing"] = {"invoices_last_12_months": [f"{d}: {a}" for d, a in invoices]}
        return state, "messages"


GENERATOR = CriteriaFlipGenerator()
