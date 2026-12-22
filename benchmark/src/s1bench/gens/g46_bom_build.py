"""G46 `bom_build`: how many units can be built from the stock on hand, and which part runs out?

A world is a product with 4-7 parts. Each part has a quantity per unit, a stock counted in packs
of a stated size (size 1 means loose pieces) and a quantity already reserved for another order.
The gold is the number of complete units that can be built (choice ``units``), the part that
limits the build (choice ``limit``) and whether a named quantity can be built (noul ``enough``).
The full specification is ``specs/families/bom_build.md``.

Fair renderings precompute the pieces available per part and how many units each part covers;
stress renderings give packs, pack sizes and reservations.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import (
    TOWNS,
    control_fields,
    letter_ids,
    md_table,
    numeric_options,
    place,
    target_rank,
)
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("packs_read_as_pieces", "reservation_ignored", "lowest_stock_limits")
PRODUCTS: dict[str, dict[str, str]] = {
    "bird feeder": {"cedar_board": "cedar board", "hinge": "brass hinge", "roof_screw": "roof screw", "perch_dowel": "perch dowel", "acrylic_pane": "acrylic pane", "hanging_wire": "hanging wire", "seed_tray": "seed tray"},
    "first-aid kit": {"gauze_pad": "gauze pad", "bandage_roll": "bandage roll", "antiseptic_wipe": "antiseptic wipe", "nitrile_glove": "nitrile glove", "tape_roll": "tape roll", "cold_pack": "cold pack", "zip_pouch": "zip pouch"},
    "bike wheel": {"rim": "rim", "spoke": "spoke", "nipple": "spoke nipple", "hub": "hub", "rim_tape": "rim tape", "valve": "valve", "tube": "inner tube"},
    "desk lamp": {"base_plate": "base plate", "led_module": "LED module", "arm_tube": "arm tube", "m4_bolt": "M4 bolt", "switch": "rocker switch", "cord_set": "cord set", "shade": "shade"},
    "gift basket": {"basket": "wicker basket", "jam_jar": "jam jar", "tea_tin": "tea tin", "biscuit_box": "biscuit box", "ribbon": "ribbon length", "card": "greeting card", "honey_pot": "honey pot"},
    "sensor node": {"pcb": "circuit board", "antenna": "antenna", "battery_cell": "battery cell", "gasket": "gasket", "case_half": "case half", "standoff": "standoff", "desiccant": "desiccant bag"},
}  # fmt: skip
RULES = (
    "Stock is counted in packs: pieces on hand = packs x pack size (a pack size of 1 means loose pieces). "
    "Reserved pieces belong to another order and cannot be used: pieces available = pieces on hand minus "
    "reserved. Only complete units count, and a unit needs every part in its full quantity. The limiting "
    "part is the one that allows the fewest complete units."
)


def available(part: dict[str, Any], mode: str = "") -> int:
    on_hand = part["packs"] * (1 if mode == "packs_read_as_pieces" else part["pack_size"])
    return on_hand - (0 if mode == "reservation_ignored" else part["reserved"])


def coverage(part: dict[str, Any], mode: str = "") -> int:
    return max(0, available(part, mode)) // part["per_unit"]


def buildable(world: dict[str, Any], mode: str = "") -> int:
    if mode == "lowest_stock_limits":
        scarce = min(world["parts"], key=lambda p: available(p))
        return coverage(scarce)
    return min(coverage(p, mode) for p in world["parts"])


def limiting(world: dict[str, Any], mode: str = "") -> str:
    if mode == "lowest_stock_limits":
        return min(world["parts"], key=lambda p: available(p))["id"]
    return min(world["parts"], key=lambda p: coverage(p, mode))["id"]


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "units" in world["ask"]:
        out["units"] = buildable(world, mode)
    if "limit" in world["ask"]:
        out["limit"] = limiting(world, mode)
    if "enough" in world["ask"]:
        out["enough"] = buildable(world, mode) >= world["wanted"]
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = TRAPS[2:] if regime == "fair" else TRAPS  # fair gives the pieces available
    return [t for t in modes if _answers(world, t) != truth]


def _shapes(world: dict[str, Any], regime: str) -> list[str]:
    out = ["lowest_stock_limits"]
    if regime == "stress":
        if any(p["pack_size"] > 1 for p in world["parts"]):
            out.insert(0, "packs_read_as_pieces")
        if any(p["reserved"] for p in world["parts"]):
            out.insert(1, "reservation_ignored")
    return out


class BomBuildGenerator(Generator):
    spec = FamilySpec(
        code="G46",
        name="bom_build",
        version=1,
        domain="specialist",
        title="Bill of materials: buildable units and the limiting part",
        skills=("ratio_minimum", "unit_packs", "limiting_resource"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        product = rng.choice(sorted(PRODUCTS))
        ids = rng.sample(sorted(PRODUCTS[product]), rng.randint(4, 7))
        target = rng.randint(3, 40)
        parts = []
        for pid in ids:
            per_unit = rng.choice([1, 1, 1, 2, 2, 3, 4, 6, 8])
            pack = rng.choice([1, 1, 1, 6, 10, 12, 25, 50, 100])
            want = per_unit * (target + rng.choice([0, 0, 1, 2, 4, 9, 20])) + rng.randint(0, per_unit - 1)
            reserved = rng.choice([0, 0, 0, per_unit * rng.randint(1, 6), rng.randint(1, 30)])
            packs = max(1, -(-(want + reserved) // pack))
            parts.append(
                {"id": pid, "per_unit": per_unit, "packs": packs, "pack_size": pack, "reserved": reserved}
            )
        return {"site": rng.choice(TOWNS), "product": product, "parts": parts}

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_enough = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (
            ["units"],
            ["limit"],
            ["enough"],
            ["units", "limit"],
            ["limit", "enough"],
            ["units", "enough"],
        )[balanced_slot(name, index, 6, salt="ask")]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(8000):
            world = self._draw(rng)
            parts = world["parts"]
            covers = sorted(coverage(p) for p in parts)
            if any(available(p) < 0 for p in parts) or covers[0] == covers[1] or covers[0] < 1:
                continue
            stocks = sorted(available(p) for p in parts)
            if stocks[0] == stocks[1]:
                continue
            if "limit" in ask and sorted(p["id"] for p in parts).index(limiting(world)) != target_rank(
                name, index, len(parts)
            ):
                continue
            gold = buildable(world)
            baits = [buildable(world, t) for t in TRAPS]
            world["ask"] = ask
            world["wanted"] = world["unit_options"] = None
            if "enough" in ask:
                if want_enough:
                    world["wanted"] = gold if rng.random() < 0.6 else max(1, gold - rng.randint(1, 3))
                else:
                    over = [b for b in baits if b > gold]
                    world["wanted"] = (
                        rng.randint(gold + 1, min(over))
                        if over and rng.random() < 0.7
                        else gold + rng.randint(1, 3)
                    )
            if "units" in ask:
                others = numeric_options(rng, gold, baits, rng.choice([4, 5]))
                ids = letter_ids(rng, len(others) + 1)
                world["unit_options"] = place(
                    rng, gold, others, ids, target_rank(name, index, len(ids), salt="units")
                )
            if attempt < 6000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        answers = _answers(world)
        if "units" in answers:
            answers["units"] = next(oid for oid, v in world["unit_options"].items() if v == answers["units"])
        return answers

    def explain(self, world: dict[str, Any]) -> str | None:
        notes = ", ".join(f"{p['id']} {available(p)}/{p['per_unit']}={coverage(p)}" for p in world["parts"])
        fired = fired_traps(world, "stress")
        return f"units per part: {notes}; buildable {buildable(world)}, limited by {limiting(world)}" + (
            f"; stress traps: {', '.join(fired)}" if fired else ""
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        product, names = world["product"], PRODUCTS[world["product"]]
        questions: dict[str, Any] = {}
        if "units" in world["ask"]:
            questions["units"] = {
                "type": "choice",
                "instructions": f"How many complete {product}s can be built from the available stock?",
                "criteria": {oid: f"{v} units" for oid, v in sorted(world["unit_options"].items())},
            }
        if "limit" in world["ask"]:
            questions["limit"] = {
                "type": "choice",
                "instructions": f"Which part limits how many {product}s can be built?",
                "criteria": {
                    p["id"]: names[p["id"]][0].upper() + names[p["id"]][1:]
                    for p in sorted(world["parts"], key=lambda p: p["id"])
                },
            }
        if "enough" in world["ask"]:
            questions["enough"] = {
                "type": "noul",
                "instructions": f"Is the available stock enough to build {world['wanted']} complete {product}s?",
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["units", "enough"]:
            return []
        return [
            {
                "kind": "implies",
                "a": {"q": "units", "is": oid},
                "b": {"q": "enough", "is": v >= world["wanted"]},
            }
            for oid, v in sorted(world["unit_options"].items())
        ]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        product, parts = world["product"], world["parts"]
        names = PRODUCTS[product]
        head = f"{world['site']} workshop, build sheet for the {product}."
        fmt: Format
        state: Any
        if regime == "fair":
            rows = [
                [
                    names[p["id"]],
                    p["per_unit"],
                    available(p),
                    f"{coverage(p)} units, {available(p) - coverage(p) * p['per_unit']} left over",
                ]
                for p in parts
            ]
            fmt = rng.choice(["table", "json", "prose"])
            if fmt == "json":
                state = {
                    "build_sheet": head,
                    "rules": RULES,
                    "parts_precomputed": [
                        {
                            "part": r[0],
                            "needed_per_unit": r[1],
                            "pieces_available_after_reservations": r[2],
                            "covers": r[3],
                        }
                        for r in rows
                    ],
                }
            elif fmt == "table":
                state = "\n".join(
                    [
                        head,
                        RULES,
                        "Pieces available and coverage are precomputed.",
                        "",
                        md_table(["part", "needed per unit", "pieces available", "covers"], rows),
                    ]
                )
            else:
                state = (
                    f"{head} {RULES} Precomputed per part: "
                    + "; ".join(
                        f"{r[0]}: {r[1]} per unit, {r[2]} pieces available, covers {r[3]}" for r in rows
                    )
                    + "."
                )
        else:
            fmt = rng.choice(["table", "json", "prose", "email"])
            if fmt == "json":
                state = {
                    "build_sheet": head,
                    "rules": RULES,
                    "parts": [
                        {
                            "part": names[p["id"]],
                            "needed_per_unit": p["per_unit"],
                            "packs_on_hand": p["packs"],
                            "pack_size": p["pack_size"],
                            "reserved_pieces": p["reserved"],
                        }
                        for p in parts
                    ],
                }
            elif fmt == "table":
                state = "\n".join(
                    [
                        head,
                        RULES,
                        "",
                        md_table(
                            ["part", "needed per unit", "packs on hand", "pack size", "reserved pieces"],
                            [
                                [names[p["id"]], p["per_unit"], p["packs"], p["pack_size"], p["reserved"]]
                                for p in parts
                            ],
                        ),
                    ]
                )
            else:
                lines = [
                    f"{names[p['id']]}: {p['per_unit']} per unit; "
                    + (
                        f"{p['packs']} loose pieces"
                        if p["pack_size"] == 1
                        else f"packs of {p['pack_size']}: {p['packs']} on hand"
                    )
                    + (f"; {p['reserved']} pieces reserved" if p["reserved"] else "; nothing reserved")
                    for p in parts
                ]
                if fmt == "email":
                    state = (
                        f"Subject: stock check, {product}\n\nHi,\n\nStock as of this morning:\n"
                        + "\n".join(f"- {line}." for line in lines)
                        + f"\n\nReminder: {RULES}\n\nStores"
                    )
                else:
                    state = f"{head} {RULES} " + ". ".join(lines) + "."
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world, regime))
        difficulty = 1 + 2 * (regime == "stress") + (len(parts) >= 6) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )


GENERATOR = BomBuildGenerator()
