"""G28 `semver_compat`: which listed versions satisfy every dependent's version constraint?

A world is one package with 5-8 published versions and 2-3 constraints written by different
dependents (``>=``, ``>``, ``<``, ``<=``, caret ``^`` and tilde ``~`` ranges). The gold is whether a
named version satisfies every constraint (noul ``ok``) and which listed version is the highest that
does (choice ``pick``, with a "none" option). The full specification is
``specs/families/semver_compat.md``.

Fair renderings spell each range out and precompute every version-by-constraint check; stress
renderings give the raw constraints and the range rules only.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import control_fields, letter_ids, md_table, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("string_compare", "caret_as_at_least", "bound_inclusive")
OPS = (">=", ">", "<", "<=", "^", "~")
PACKAGES = [
    "libtarif", "quai-core", "pylon-http", "nordet-auth", "fjord-cache", "castor-queue", "boreal-orm",
    "harfang-log", "chinook-rpc", "sapin-config", "outarde-csv", "brume-metrics",
]  # fmt: skip
DEPENDENTS = [
    "billing-api", "auth-gateway", "report-worker", "mobile-backend", "search-indexer", "notif-service",
    "ledger-batch", "admin-portal", "export-job", "pricing-engine",
]  # fmt: skip

Version = tuple[int, int, int]


def parse(text: str) -> Version:
    major, minor, patch = text.split(".")
    return int(major), int(minor), int(patch)


def fmt(version: Version) -> str:
    return ".".join(str(part) for part in version)


def satisfies(version: Version, op: str, bound: Version) -> bool:
    if op == ">=":
        return version >= bound
    if op == ">":
        return version > bound
    if op == "<":
        return version < bound
    if op == "<=":
        return version <= bound
    if op == "^":
        return bound <= version < (bound[0] + 1, 0, 0)
    return bound <= version < (bound[0], bound[1] + 1, 0)  # "~"


def _all_ok(version: str, constraints: list[dict[str, Any]]) -> bool:
    return all(satisfies(parse(version), c["op"], parse(c["version"])) for c in constraints)


def _best(world: dict[str, Any]) -> str | None:
    good = [v for v in world["candidates"] if _all_ok(v, world["constraints"])]
    return max(good, key=parse) if good else None


# ---- naive readers (traps) -------------------------------------------------------------------


def _naive_satisfies(mode: str, version: str, op: str, bound: str) -> bool:
    if mode == "string_compare":
        v, b = tuple(version.split(".")), tuple(bound.split("."))
        table = {">=": v >= b, ">": v > b, "<": v < b, "<=": v <= b}
        if op in table:
            return table[op]
        upper = (str(int(b[0]) + 1), "0", "0") if op == "^" else (b[0], str(int(b[1]) + 1), "0")
        return b <= v < upper
    if mode == "caret_as_at_least" and op in ("^", "~"):
        return parse(version) >= parse(bound)
    if mode == "bound_inclusive" and op in (">", "<"):
        return satisfies(parse(version), op + "=", parse(bound))
    return satisfies(parse(version), op, parse(bound))


def _naive_gold(world: dict[str, Any], mode: str, regime: str) -> dict[str, Any]:
    """What a naive reader answers. In fair the per-constraint checks are given, so only the
    ordering of the satisfying versions can still go wrong (string_compare on ``pick``)."""
    constraints = world["constraints"]

    def ok(version: str) -> bool:
        if regime == "fair":
            return _all_ok(version, constraints)
        return all(_naive_satisfies(mode, version, c["op"], c["version"]) for c in constraints)

    out: dict[str, Any] = {}
    if "ok" in world["ask"]:
        out["ok"] = ok(world["probe"])
    if "pick" in world["ask"]:
        good = [v for v in world["candidates"] if ok(v)]
        if not good:
            out["pick"] = None
        elif mode == "string_compare":
            out["pick"] = max(good, key=lambda v: tuple(v.split(".")))
        else:
            out["pick"] = max(good, key=parse)
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth: dict[str, Any] = {}
    if "ok" in world["ask"]:
        truth["ok"] = _all_ok(world["probe"], world["constraints"])
    if "pick" in world["ask"]:
        truth["pick"] = _best(world)
    return [t for t in TRAPS if _naive_gold(world, t, regime) != truth]


def _shapes(world: dict[str, Any]) -> list[str]:
    ops = {c["op"] for c in world["constraints"]}
    out = []
    if any(max(parse(v)[1:]) >= 10 for v in world["candidates"]):
        out.append("string_compare")
    if ops & {"^", "~"}:
        out.append("caret_as_at_least")
    if ops & {">", "<"}:
        out.append("bound_inclusive")
    return out


# ---- text ------------------------------------------------------------------------------------

RULES = (
    "Versions are MAJOR.MINOR.PATCH; each part compares as a whole number, major first. "
    "A plain bound compares with the stated version: >= that version or newer, > strictly newer, "
    "<= that version or older, < strictly older. "
    "A caret range ^X.Y.Z accepts X.Y.Z and anything newer below (X+1).0.0. "
    "A tilde range ~X.Y.Z accepts X.Y.Z and anything newer below X.(Y+1).0. "
    "Only the listed versions exist."
)


def _expand(op: str, bound: str) -> str:
    b = parse(bound)
    if op == "^":
        return f"at least {bound} and below {b[0] + 1}.0.0"
    if op == "~":
        return f"at least {bound} and below {b[0]}.{b[1] + 1}.0"
    return {">=": "at least", ">": "newer than", "<": "older than", "<=": "at most"}[op] + f" {bound}"


class SemverCompatGenerator(Generator):
    spec = FamilySpec(
        code="G28",
        name="semver_compat",
        version=1,
        domain="ops_security",
        title="Version constraints: which release satisfies every dependent",
        skills=("version_ordering", "range_constraints", "conjunction"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> tuple[list[str], list[dict[str, Any]]]:
        major = rng.randint(1, 6)
        minors = rng.choice([(7, 12), (8, 11), (0, 4), (2, 6), (9, 13), (3, 10)])
        centre = (major, rng.randint(*minors), rng.randint(0, 9))

        def near() -> Version:
            roll = rng.random()
            if roll < 0.12:
                return (major + 1, 0, rng.randint(0, 2))
            if roll < 0.2 and major > 1:
                return (major - 1, rng.randint(8, 14), rng.randint(0, 9))
            minor = max(0, centre[1] + rng.randint(-3, 3))
            return (major, minor, rng.choice([0, 0, 1, 2, 5, 9, 10, 11, 12]))

        constraints: list[dict[str, Any]] = []
        owners = rng.sample(DEPENDENTS, 3)
        for owner in owners[: rng.choice([2, 2, 3])]:
            op = rng.choice(OPS)
            bound = near() if op in ("<", "<=") else min(near(), near())
            if op in ("<", "<=") and rng.random() < 0.4:
                bound = (bound[0], bound[1] + 1, 0)
            constraints.append({"by": owner, "op": op, "version": fmt(bound)})
        pool: set[Version] = set()
        for c in constraints:  # versions exactly at and just around each bound
            b = parse(c["version"])
            pool.update({b, (b[0], b[1], b[2] + 1), (b[0], b[1] + 1, 0), (b[0] + 1, 0, 0)})
            if b[2] > 0:
                pool.add((b[0], b[1], b[2] - 1))
        while len(pool) < 12:
            pool.add(near())
        candidates = rng.sample(sorted(pool), rng.randint(5, 8))
        rng.shuffle(candidates)
        return [fmt(v) for v in candidates], constraints

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_ok = balanced_slot(name, index, 2, salt="truth") == 0
        want_none = balanced_slot(name, index, 8, salt="none") == 0
        ask = (["ok"], ["pick"], ["ok", "pick"], ["ok", "pick"])[balanced_slot(name, index, 4, salt="ask")]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        if "pick" not in ask or ("ok" in ask and want_ok):
            want_none = False  # no version can pass when none satisfies every constraint
        for attempt in range(4000):
            candidates, constraints = self._draw(rng)
            good = [v for v in candidates if _all_ok(v, constraints)]
            if (not good) != want_none or len(good) > len(candidates) - 2:
                continue
            probes = [v for v in candidates if (v in good) == want_ok]
            if "ok" in ask and not probes:
                continue
            world: dict[str, Any] = {
                "package": rng.choice(PACKAGES),
                "candidates": candidates,
                "constraints": constraints,
                "ask": ask,
                "probe": rng.choice(probes) if "ok" in ask else None,
                "pick_options": None,
                "style": rng.randrange(6),
            }
            if attempt < 3000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            if "pick" in ask:
                ids = letter_ids(rng, len(candidates) + 1)
                best = _best(world)
                others = [v for v in [*candidates, None] if v != best]
                world["pick_options"] = place(rng, best, others, ids, target_rank(name, index, len(ids)))
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        gold: dict[str, Answer] = {}
        if "ok" in world["ask"]:
            gold["ok"] = _all_ok(world["probe"], world["constraints"])
        if "pick" in world["ask"]:
            best = _best(world)
            gold["pick"] = next(oid for oid, v in world["pick_options"].items() if v == best)
        return gold

    def explain(self, world: dict[str, Any]) -> str | None:
        good = sorted((v for v in world["candidates"] if _all_ok(v, world["constraints"])), key=parse)
        cons = ", ".join(f"{c['op']}{c['version']}" for c in world["constraints"])
        fired = fired_traps(world, "stress")
        return (
            f"constraints {cons}; satisfying versions: {', '.join(good) or 'none'}; highest "
            f"{good[-1] if good else 'none'}" + (f"; stress traps: {', '.join(fired)}" if fired else "")
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        package = world["package"]
        questions: dict[str, Any] = {}
        if "ok" in world["ask"]:
            questions["ok"] = {
                "type": "noul",
                "instructions": f"Does {package} version {world['probe']} satisfy every listed constraint?",
            }
        if "pick" in world["ask"]:
            questions["pick"] = {
                "type": "choice",
                "instructions": f"Which listed {package} version is the highest one that satisfies every constraint?",
                "criteria": {
                    oid: (f"Version {v}" if v is not None else "No listed version satisfies every constraint")
                    for oid, v in sorted(world["pick_options"].items())
                },
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["ok", "pick"]:
            return []
        oid = next(o for o, v in world["pick_options"].items() if v == world["probe"])
        return [{"kind": "implies", "a": {"q": "pick", "is": oid}, "b": {"q": "ok", "is": True}}]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        package, cands, cons = world["package"], world["candidates"], world["constraints"]
        fmt_: Format
        if regime == "fair":
            checks = {
                v: {c["by"]: satisfies(parse(v), c["op"], parse(c["version"])) for c in cons} for v in cands
            }
            ranges = [
                f"{c['by']} requires {package} {c['op']}{c['version']} (that is: {_expand(c['op'], c['version'])})"
                for c in cons
            ]
            fmt_ = rng.choice(["table", "json", "prose"])
            state: Any
            if fmt_ == "json":
                state = {
                    "package": package,
                    "rules": RULES,
                    "constraints": [
                        {
                            "dependent": c["by"],
                            "range": c["op"] + c["version"],
                            "meaning": _expand(c["op"], c["version"]),
                        }
                        for c in cons
                    ],
                    "published_versions": [{"version": v, "checks_precomputed": checks[v]} for v in cands],
                }
            elif fmt_ == "table":
                rows = [[v, *("ok" if checks[v][c["by"]] else "fails" for c in cons)] for v in cands]
                state = "\n".join(
                    [
                        f"Dependency review for {package}.",
                        RULES,
                        *ranges,
                        "",
                        "Precomputed check of each published version against each constraint:",
                        md_table(["version", *(c["by"] for c in cons)], rows),
                    ]
                )
            else:
                lines = [
                    f"{v}: " + ", ".join(f"{c['by']} {'ok' if checks[v][c['by']] else 'fails'}" for c in cons)
                    for v in cands
                ]
                state = (
                    f"Dependency review for {package}. {RULES} "
                    + ". ".join(ranges)
                    + ". Precomputed checks per published version: "
                    + "; ".join(lines)
                    + "."
                )
        else:
            fmt_ = rng.choice(["code", "json", "email", "table"])
            if fmt_ == "json":
                state = {
                    "package": package,
                    "rules": RULES,
                    "required_by": {c["by"]: c["op"] + c["version"] for c in cons},
                    "published_versions": cands,
                }
            elif fmt_ == "code":
                state = "\n".join(
                    [
                        f"# {RULES}",
                        *(f"# {c['by']}/requirements\n{package}{c['op']}{c['version']}" for c in cons),
                        f"# registry: published versions of {package}",
                        *(f"{package}=={v}" for v in cands),
                    ]
                )
            elif fmt_ == "email":
                state = (
                    f"Subject: pinning {package} for the next release\n\n"
                    f"Hi team,\n\nThe registry currently has these versions of {package}: {', '.join(cands)}.\n"
                    + "".join(f"{c['by']} declares {package}{c['op']}{c['version']}.\n" for c in cons)
                    + f"\nReminder of how we read ranges: {RULES}\n\nThanks,\nRelease desk"
                )
            else:
                state = "\n".join(
                    [
                        f"{package}: constraints and published versions. {RULES}",
                        "",
                        md_table(["dependent", "range"], [[c["by"], c["op"] + c["version"]] for c in cons]),
                        "",
                        md_table(["published version"], [[v] for v in cands]),
                    ]
                )
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world))
        difficulty = 1 + (regime == "stress") + (len(cons) >= 3) + min(2, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt_,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )


GENERATOR = SemverCompatGenerator()
