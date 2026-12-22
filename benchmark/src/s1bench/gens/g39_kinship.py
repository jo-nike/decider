"""G39 `kinship`: what is one person to another in a family described by parent and marriage facts?

A world is a three- or four-generation family: married couples, each child with both parents
named. The gold is the relation of one person to another among ten options (choice ``rel``:
parent, child, sibling, grandparent, grandchild, aunt or uncle, niece or nephew, cousin, spouse,
none of these) and whether a stated relation holds (noul ``claim``). Relations count by blood
only, except ``spouse``. The full specification is ``specs/families/kinship.md``.

Fair renderings group the facts by couple; stress renderings give one shuffled fact per line in
mixed phrasings.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import control_fields
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("direction_reversed", "marriage_counted_as_blood")
RELATIONS = ("aunt_or_uncle", "child", "cousin", "grandchild", "grandparent", "niece_or_nephew", "none_of_these", "parent", "sibling", "spouse")  # fmt: skip
INVERSE = {
    "aunt_or_uncle": "niece_or_nephew", "niece_or_nephew": "aunt_or_uncle", "child": "parent", "parent": "child",
    "grandchild": "grandparent", "grandparent": "grandchild", "cousin": "cousin", "sibling": "sibling",
    "spouse": "spouse", "none_of_these": "none_of_these",
}  # fmt: skip
PHRASE = {
    "aunt_or_uncle": "an aunt or uncle of", "child": "a child of", "cousin": "a first cousin of",
    "grandchild": "a grandchild of", "grandparent": "a grandparent of", "niece_or_nephew": "a niece or nephew of",
    "parent": "a parent of", "sibling": "a sibling of", "spouse": "the spouse of",
}  # fmt: skip
WOMEN = ["Amélie", "Camille", "Élodie", "Gaëlle", "Inès", "Karine", "Maude", "Océane", "Rosalie", "Tania", "Valérie", "Yasmine", "Anouk", "Clara", "Esther", "Gisèle", "Irène", "Léonie", "Noémie", "Solange"]  # fmt: skip
MEN = ["Bastien", "Damien", "Fabrice", "Hugo", "Jérôme", "Loïc", "Nathan", "Pascal", "Quentin", "Simon", "Ulysse", "William", "Xavier", "Zacharie", "Bruno", "Denis", "Florent", "Henri", "Jacob", "Marius"]  # fmt: skip
RULES = (
    "Every marriage and every parent-child link among these people is listed; there are no others. "
    "Relations count by blood only, never through a marriage: siblings share both parents, an aunt or "
    "uncle is a sibling of a parent, and first cousins are children of two siblings. The one "
    "exception is 'spouse', which means the two are married to each other."
)


def relation(world: dict[str, Any], x: str, y: str) -> str:
    """What ``x`` is to ``y`` (one of RELATIONS)."""
    parents: dict[str, list[str]] = world["parents"]

    def par(p: str) -> set[str]:
        return set(parents.get(p, []))

    def siblings(p: str) -> set[str]:
        return {q for q in parents if q != p and par(q) == par(p) and par(p)}

    if any({x, y} == set(c) for c in world["couples"]):
        return "spouse"
    if x in par(y):
        return "parent"
    if y in par(x):
        return "child"
    if x in siblings(y):
        return "sibling"
    if any(x in par(p) for p in par(y)):
        return "grandparent"
    if any(y in par(p) for p in par(x)):
        return "grandchild"
    if any(x in siblings(p) for p in par(y)):
        return "aunt_or_uncle"
    if any(y in siblings(p) for p in par(x)):
        return "niece_or_nephew"
    if any(q in siblings(p) for p in par(x) for q in par(y)):
        return "cousin"
    return "none_of_these"


def _spouse(world: dict[str, Any], p: str) -> str | None:
    for a, b in world["couples"]:
        if p == a:
            return b
        if p == b:
            return a
    return None


def naive_relation(world: dict[str, Any], x: str, y: str, mode: str) -> str:
    if mode == "direction_reversed":
        return relation(world, y, x)
    found = relation(world, x, y)  # marriage_counted_as_blood
    if found != "none_of_these":
        return found
    for a, b in ((_spouse(world, x), y), (x, _spouse(world, y))):
        if a and b:
            via = relation(world, a, b)
            if via not in ("none_of_these", "spouse"):
                return via
    return found


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    x, y = world["pair"]
    found = naive_relation(world, x, y, mode) if mode else relation(world, x, y)
    out: dict[str, Any] = {}
    if "rel" in world["ask"]:
        out["rel"] = found
    if "claim" in world["ask"]:
        out["claim"] = found == world["claimed"]
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    return [t for t in TRAPS if _answers(world, t) != truth]


class KinshipGenerator(Generator):
    spec = FamilySpec(
        code="G39",
        name="kinship",
        version=1,
        domain="reasoning",
        title="Family relations from parent and marriage facts",
        skills=("relational_composition", "direction_of_relation", "multi_hop"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        women, men = rng.sample(WOMEN, len(WOMEN)), rng.sample(MEN, len(MEN))
        sex: dict[str, str] = {}

        def person(s: str | None = None) -> str:
            s = s or rng.choice("FM")
            name = (women if s == "F" else men).pop()
            sex[name] = s
            return name

        couples: list[list[str]] = []
        parents: dict[str, list[str]] = {}

        def family(mother: str, father: str, depth: int) -> None:
            couples.append([mother, father])
            for _ in range(rng.choice([2, 2, 3]) if depth == 0 else rng.choice([1, 2, 2, 3])):
                child = person()
                parents[child] = [mother, father]
                if depth < 2 and rng.random() < (0.85 if depth == 0 else 0.3) and len(sex) < 15:
                    partner = person("M" if sex[child] == "F" else "F")
                    pair = (child, partner) if sex[child] == "F" else (partner, child)
                    if rng.random() < 0.85:
                        family(pair[0], pair[1], depth + 1)
                    else:
                        couples.append(list(pair))

        family(person("F"), person("M"), 0)
        return {"sex": sex, "couples": couples, "parents": parents}

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_claim = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["rel"], ["claim"], ["rel", "claim"])[balanced_slot(name, index, 3, salt="ask")]
        slot = balanced_slot(name, index, 10, salt="rel")
        if "claim" in ask and want_claim and RELATIONS[slot] == "none_of_these":
            slot = balanced_slot(name, index, 9, salt="rel2") + (
                balanced_slot(name, index, 9, salt="rel2") >= 6
            )
        target = RELATIONS[slot]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(400):
            world = self._draw(rng)
            people = sorted(world["sex"])
            if not 8 <= len(people) <= 15:
                continue
            pairs = [(x, y) for x in people for y in people if x != y and relation(world, x, y) == target]
            if not pairs:
                continue
            if target == "none_of_these":  # prefer in-laws and other near misses over strangers
                near = [p for p in pairs if naive_relation(world, *p, "marriage_counted_as_blood") != target]
                pairs = near or pairs
            x, y = rng.choice(pairs)
            world["pair"] = [x, y]
            world["ask"] = ask
            world["claimed"] = None
            if "claim" in ask:
                if want_claim:
                    world["claimed"] = target
                else:
                    wrong = [INVERSE[target], naive_relation(world, x, y, "marriage_counted_as_blood")]
                    wrong = [r for r in wrong if r not in (target, "none_of_these")]
                    world["claimed"] = rng.choice(
                        wrong or [r for r in RELATIONS if r not in (target, "none_of_these")]
                    )
            if attempt < 60 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _answers(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        x, y = world["pair"]
        fired = fired_traps(world, "stress")
        return f"{x} is to {y}: {relation(world, x, y)}; {y} is to {x}: {relation(world, y, x)}" + (
            f"; traps: {', '.join(fired)}" if fired else ""
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        x, y = world["pair"]
        questions: dict[str, Any] = {}
        if "rel" in world["ask"]:
            criteria = {r: f"{x} is {PHRASE[r]} {y}" for r in RELATIONS if r != "none_of_these"}
            criteria["none_of_these"] = f"{x} is none of the other listed relations to {y}"
            questions["rel"] = {
                "type": "choice",
                "instructions": f"Which statement about {x} and {y} is true?",
                "criteria": dict(sorted(criteria.items())),
            }
        if "claim" in world["ask"]:
            questions["claim"] = {"type": "noul", "instructions": f"Is {x} {PHRASE[world['claimed']]} {y}?"}
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["rel", "claim"]:
            return []
        return [{"kind": "equiv", "a": {"q": "rel", "is": world["claimed"]}, "b": {"q": "claim", "is": True}}]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        sex, couples, parents = world["sex"], world["couples"], world["parents"]
        fmt: Format
        state: Any
        if regime == "fair":
            groups = []
            for mother, father in couples:
                kids = [c for c, p in parents.items() if p == [mother, father]]
                groups.append((mother, father, kids))
            fmt = rng.choice(["prose", "json"])
            if fmt == "json":
                state = {
                    "rules": RULES,
                    "couples": [{"married": [m, f], "children": kids} for m, f, kids in groups],
                }
            else:
                lines = [
                    f"{m} and {f} are married"
                    + (f"; their children are {', '.join(kids)}" if kids else "; they have no children")
                    for m, f, kids in groups
                ]
                state = f"Family record. {RULES} " + ". ".join(lines) + "."
        else:
            facts = []
            for a, b in couples:
                facts.append(
                    rng.choice([f"{a} is married to {b}", f"{b} and {a} are married", f"{b}'s wife is {a}"])
                )
            for child, (mother, father) in parents.items():
                kid = "daughter" if sex[child] == "F" else "son"
                facts.append(
                    rng.choice(
                        [
                            f"{child}'s mother is {mother}",
                            f"{mother} is the mother of {child}",
                            f"{child} is a {kid} of {mother}",
                        ]
                    )
                )
                facts.append(
                    rng.choice(
                        [
                            f"{child}'s father is {father}",
                            f"{father} is the father of {child}",
                            f"{child} is a {kid} of {father}",
                        ]
                    )
                )
            rng.shuffle(facts)
            fmt = rng.choice(["prose", "log", "json"])
            if fmt == "json":
                state = {"rules": RULES, "facts": facts}
            elif fmt == "log":
                state = "\n".join(
                    [f"# {RULES}"] + [f"FACT {i + 1:02d}: {fact}." for i, fact in enumerate(facts)]
                )
            else:
                state = f"Family record. {RULES} " + ". ".join(facts) + "."
        traps, control, tags = control_fields(fired_traps(world, regime), ["direction_reversed"])
        hops = relation(world, *world["pair"]) in (
            "aunt_or_uncle",
            "niece_or_nephew",
            "cousin",
            "none_of_these",
        )
        difficulty = 1 + (regime == "stress") + hops + (len(sex) >= 12) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )


GENERATOR = KinshipGenerator()
