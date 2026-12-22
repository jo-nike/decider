"""G38 `check_digit`: is an identifier valid under a stated format and check-digit scheme?

A world is an identifier scheme (allowed two-letter prefixes, a fixed number of body digits, a
repeating weight pattern and a check-digit formula) and some identifiers. The gold is whether one
identifier is valid (noul ``valid``), which of four listed identifiers is the only valid one
(choice ``which``) and which check digit completes a stem (choice ``digit``). The full
specification is ``specs/families/check_digit.md``.

Fair renderings precompute the weighted sum of each identifier's body digits; stress renderings
give the scheme and the raw identifiers.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import control_fields, letter_ids, md_table, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("format_only", "check_digit_only", "weights_ignored", "formula_swapped")
PREFIXES = ["QC", "NB", "ON", "MB", "TN", "YK", "PE", "NS", "LB", "GS", "RM", "SH"]
WEIGHTS = ([3, 1], [7, 3, 1], [2, 1], [1, 3], [5, 3, 1], [1, 2, 3])
KINDS = ["staff badge", "pallet tag", "library card", "permit", "sample vial", "locker key"]


def weighted_sum(body: str, weights: list[int]) -> int:
    return sum(int(ch) * weights[i % len(weights)] for i, ch in enumerate(body))


def check_for(body: str, scheme: dict[str, Any], mode: str = "") -> int:
    weights = [1] if mode == "weights_ignored" else scheme["weights"]
    total = weighted_sum(body, weights)
    complement = scheme["formula"] == "complement"
    if mode == "formula_swapped":
        complement = not complement
    return (10 - total % 10) % 10 if complement else total % 10


def well_formed(ident: str, scheme: dict[str, Any], *, any_prefix: bool = False) -> bool:
    n = scheme["digits"]
    if len(ident) != n + 3:
        return False
    prefix_ok = ident[:2] in scheme["prefixes"] or (any_prefix and ident[:2].isalpha())
    return prefix_ok and ident[2:].isascii() and ident[2:].isdigit()


def is_valid(ident: str, scheme: dict[str, Any], mode: str = "") -> bool:
    if not well_formed(ident, scheme, any_prefix=mode == "check_digit_only"):
        return False
    if mode == "format_only":
        return True
    return int(ident[-1]) == check_for(ident[2:-1], scheme, mode)


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    scheme = world["scheme"]
    out: dict[str, Any] = {}
    if "valid" in world["ask"]:
        out["valid"] = is_valid(world["probe"], scheme, mode)
    if "which" in world["ask"]:
        good = [i for i in world["listed"] if is_valid(i, scheme, mode)]
        out["which"] = good[0] if good else None
    if "digit" in world["ask"]:
        out["digit"] = str(check_for(world["stem"][2:], scheme, mode))
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = [t for t in TRAPS if not (regime == "fair" and t == "weights_ignored")]
    return [t for t in modes if _answers(world, t) != truth]


def _rules(scheme: dict[str, Any]) -> str:
    n, weights = scheme["digits"], scheme["weights"]
    formula = (
        "the check digit is 10 minus the last digit of that sum, or 0 when the sum ends in 0"
        if scheme["formula"] == "complement"
        else "the check digit is the last digit of that sum"
    )
    return (
        f"A valid identifier is exactly {n + 3} characters: one of the prefixes {', '.join(scheme['prefixes'])} "
        f"in capital letters, then {n} body digits, then one check digit; nothing else is allowed. "
        f"Check digit: multiply the body digits, left to right, by the weights {', '.join(map(str, weights))} "
        f"(repeating the pattern), add the products; {formula}. An identifier is valid only if both the "
        "format and the check digit are right."
    )


class CheckDigitGenerator(Generator):
    spec = FamilySpec(
        code="G38",
        name="check_digit",
        version=1,
        domain="core_skills",
        title="Identifier validation: format rules and a weighted check digit",
        skills=("formal_spec_application", "character_level_reading", "modular_arithmetic"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _good(self, rng: random.Random, scheme: dict[str, Any]) -> str:
        body = "".join(rng.choice("0123456789") for _ in range(scheme["digits"]))
        return f"{rng.choice(scheme['prefixes'])}{body}{check_for(body, scheme)}"

    def _bad(self, rng: random.Random, scheme: dict[str, Any]) -> str:
        """An identifier with exactly one defect (always invalid)."""
        for _ in range(200):
            ident = self._good(rng, scheme)
            body = ident[2:-1]
            kind = rng.choice(["check", "check", "swap", "prefix", "case", "length", "letter"])
            if kind == "check":
                ident = ident[:-1] + str((int(ident[-1]) + rng.randint(1, 9)) % 10)
            elif kind == "swap":
                i = rng.randrange(len(body) - 1)
                swapped = body[:i] + body[i + 1] + body[i] + body[i + 2 :]
                ident = ident[:2] + swapped + ident[-1]
            elif kind == "prefix":
                other = rng.choice([p for p in PREFIXES if p not in scheme["prefixes"]])
                ident = other + ident[2:]
            elif kind == "case":
                ident = ident[:2].lower() + ident[2:]
            elif kind == "length":
                extra = rng.choice("0123456789")
                longer = body + extra
                ident = ident[:2] + longer + str(check_for(longer, scheme))
            else:
                i = rng.randrange(len(body))
                ident = ident[:2] + body[:i] + rng.choice("OIBS") + body[i + 1 :] + ident[-1]
            if not is_valid(ident, scheme):
                return ident
        raise RuntimeError("no defect found")

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        scheme = {
            "prefixes": sorted(rng.sample(PREFIXES, rng.choice([2, 3]))),
            "digits": rng.randint(5, 8),
            "weights": list(rng.choice(WEIGHTS)),
            "formula": rng.choice(["complement", "plain"]),
        }
        return {"kind": rng.choice(KINDS), "scheme": scheme}

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_valid = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["valid"], ["valid"], ["which"], ["digit"], ["valid", "which"], ["valid", "digit"])[
            balanced_slot(name, index, 6, salt="ask")
        ]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        digit_rank = balanced_slot(name, index, 10, salt="digit")
        for attempt in range(9000):
            world = self._draw(rng)
            scheme = world["scheme"]
            world["ask"] = ask
            world["probe"] = world["listed"] = world["stem"] = world["which_options"] = None
            if "which" in ask:
                good = self._good(rng, scheme)
                bad = []
                while len(bad) < 3:
                    candidate = self._bad(rng, scheme)
                    if candidate not in bad:
                        bad.append(candidate)
                ids = letter_ids(rng, 4)
                options = place(rng, good, bad, ids, target_rank(name, index, 4))
                world["which_options"] = options
                world["listed"] = [options[i] for i in ids]
            if "valid" in ask:
                if world["listed"] and rng.random() < 0.6:
                    pool = [i for i in world["listed"] if is_valid(i, scheme) == want_valid]
                    world["probe"] = rng.choice(pool)
                else:
                    world["probe"] = self._good(rng, scheme) if want_valid else self._bad(rng, scheme)
            if "digit" in ask:
                stem = self._good(rng, scheme)[:-1]
                if check_for(stem[2:], scheme) != digit_rank:
                    continue
                world["stem"] = stem
            if attempt < 7000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        answers = _answers(world)
        if "which" in answers:
            answers["which"] = next(oid for oid, v in world["which_options"].items() if v == answers["which"])
        return answers

    def explain(self, world: dict[str, Any]) -> str | None:
        scheme = world["scheme"]
        notes = []
        for ident in dict.fromkeys([i for i in [world["probe"], *(world["listed"] or [])] if i]):
            if well_formed(ident, scheme):
                notes.append(
                    f"{ident}: sum {weighted_sum(ident[2:-1], scheme['weights'])}, check {check_for(ident[2:-1], scheme)}, {'valid' if is_valid(ident, scheme) else 'invalid'}"
                )
            else:
                notes.append(f"{ident}: format wrong")
        if world["stem"]:
            notes.append(
                f"{world['stem']}_: sum {weighted_sum(world['stem'][2:], scheme['weights'])}, check {check_for(world['stem'][2:], scheme)}"
            )
        fired = fired_traps(world, "stress")
        return "; ".join(notes) + (f"; stress traps: {', '.join(fired)}" if fired else "")

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        kind = world["kind"]
        questions: dict[str, Any] = {}
        if "valid" in world["ask"]:
            questions["valid"] = {
                "type": "noul",
                "instructions": f"Is the {kind} identifier {world['probe']} valid under the stated scheme?",
            }
        if "which" in world["ask"]:
            questions["which"] = {
                "type": "choice",
                "instructions": "Exactly one of the listed identifiers is valid under the scheme. Which one?",
                "criteria": dict(sorted(world["which_options"].items())),
            }
        if "digit" in world["ask"]:
            questions["digit"] = {
                "type": "choice",
                "instructions": f"Which check digit completes the identifier that starts {world['stem']}?",
                "criteria": {str(d): f"Check digit {d}" for d in range(10)},
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["valid", "which"] or world["probe"] not in world["listed"]:
            return []
        oid = next(o for o, v in world["which_options"].items() if v == world["probe"])
        return [{"kind": "equiv", "a": {"q": "which", "is": oid}, "b": {"q": "valid", "is": True}}]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        scheme, kind = world["scheme"], world["kind"]
        rules = _rules(scheme)
        idents = list(dict.fromkeys([i for i in [*(world["listed"] or []), world["probe"]] if i]))
        stem = world["stem"]

        def fact(ident: str) -> str:
            body = ident[2:-1]
            if body.isascii() and body.isdigit():
                return (
                    f"the {len(body)} characters between the first two and the last are digits; their weighted "
                    f"sum = {weighted_sum(body, scheme['weights'])}"
                )
            return "the characters between the first two and the last are not all digits; no weighted sum"

        fmt: Format
        state: Any
        if regime == "fair":
            facts = {i: fact(i) for i in idents}
            if stem:
                facts[f"{stem}_"] = (
                    f"the {len(stem) - 2} body digits have the weighted sum {weighted_sum(stem[2:], scheme['weights'])}"
                )
            fmt = rng.choice(["table", "json", "prose"])
            if fmt == "json":
                state = {
                    "record_type": kind,
                    "scheme": rules,
                    "identifiers": [{"identifier": i, "precomputed": f} for i, f in facts.items()],
                }
            elif fmt == "table":
                state = "\n".join(
                    [
                        f"Identifier scheme for {kind}s. {rules}",
                        "",
                        md_table(["identifier", "precomputed"], facts.items()),
                    ]
                )
            else:
                state = (
                    f"Identifier scheme for {kind}s. {rules} Precomputed: "
                    + "; ".join(f"{i}: {f}" for i, f in facts.items())
                    + "."
                )
        else:
            shown = [*idents, *([f"{stem}_ (check digit missing)"] if stem else [])]
            fmt = rng.choice(["prose", "json", "log", "email"])
            if fmt == "json":
                state = {"record_type": kind, "scheme": rules, "scanned": shown}
            elif fmt == "log":
                state = "\n".join(
                    [f"# {kind} scans", f"# {rules}"]
                    + [f"SCAN {i + 1:02d} id={s}" for i, s in enumerate(shown)]
                )
            elif fmt == "email":
                state = (
                    f"Subject: {kind} identifiers to verify\n\nHi,\n\nPlease check these before the import: "
                    + ", ".join(shown)
                    + f".\n\nScheme, from the standard: {rules}\n\nData desk"
                )
            else:
                state = (
                    f"Identifier scheme for {kind}s. {rules} Identifiers received: " + ", ".join(shown) + "."
                )
        traps, control, tags = control_fields(fired_traps(world, regime), ["format_only"])
        difficulty = 2 + (regime == "stress") + ("which" in world["ask"]) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )


GENERATOR = CheckDigitGenerator()
