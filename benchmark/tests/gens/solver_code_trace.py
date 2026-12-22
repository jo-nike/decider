"""Independent solver for the `code_trace` family, written from specs/families/code_trace.md only."""

from __future__ import annotations

_BUILTIN_NAMES = [
    "abs",
    "all",
    "any",
    "bool",
    "dict",
    "enumerate",
    "float",
    "int",
    "isinstance",
    "len",
    "list",
    "max",
    "min",
    "range",
    "reversed",
    "round",
    "set",
    "sorted",
    "str",
    "sum",
    "tuple",
    "zip",
]


def _printed_line(program: list[str]) -> str:
    import builtins

    lines: list[str] = []

    def _print(*args, sep=" ", end="\n"):
        lines.append(sep.join(str(a) for a in args) + end)

    namespace = {name: getattr(builtins, name) for name in _BUILTIN_NAMES}
    namespace["print"] = _print
    source = "\n".join(program) + "\n"
    exec(compile(source, "<program>", "exec"), {"__builtins__": namespace, "__name__": "program"})
    assert len(lines) == 1, f"expected exactly one print, got {len(lines)}"
    return "".join(lines).removesuffix("\n")


def solve(world: dict) -> dict:
    out = _printed_line(world["program"])
    qid = world["question"]["id"]
    if world["mode"] == "noul":
        return {qid: out == "True"}
    matches = [oid for oid, line in world["options"].items() if line == out]
    assert len(matches) == 1, f"expected one matching option, got {matches} for {out!r}"
    return {qid: matches[0]}
