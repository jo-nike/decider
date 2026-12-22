"""G41 `reconcile`: do two documents agree, line by line, once split lines are added up?

A world is a pair of documents listing SKUs with quantities (a purchase order and a delivery
note, a pick list and a packing scan, ...). The second document may list an SKU on several lines,
which are added together, and may contain lookalike SKUs that differ by one character. The gold
is whether a named SKU has the same total on both (noul ``same``), how many SKUs disagree (score
``level``) and which ordered SKU is entirely absent from the second document (choice ``absent``).
The full specification is ``specs/families/reconcile.md``.

Fair renderings align the two documents in one table with totals precomputed; stress renderings
give the two raw lists in different orders.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import TOWNS, control_fields, letter_ids, md_table, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("split_lines_not_added", "lookalike_treated_as_same")
PAIRS = [
    ("purchase order", "delivery note"), ("pick list", "packing scan"), ("transfer request", "receiving count"),
    ("catering order", "kitchen prep sheet"), ("kit list", "bench count"),
]  # fmt: skip
PREFIXES = ["KT", "VO", "BX", "LM", "RZ", "HD", "PN", "GC", "TW", "SI"]
LEVELS = ["No SKU disagrees", "Exactly 1 SKU disagrees", "2 or 3 SKUs disagree", "4 or more SKUs disagree"]
RULES = (
    "An SKU must match character for character; SKUs that merely look alike are different SKUs. "
    "When a document lists the same SKU on several lines, the quantities are added together. "
    "An SKU disagrees when its total quantity differs between the two documents, which includes an "
    "SKU that appears on only one of them; each such SKU counts once. An SKU has the same total on both "
    "documents only if it is listed on both and the totals are equal."
)


def _norm(sku: str) -> str:
    return sku.replace("O", "0").replace("I", "1")


def totals(lines: list[dict[str, Any]], mode: str = "") -> dict[str, int]:
    out: dict[str, int] = {}
    for line in lines:
        key = _norm(line["sku"]) if mode == "lookalike_treated_as_same" else line["sku"]
        if mode == "split_lines_not_added" and key in out:
            continue
        out[key] = out.get(key, 0) + line["qty"]
    return out


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    a, b = totals(world["first"], mode), totals(world["second"], mode)

    def key(sku: str) -> str:
        return _norm(sku) if mode == "lookalike_treated_as_same" else sku

    out: dict[str, Any] = {}
    if "same" in world["ask"]:
        k = key(world["probe"])
        out["same"] = k in a and k in b and a[k] == b[k]
    if "level" in world["ask"]:
        n = sum(a.get(k) != b.get(k) for k in set(a) | set(b))
        out["level"] = 0 if n == 0 else 1 if n == 1 else 2 if n <= 3 else 3
    if "absent" in world["ask"]:
        gone = [line["sku"] for line in world["first"] if key(line["sku"]) not in b]
        out["absent"] = gone[0] if gone else None
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = TRAPS[1:] if regime == "fair" else TRAPS  # fair gives the totals
    return [t for t in modes if _answers(world, t) != truth]


def _shapes(world: dict[str, Any]) -> list[str]:
    skus = [line["sku"] for line in world["second"]]
    out = []
    if len(set(skus)) < len(skus):
        out.append("split_lines_not_added")
    every = {line["sku"] for line in world["first"]} | set(skus)
    if len({_norm(s) for s in every}) < len(every):
        out.append("lookalike_treated_as_same")
    return out


class ReconcileGenerator(Generator):
    spec = FamilySpec(
        code="G41",
        name="reconcile",
        version=1,
        domain="documents_policy",
        title="Two-document reconciliation with split lines and lookalike SKUs",
        skills=("cross_document_comparison", "exact_identifier_matching", "aggregation"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _sku(self, rng: random.Random) -> str:
        body = "".join(rng.choice("0123456789") for _ in range(4))
        if rng.random() < 0.5:  # make room for an O/0 or I/1 lookalike
            i = rng.randrange(4)
            body = body[:i] + rng.choice("01") + body[i + 1 :]
        return f"{rng.choice(PREFIXES)}-{body}"

    def _draw(self, rng: random.Random, n_bad: int) -> dict[str, Any]:
        n = rng.randint(6, 13)
        skus: list[str] = []
        while len(skus) < n:
            sku = self._sku(rng)
            if _norm(sku) not in {_norm(s) for s in skus}:
                skus.append(sku)
        first = [{"sku": s, "qty": rng.choice([1, 2, 3, 4, 5, 6, 8, 10, 12, 20, 24, 36, 48])} for s in skus]
        second: list[dict[str, Any]] = []
        bad = set(rng.sample(skus, min(n_bad, n)))
        for line in first:
            sku, qty = line["sku"], line["qty"]
            if sku in bad:
                kind = rng.choice(["short", "over", "absent", "lookalike", "lookalike"])
                swap = (
                    sku.replace("0", "O", 1)
                    if "0" in sku[3:]
                    else sku.replace("1", "I", 1)
                    if "1" in sku[3:]
                    else None
                )
                if kind == "lookalike" and swap:
                    second.append({"sku": swap, "qty": qty})
                    continue
                if kind == "absent":
                    continue
                qty = (
                    max(1, qty - rng.randint(1, 3))
                    if kind == "short" and qty > 1
                    else qty + rng.randint(1, 4)
                )
            if qty >= 2 and rng.random() < 0.3:  # split line; the parts add up to qty
                part = rng.randint(1, qty - 1)
                second += [{"sku": sku, "qty": part}, {"sku": sku, "qty": qty - part}]
            else:
                second.append({"sku": sku, "qty": qty})
        if rng.random() < 0.2:
            second.append({"sku": self._sku(rng), "qty": rng.randint(1, 12)})
        rng.shuffle(second)
        a, b = rng.choice(PAIRS)
        return {"site": rng.choice(TOWNS), "doc_first": a, "doc_second": b, "first": first, "second": second}

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_same = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["same"], ["level"], ["same", "level"], ["absent"], ["same", "absent"])[
            balanced_slot(name, index, 5, salt="ask")
        ]
        level = balanced_slot(name, index, 4, salt="level")
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        if ask == ["same", "level"] and level == 0 and not want_same:
            level = 1 + balanced_slot(name, index, 3, salt="level2")  # a mismatch needs a disagreeing SKU
        for attempt in range(9000):
            world = self._draw(
                rng, rng.choice([[0], [1], [2, 3], [4, 5]][level]) if "level" in ask else rng.randint(0, 4)
            )
            world["ask"] = ask
            world["probe"] = world["absent_options"] = None
            a, b = totals(world["first"]), totals(world["second"])
            if "same" in ask:
                pool = [s for s in a if (a[s] == b.get(s)) == want_same]
                split = [s for s in pool if sum(line["sku"] == s for line in world["second"]) > 1]
                look = [s for s in pool if s not in b and _norm(s) in {_norm(x) for x in b}]
                if not pool:
                    continue
                world["probe"] = rng.choice(split or look or pool) if rng.random() < 0.7 else rng.choice(pool)
            if "level" in ask and _answers({**world, "ask": ["level"]})["level"] != level:
                continue
            if "absent" in ask:
                gone = [s for s in a if s not in b]
                if len(gone) > 1:
                    continue
                gold = gone[0] if gone else None
                wrong: list[str | None] = [s for s in a if s != gold and a[s] != b.get(s)]
                rest = [s for s in a if s != gold and s not in wrong]
                rng.shuffle(rest)
                others = [*wrong, *rest][:3] + ([None] if gold is not None else [])
                others += rest[3:4] if gold is None else []
                ids = letter_ids(rng, len(others) + 1)
                world["absent_options"] = place(rng, gold, others, ids, target_rank(name, index, len(ids)))
            if attempt < 7000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        answers = _answers(world)
        if "absent" in answers:
            answers["absent"] = next(
                oid for oid, v in world["absent_options"].items() if v == answers["absent"]
            )
        return answers

    def explain(self, world: dict[str, Any]) -> str | None:
        a, b = totals(world["first"]), totals(world["second"])
        diff = [
            f"{k} ({a.get(k, 'absent')} vs {b.get(k, 'absent')})"
            for k in sorted(set(a) | set(b))
            if a.get(k) != b.get(k)
        ]
        fired = fired_traps(world, "stress")
        return f"disagreeing SKUs: {', '.join(diff) or 'none'}" + (
            f"; stress traps: {', '.join(fired)}" if fired else ""
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        da, db = world["doc_first"], world["doc_second"]
        questions: dict[str, Any] = {}
        if "same" in world["ask"]:
            questions["same"] = {
                "type": "noul",
                "instructions": f"Does SKU {world['probe']} have the same total quantity on the {da} and on the {db}?",
            }
        if "level" in world["ask"]:
            questions["level"] = {
                "type": "score",
                "instructions": f"How many SKUs disagree between the {da} and the {db}?",
                "criteria": list(LEVELS),
            }
        if "absent" in world["ask"]:
            questions["absent"] = {
                "type": "choice",
                "instructions": f"Which SKU on the {da} does not appear at all on the {db}?",
                "criteria": {
                    oid: (f"Every SKU on the {da} appears on the {db}" if v is None else f"SKU {v}")
                    for oid, v in sorted(world["absent_options"].items())
                },
            }
        return questions

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        da, db = world["doc_first"], world["doc_second"]
        head = f"{world['site']} depot: {da} against {db}."
        fmt: Format
        state: Any
        if regime == "fair":
            a, b = totals(world["first"]), totals(world["second"])
            keys = sorted(set(a) | set(b))
            fmt = rng.choice(["table", "json"])
            if fmt == "json":
                state = {
                    "documents": [da, db],
                    "rules": RULES,
                    "totals_per_sku_precomputed": [
                        {
                            "sku": k,
                            da.replace(" ", "_"): a.get(k, "not listed"),
                            db.replace(" ", "_"): b.get(k, "not listed"),
                        }
                        for k in keys
                    ],
                }
            else:
                state = "\n".join(
                    [
                        head,
                        RULES,
                        "Totals per SKU, split lines already added (precomputed):",
                        "",
                        md_table(
                            ["SKU", f"total on {da}", f"total on {db}"],
                            [[k, a.get(k, "not listed"), b.get(k, "not listed")] for k in keys],
                        ),
                    ]
                )
        else:
            fmt = rng.choice(["table", "json", "prose", "log"])
            first, second = world["first"], world["second"]
            if fmt == "json":
                state = {"rules": RULES, da.replace(" ", "_"): first, db.replace(" ", "_"): second}
            elif fmt == "table":
                state = "\n".join(
                    [
                        head,
                        RULES,
                        "",
                        f"{da.capitalize()}:",
                        md_table(
                            ["line", "SKU", "qty"], [[i + 1, x["sku"], x["qty"]] for i, x in enumerate(first)]
                        ),
                        "",
                        f"{db.capitalize()}:",
                        md_table(
                            ["line", "SKU", "qty"],
                            [[i + 1, x["sku"], x["qty"]] for i, x in enumerate(second)],
                        ),
                    ]
                )
            elif fmt == "log":
                state = "\n".join(
                    [f"# {head}", f"# {RULES}"]
                    + [
                        f"{da.upper().replace(' ', '_')} line={i + 1:02d} sku={x['sku']} qty={x['qty']}"
                        for i, x in enumerate(first)
                    ]
                    + [
                        f"{db.upper().replace(' ', '_')} line={i + 1:02d} sku={x['sku']} qty={x['qty']}"
                        for i, x in enumerate(second)
                    ]
                )
            else:
                state = (
                    f"{head} {RULES} {da.capitalize()}: "
                    + "; ".join(f"{x['qty']} x {x['sku']}" for x in first)
                    + f". {db.capitalize()}: "
                    + "; ".join(f"{x['qty']} x {x['sku']}" for x in second)
                    + "."
                )
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world))
        difficulty = 1 + 2 * (regime == "stress") + (len(world["first"]) >= 10) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
        )


GENERATOR = ReconcileGenerator()
