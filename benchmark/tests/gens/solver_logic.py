"""Independent solver for the `logic` family, written from specs/families/logic.md only."""

from __future__ import annotations

from itertools import permutations, product

NEGATE = {"all": "some_not", "some_not": "all", "no": "some", "some": "no"}


def _terms(statements: list[dict]) -> list[str]:
    seen: list[str] = []
    for st in statements:
        for t in (st["a"], st["b"]):
            if t not in seen:
                seen.append(t)
    return seen


def _cat_satisfiable(statements: list[dict]) -> bool:
    """Model exists with every term non-empty; individuals are subsets of terms."""
    terms = _terms(statements)
    allowed = []
    for bits in product((False, True), repeat=len(terms)):
        member = dict(zip(terms, bits, strict=True))
        ok = True
        for st in statements:
            a, b = member[st["a"]], member[st["b"]]
            if a and ((st["form"] == "all" and not b) or (st["form"] == "no" and b)):
                ok = False
        if ok:
            allowed.append(member)
    for t in terms:
        if not any(m[t] for m in allowed):
            return False
    for st in statements:
        if st["form"] == "some" and not any(m[st["a"]] and m[st["b"]] for m in allowed):
            return False
        if st["form"] == "some_not" and not any(m[st["a"]] and not m[st["b"]] for m in allowed):
            return False
    return True


def _cat_follows(premises: list[dict], claim: dict) -> bool:
    neg = {"form": NEGATE[claim["form"]], "a": claim["a"], "b": claim["b"]}
    return not _cat_satisfiable([*premises, neg])


def _atoms(f, out: set[str]) -> set[str]:
    if isinstance(f, str):
        out.add(f)
    elif f[0] in ("exactly", "atleast", "atmost"):
        out.update(f[2])
    else:
        for sub in f[1:]:
            _atoms(sub, out)
    return out


def _eval(f, env: dict) -> bool:
    if isinstance(f, str):
        return bool(env[f])
    op = f[0]
    if op == "not":
        return not _eval(f[1], env)
    if op == "and":
        return all(_eval(g, env) for g in f[1:])
    if op == "or":
        return any(_eval(g, env) for g in f[1:])
    if op == "imp":
        return (not _eval(f[1], env)) or _eval(f[2], env)
    if op == "iff":
        return _eval(f[1], env) == _eval(f[2], env)
    count = sum(1 for x in f[2] if env[x])
    if op == "exactly":
        return count == f[1]
    if op == "atleast":
        return count >= f[1]
    if op == "atmost":
        return count <= f[1]
    raise ValueError(f"unknown operator {op!r}")


def _prop_follows(premises: list, claim) -> bool:
    atoms: set[str] = set()
    for f in [*premises, claim]:
        _atoms(f, atoms)
    names = sorted(atoms)
    for bits in product((False, True), repeat=len(names)):
        env = dict(zip(names, bits, strict=True))
        if all(_eval(p, env) for p in premises) and not _eval(claim, env):
            return False
    return True


def _follows(system: str, premises: list, claim) -> bool:
    if system == "categorical":
        return _cat_follows(premises, claim)
    return _prop_follows(premises, claim)


def _ordering(world: dict) -> str:
    ids = [it["id"] for it in world["items"]]
    slot = world["slot"]

    def holds(c: dict, pos: dict) -> bool:
        k = c["kind"]
        if k == "before":
            return pos[c["a"]] < pos[c["b"]]
        if k == "next":
            return pos[c["b"]] == pos[c["a"]] + 1
        if k == "at":
            return pos[c["a"]] == c["pos"]
        if k == "not_at":
            return pos[c["a"]] != c["pos"]
        if k == "adjacent":
            return abs(pos[c["a"]] - pos[c["b"]]) == 1
        if k == "apart":
            return abs(pos[c["a"]] - pos[c["b"]]) > 1
        if k == "gate":
            return (pos[c["a"]] < pos[c["b"]]) == (c["ta"] < c["tb"])
        raise ValueError(f"unknown constraint {k!r}")

    found: set[str] = set()
    for perm in permutations(ids):
        pos = {x: i + 1 for i, x in enumerate(perm)}
        if all(holds(c, pos) for c in world["constraints"]):
            found.add(perm[slot - 1])
    return found.pop() if len(found) == 1 else world["unknown_id"]


def solve(world: dict) -> dict:
    kind = world["kind"]
    if kind in ("syllogism", "propositional"):
        return {"follows": _follows(world["system"], world["premises"], world["claim"])}
    if kind == "must":
        hits = [
            oid
            for oid, st in sorted(world["options"].items())
            if _follows(world["system"], world["premises"], st)
        ]
        return {"must": hits[0]}
    if kind == "knights":
        ids = [p["id"] for p in world["people"]]
        fits = []
        for bits in product((True, False), repeat=len(ids)):
            env = dict(zip(ids, bits, strict=True))
            if all(_eval(s["says"], env) == env[s["speaker"]] for s in world["statements"]):
                fits.append(env)
        sol = fits[0]
        for oid, assign in sorted(world["options"].items()):
            if all(bool(assign[i]) == sol[i] for i in ids):
                return {"roles": oid}
        raise ValueError("no option matches the solution")
    if kind == "ordering":
        return {"slot": _ordering(world)}
    raise ValueError(f"unknown kind {kind!r}")
