"""G35 `glob_match`: which ownership rule does a file path fall under?

A world is an ordered list of 4-7 rules (a wildcard pattern and an owner), a precedence policy
(the first or the last matching rule wins), a default owner for paths no rule matches, and one
file path. Patterns use ``?``, ``*`` (never crosses a ``/``) and ``**`` (crosses ``/``), must match
the whole path and are case-sensitive. The gold is the owner (choice ``owner``) and whether one
numbered rule matches the path (noul ``hit``). The full specification is
``specs/families/glob_match.md``.

Fair renderings precompute, per rule, whether its pattern matches the path; stress renderings
give patterns only.
"""

from __future__ import annotations

import random
from functools import cache
from typing import Any

from s1bench.gens._common import control_fields, md_table, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("star_crosses_slash", "prefix_is_enough", "case_ignored", "precedence_swapped")
DEFAULTS = ("catch_all", "maintainers", "triage", "unowned")
OWNERS = ["billing", "data_eng", "design", "docs_team", "frontend", "infra", "mobile", "payments", "platform", "qa", "security", "support_tools"]  # fmt: skip
DIRS = ["src", "docs", "tests", "assets", "deploy", "scripts", "config", "lib", "tools", "web"]
SUBDIRS = ["api", "core", "img", "guide", "helm", "unit", "auth", "db", "ui", "jobs", "v2", "fr"]
STEMS = ["index", "main", "user", "report", "logo", "schema", "README", "deploy", "invoice", "test_a", "test_b", "setup"]  # fmt: skip
EXTS = ["py", "md", "yml", "png", "sql", "ts", "PNG", "json", "sh"]
RULES = (
    "Pattern syntax: '?' matches exactly one character other than '/'; '*' matches any run of "
    "characters (possibly empty) that contains no '/'; '**' matches any run of characters (possibly "
    "empty), including '/'; every other character matches only itself. Matching is case-sensitive "
    "and a pattern must match the whole path, not just a part of it."
)


def _tokens(pattern: str) -> tuple[str, ...]:
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append("**")
            i += 2
        else:
            out.append(pattern[i])
            i += 1
    return tuple(out)


def glob_match(pattern: str, path: str, mode: str = "") -> bool:
    """Whole-path wildcard match. ``mode`` selects a naive reading (traps only)."""
    if mode == "case_ignored":
        pattern, path = pattern.lower(), path.lower()
    tokens = _tokens(pattern)
    crossing = mode == "star_crosses_slash"

    @cache
    def go(ti: int, pi: int) -> bool:
        if ti == len(tokens):
            return pi == len(path) or mode == "prefix_is_enough"
        token = tokens[ti]
        if token in ("*", "**"):
            j = pi
            while True:
                if go(ti + 1, j):
                    return True
                if j == len(path) or (token == "*" and not crossing and path[j] == "/"):
                    return False
                j += 1
        if pi == len(path):
            return False
        if token == "?":
            return path[pi] != "/" and go(ti + 1, pi + 1)
        return path[pi] == token and go(ti + 1, pi + 1)

    return go(0, 0)


def owner_of(world: dict[str, Any], mode: str = "") -> str:
    hits = [r["owner"] for r in world["rules"] if glob_match(r["pattern"], world["path"], mode)]
    if not hits:
        return world["default"]
    first = world["precedence"] == "first"
    if mode == "precedence_swapped":
        first = not first
    return hits[0] if first else hits[-1]


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "owner" in world["ask"]:
        out["owner"] = owner_of(world, mode)
    if "hit" in world["ask"]:
        out["hit"] = glob_match(world["rules"][world["probe"] - 1]["pattern"], world["path"], mode)
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = ["precedence_swapped"] if regime == "fair" else TRAPS  # fair gives every match flag
    return [t for t in modes if _answers(world, t) != truth]


def _policy(world: dict[str, Any]) -> str:
    which = "first" if world["precedence"] == "first" else "last"
    return (
        f"Rules are numbered in file order. When several rules match a path, the {which} matching rule "
        f"in the file decides the owner. A path that no rule matches belongs to '{world['default']}'."
    )


