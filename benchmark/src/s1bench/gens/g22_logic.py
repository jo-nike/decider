"""G22 `logic`: solver-checked syllogisms, entailment, knights and knaves, orderings.

Five kinds of world, each with a small exact solver:

- ``syllogism`` (noul ``follows``): categorical premises (all / no / some / some ... not) over named
  groups and a claim; the claim follows iff no model of the premises (every named group non-empty)
  falsifies it, checked over Venn regions.
- ``propositional`` (noul ``follows``): premises over yes/no facts; truth tables.
- ``must`` (choice ``must``): categorical or propositional premises; exactly one of four
  statements is entailed.
- ``knights`` (choice ``roles``): knights always tell the truth, knaves always lie; brute force
  over every assignment, exactly one fits.
- ``ordering`` (choice ``slot``): arrival-order constraints; brute force over permutations; the
  carrier in a given position, or "cannot be determined".

Labels are fixed first with :func:`balanced_slot` (kind and noul truth jointly, the choice gold's
sorted rank, sizes, whether to aim for a trap) and the premises are sampled around them; retries
only ever resample premises, never the label. Traps are measured, not intended: each rendering runs
one naive reader per trap and records the trap only when that reader gets a definite, different
answer. The full specification is ``specs/families/logic.md``.
"""

from __future__ import annotations

import itertools
import random
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("affirming_the_consequent", "illicit_conversion", "some_vs_all", "distractor_premise")
KINDS = ("syllogism", "propositional", "knights", "ordering", "must")
FORMS = ("all", "no", "some", "some_not")
NEG_FORM = {"all": "some_not", "some_not": "all", "no": "some", "some": "no"}
SEVERAL = "__several__"  # a naive reader that finds more than one entailed option

# --------------------------------------------------------------------------------------------
# Vocabulary (render only; solve never reads a text)
# --------------------------------------------------------------------------------------------

CAT_THEMES: dict[str, dict[str, Any]] = {
    "staff": {
        "source": [
            "staff file at Dépôt Laurentien",
            "HR roster of Centre Chaudière",
            "crew list at Terminal Lanaudière",
        ],
        "pairs": [
            ("night-shift couriers", "night-shift dispatchers"),
            ("employees certified on forklifts", "employees certified on pallet jacks"),
            ("drivers based in Lévis", "drivers based in Laval"),
            ("members of the safety committee", "members of the social committee"),
            ("staff on the Saguenay rotation", "staff on the Sherbrooke rotation"),
            ("employees with a TDG card", "employees with a TDG waiver"),
            ("weekend sorters", "weekend loaders"),
            ("mechanics hired in 2024", "mechanics hired in 2021"),
            ("bilingual agents", "bilingual supervisors"),
            ("union stewards", "union trustees"),
        ],
    },
    "fleet": {
        "source": [
            "fleet register of Transport Fleuve-Est",
            "equipment ledger at Dépôt Haute-Côte",
            "yard audit at Plateforme Bas-Saint-Laurent",
        ],
        "pairs": [
            ("reefer trailers", "reefer containers"),
            ("trailers inspected in May", "trailers inspected in March"),
            ("units with a GPS tag", "units with a GPS fault"),
            ("tractors leased from Rapide Beauce", "tractors leased from Rapide Bellechasse"),
            ("vehicles in the Rimouski pool", "vehicles in the Rouyn pool"),
            ("trucks with winter tires", "trucks with winter chains"),
            ("vans due for service", "vans due for sale"),
            ("chassis rated for 40 t", "chassis rated for 30 t"),
            ("tankers cleared for food grade", "tankers cleared for fuel grade"),
        ],
    },
    "parcels": {
        "source": [
            "parcel audit at Centre Estrie-Sud",
            "exceptions report of Colis Rive-Nord",
            "sort review at Entrepôt Fleuve-Est",
        ],
        "pairs": [
            ("parcels from Rimouski", "parcels from Rivière-du-Loup"),
            ("signature-required parcels", "signature-waived parcels"),
            ("oversize parcels", "oversize pallets"),
            ("parcels scanned at Laval", "parcels scanned at Lévis"),
            ("insured shipments", "insured returns"),
            ("cold-chain parcels", "cold-chain returns"),
            ("parcels routed via Drummondville", "parcels routed via Victoriaville"),
            ("priority envelopes", "priority boxes"),
            ("parcels held at customs", "parcels held at the depot"),
        ],
    },
}
CAT_THEME_KEYS = tuple(CAT_THEMES)

CAT_TEMPLATES: dict[str, list[str]] = {
    "all": [
        "All {a} are {b}.",
        "Every one of the {a} is among the {b}.",
        "There are no {a} that are not {b}.",
    ],
    "no": ["No {a} are {b}.", "None of the {a} are {b}.", "Not one of the {a} is among the {b}."],
    "some": [
        "Some {a} are {b}.",
        "At least one of the {a} is among the {b}.",
        "A number of {a} are also {b}.",
    ],
    "some_not": [
        "Some {a} are not {b}.",
        "At least one of the {a} is not among the {b}.",
        "Not all {a} are {b}.",
    ],
}

ATOM_TEMPLATES: list[tuple[str, str, str]] = [
    ("the trailer at door {x} is sealed", "the trailer at door {x} is not sealed", "n"),
    ("truck {x} left on schedule", "truck {x} did not leave on schedule", "n"),
    ("the reefer on trailer {x} is running", "the reefer on trailer {x} is not running", "n"),
    ("bay {x} is staffed", "bay {x} is not staffed", "n"),
    ("the manifest for load {x} is signed", "the manifest for load {x} is not signed", "n"),
    ("scanner {x} is charged", "scanner {x} is not charged", "n"),
    ("Route {x} is closed", "Route {x} is not closed", "n"),
    ("the backup job on server {x} succeeded", "the backup job on server {x} did not succeed", "n"),
    ("alarm {x} is armed", "alarm {x} is not armed", "n"),
    ("pallet {x} cleared inspection", "pallet {x} did not clear inspection", "n"),
    ("the gate camera at lane {x} is recording", "the gate camera at lane {x} is not recording", "n"),
    ("the {x} shuttle is delayed", "the {x} shuttle is not delayed", "place"),
    ("the {x} hub accepts returns today", "the {x} hub does not accept returns today", "place"),
    ("the {x} crew finished its count", "the {x} crew did not finish its count", "place"),
]
PLACE_PAIRS = [
    ("Lévis", "Laval"),
    ("Rimouski", "Roberval"),
    ("Gaspé", "Granby"),
    ("Magog", "Matane"),
    ("Alma", "Amos"),
    ("Joliette", "Jonquière"),
    ("Sorel", "Sutton"),
    ("Bécancour", "Beauceville"),
]
PROP_SOURCES = [
    "shift handover at Dépôt Laurentien",
    "night operations notes, Terminal Lanaudière",
    "yard supervisor's log at Centre Chaudière",
    "control-room notes, Plateforme Bas-Saint-Laurent",
    "dispatch briefing at Entrepôt Fleuve-Est",
]

CARRIERS: list[tuple[str, str, str]] = [
    ("abitibi", "Transport Abitibi", "Abitibi Express"),
    ("beauce", "Beauce Cargo", "Beauce Courrier"),
    ("charlevoix", "Fret Charlevoix", "Charlevoix Transit"),
    ("estrie", "Estrie Lignes", "Estrie Logistique"),
    ("gaspesie", "Gaspésie Express", "Gaspésie Expéditions"),
    ("haute_cote", "Haute-Côte Transport", "Haute-Côte Transit"),
    ("lanaudiere", "Lanaudière Fret", "Lanaudière Freight"),
    ("mauricie", "Mauricie Cargo", "Mauricie Camionnage"),
    ("nicolet", "Nicolet Transit", "Nicolet Transport"),
    ("outaouais", "Outaouais Lignes", "Outaouais Livraison"),
    ("portneuf", "Portneuf Express", "Portneuf Expédition"),
    ("rouville", "Rouville Fret", "Rouville Fréteur"),
    ("saguenay", "Saguenay Cargo", "Saguenay Courrier"),
    ("temis", "Témis Transport", "Témis Transit"),
    ("vallee", "Vallée Express", "Vallée Expéditions"),
]
UNKNOWN_IDS = ("cannot_tell", "either", "not_fixed", "open", "tbd", "undecided", "unresolved")
UNKNOWN_TEXT = "Cannot be determined from the information given"
DOCK_SITES = [
    "Centre Chaudière",
    "Dépôt Laurentien",
    "Terminal Lanaudière",
    "Entrepôt Fleuve-Est",
    "Centre Estrie-Sud",
]
ORDINALS = ("first", "second", "third", "fourth", "fifth")

KNIGHT_NAMES = [
    "Mireille", "Théo", "Anaïs", "Jérôme", "Élodie", "Gabriel", "Noémie", "Olivier", "Rosalie",
    "Samuel", "Léa", "Félix", "Maude", "Antoine", "Émile", "Josée", "Rémi", "Solène",
]  # fmt: skip
KNIGHT_FEMININE = {"Mireille", "Anaïs", "Élodie", "Noémie", "Rosalie", "Léa", "Maude", "Josée", "Solène"}
ISLANDS = ["Île Brumeuse", "Île-aux-Hérons-Gris", "Île Sauvageonne", "Île du Grand-Phare", "Île des Battures"]
VISITORS = [
    "a ferry clerk from the mainland",
    "a visiting surveyor",
    "a tourist on a day trip",
    "a courier from Rimouski",
]

LETTER_SETS_4 = ("ABCD", "PQRS", "KLMN", "WXYZ", "EFGH")
LETTER_SETS_8 = ("ABCDEFGH", "JKLMNPQR", "STUVWXYZ")

# --------------------------------------------------------------------------------------------
# Solvers
# --------------------------------------------------------------------------------------------

Stmt = dict[str, Any]


def _cat_ok(stmt: Stmt, region: frozenset[str]) -> bool:
    """Whether one element in ``region`` (the set of groups it belongs to) satisfies a universal
    statement, or witnesses an existential one."""
    form, a, b = stmt["form"], stmt["a"], stmt["b"]
    if form == "all":
        return not (a in region and b not in region)
    if form == "no":
        return not (a in region and b in region)
    if form == "some":
        return a in region and b in region
    return a in region and b not in region


def _cat_terms(stmts: list[Stmt]) -> list[str]:
    return sorted({t for s in stmts for t in (s["a"], s["b"])})


def _cat_consistent(stmts: list[Stmt], terms: list[str]) -> bool:
    """A model exists in which every statement holds and every term in ``terms`` is non-empty."""
    universals = [s for s in stmts if s["form"] in ("all", "no")]
    allowed: list[frozenset[str]] = []
    for mask in range(1 << len(terms)):
        region = frozenset(t for i, t in enumerate(terms) if mask >> i & 1)
        if all(_cat_ok(u, region) for u in universals):
            allowed.append(region)
    for s in stmts:
        if s["form"] in ("some", "some_not") and not any(_cat_ok(s, r) for r in allowed):
            return False
    return all(any(t in r for r in allowed) for t in terms)


def _cat_entails(premises: list[Stmt], claim: Stmt) -> bool | None:
    terms = _cat_terms([*premises, claim])
    if not _cat_consistent(premises, terms):
        return None
    negation = {"form": NEG_FORM[claim["form"]], "a": claim["a"], "b": claim["b"]}
    return not _cat_consistent([*premises, negation], terms)


def _ev(f: Any, val: dict[str, bool]) -> bool:
    if isinstance(f, str):
        return val[f]
    op = f[0]
    if op == "not":
        return not _ev(f[1], val)
    if op == "and":
        return all(_ev(x, val) for x in f[1:])
    if op == "or":
        return any(_ev(x, val) for x in f[1:])
    if op == "imp":
        return (not _ev(f[1], val)) or _ev(f[2], val)
    if op == "iff":
        return _ev(f[1], val) == _ev(f[2], val)
    count = sum(val[x] for x in f[2])
    if op == "exactly":
        return count == f[1]
    if op == "atleast":
        return count >= f[1]
    if op == "atmost":
        return count <= f[1]
    raise ValueError(f"unknown operator {op!r}")


def _atoms(f: Any) -> set[str]:
    if isinstance(f, str):
        return {f}
    if f[0] in ("exactly", "atleast", "atmost"):
        return set(f[2])
    out: set[str] = set()
    for x in f[1:]:
        out |= _atoms(x)
    return out


def _models(formulas: list[Any], atoms: list[str]) -> list[dict[str, bool]]:
    out = []
    for bits in itertools.product((False, True), repeat=len(atoms)):
        val = dict(zip(atoms, bits, strict=True))
        if all(_ev(f, val) for f in formulas):
            out.append(val)
    return out


def _prop_entails(premises: list[Any], claim: Any) -> bool | None:
    atoms: set[str] = _atoms(claim)
    for p in premises:
        atoms |= _atoms(p)
    models = _models(premises, sorted(atoms))
    if not models:
        return None
    return all(_ev(claim, v) for v in models)


def _entails(system: str, premises: list[Any], claim: Any) -> bool | None:
    return _cat_entails(premises, claim) if system == "categorical" else _prop_entails(premises, claim)


def _consistent(system: str, premises: list[Any]) -> bool:
    if system == "categorical":
        return _cat_consistent(premises, _cat_terms(premises))
    atoms: set[str] = set()
    for p in premises:
        atoms |= _atoms(p)
    return bool(_models(premises, sorted(atoms)))


def _entail_answer(world: dict[str, Any], premises: list[Any]) -> Answer | None:
    """The gold rule of the syllogism, propositional and must kinds applied to ``premises``.
    None when the premises are inconsistent; ``SEVERAL`` when a must reading entails several."""
    system = world["system"]
    if not _consistent(system, premises):
        return None
    if world["kind"] != "must":
        result = _entails(system, premises, world["claim"])
        return result
    hits = [oid for oid, st in sorted(world["options"].items()) if _entails(system, premises, st)]
    return hits[0] if len(hits) == 1 else SEVERAL


def _knight_models(world: dict[str, Any], extra: list[Any] | None = None) -> list[dict[str, bool]]:
    ids = [p["id"] for p in world["people"]]
    formulas: list[Any] = [["iff", s["speaker"], s["says"]] for s in world["statements"]]
    return _models(formulas + (extra or []), ids)


def _order_ok(pos: dict[str, int], c: dict[str, Any]) -> bool:
    kind = c["kind"]
    if kind == "before":
        return pos[c["a"]] < pos[c["b"]]
    if kind == "next":
        return pos[c["b"]] == pos[c["a"]] + 1
    if kind == "at":
        return pos[c["a"]] == c["pos"]
    if kind == "not_at":
        return pos[c["a"]] != c["pos"]
    if kind == "adjacent":
        return abs(pos[c["a"]] - pos[c["b"]]) == 1
    if kind == "apart":
        return abs(pos[c["a"]] - pos[c["b"]]) > 1
    if kind == "gate":
        return (pos[c["a"]] < pos[c["b"]]) == (c["ta"] < c["tb"])
    raise ValueError(f"unknown constraint {kind!r}")


def _order_answer(items: list[str], constraints: list[dict[str, Any]], slot: int, unknown: str) -> str | None:
    """The item in position ``slot`` in every consistent order, else ``unknown``; None if none."""
    seen: set[str] = set()
    for perm in itertools.permutations(items):
        pos = {item: i + 1 for i, item in enumerate(perm)}
        if all(_order_ok(pos, c) for c in constraints):
            seen.add(perm[slot - 1])
            if len(seen) > 1:
                return unknown
    if not seen:
        return None
    return next(iter(seen))


# --------------------------------------------------------------------------------------------
# Naive readers
# --------------------------------------------------------------------------------------------


def _converse(s: Stmt) -> Stmt:
    return {"form": s["form"], "a": s["b"], "b": s["a"]}


def _conversion_reading(premises: list[Stmt]) -> list[Stmt]:
    return premises + [_converse(s) for s in premises if s["form"] in ("all", "some_not")]


def _some_all_reading(premises: list[Stmt]) -> list[Stmt]:
    swap = {"some": "all", "some_not": "no"}
    return [{**s, "form": swap.get(s["form"], s["form"])} for s in premises]


def _affirming_reading(premises: list[Any]) -> list[Any]:
    return [["iff", p[1], p[2]] if isinstance(p, list) and p[0] == "imp" else p for p in premises]


def _rename(f: Any, mapping: dict[str, str]) -> Any:
    if isinstance(f, str):
        return mapping.get(f, f)
    if isinstance(f, dict):
        return {**f, "a": mapping.get(f["a"], f["a"]), "b": mapping.get(f["b"], f["b"])}
    if f[0] in ("exactly", "atleast", "atmost"):
        return [f[0], f[1], [mapping.get(x, x) for x in f[2]]]
    return [f[0], *(_rename(x, mapping) for x in f[1:])]