class GlobMatchGenerator(Generator):
    spec = FamilySpec(
        code="G35",
        name="glob_match",
        version=1,
        domain="ops_security",
        title="Wildcard path patterns and rule precedence",
        skills=("pattern_matching", "rule_precedence", "literal_reading"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _path(self, rng: random.Random) -> list[str]:
        depth = rng.choice([0, 1, 1, 2, 2, 3])
        parts = [rng.choice(DIRS)] if depth else []
        parts += rng.sample(SUBDIRS, max(0, depth - 1))
        return [*parts, f"{rng.choice(STEMS)}.{rng.choice(EXTS)}"]

    def _pattern(self, rng: random.Random, parts: list[str]) -> str:
        """A pattern derived from a path: an exact match or a near miss of it."""
        file = parts[-1]
        stem, ext = file.rsplit(".", 1)
        dirs = parts[:-1]
        roll = rng.randrange(12)
        if roll == 0:
            return f"*.{ext}"
        if roll == 1:
            return f"**/*.{ext}" if dirs else f"**.{ext}"
        if roll == 2 and dirs:
            return f"{dirs[0]}/*"
        if roll == 3 and dirs:
            return f"{dirs[0]}/**"
        if roll == 4 and dirs:
            return "/".join([*dirs, f"*.{ext}"])
        if roll == 5 and dirs:
            return f"{dirs[0]}/*/{file}"
        if roll == 6:
            return "/".join([*dirs, f"{stem[:-1]}?.{ext}"])
        if roll == 7:
            return "/".join([*dirs, f"{stem}.{ext.swapcase()}"])
        if roll == 8 and dirs:
            return "/".join(dirs)
        if roll == 9:
            return f"**/{stem}.*"
        if roll == 10 and len(dirs) >= 2:
            return f"{dirs[0]}/**/{stem}?.{ext}"
        return f"*{stem[1:]}*" if rng.random() < 0.5 else "/".join([*dirs, f"{stem}*"])

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        parts = self._path(rng)
        n = rng.randint(4, 7)
        owners = rng.sample(OWNERS, rng.randint(3, min(5, n)))
        rules, seen = [], set()
        while len(rules) < n:
            source = parts if rng.random() < 0.75 else self._path(rng)
            pattern = self._pattern(rng, source)
            if pattern in seen:
                continue
            seen.add(pattern)
            rules.append(
                {
                    "pattern": pattern,
                    "owner": owners[len(rules)] if len(rules) < len(owners) else rng.choice(owners),
                }
            )
        rng.shuffle(rules)
        return {
            "repo": rng.choice(["quai-web", "boreal-api", "castor-mobile", "harfang-infra", "sapin-docs"]),
            "rules": rules,
            "precedence": rng.choice(["first", "last"]),
            "default": rng.choice(DEFAULTS),
            "path": "/".join(parts),
        }

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_hit = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["owner"], ["hit"], ["owner", "hit"], ["owner", "hit"])[
            balanced_slot(name, index, 4, salt="ask")
        ]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(9000):
            world = self._draw(rng)
            options = sorted({r["owner"] for r in world["rules"]} | {world["default"]})
            if "owner" in ask and options.index(owner_of(world)) != target_rank(name, index, len(options)):
                continue
            flags = [glob_match(r["pattern"], world["path"]) for r in world["rules"]]
            if sum(flags) > len(flags) - 2:
                continue
            pool = [i + 1 for i, f in enumerate(flags) if f == want_hit]
            if "hit" in ask and not pool:
                continue
            baits = [
                i
                for i in pool
                if any(
                    glob_match(world["rules"][i - 1]["pattern"], world["path"], t) != want_hit
                    for t in TRAPS[:3]
                )
            ]
            world["ask"] = ask
            world["probe"] = rng.choice(baits or pool) if "hit" in ask else None
            if attempt < 7000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _answers(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        hits = [i + 1 for i, r in enumerate(world["rules"]) if glob_match(r["pattern"], world["path"])]
        fired = fired_traps(world, "stress")
        return (
            f"path {world['path']}; matching rules: {hits or 'none'}; {world['precedence']} match wins -> "
            f"{owner_of(world)}" + (f"; stress traps: {', '.join(fired)}" if fired else "")
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        questions: dict[str, Any] = {}
        if "owner" in world["ask"]:
            options = sorted({r["owner"] for r in world["rules"]} | {world["default"]})
            questions["owner"] = {
                "type": "choice",
                "instructions": f"Which owner do the rules assign to the path {world['path']}?",
                "criteria": {
                    o: (
                        f"Owner '{o}' (no rule matches the path)" if o == world["default"] else f"Owner '{o}'"
                    )
                    for o in options
                },
            }
        if "hit" in world["ask"]:
            questions["hit"] = {
                "type": "noul",
                "instructions": f"Does the pattern of rule {world['probe']} match the path {world['path']}?",
            }
        return questions

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        rules, path, policy = world["rules"], world["path"], _policy(world)
        fmt: Format
        state: Any
        if regime == "fair":
            flags = ["matches" if glob_match(r["pattern"], path) else "does not match" for r in rules]
            fmt = rng.choice(["table", "json"])
            if fmt == "json":
                state = {
                    "repository": world["repo"],
                    "syntax": RULES,
                    "policy": policy,
                    "path": path,
                    "rules": [
                        {
                            "rule": i + 1,
                            "pattern": r["pattern"],
                            "owner": r["owner"],
                            "precomputed_against_path": f,
                        }
                        for i, (r, f) in enumerate(zip(rules, flags, strict=True))
                    ],
                }
            else:
                state = "\n".join(
                    [
                        f"Ownership rules for {world['repo']}. {RULES} {policy}",
                        f"Path under review: {path}",
                        "",
                        md_table(
                            ["rule", "pattern", "owner", f"against {path} (precomputed)"],
                            [
                                [i + 1, r["pattern"], r["owner"], f]
                                for i, (r, f) in enumerate(zip(rules, flags, strict=True))
                            ],
                        ),
                    ]
                )
        else:
            fmt = rng.choice(["code", "json", "table"])
            if fmt == "json":
                state = {
                    "repository": world["repo"],
                    "syntax": RULES,
                    "policy": policy,
                    "rules": [
                        {"rule": i + 1, "pattern": r["pattern"], "owner": r["owner"]}
                        for i, r in enumerate(rules)
                    ],
                    "changed_file": path,
                }
            elif fmt == "code":
                state = "\n".join(
                    [f"# OWNERS file of {world['repo']}", f"# {RULES}", f"# {policy}"]
                    + [f"{r['pattern']}    @{r['owner']}    # rule {i + 1}" for i, r in enumerate(rules)]
                    + ["", f"# changed file: {path}"]
                )
            else:
                state = "\n".join(
                    [
                        f"Ownership rules for {world['repo']}. {RULES} {policy}",
                        "",
                        md_table(
                            ["rule", "pattern", "owner"],
                            [[i + 1, r["pattern"], r["owner"]] for i, r in enumerate(rules)],
                        ),
                        "",
                        f"Changed file: {path}",
                    ]
                )
        traps, control, tags = control_fields(fired_traps(world, regime), ["precedence_swapped"])
        difficulty = 1 + 2 * (regime == "stress") + (len(rules) >= 6) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
        )


GENERATOR = GlobMatchGenerator()