def _twins(world: dict[str, Any]) -> dict[str, str]:
    return {vid: v["twin"] for vid, v in world["vocab"].items() if v["role"] == "lookalike"}


def _premise_set(world: dict[str, Any], regime: str) -> tuple[list[Any], list[Any]]:
    """(premises other than distractors, distractors) as shown in ``regime``."""
    core = world["premises"]
    if regime == "fair":
        return list(core), []
    expanded = {c["replaces"] for c in world["chains"]}
    steps = [s for c in world["chains"] for s in c["steps"]]
    return [p for i, p in enumerate(core) if i not in expanded] + steps, list(world["distractors"])


def _entail_fired(world: dict[str, Any], regime: str, gold: Answer) -> tuple[list[str], list[str]]:
    """(traps that fire, trap shapes present) for the syllogism, propositional and must kinds."""
    base, distractors = _premise_set(world, regime)
    shown = base + distractors
    fired: set[str] = set()
    shapes: set[str] = set()

    def check(trap: str, premises: list[Any]) -> None:
        shapes.add(trap)
        naive = _entail_answer(world, premises)
        if naive is not None and naive != gold:
            fired.add(trap)

    if world["system"] == "categorical":
        if any(s["form"] in ("all", "some_not") for s in shown):
            check("illicit_conversion", _conversion_reading(shown))
        if any(s["form"] in ("some", "some_not") for s in shown):
            check("some_vs_all", _some_all_reading(shown))
    elif any(isinstance(p, list) and p[0] == "imp" for p in shown):
        check("affirming_the_consequent", _affirming_reading(shown))
    if distractors:
        mapping = _twins(world)
        check("distractor_premise", base + [_rename(d, mapping) for d in distractors])
    return [t for t in TRAPS if t in fired], [t for t in TRAPS if t in shapes]


def _knights_fired(world: dict[str, Any], regime: str, gold: Answer) -> tuple[list[str], list[str]]:
    """The naive reader takes the visitor's remark as true. The solution is unique, so the remark
    misleads exactly when it is false under the solution (trusting it rules the gold out)."""
    visitor = world["visitor"]
    if regime == "fair" or visitor is None:
        return [], []
    fired = not _ev(visitor["says"], world["options"][str(gold)])
    return (["distractor_premise"] if fired else []), ["distractor_premise"]


def _option_for(world: dict[str, Any], model: dict[str, bool]) -> str:
    return next(oid for oid, assign in sorted(world["options"].items()) if assign == model)


def _ordering_fired(world: dict[str, Any], regime: str, gold: Answer) -> tuple[list[str], list[str]]:
    if regime == "fair" or not world["distractors"]:
        return [], []
    mapping = {o["id"]: o["twin"] for o in world["dock_b"]}
    items = [i["id"] for i in world["items"]]
    naive = _order_answer(
        items,
        world["constraints"] + [_rename_constraint(c, mapping) for c in world["distractors"]],
        world["slot"],
        world["unknown_id"],
    )
    fired = naive is not None and naive != gold
    return (["distractor_premise"] if fired else []), ["distractor_premise"]


def _rename_constraint(c: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    return {k: (mapping.get(v, v) if k in ("a", "b") else v) for k, v in c.items()}


# --------------------------------------------------------------------------------------------
# Text helpers
# --------------------------------------------------------------------------------------------


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _cat_text(s: Stmt, vocab: dict[str, Any], style: int = 0) -> str:
    return CAT_TEMPLATES[s["form"]][style].format(a=vocab[s["a"]]["text"], b=vocab[s["b"]]["text"])


def _lit_text(f: Any, vocab: dict[str, Any]) -> str:
    if isinstance(f, str):
        return vocab[f]["text"]
    assert f[0] == "not" and isinstance(f[1], str)
    return vocab[f[1]]["neg"]


def _is_lit(f: Any) -> bool:
    return isinstance(f, str) or (f[0] == "not" and isinstance(f[1], str))


def _neg_lit(f: Any) -> Any:
    return f[1] if isinstance(f, list) else ["not", f]


def _prop_clause(f: Any, vocab: dict[str, Any]) -> str:
    """A formula as a clause without a final period (used for claims and options)."""
    if _is_lit(f):
        return _lit_text(f, vocab)
    op = f[0]
    if op == "imp":
        return f"if {_lit_text(f[1], vocab)}, then {_lit_text(f[2], vocab)}"
    if op == "or":
        return f"{_lit_text(f[1], vocab)}, or {_lit_text(f[2], vocab)}, or both"
    if op == "and":
        return f"{_lit_text(f[1], vocab)}, and {_lit_text(f[2], vocab)}"
    if op == "not" and f[1][0] == "and":
        return f"not both of these hold: {_lit_text(f[1][1], vocab)}; {_lit_text(f[1][2], vocab)}"
    raise ValueError(f"cannot render {f!r}")


def _prop_text(f: Any, vocab: dict[str, Any], style: int = 0) -> str:
    """A formula as a sentence; style 0 is the canonical wording."""
    if _is_lit(f):
        return _cap(_lit_text(f, vocab)) + "."
    op = f[0]
    if op == "imp":
        a, b = _lit_text(f[1], vocab), _lit_text(f[2], vocab)
        return [f"If {a}, then {b}.", f"{_cap(b)} whenever {a}.", f"Whenever {a}, {b}."][style]
    if op == "or":
        a, b = _lit_text(f[1], vocab), _lit_text(f[2], vocab)
        return [
            f"{_cap(a)}, or {b}, or both.",
            f"At least one of these holds: {a}; {b}.",
            f"Either {a} or {b} (possibly both).",
        ][style]
    if op == "not" and f[1][0] == "and":
        a, b = _lit_text(f[1][1], vocab), _lit_text(f[1][2], vocab)
        return [
            f"Not both of these hold: {a}; {b}.",
            f"It is not the case that both {a} and {b}.",
            f"At most one of these holds: {a}; {b}.",
        ][style]
    return _cap(_prop_clause(f, vocab)) + "."


def _stmt_text(world: dict[str, Any], s: Any, style: int = 0) -> str:
    if world["system"] == "categorical":
        return _cat_text(s, world["vocab"], style)
    return _prop_text(s, world["vocab"], style)


def _join_names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _knight_cond(f: Any, names: dict[str, str]) -> str:
    """Third-person truth condition of a statement about the islanders."""
    if isinstance(f, str):
        return f"{names[f]} is a knight"
    op = f[0]
    if op == "not":
        g = f[1]
        if isinstance(g, str):
            return f"{names[g]} is a knave"
        if g[0] == "iff":
            return f"{names[g[1]]} and {names[g[2]]} are of different kinds"
        return f"it is not the case that {_knight_cond(g, names)}"
    if op == "and":
        return " and ".join(_knight_cond(x, names) for x in f[1:])
    if op == "or":
        return " or ".join(_knight_cond(x, names) for x in f[1:]) + " (or both)"
    if op == "imp":
        return f"{_knight_cond(f[2], names)} or {_knight_cond(['not', f[1]], names)} (or both)"
    if op == "iff":
        return f"{names[f[1]]} and {names[f[2]]} are both knights or both knaves"
    who = _join_names([names[x] for x in f[2]])
    word = {"exactly": "exactly", "atleast": "at least", "atmost": "at most"}[op]
    return f"{word} {f[1]} of {who} {'is a knight' if f[1] == 1 and op == 'exactly' else 'are knights'}"


def _speech(st: dict[str, Any], names: dict[str, str], n: int, style: int) -> str:
    """What the speaker says, in the first person. Style 0 is plain; 1 and 2 are roundabout."""
    form, o = st["form"], st["others"]
    a = names[o[0]] if o else ""
    b = names[o[1]] if len(o) > 1 else ""
    k = st.get("k", 0)
    table: dict[str, list[str]] = {
        "knave": [f"{a} is a knave.", f"{a} is not a knight.", f"{a} never tells the truth."],
        "knight": [f"{a} is a knight.", f"{a} is not a knave.", f"{a} never lies."],
        "both_knaves": [
            f"{a} and I are both knaves.",
            f"Neither {a} nor I ever tells the truth.",
            f"{a} is a knave, and so am I.",
        ],
        "one_knave": [
            f"At least one of {a} and me is a knave.",
            f"{a} and I are not both knights.",
            f"It is not true that {a} and I both tell the truth.",
        ],
        "same": [
            f"{a} and I are the same kind.",
            f"{a} is a knight if and only if I am a knight.",
            f"{a} and I are either both truthful or both liars.",
        ],
        "different": [
            f"{a} and I are of different kinds.",
            f"Exactly one of {a} and me tells the truth.",
            f"{a} is a knight if and only if I am a knave.",
        ],
        "if_me_knave": [
            f"If I am a knight, then {a} is a knave.",
            f"{a} is a knave, provided that I am a knight.",
            f"Either I am a knave or {a} is a knave (or both).",
        ],
        "count": [
            f"Exactly {k} of us {'is a knight' if k == 1 else 'are knights'}.",
            f"Exactly {n - k} of us {'is a knave' if n - k == 1 else 'are knaves'}.",
            f"Among the {n} of us, the knights number exactly {k}.",
        ],
        "one_of_two": [
            f"{a} or {b} is a knight, or both are.",
            f"{a} and {b} are not both knaves.",
            f"At least one of {a} and {b} tells the truth.",
        ],
        "pair_same": [
            f"{a} and {b} are the same kind.",
            f"{a} is a knight if and only if {b} is a knight.",
            f"{a} and {b} are either both truthful or both liars.",
        ],
    }
    return table[form][style]


def _visitor_text(v: dict[str, Any], names: dict[str, str], n: int) -> str:
    f = v["says"]
    if isinstance(f, str):
        return f"{names[f]} is a knight."
    if f[0] == "not":
        return f"{names[f[1]]} is a knave."
    k = f[1]
    return f"Exactly {k} of the islanders here {'is a knight' if k == 1 else 'are knights'}."


def _clock(t: str, twelve: bool) -> str:
    if not twelve:
        return t
    h, m = (int(x) for x in t.split(":"))
    suffix = "a.m." if h < 12 else "p.m."
    return f"{(h % 12) or 12}:{m:02d} {suffix}"


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class LogicGenerator(Generator):
    spec = FamilySpec(
        code="G22",
        name="logic",
        version=1,
        domain="reasoning",
        title="Solver-checked logic: syllogisms, entailment, knights and knaves, orderings",
        skills=("deduction",),
        default_count=150,
    )

    # ---------------------------------------------------------------- labels

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        slot = balanced_slot(name, index, 2 * len(KINDS), salt="kind_truth")
        kind = KINDS[slot // 2]
        # occurrence number of this kind: each block of 10 indices holds each kind exactly twice
        j = 2 * (index // (2 * len(KINDS))) + slot % 2
        bait = balanced_slot(name, index, 4, salt="bait") < 3
        dbait = balanced_slot(name, index, 2, salt="dbait") == 0
        big = balanced_slot(name, index, 2, salt="size") == 0
        if kind in ("syllogism", "propositional"):
            world = self._entail_world(rng, kind, truth=slot % 2 == 0, bait=bait, dbait=dbait, big=big)
        elif kind == "must":
            system = "categorical" if balanced_slot(name, index, 2, salt="system") == 0 else "propositional"
            rank = balanced_slot(name, j, 4, salt="rank:must")
            world = self._must_world(rng, system, rank=rank, bait=bait, dbait=dbait, big=big)
        elif kind == "knights":
            n = 2 + balanced_slot(name, j, 2, salt="n:knights")
            rank = balanced_slot(name, j, 8, salt="rank:knights") % (2**n)
            world = self._knights_world(rng, n, rank=rank, dbait=dbait)
        else:
            n = 4 + balanced_slot(name, j, 2, salt="n:ordering")
            rank = balanced_slot(name, j, 30, salt="rank:ordering") % (n + 1)
            world = self._ordering_world(rng, n, rank=rank, dbait=dbait)
        world["q_style"] = rng.randrange(3)
        return world

    # ---------------------------------------------------------------- vocabularies

    def _cat_vocab(self, rng: random.Random, core: list[str], n_chain: int) -> tuple[str, dict[str, Any]]:
        theme = rng.choice(CAT_THEME_KEYS)
        pairs = list(CAT_THEMES[theme]["pairs"])
        rng.shuffle(pairs)
        vocab: dict[str, Any] = {}
        for tid, (text, alt) in zip(core, pairs, strict=False):
            if rng.random() < 0.5:
                text, alt = alt, text
            vocab[tid] = {"text": text, "role": "core", "twin": None}
            vocab[f"alt_{tid}"] = {"text": alt, "role": "lookalike", "twin": tid}
        for i, (text, _alt) in enumerate(pairs[len(core) : len(core) + n_chain]):
            vocab[f"x{i + 1}"] = {"text": text, "role": "chain", "twin": None}
        return theme, vocab

    def _prop_vocab(self, rng: random.Random, core: list[str], n_chain: int) -> dict[str, Any]:
        templates = rng.sample(ATOM_TEMPLATES, len(core) + n_chain)
        used_n: set[int] = set()
        places = list(PLACE_PAIRS)
        rng.shuffle(places)
        vocab: dict[str, Any] = {}

        def fill(tpl: tuple[str, str, str]) -> tuple[str, str]:
            if tpl[2] == "place":
                a, b = places.pop()
                return (a, b) if rng.random() < 0.5 else (b, a)
            while True:
                tens, ones = rng.sample(range(1, 10), 2)
                x, y = 10 * tens + ones, 10 * ones + tens
                if x not in used_n and y not in used_n:
                    used_n.update((x, y))
                    return str(x), str(y)

        for i, tpl in enumerate(templates):
            x, y = fill(tpl)
            if i < len(core):
                aid = core[i]
                vocab[aid] = {
                    "text": tpl[0].format(x=x),
                    "neg": tpl[1].format(x=x),
                    "role": "core",
                    "twin": None,
                }
                vocab[f"alt_{aid}"] = {
                    "text": tpl[0].format(x=y),
                    "neg": tpl[1].format(x=y),
                    "role": "lookalike",
                    "twin": aid,
                }
            else:
                cid = f"x{i - len(core) + 1}"
                vocab[cid] = {
                    "text": tpl[0].format(x=x),
                    "neg": tpl[1].format(x=x),
                    "role": "chain",
                    "twin": None,
                }
        return vocab

    # ---------------------------------------------------------------- premise samplers

    def _cat_premises(self, rng: random.Random, core: list[str]) -> list[Stmt]:
        out = []
        for u, v in itertools.pairwise(core):
            a, b = (u, v) if rng.random() < 0.5 else (v, u)
            out.append({"form": rng.choice(FORMS), "a": a, "b": b})
        rng.shuffle(out)
        return out

    def _prop_premises(self, rng: random.Random, atoms: list[str], n_prem: int) -> list[Any]:
        def lit(a: str) -> Any:
            return a if rng.random() < 0.6 else ["not", a]

        def rel(u: str, v: str) -> Any:
            kind = rng.choices(("imp", "or", "nand"), weights=(5, 2, 1))[0]
            if kind == "imp":
                return ["imp", lit(u), lit(v)] if rng.random() < 0.7 else ["imp", lit(v), lit(u)]
            if kind == "or":
                return ["or", lit(u), lit(v)]
            return ["not", ["and", lit(u), lit(v)]]

        out = [rel(u, v) for u, v in itertools.pairwise(atoms)]
        if n_prem > len(out):
            if rng.random() < 0.6:
                out.append(lit(rng.choice(atoms)))
            else:
                out.append(rel(atoms[0], atoms[-1]))
        elif rng.random() < 0.35:
            out[rng.randrange(len(out))] = lit(rng.choice(atoms))
        rng.shuffle(out)
        return out

    def _prop_candidates(self, atoms: list[str]) -> list[Any]:
        lits: list[Any] = [x for a in atoms for x in (a, ["not", a])]
        out: list[Any] = list(lits)
        for x, y in itertools.permutations(lits, 2):
            ax, ay = _atoms(x), _atoms(y)
            if ax == ay:
                continue
            out.append(["imp", x, y])
            if repr(x) < repr(y):
                out.append(["or", x, y])
        return out

    def _cat_candidates(self, pairs: list[tuple[str, str]]) -> list[Stmt]:
        return [{"form": f, "a": a, "b": b} for a, b in pairs for f in FORMS]

    def _trivial(self, system: str, premises: list[Any], claim: Any) -> bool:
        """The claim restates one premise, one premise alone entails it, or it holds only vacuously
        (a conditional whose antecedent is ruled out or whose consequent is entailed outright, a
        disjunction with an entailed disjunct)."""
        if any(p == claim or _entails(system, [p], claim) for p in premises):
            return True
        if system == "propositional" and isinstance(claim, list) and claim[0] in ("imp", "or"):
            first = _neg_lit(claim[1]) if claim[0] == "imp" else claim[1]
            return bool(_entails(system, premises, first) or _entails(system, premises, claim[2]))
        return False

    # ---------------------------------------------------------------- chains and distractors

    def _chain(self, system: str, premise: Any, x: str) -> list[Any]:
        if system == "categorical":
            f, a, b = premise["form"], premise["a"], premise["b"]
            first = "all" if f in ("all", "no") else "some"
            second = "all" if f in ("all", "some") else "no"
            return [{"form": first, "a": a, "b": x}, {"form": second, "a": x, "b": b}]
        if _is_lit(premise):
            return [x, ["imp", x, premise]]
        return [["imp", premise[1], x], ["imp", x, premise[2]]]

    def _distractor(self, rng: random.Random, system: str, core: list[str]) -> Any:
        target = rng.choice(core)
        alt = f"alt_{target}"
        other = rng.choice([c for c in core if c != target])
        if system == "categorical":
            a, b = (alt, other) if rng.random() < 0.6 else (other, alt)
            return {"form": rng.choice(FORMS), "a": a, "b": b}
        la = alt if rng.random() < 0.6 else ["not", alt]
        lo = other if rng.random() < 0.6 else ["not", other]
        kind = rng.choices(("imp1", "imp2", "or", "fact"), weights=(3, 2, 1, 1))[0]
        if kind == "imp1":
            return ["imp", la, lo]
        if kind == "imp2":
            return ["imp", lo, la]
        if kind == "or":
            return ["or", la, lo]
        return la

    def _add_stress(
        self,
        rng: random.Random,
        world: dict[str, Any],
        gold: Answer,
        core_ids: list[str],
        n_chain: int,
        dbait: bool,
    ) -> None:
        """Chains (one or two premises spelled out through fresh intermediate terms) and 1-3
        lookalike distractors, all checked to leave the gold unchanged."""
        system = world["system"]
        chainable = [
            i
            for i, p in enumerate(world["premises"])
            if system == "categorical" or _is_lit(p) or p[0] == "imp"
        ]
        idx = rng.sample(chainable, min(n_chain, len(chainable)))
        world["chains"] = [
            {"replaces": i, "steps": self._chain(system, world["premises"][i], f"x{k + 1}")}
            for k, i in enumerate(sorted(idx))
        ]
        base, _ = _premise_set(world, "stress")
        if _entail_answer(world, base) != gold:
            raise AssertionError("a chain changed the gold")
        mapping = _twins(world)
        fallback: list[Any] | None = None
        for attempt in range(120):
            count = rng.randint(1, 3)
            ds = [self._distractor(rng, system, core_ids) for _ in range(count)]
            if _entail_answer(world, base + ds) != gold:
                continue
            naive = _entail_answer(world, base + [_rename(d, mapping) for d in ds])
            fires = naive is not None and naive != gold
            if fires == dbait or attempt >= 100:
                world["distractors"] = ds
                return
            fallback = fallback or ds
        world["distractors"] = fallback or []

    # ---------------------------------------------------------------- entailment worlds

    def _entail_world(
        self, rng: random.Random, kind: str, *, truth: bool, bait: bool, dbait: bool, big: bool
    ) -> dict[str, Any]:
        system = "categorical" if kind == "syllogism" else "propositional"
        if system == "categorical":
            core = ["S", "M", "N", "P"] if big else ["S", "M", "P"]
        else:
            core = ["p", "q", "r"]
        n_prem = 3 if big else 2
        n_chain = 2 if big and rng.random() < 0.5 else 1
        if system == "categorical":
            theme, vocab = self._cat_vocab(rng, core, n_chain)
        else:
            theme, vocab = rng.choice(PROP_SOURCES), self._prop_vocab(rng, core, n_chain)
        world: dict[str, Any] = {"kind": kind, "system": system, "theme": theme, "vocab": vocab}
        chosen: tuple[list[Any], Any] | None = None
        for attempt in range(600):
            if system == "categorical":
                premises: list[Any] = self._cat_premises(rng, core)
                cands: list[Any] = self._cat_candidates([("S", "P"), ("P", "S")])
            else:
                premises = self._prop_premises(rng, core, n_prem)
                cands = self._prop_candidates(core)
            if not _consistent(system, premises):
                continue
            good = [c for c in cands if _entails(system, premises, c) is truth and c not in premises]
            if truth:
                good = [c for c in good if not self._trivial(system, premises, c)] or (
                    good if attempt > 400 else []
                )
            if not good:
                continue
            probe = dict(world, premises=premises, chains=[], distractors=[])
            baited = [c for c in good if _entail_fired(dict(probe, claim=c), "fair", truth)[0]]
            plain = [c for c in good if c not in baited]
            want = baited if (bait and not truth) else plain
            if not want and attempt < 500:
                continue
            chosen = (premises, rng.choice(want or good))
            break
        assert chosen is not None, "no premise set found"
        world["premises"], world["claim"] = chosen
        world["chains"], world["distractors"] = [], []
        self._add_stress(rng, world, truth, core, n_chain, dbait)
        return world

    def _must_world(
        self, rng: random.Random, system: str, *, rank: int, bait: bool, dbait: bool, big: bool
    ) -> dict[str, Any]:
        if system == "categorical":
            core = ["S", "M", "N", "P"] if big else ["S", "M", "P"]
        else:
            core = ["p", "q", "r"]
        n_prem = 3 if big else 2
        n_chain = 1
        if system == "categorical":
            theme, vocab = self._cat_vocab(rng, core, n_chain)
        else:
            theme, vocab = rng.choice(PROP_SOURCES), self._prop_vocab(rng, core, n_chain)
        letters = sorted(rng.choice(LETTER_SETS_4))
        world: dict[str, Any] = {"kind": "must", "system": system, "theme": theme, "vocab": vocab}
        for attempt in range(800):
            if system == "categorical":
                premises: list[Any] = self._cat_premises(rng, core)
                cands: list[Any] = self._cat_candidates(list(itertools.permutations(core, 2)))
            else:
                premises = self._prop_premises(rng, core, n_prem)
                cands = self._prop_candidates(core)
            if not _consistent(system, premises):
                continue
            cands = [c for c in cands if c not in premises]
            entailed = [c for c in cands if _entails(system, premises, c)]
            others = [c for c in cands if c not in entailed]
            golds = [c for c in entailed if not self._trivial(system, premises, c)]
            if not golds or len(others) < 3:
                continue
            gold = rng.choice(golds)
            if system == "categorical":
                readings = [_conversion_reading(premises), _some_all_reading(premises)]
            else:
                readings = [_affirming_reading(premises)]
            readings = [r for r in readings if _consistent(system, r)]
            baitable = [c for c in others if any(_entails(system, r, c) for r in readings)]
            safe = [c for c in others if c not in baitable]
            if bait:
                if not baitable and attempt < 600:
                    continue
                n_bait = min(len(baitable), rng.choice((1, 1, 2)))
                picks = rng.sample(baitable, n_bait)
                rest = [c for c in others if c not in picks]
                picks += rng.sample(rest, 3 - n_bait)
            else:
                if len(safe) < 3:
                    if attempt < 600:
                        continue
                    safe = others
                picks = rng.sample(safe, 3)
            rng.shuffle(picks)
            picks.insert(rank, gold)
            world["premises"] = premises
            world["options"] = dict(zip(letters, picks, strict=True))
            world["chains"], world["distractors"] = [], []
            if _entail_answer(world, premises) != letters[rank]:
                continue
            self._add_stress(rng, world, letters[rank], core, n_chain, dbait)
            return world
        raise AssertionError("no must world found")

    # ---------------------------------------------------------------- knights

    def _knight_statement(self, rng: random.Random, speaker: str, ids: list[str]) -> dict[str, Any]:
        others = [x for x in ids if x != speaker]
        o = rng.choice(others)
        forms = ["knave", "knight", "both_knaves", "one_knave", "same", "different", "if_me_knave", "count"]
        if len(others) >= 2:
            forms += ["one_of_two", "pair_same"]
        form = rng.choice(forms)
        if form == "knave":
            return {"form": form, "others": [o], "says": ["not", o]}
        if form == "knight":
            return {"form": form, "others": [o], "says": o}
        if form == "both_knaves":
            return {"form": form, "others": [o], "says": ["and", ["not", speaker], ["not", o]]}
        if form == "one_knave":
            return {"form": form, "others": [o], "says": ["or", ["not", speaker], ["not", o]]}
        if form == "same":
            return {"form": form, "others": [o], "says": ["iff", speaker, o]}
        if form == "different":
            return {"form": form, "others": [o], "says": ["not", ["iff", speaker, o]]}
        if form == "if_me_knave":
            return {"form": form, "others": [o], "says": ["imp", speaker, ["not", o]]}
        if form == "count":
            k = rng.randint(0, len(ids))
            return {"form": form, "others": [], "k": k, "says": ["exactly", k, list(ids)]}
        o1, o2 = rng.sample(others, 2)
        if form == "one_of_two":
            return {"form": form, "others": [o1, o2], "says": ["or", o1, o2]}
        return {"form": form, "others": [o1, o2], "says": ["iff", o1, o2]}

    def _knights_world(self, rng: random.Random, n: int, *, rank: int, dbait: bool) -> dict[str, Any]:
        names = rng.sample(KNIGHT_NAMES, n)
        ids = [chr(ord("a") + i) for i in range(n)]
        people = [{"id": i, "name": nm} for i, nm in zip(ids, names, strict=True)]
        assignments = [
            dict(zip(ids, bits, strict=True)) for bits in itertools.product((True, False), repeat=n)
        ]
        target = rng.choice(assignments)
        letters = sorted(rng.choice(LETTER_SETS_4 if n == 2 else LETTER_SETS_8))
        others = [a for a in assignments if a != target]
        rng.shuffle(others)
        others.insert(rank, target)
        options = dict(zip(letters, others, strict=True))
        world: dict[str, Any] = {
            "kind": "knights",
            "island": rng.choice(ISLANDS),
            "people": people,
            "options": options,
            "visitor": None,
        }
        for _ in range(5000):
            statements = []
            for pid in ids:
                for _try in range(50):
                    st = self._knight_statement(rng, pid, ids)
                    if _ev(st["says"], target) == target[pid]:
                        statements.append({"speaker": pid, **st})
                        break
            if len(statements) < n and not (n == 3 and len(statements) == n - 1):
                continue
            world["statements"] = statements
            models = _knight_models(world)
            if len(models) == 1 and models[0] == target:
                break
        else:
            raise AssertionError("no knights world found")
        # visitor remark (stress only): false under the solution when aiming to fire
        candidates: list[Any] = [
            *ids,
            *(["not", x] for x in ids),
            *(["exactly", k, list(ids)] for k in range(n + 1)),
        ]
        fitting = [f for f in candidates if _ev(f, target) != dbait]
        if rng.random() < 0.85:
            world["visitor"] = {"who": rng.choice(VISITORS), "says": rng.choice(fitting)}
        return world

    # ---------------------------------------------------------------- ordering

    def _ordering_world(self, rng: random.Random, n: int, *, rank: int, dbait: bool) -> dict[str, Any]:
        picks = rng.sample(CARRIERS, n)
        items = [{"id": cid, "name": name} for cid, name, _twin in picks]
        twins = {cid: twin for cid, _name, twin in picks}
        unknown = rng.choice(UNKNOWN_IDS)
        ids = [i["id"] for i in items]
        order_ids = sorted([*ids, unknown])
        gold = order_ids[rank]
        slot = rng.randint(1, n)
        for _ in range(2000):
            perm = list(ids)
            rng.shuffle(perm)
            if gold != unknown:
                perm.remove(gold)
                perm.insert(slot - 1, gold)
            pos = {item: i + 1 for i, item in enumerate(perm)}
            minute = rng.randint(5 * 60, 8 * 60)
            times: dict[str, str] = {}
            for item in perm:
                times[item] = f"{minute // 60:02d}:{minute % 60:02d}"
                minute += rng.randint(3, 25)
            pool: list[dict[str, Any]] = []
            for a, b in itertools.permutations(perm, 2):
                if pos[a] < pos[b]:
                    pool.append({"kind": "before", "a": a, "b": b})
                if pos[b] == pos[a] + 1:
                    pool.append({"kind": "next", "a": a, "b": b})
                if a < b:
                    pool.append(
                        {"kind": "adjacent" if abs(pos[a] - pos[b]) == 1 else "apart", "a": a, "b": b}
                    )
            for a in perm:
                if not (a == gold and pos[a] == slot):
                    pool.append({"kind": "at", "a": a, "pos": pos[a]})
                for p in range(1, n + 1):
                    if p != pos[a]:
                        pool.append({"kind": "not_at", "a": a, "pos": p})
            rng.shuffle(pool)
            n_gate = rng.choice((1, 1, 2))
            constraints = []
            for a, b in rng.sample(list(itertools.combinations(perm, 2)), n_gate):
                if rng.random() < 0.5:
                    a, b = b, a
                constraints.append({"kind": "gate", "a": a, "ta": times[a], "b": b, "tb": times[b]})
            limit = rng.randint(3, 5)
            for c in pool:
                ans = _order_answer(ids, [*constraints, c], slot, unknown)
                if gold == unknown:
                    if ans == unknown:
                        constraints.append(c)
                    if len(constraints) >= limit:
                        break
                else:
                    constraints.append(c)
                    if ans == gold:
                        break
            if gold != unknown:  # drop redundant non-gate constraints
                for c in list(constraints):
                    if c["kind"] == "gate":
                        continue
                    rest = [x for x in constraints if x is not c]
                    if _order_answer(ids, rest, slot, unknown) == gold:
                        constraints = rest
            if _order_answer(ids, constraints, slot, unknown) != gold or len(constraints) < 2:
                continue
            rng.shuffle(constraints)
            break
        else:
            raise AssertionError("no ordering world found")
        world: dict[str, Any] = {
            "kind": "ordering",
            "site": rng.choice(DOCK_SITES),
            "dock": rng.randint(2, 9),
            "items": items,
            "constraints": constraints,
            "slot": slot,
            "unknown_id": unknown,
            "dock_b": [],
            "distractors": [],
        }
        # dock B: lookalike carriers at a separate dock, with constraints of their own
        mentioned = rng.sample(ids, rng.randint(2, min(3, n)))
        dock_b = [{"id": f"{cid}_b", "name": twins[cid], "twin": cid} for cid in mentioned]
        b_ids = [o["id"] for o in dock_b]
        mapping = {o["id"]: o["twin"] for o in dock_b}
        fallback: list[dict[str, Any]] | None = None
        for attempt in range(150):
            bperm = list(b_ids)
            rng.shuffle(bperm)
            bpos = {x: i + 1 for i, x in enumerate(bperm)}
            pool = [
                {"kind": "before", "a": a, "b": b}
                for a, b in itertools.permutations(bperm, 2)
                if bpos[a] < bpos[b]
            ]
            pool += [{"kind": "at", "a": a, "pos": bpos[a]} for a in bperm]
            ds = rng.sample(pool, rng.randint(1, 2))
            naive = _order_answer(
                ids, constraints + [_rename_constraint(c, mapping) for c in ds], slot, unknown
            )
            fires = naive is not None and naive != gold
            if fires == dbait or attempt >= 120:
                world["dock_b"], world["distractors"] = dock_b, ds
                break
            fallback = fallback or ds
        else:
            world["dock_b"], world["distractors"] = dock_b, fallback or []
        return world

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        kind = world["kind"]
        if kind in ("syllogism", "propositional"):
            result = _entails(world["system"], world["premises"], world["claim"])
            assert result is not None, "inconsistent premises"
            return {"follows": result}
        if kind == "must":
            hits = [
                oid
                for oid, st in sorted(world["options"].items())
                if _entails(world["system"], world["premises"], st)
            ]
            assert len(hits) == 1, f"expected one entailed option, got {hits}"
            return {"must": hits[0]}
        if kind == "knights":
            models = _knight_models(world)
            assert len(models) == 1, "expected a unique assignment"
            return {"roles": _option_for(world, models[0])}
        ans = _order_answer(
            [i["id"] for i in world["items"]], world["constraints"], world["slot"], world["unknown_id"]
        )
        assert ans is not None, "inconsistent constraints"
        return {"slot": ans}

    def explain(self, world: dict[str, Any]) -> str | None:
        gold = next(iter(self.solve(world).values()))
        kind = world["kind"]
        fired, _ = self._fired(world, "stress", gold)
        tail = f"; stress traps: {', '.join(fired)}" if fired else "; stress control"
        if kind in ("syllogism", "propositional", "must"):
            prem = " / ".join(_stmt_text(world, p) for p in world["premises"])
            if kind == "must":
                what = f"only option {gold} ({_stmt_text(world, world['options'][gold])}) is entailed"
            else:
                what = (
                    f"claim '{_stmt_text(world, world['claim'])}' {'follows' if gold else 'does not follow'}"
                )
            return f"{prem} -> {what}{tail}"
        if kind == "knights":
            names = {p["id"]: p["name"] for p in world["people"]}
            assign = world["options"][gold]
            roles = ", ".join(f"{names[k]} {'knight' if v else 'knave'}" for k, v in assign.items())
            return f"unique consistent assignment: {roles} (option {gold}){tail}"
        return (
            f"{len(world['constraints'])} constraints over {len(world['items'])} carriers; "
            f"position {world['slot']} -> {gold}{tail}"
        )

    def _fired(self, world: dict[str, Any], regime: str, gold: Answer) -> tuple[list[str], list[str]]:
        kind = world["kind"]
        if kind == "knights":
            return _knights_fired(world, regime, gold)
        if kind == "ordering":
            return _ordering_fired(world, regime, gold)
        return _entail_fired(world, regime, gold)

    # ---------------------------------------------------------------- rendering

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        gold = next(iter(self.solve(world).values()))
        kind = world["kind"]
        if kind in ("syllogism", "propositional", "must"):
            state, fmt = self._render_entail(world, regime, rng)
        elif kind == "knights":
            state, fmt = self._render_knights(world, regime, rng)
        else:
            state, fmt = self._render_ordering(world, regime, rng)
        traps, shapes = self._fired(world, regime, gold)
        control = not traps
        tags = [f"shape:{t}" for t in shapes] if control else []
        difficulty = self._difficulty(world, regime, traps)
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=difficulty,
            traps=traps,
            control=control,
            tags=tags,
            skills=[kind if kind != "must" else f"must_be_true_{world['system']}"],
        )

    def _difficulty(self, world: dict[str, Any], regime: str, traps: list[str]) -> int:
        kind = world["kind"]
        d = 2
        if kind in ("syllogism", "propositional", "must"):
            d += len(world["premises"]) >= 3
        elif kind == "knights":
            d += len(world["people"]) == 3
        else:
            d += len(world["items"]) == 5
        d += regime == "stress"
        d += bool(traps)
        if (
            kind in ("syllogism", "propositional")
            and regime == "fair"
            and not traps
            and len(world["premises"]) == 2
        ):
            d -= 1
        return max(1, min(5, d))

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        kind, style = world["kind"], world["q_style"]
        if kind in ("syllogism", "propositional"):
            text = [
                "Does the claim stated in the record follow necessarily from the premises?",
                "Is the claim in the record guaranteed by the premises listed there?",
                "Given only the premises in the record, must the stated claim be true?",
            ][style]
            return {
                "follows": {
                    "type": "noul",
                    "instructions": text,
                    "criteria": {
                        "true": "The premises guarantee the claim",
                        "false": "The premises do not guarantee the claim",
                    },
                }
            }
        if kind == "must":
            text = [
                "Which one of these statements must be true, given the premises in the record?",
                "Given the premises in the record, which statement is necessarily true?",
                "Which statement is guaranteed by the premises in the record?",
            ][style]
            return {
                "must": {
                    "type": "choice",
                    "instructions": text,
                    "criteria": {oid: _stmt_text(world, st) for oid, st in sorted(world["options"].items())},
                }
            }
        if kind == "knights":
            names = {p["id"]: p["name"] for p in world["people"]}
            text = [
                "Which assignment of knights and knaves is consistent with every islander's statement?",
                "Who is a knight and who is a knave, given the islanders' statements?",
                "Which combination of knights and knaves fits all the statements made by the islanders?",
            ][style]
            criteria = {
                oid: "; ".join(f"{names[k]}: {'knight' if v else 'knave'}" for k, v in assign.items())
                for oid, assign in sorted(world["options"].items())
            }
            return {"roles": {"type": "choice", "instructions": text, "criteria": criteria}}
        ordinal = ORDINALS[world["slot"] - 1]
        text = [
            f"Which carrier arrived {ordinal} at the dock, if the information settles it?",
            f"Who was the {ordinal} carrier to arrive, or is it not determined?",
            f"Which carrier holds the {ordinal} arrival position, if that can be determined?",
        ][style]
        criteria = {i["id"]: i["name"] for i in world["items"]} | {world["unknown_id"]: UNKNOWN_TEXT}
        return {"slot": {"type": "choice", "instructions": text, "criteria": dict(sorted(criteria.items()))}}

    # entailment kinds ---------------------------------------------------------------------

    def _conventions(self, world: dict[str, Any], rng: random.Random) -> str:
        if world["system"] == "categorical":
            return rng.choice(
                [
                    "Reading rules: 'some' means at least one, possibly all; every group named in this record has "
                    "at least one member; a statement follows only if it is true in every situation where all the "
                    "premises are true.",
                    "How to read this: each group mentioned here is non-empty; 'some' means one or more and does not "
                    "exclude 'all'; something is guaranteed only when no situation satisfying every premise makes "
                    "it false.",
                    "Conventions: 'some X' means at least one X (it may be all of them); none of the groups named is "
                    "empty; a conclusion follows when every situation consistent with the premises makes it true.",
                ]
            )
        return rng.choice(
            [
                "Reading rules: each statement about a door, truck, crew or system is simply true or false; "
                "'if A, then B' rules out only A true with B false; 'or' allows both; a statement follows only if "
                "it is true in every situation where all the premises are true.",
                "How to read this: every fact here is either true or false; an 'if ... then' premise is broken only "
                "when its first part holds and its second does not; 'or' is inclusive; something is guaranteed only "
                "when no situation satisfying every premise makes it false.",
                "Conventions: facts are two-valued; 'if A, then B' excludes only the case A true and B false; "
                "'either A or B' permits both; a conclusion follows when every situation consistent with the "
                "premises makes it true.",
            ]
        )

    def _source(self, world: dict[str, Any], rng: random.Random) -> str:
        if world["system"] == "categorical":
            return rng.choice(CAT_THEMES[world["theme"]]["source"])
        return world["theme"]

    def _render_entail(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> tuple[Any, Format]:
        raw_source = self._source(world, rng)
        source = _cap(raw_source)
        conventions = self._conventions(world, rng)
        claim = None if world["kind"] == "must" else _stmt_text(world, world["claim"])
        if regime == "fair":
            chained = {c["replaces"]: c["steps"] for c in world["chains"]}
            lines: list[str] = []
            for i, p in enumerate(world["premises"]):
                text = _stmt_text(world, p)
                if i in chained:
                    steps = " ".join(_stmt_text(world, s) for s in chained[i])
                    text = f"{steps} Together these give: {text}"
                lines.append(text)
            fmt: Format = rng.choice(["prose", "json"])
            if fmt == "json":
                state: dict[str, Any] = {"source": source, "premises": lines, "reading_rules": conventions}
                if claim is not None:
                    state["claim"] = claim
                return state, fmt
            body = " ".join(f"({k}) {line}" for k, line in enumerate(lines, 1))
            opener = rng.choice(
                [
                    f"{source}. Premises:",
                    f"From the {raw_source}, the premises are:",
                    f"{source}, premises on record:",
                ]
            )
            text = f"{opener} {body} {conventions}"
            if claim is not None:
                text += f" Claim: {claim}"
            return text, "prose"
        base, distractors = _premise_set(world, "stress")
        shown = [_stmt_text(world, p, rng.randrange(3)) for p in base + distractors]
        rng.shuffle(shown)
        fmt = rng.choice(["prose", "json", "log", "messages"])
        if fmt == "json":
            state = {"source": source, "statements": shown, "reading_rules": conventions}
            if claim is not None:
                state["claim"] = claim
            return state, fmt
        if fmt == "log":
            day = rng.randint(1, 28)
            month = rng.randint(1, 12)
            minute = rng.randint(6 * 60, 20 * 60)
            out = [f"# {source}", f"# {conventions}"]
            for s in shown:
                minute += rng.randint(1, 40)
                out.append(f"2026-{month:02d}-{day:02d} {minute // 60 % 24:02d}:{minute % 60:02d} NOTE {s}")
            if claim is not None:
                out.append(f"# claim under review: {claim}")
            return "\n".join(out), fmt
        if fmt == "messages":
            people = rng.sample(KNIGHT_NAMES, 3)
            msgs: list[dict[str, str]] = [
                {"from": people[0], "text": f"Pulling the facts from the {raw_source}."}
            ]
            for k, s in enumerate(shown):
                msgs.append({"from": people[1 + k % 2], "text": s})
            tail = conventions if claim is None else f"{conventions} The claim to check: {claim}"
            msgs.append({"from": people[0], "text": tail})
            return msgs, fmt
        text = (
            f"{source}. The following statements are all on record: "
            + " ".join(shown)
            + f" {conventions}"
            + (f" Claim: {claim}" if claim is not None else "")
        )
        return text, "prose"

    # knights ------------------------------------------------------------------------------

    def _render_knights(
        self, world: dict[str, Any], regime: Regime, rng: random.Random
    ) -> tuple[Any, Format]:
        names = {p["id"]: p["name"] for p in world["people"]}
        n = len(world["people"])
        island = world["island"]
        who = _join_names([p["name"] for p in world["people"]])
        rules = rng.choice(
            [
                f"On {island} every resident is either a knight, who always tells the truth, or a knave, who "
                "always lies.",
                f"Each islander of {island} is exactly one of two kinds: knights, whose every statement is true, and "
                "knaves, whose every statement is false.",
                f"{island} has two kinds of residents: knights never lie and knaves never tell the truth; everyone "
                "is one or the other.",
            ]
        )
        intro = f"You meet {n} residents: {who}."
        lines = []
        for st in world["statements"]:
            speaker = names[st["speaker"]]
            if regime == "fair":
                speech = _speech(st, names, n, 0)
                pron = "her" if speaker in KNIGHT_FEMININE else "his"
                cond = _knight_cond(st["says"], names)
                lines.append(
                    f'{speaker} says: "{speech}" [{_cap(pron)} statement is true exactly when {cond}.]'
                )
            else:
                speech = _speech(st, names, n, rng.randrange(1, 3))
                verb = rng.choice(["says", "declares", "tells you", "insists"])
                lines.append(f'{speaker} {verb}: "{speech}"')
        silent = [names[p] for p in names if p not in {s["speaker"] for s in world["statements"]}]
        if silent:
            lines.append(f"{_join_names(silent)} says nothing.")
        extra = []
        visitor = world["visitor"]
        if regime == "stress" and visitor is not None:
            vtext = _visitor_text(visitor, names, n)
            extra.append(
                f"Visitors to {island} are neither knights nor knaves, and their remarks may be true or false. "
                f'{_cap(visitor["who"])} standing nearby remarks: "{vtext}"'
            )
            lines.insert(rng.randrange(len(lines) + 1), extra[-1])
        if regime == "stress":
            rng.shuffle(lines)
        fmt: Format = rng.choice(["prose", "json"] if regime == "fair" else ["prose", "json", "messages"])
        if fmt == "json":
            return {"island": island, "rules": rules, "residents": who, "statements": lines}, fmt
        if fmt == "messages":
            msgs = [{"from": "guide", "text": f"{rules} {intro}"}]
            msgs += [{"from": "notes", "text": line} for line in lines]
            return msgs, fmt
        return " ".join([rules, intro, *lines]), "prose"

    # ordering -----------------------------------------------------------------------------

    def _order_text(
        self, c: dict[str, Any], names: dict[str, str], regime: str, rng: random.Random, twelve: bool
    ) -> str:
        a = names[c["a"]]
        b = names.get(c.get("b", ""), "")
        kind = c["kind"]
        style = 0 if regime == "fair" else rng.randrange(3)
        if kind == "before":
            return [
                f"{a} arrived before {b}.",
                f"{b} arrived after {a}.",
                f"{a} pulled in at some point ahead of {b}.",
            ][style]
        if kind == "next":
            return [
                f"{b} arrived immediately after {a}.",
                f"{a} was directly followed by {b}, with no one in between.",
                f"Right after {a} came {b}.",
            ][style]
        if kind == "at":
            o = ORDINALS[c["pos"] - 1]
            return [f"{a} was the {o} to arrive.", f"{a} arrived {o}.", f"{a} took the {o} arrival slot."][
                style
            ]
        if kind == "not_at":
            o = ORDINALS[c["pos"] - 1]
            return [
                f"{a} was not the {o} to arrive.",
                f"{a} did not arrive {o}.",
                f"The {o} arrival was not {a}.",
            ][style]
        if kind == "adjacent":
            return [
                f"{a} and {b} arrived one right after the other, in some order.",
                f"{a} and {b} arrived consecutively (order unknown).",
                f"No one arrived between {a} and {b}.",
            ][style]
        if kind == "apart":
            return [
                f"{a} and {b} did not arrive consecutively.",
                f"At least one carrier arrived between {a} and {b}.",
                f"{a} and {b} were not back to back.",
            ][style]
        ta, tb = c["ta"], c["tb"]
        if regime == "fair":
            first, second, t1, t2 = (a, b, ta, tb) if ta < tb else (b, a, tb, ta)
            return f"Per the gate log, {first} ({t1}) arrived before {second} ({t2})."
        return rng.choice(
            [
                f"Gate log: {a} badged in at {_clock(ta, twelve)}; {b} badged in at {_clock(tb, twelve)}.",
                f"Gate camera times: {b} {_clock(tb, twelve)}, {a} {_clock(ta, twelve)}.",
            ]
        ).replace("m..", "m.")

    def _render_ordering(
        self, world: dict[str, Any], regime: Regime, rng: random.Random
    ) -> tuple[Any, Format]:
        n = len(world["items"])
        names = {i["id"]: i["name"] for i in world["items"]} | {o["id"]: o["name"] for o in world["dock_b"]}
        dock, site = world["dock"], world["site"]
        twelve = regime == "stress" and rng.random() < 0.5
        rules = rng.choice(
            [
                f"{n} carriers arrived at dock {dock} of {site} this morning, one at a time; no two arrived together. "
                f"Positions run from first (earliest) to {ORDINALS[n - 1]} (latest). 'Before' and 'after' do not "
                "mean immediately unless stated.",
                f"Dock {dock}, {site}: {n} trucks pulled in one by one this morning (no ties), ranked from first "
                f"(earliest) to {ORDINALS[n - 1]}. 'Before' or 'after' alone does not mean directly before or after.",
                f"Morning arrivals at {site}, dock {dock}: {n} carriers, each arriving alone, numbered by arrival "
                f"from first to {ORDINALS[n - 1]}. Unless 'immediately' is said, 'before' allows others in between.",
            ]
        )
        carriers = "Carriers: " + ", ".join(i["name"] for i in world["items"]) + "."
        gate_rule = "Gate log times are same-day clock times; an earlier time means an earlier arrival."
        lines = [self._order_text(c, names, regime, rng, twelve) for c in world["constraints"]]
        if regime == "stress" and world["distractors"]:
            note = (
                f"Dock {dock + 1 if dock < 9 else dock - 1} is a separate dock with its own arrival order; "
                "its log is not part of this question."
            )
            other = [
                f"Dock {dock + 1 if dock < 9 else dock - 1}: "
                + self._order_text(c, names, "fair", rng, False)
                for c in world["distractors"]
            ]
            lines += other
            rng.shuffle(lines)
            lines.append(note)
        elif regime == "stress":
            rng.shuffle(lines)
        if regime == "stress":
            lines.append(gate_rule)
        fmt: Format = rng.choice(["prose", "json"] if regime == "fair" else ["prose", "json", "log"])
        if fmt == "json":
            return {
                "dock": f"{site}, dock {dock}",
                "rules": rules,
                "carriers": [i["name"] for i in world["items"]],
                "notes": lines,
            }, fmt
        if fmt == "log":
            out = [f"# {rules}", f"# {carriers}"]
            out += [f"[dock-notes] {line}" for line in lines]
            return "\n".join(out), fmt
        return " ".join([rules, carriers, *lines]), "prose"


GENERATOR = LogicGenerator()
