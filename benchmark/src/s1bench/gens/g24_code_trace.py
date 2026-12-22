"""G24 `code_trace`: trace a fresh small Python program and decide what it prints.

A world is a short generated program (a core of at most 8 lines, plus an equivalent longer stress
version) that ends in exactly one ``print``. The gold comes from executing the core program
in-process with a restricted builtins allowlist (no imports, no I/O) under a line-step limit.
Questions: a noul "Does this program print True?" (the last line prints a comparison) or a choice
"What does it print?" among four printed lines (the true one and slips).

Traps are decided mechanically. Each trap is a "naive reader", an AST rewrite of the program that
encodes one slip (an alias read as a copy, a range end read as inclusive, ``//`` read as rounding,
a slice end read as inclusive). A trap fires in a rendering when its rewrite touches code that runs
and the rewritten program prints something else (for a noul, the other boolean). The full
specification is ``specs/families/code_trace.md``.

Label balance: ``balanced_slot`` with salt ``kind`` (k=8) fixes the mode and the label first
(choice gold at each of the 4 sorted positions, noul true twice, noul false twice); the threshold
of the noul comparison is then chosen around the computed value. Salt ``focus`` (k=4) picks the
trap a world is built around and salt ``control`` (k=20, 8 slots) makes 40% of worlds controls.
"""

from __future__ import annotations

import ast
import builtins
import math
import random
import re
import sys
from collections.abc import Callable
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("aliasing", "range_end", "integer_division", "slicing")
MAX_STEPS = 20_000
FAIR_MAX_LINES = 8

SAFE_BUILTIN_NAMES = (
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
)
SAFE_BUILTINS: dict[str, Any] = {name: getattr(builtins, name) for name in SAFE_BUILTIN_NAMES}

# --------------------------------------------------------------------------------------------
# Vocabulary (fictional files, teams and people; real Québec place names as string data)
# --------------------------------------------------------------------------------------------

PLACES = [
    "Matane",
    "Gaspé",
    "Percé",
    "Rimouski",
    "Amqui",
    "Sayabec",
    "Cap-Chat",
    "Mont-Joli",
    "Baie-Comeau",
    "Chibougamau",
    "Sept-Îles",
    "Roberval",
    "Dolbeau",
    "Magog",
    "Coaticook",
    "Montmagny",
    "Kamouraska",
    "Trois-Pistoles",
    "Lévis",
    "Chandler",
    "Bonaventure",
    "Carleton",
    "Témiscouata",
    "Saguenay",
]
STATION_CODES = ["RMK", "GSP", "MTN", "LVS", "SGY", "BCM", "CHB", "MGG", "PCE", "AMQ", "KMR", "TPS"]
SUFFIXES = ["QC", "EST", "NORD", "B", "X", "OUEST"]
LIST_NAMES = [
    "stops",
    "loads",
    "delays",
    "crates",
    "shifts",
    "bins",
    "orders",
    "pallets",
    "readings",
    "slots",
]
ALIAS_NAMES = ["route", "spare", "draft", "plan", "batch", "working", "mirror", "staged", "view", "backup"]
DICT_NAMES = ["stock", "counts", "seats", "bays", "quota", "tally", "docks"]
FUNC_NAMES = ["add_stop", "push", "enqueue", "log_item", "stash", "record"]
PARAM_NAMES = ["items", "xs", "bucket", "seq", "queue"]
VALUE_NAMES = ["val", "item", "extra", "new"]
ACC_NAMES = ["total", "acc", "score", "count", "hits", "result"]
INDEX_NAMES = ["i", "j", "k", "idx", "n"]
WORD_NAMES = ["word", "town", "name", "label", "station", "place"]
OUT_NAMES = ["out", "picked", "letters", "built", "code_part"]
CODE_NAMES = ["code", "ref", "plate", "sku", "waybill", "tag"]
SMALL_NAMES = ["lo", "hi", "start", "stop", "step", "size", "per", "width", "limit", "chunk"]
MISC_NAMES = [
    "full",
    "rest",
    "share",
    "mid",
    "avg",
    "above",
    "head",
    "tail",
    "part",
    "cut",
    "half",
    "steps",
    "left",
]
NOISE_NAMES = [
    "tmp",
    "cache",
    "audit",
    "note",
    "scratch",
    "unused",
    "seen",
    "banner",
    "marker",
    "spare_total",
    "debug_flag",
    "header",
    "probe",
    "trace_id",
    "hint",
]
FILES = [
    "tri_colis.py",
    "quai_rimouski.py",
    "inventaire.py",
    "manifest_check.py",
    "routes_gaspe.py",
    "bilan_quai.py",
    "sort_audit.py",
    "charge_lots.py",
    "relais_matane.py",
    "horaire_navette.py",
]
TEAMS = [
    "Colis Rive-Nord dispatch",
    "Fret Nordet tooling",
    "Réseau Fleuve analytics",
    "Messagerie Trois-Rives ops",
    "Navette Lévis-Est IT",
    "Entrepôt Saguenay data",
]
PEOPLE = [
    "Mireille",
    "Étienne",
    "Josée",
    "Rosalie",
    "Gaétan",
    "Nadia",
    "Benoît",
    "Ariane",
    "Yannick",
    "Maude",
]

NOUL_IDS = ["verdict", "check", "result", "flag", "outcome"]
NOUL_TEXT = [
    "Does this program print True?",
    "Is the line this script prints exactly True?",
    "When it runs, does the program output True rather than False?",
]
CHOICE_IDS = ["output", "printed", "line", "answer", "shown"]
CHOICE_TEXT = [
    "What does the program print?",
    "Which option is exactly the line this script prints?",
    "What line does the program write to standard output?",
]
OPTION_ID_SETS = [
    ("a", "b", "c", "d"),
    ("p", "q", "r", "s"),
    ("opt_1", "opt_2", "opt_3", "opt_4"),
    ("w", "x", "y", "z"),
    ("k1", "k2", "k3", "k4"),
]
INTROS = [
    "A teammate pasted this snippet from `{file}` into the review thread.",
    "Script `{file}` from the {team} repo, as committed:",
    "The nightly job runs `{file}`. Its full source follows.",
    "Code under review for the {team} team ({file}):",
    "From the {team} onboarding quiz, file `{file}`:",
    "{person} asked what `{file}` prints before merging it.",
]
RULES = [
    "It runs once under CPython 3.12 with no input and no imports; its only output is the single print.",
    "Treat it as standard Python 3.12: the script executes top to bottom and writes exactly one line with print.",
    "Assume plain Python 3 semantics. Nothing else runs, and the one print call is the only output.",
    "Run as written with Python 3.12; nothing is read from input, and print is called exactly once.",
]
FACT_HEADS = ["Precomputed facts:", "Facts about the initial values:", "Notes (computed ahead of time):"]

# --------------------------------------------------------------------------------------------
# Restricted execution
# --------------------------------------------------------------------------------------------


class ProgramError(Exception):
    """The program broke a rule of the sandbox (a forbidden token, the step limit, print count)."""


def _check_source(source: str) -> None:
    for banned in ("import", "__", "open(", "exec", "eval", "global", "lambda"):
        if banned in source:
            raise ProgramError(f"forbidden token {banned!r}")


def _execute(code: Any, extra: dict[str, Any] | None = None) -> tuple[str, Any]:
    """Run compiled code with the allowlisted builtins; return (printed text, printed object)."""
    printed: list[tuple[str, tuple[Any, ...]]] = []

    def _print(*args: Any, sep: str = " ", end: str = "\n") -> None:
        printed.append((sep.join(str(a) for a in args) + end, args))

    env: dict[str, Any] = {"__builtins__": {**SAFE_BUILTINS, "print": _print}}
    if extra:
        env.update(extra)
    steps = 0

    def tracer(frame: Any, event: str, arg: Any) -> Any:
        nonlocal steps
        if event == "line":
            steps += 1
            if steps > MAX_STEPS:
                raise ProgramError("step limit")
        return tracer

    previous = sys.gettrace()
    sys.settrace(tracer)
    try:
        exec(code, env)
    finally:
        sys.settrace(previous)
    if len(printed) != 1:
        raise ProgramError(f"printed {len(printed)} times")
    text, args = printed[0]
    text = text.removesuffix("\n")
    return text, (args[0] if len(args) == 1 else None)


def run_program(lines: list[str]) -> tuple[str, Any]:
    """Execute a program (list of source lines); return the printed text and the printed object."""
    source = "\n".join(lines) + "\n"
    _check_source(source)
    return _execute(compile(source, "<program>", "exec"))


def output_of(lines: list[str]) -> str:
    return run_program(lines)[0]


# --------------------------------------------------------------------------------------------
# Naive readers (one AST rewrite per trap)
# --------------------------------------------------------------------------------------------


def _call(name: str, args: list[ast.expr]) -> ast.Call:
    return ast.Call(func=ast.Name(id=name, ctx=ast.Load()), args=args, keywords=[])


class _Slip(ast.NodeTransformer):
    def __init__(self, trap: str, funcs: set[str]) -> None:
        self.trap = trap
        self.funcs = funcs

    def visit_Assign(self, node: ast.Assign) -> Any:
        self.generic_visit(node)
        if self.trap == "aliasing" and len(node.targets) == 1 and isinstance(node.value, ast.Name):
            node.value = _call("_slip_copy", [node.value])
        return node

    def visit_Call(self, node: ast.Call) -> Any:
        self.generic_visit(node)
        if isinstance(node.func, ast.Name):
            if self.trap == "range_end" and node.func.id == "range":
                node.func = ast.Name(id="_slip_range", ctx=ast.Load())
            elif self.trap == "aliasing" and node.func.id in self.funcs:
                node.args = [_call("_slip_copy", [a]) if isinstance(a, ast.Name) else a for a in node.args]
        return node

    def visit_Subscript(self, node: ast.Subscript) -> Any:
        self.generic_visit(node)
        sl = node.slice
        if (
            self.trap == "slicing"
            and isinstance(node.ctx, ast.Load)
            and isinstance(sl, ast.Slice)
            and sl.upper is not None
        ):
            none = ast.Constant(value=None)
            return _call("_slip_slice", [node.value, sl.lower or none, sl.upper, sl.step or none])
        return node

    def visit_BinOp(self, node: ast.BinOp) -> Any:
        self.generic_visit(node)
        if self.trap == "integer_division" and isinstance(node.op, ast.FloorDiv):
            return _call("_slip_div", [node.left, node.right])
        return node

    def visit_AugAssign(self, node: ast.AugAssign) -> Any:
        self.generic_visit(node)
        if (
            self.trap == "integer_division"
            and isinstance(node.op, ast.FloorDiv)
            and isinstance(node.target, ast.Name)
        ):
            target = node.target.id
            value = _call("_slip_div", [ast.Name(id=target, ctx=ast.Load()), node.value])
            return ast.Assign(targets=[ast.Name(id=target, ctx=ast.Store())], value=value)
        return node


def _slip_helpers(hits: list[int]) -> dict[str, Callable[..., Any]]:
    def _slip_copy(x: Any) -> Any:
        if isinstance(x, (list, dict, set)):
            hits[0] += 1
            return x.copy()
        return x

    def _slip_range(*a: int) -> range:
        hits[0] += 1
        if len(a) == 1:
            return range(a[0] + 1)
        if len(a) == 2:
            return range(a[0], a[1] + 1)
        return range(a[0], a[1] + (1 if a[2] > 0 else -1), a[2])

    def _slip_slice(seq: Any, lo: Any, hi: int, step: Any) -> Any:
        hits[0] += 1
        if step is None or step > 0:
            hi = None if hi + 1 == 0 else hi + 1  # type: ignore[assignment]
        return seq[lo:hi:step]

    def _slip_div(a: Any, b: Any) -> Any:
        hits[0] += 1
        q = a / b
        return int(q) if q < 0 else math.floor(q + 0.5)

    return {
        "_slip_copy": _slip_copy,
        "_slip_range": _slip_range,
        "_slip_slice": _slip_slice,
        "_slip_div": _slip_div,
    }


def slip_output(lines: list[str], trap: str) -> tuple[bool, str | None]:
    """What the naive reader for ``trap`` thinks the program prints.

    Returns (hit, text): ``hit`` is False when the rewrite never changes a value that runs (the trap
    is not even shaped); ``text`` is None when the naive reading crashes.
    """
    source = "\n".join(lines) + "\n"
    tree = ast.parse(source)
    funcs = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    tree = ast.fix_missing_locations(_Slip(trap, funcs).visit(tree))
    hits = [0]
    try:
        text, _ = _execute(compile(tree, "<slip>", "exec"), _slip_helpers(hits))
    except Exception:
        return hits[0] > 0, None
    return hits[0] > 0, text


def trap_report(lines: list[str]) -> dict[str, Any]:
    """Output plus, per trap, whether it fires (naive reading differs) or is only shaped."""
    out = output_of(lines)
    fired: list[str] = []
    shaped: list[str] = []
    slips: dict[str, str | None] = {}
    for trap in TRAPS:
        hit, text = slip_output(lines, trap)
        if not hit:
            continue
        slips[trap] = text
        if text is None or text != out:
            fired.append(trap)
        else:
            shaped.append(trap)
    return {"out": out, "fired": fired, "shaped": shaped, "slips": slips}


# --------------------------------------------------------------------------------------------
# Templates: each returns the body (no print), numeric expressions and printable expressions
# --------------------------------------------------------------------------------------------


class _Names:
    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.taken: set[str] = set()

    def pick(self, pool: list[str]) -> str:
        free = [n for n in pool if n not in self.taken]
        name = self.rng.choice(free)
        self.taken.add(name)
        return name


Template = dict[str, Any]


def _ints(rng: random.Random, n: int, lo: int = 1, hi: int = 20) -> list[int]:
    return [rng.randint(lo, hi) for _ in range(n)]


def _place(rng: random.Random, min_len: int = 5) -> str:
    return rng.choice([p for p in PLACES if len(p) >= min_len])


def t_alias_append(rng: random.Random, nm: _Names, control: bool) -> Template:
    lst, alias = nm.pick(LIST_NAMES), nm.pick(ALIAS_NAMES)
    vals = _ints(rng, rng.randint(3, 5))
    e, f = rng.randint(1, 20), rng.randint(1, 20)
    body = [f"{lst} = {vals}", f"{alias} = {lst}"]
    if control:
        body += rng.choice(
            [
                [f"{alias} = {alias} + [{e}]"],
                [f"{alias} = sorted({alias} + [{e}, {f}])"],
                [f"for x in [{e}, {f}]:", f"    {alias} = {alias} + [x]"],
            ]
        )
    else:
        i = rng.randrange(len(vals))
        new = vals[i] + rng.randint(1, 9)
        body += rng.choice(
            [
                [f"{alias}.append({e})"],
                [f"{alias}.extend([{e}, {f}])"],
                [f"{alias}.insert(0, {e})"],
                [f"{alias}[{i}] = {new}"],
                [f"{alias} += [{e}]"],
                [f"{alias}.pop()"],
                [f"for x in [{e}, {f}]:", f"    {alias}.append(x * 2)"],
            ]
        )
    return {
        "body": body,
        "num": [f"sum({lst})", f"len({lst})", f"len({lst}) + len({alias})", f"sum({lst}) - sum({alias})"],
        "any": [lst, f"sum({lst})", f"[len({lst}), len({alias})]"],
    }


def t_alias_func(rng: random.Random, nm: _Names, control: bool) -> Template:
    fn, p, v = nm.pick(FUNC_NAMES), nm.pick(PARAM_NAMES), nm.pick(VALUE_NAMES)
    lst, n = nm.pick(LIST_NAMES), nm.pick(ACC_NAMES)
    vals = _ints(rng, rng.randint(2, 4))
    e = rng.randint(1, 20)
    if control:
        op = rng.choice([f"{p} = {p} + [{v}]", f"{p} = [{v}] + {p}"])
    else:
        op = rng.choice(
            [f"{p}.append({v})", f"{p}.insert(0, {v})", f"{p}.extend([{v}, {v}])", f"{p} += [{v}]"]
        )
    body = [
        f"def {fn}({p}, {v}):",
        f"    {op}",
        f"    return len({p})",
        f"{lst} = {vals}",
        f"{n} = {fn}({lst}, {e})",
    ]
    return {
        "body": body,
        "num": [f"{n} + len({lst})", f"sum({lst})", f"{n} * 10 + len({lst})"],
        "any": [lst, f"{n} + len({lst})", f"[{n}, len({lst})]"],
    }


def t_alias_dict(rng: random.Random, nm: _Names, control: bool) -> Template:
    d, alias = nm.pick(DICT_NAMES), nm.pick(ALIAS_NAMES)
    keys = rng.sample([p for p in PLACES if "'" not in p], 3)
    vals = _ints(rng, 2, 1, 15)
    lit = "{" + ", ".join(f'"{k}": {x}' for k, x in zip(keys[:2], vals, strict=True)) + "}"
    c = rng.randint(1, 15)
    k_old, k_new = rng.choice(keys[:2]), keys[2]
    body = [f"{d} = {lit}", f"{alias} = {d}"]
    if control:
        body += rng.choice(
            [
                [f'{alias} = {alias} | {{"{k_new}": {c}}}'],
                [f"{alias} = dict({alias})", f'{alias}["{k_old}"] = {c + vals[0]}'],
            ]
        )
    else:
        body += rng.choice(
            [
                [f'{alias}["{k_old}"] = {c + vals[0] + vals[1]}'],
                [f'{alias}["{k_new}"] = {c}'],
                [f'{alias}["{k_old}"] += {c}'],
            ]
        )
    return {
        "body": body,
        "num": [f"sum({d}.values())", f"len({d})", f"sum({d}.values()) + len({alias})"],
        "any": [f"sorted({d}.values())", f"list({d})", f"sum({d}.values())"],
    }


def t_alias_range(rng: random.Random, nm: _Names, control: bool) -> Template:
    lst, alias, i = nm.pick(LIST_NAMES), nm.pick(ALIAS_NAMES), nm.pick(INDEX_NAMES)
    vals = _ints(rng, rng.randint(4, 6))
    a = rng.randint(0, 1)
    b = rng.randint(a + 1, len(vals) - 1)
    body = [
        f"{lst} = {vals}",
        f"{alias} = {lst}",
        f"for {i} in range({a}, {b}):",
        f"    {alias}.append({lst}[{i}] * 2)",
    ]
    return {"body": body, "num": [f"len({lst})", f"sum({lst})"], "any": [lst, f"len({lst})"]}


def t_range_index(rng: random.Random, nm: _Names, control: bool) -> Template:
    lst, acc, i = nm.pick(LIST_NAMES), nm.pick(ACC_NAMES), nm.pick(INDEX_NAMES)
    vals = _ints(rng, rng.randint(6, 8), 1, 15)
    a = rng.choice([0, 0, 1, 2])
    b = rng.randint(a + 2, len(vals) - 2)
    rng_text = f"range({b})" if a == 0 and rng.random() < 0.5 else f"range({a}, {b})"
    if rng.random() < 0.5:
        if control:
            vals[b] = 0
        body = [f"{lst} = {vals}", f"{acc} = 0", f"for {i} in {rng_text}:", f"    {acc} += {lst}[{i}]"]
    else:
        t = rng.randint(4, 11)
        vals[b] = rng.randint(1, t) if control else rng.randint(t + 1, 15)
        body = [
            f"{lst} = {vals}",
            f"{acc} = 0",
            f"for {i} in {rng_text}:",
            f"    if {lst}[{i}] > {t}:",
            f"        {acc} += 1",
        ]
    return {"body": body, "num": [acc, f"{acc} * 2"], "any": [acc, f"[{acc}, {i}]" if not control else acc]}


def t_range_word(rng: random.Random, nm: _Names, control: bool) -> Template:
    w, out, i = nm.pick(WORD_NAMES), nm.pick(OUT_NAMES), nm.pick(INDEX_NAMES)
    word = _place(rng, 7)
    a = rng.randint(0, 2)
    if control:
        b = a + rng.choice([3, 5])
        while b > len(word) - 1:
            b -= 2
        step = ", 2"
    else:
        b = rng.randint(a + 2, len(word) - 1)
        step = rng.choice(["", "", ", 2"]) if (b - a) % 2 == 0 else ""
    body = [f'{w} = "{word}"', f'{out} = ""', f"for {i} in range({a}, {b}{step}):", f"    {out} += {w}[{i}]"]
    return {"body": body, "num": [f"len({out})", f"len({out}) * 3"], "any": [out, f"{out}.upper()"]}


def t_range_count(rng: random.Random, nm: _Names, control: bool) -> Template:
    w, n, t = nm.pick(SMALL_NAMES), nm.pick(ACC_NAMES), nm.pick(INDEX_NAMES)
    weight = rng.randint(2, 15)
    s = rng.choice([2, 3, 4, 5])
    a = rng.randint(0, 9)
    k = rng.randint(2, 6)
    b = a + k * s + (rng.randint(1, s - 1) if control else 0)
    body = [f"{w} = {weight}", f"{n} = 0", f"for {t} in range({a}, {b}, {s}):", f"    {n} += {w}"]
    return {"body": body, "num": [n, f"{n} + {w}"], "any": [n, f"[{n}, {t}]" if not control else n]}


def t_range_sum(rng: random.Random, nm: _Names, control: bool) -> Template:
    lo, hi, tot = nm.pick(SMALL_NAMES), nm.pick(SMALL_NAMES), nm.pick(ACC_NAMES)
    a = rng.randint(1, 8)
    b = a + rng.randint(3, 7)
    body = [f"{lo} = {a}", f"{hi} = {b}", f"{tot} = sum(range({lo}, {hi}))"]
    return {"body": body, "num": [tot, f"{tot} - {hi}"], "any": [tot, f"[{tot}, {hi}]"]}


def t_div_trucks(rng: random.Random, nm: _Names, control: bool) -> Template:
    c, p, full, rest = nm.pick(LIST_NAMES), nm.pick(SMALL_NAMES), nm.pick(MISC_NAMES), nm.pick(MISC_NAMES)
    per = rng.randint(3, 12)
    q = rng.randint(2, 20)
    half = (per + 1) // 2  # remainders >= half round up under the naive reading
    r = rng.randint(0, half - 1) if control else rng.randint(half, per - 1)
    body = [f"{c} = {q * per + r}", f"{p} = {per}", f"{full} = {c} // {p}", f"{rest} = {c} % {p}"]
    return {
        "body": body,
        "num": [full, f"{full} * 10 + {rest}", f"{full} + {rest}"],
        "any": [f"[{full}, {rest}]", full, f"{full} * 10 + {rest}"],
    }


def t_div_avg(rng: random.Random, nm: _Names, control: bool) -> Template:
    lst, avg, above = nm.pick(LIST_NAMES), nm.pick(MISC_NAMES), nm.pick(MISC_NAMES)
    v = nm.pick(["v", "x", "q", "m"])
    vals = _ints(rng, rng.randint(3, 6), 1, 30)
    body = [
        f"{lst} = {vals}",
        f"{avg} = sum({lst}) // len({lst})",
        f"{above} = [{v} for {v} in {lst} if {v} > {avg}]",
    ]
    return {
        "body": body,
        "num": [f"len({above})", avg, f"sum({above})"],
        "any": [above, f"len({above})", avg],
    }


def t_div_halving(rng: random.Random, nm: _Names, control: bool) -> Template:
    n, steps = nm.pick(SMALL_NAMES), nm.pick(MISC_NAMES)
    d = rng.choice([2, 2, 3])
    lim = rng.choice([0, 1, 2, 5])
    start = rng.randint(20, 400)
    op = f"{n} //= {d}" if rng.random() < 0.4 else f"{n} = {n} // {d}"
    body = [f"{n} = {start}", f"{steps} = 0", f"while {n} > {lim}:", f"    {op}", f"    {steps} += 1"]
    return {"body": body, "num": [steps, n, f"{steps} * 10 + {n}"], "any": [f"[{steps}, {n}]", steps, n]}


def t_div_negative(rng: random.Random, nm: _Names, control: bool) -> Template:
    b, p, share = nm.pick(ACC_NAMES), nm.pick(SMALL_NAMES), nm.pick(MISC_NAMES)
    per = rng.randint(2, 9)
    n = per * rng.randint(2, 15) + (0 if control else rng.randint(1, per - 1))
    body = [f"{b} = -{n}", f"{p} = {per}", f"{share} = {b} // {p}"]
    return {
        "body": body,
        "num": [share, f"{share} * {p}", f"{share} + {p}"],
        "any": [share, f"{share} * {p}", f"[{share}, {b} % {p}]"],
    }


def t_div_mid(rng: random.Random, nm: _Names, control: bool) -> Template:
    w, mid, tag = nm.pick(WORD_NAMES), nm.pick(MISC_NAMES), nm.pick(CODE_NAMES)
    pool = [p for p in PLACES if len(p) >= 5 and (len(p) % 2 == 0) == control]
    word = rng.choice(pool)
    body = [f'{w} = "{word}"', f"{mid} = len({w}) // 2", f"{tag} = {w}.upper()"]
    return {
        "body": body,
        "num": [mid, f"{mid} + len({w})"],
        "any": [f"{tag}[{mid}]", f"{tag}[{mid}:]", f"{w}[:{mid}]"],
    }


def _code_value(rng: random.Random) -> str:
    return f"{rng.choice(STATION_CODES)}-{rng.randint(100, 9999)}-{rng.choice(SUFFIXES)}"


def t_slice_code(rng: random.Random, nm: _Names, control: bool) -> Template:
    c, part = nm.pick(CODE_NAMES), nm.pick(MISC_NAMES)
    code = _code_value(rng)
    a = rng.randint(0, 4)
    b = len(code) + rng.randint(0, 3) if control else rng.randint(a + 2, len(code) - 1)
    sl = f"{c}[:{b}]" if a == 0 and rng.random() < 0.5 else f"{c}[{a}:{b}]"
    body = [f'{c} = "{code}"', f"{part} = {sl}"]
    return {"body": body, "num": [f"len({part})", f"len({part}) * 2"], "any": [part, f"{part}.lower()"]}


def t_slice_split(rng: random.Random, nm: _Names, control: bool) -> Template:
    lst, k, head, tail = nm.pick(LIST_NAMES), nm.pick(SMALL_NAMES), nm.pick(MISC_NAMES), nm.pick(MISC_NAMES)
    vals = _ints(rng, rng.randint(5, 7), 1, 12)
    cut = rng.randint(1, len(vals) - 2)
    if control:
        vals[cut] = 0
    body = [f"{lst} = {vals}", f"{k} = {cut}", f"{head} = {lst}[:{k}]", f"{tail} = {lst}[{k}:]"]
    sums = [f"sum({head}) - sum({tail})", f"sum({head})"]
    return {
        "body": body,
        "num": sums if control else [*sums, f"len({head}) * 10 + len({tail})"],
        "any": sums if control else [head, *sums, f"[len({head}), len({tail})]"],
    }


def t_slice_step(rng: random.Random, nm: _Names, control: bool) -> Template:
    lst, picked = nm.pick(LIST_NAMES), nm.pick(OUT_NAMES)
    vals = _ints(rng, rng.randint(7, 9), 1, 15)
    s = rng.choice([2, 3])
    a = rng.randint(0, 2)
    k = rng.randint(1, (len(vals) - 1 - a) // s)
    b = a + k * s
    if control:
        b -= rng.randint(1, s - 1)
    body = [f"{lst} = {vals}", f"{picked} = {lst}[{a}:{b}:{s}]"]
    return {"body": body, "num": [f"sum({picked})", f"len({picked})"], "any": [picked, f"sum({picked})"]}


def t_slice_negative(rng: random.Random, nm: _Names, control: bool) -> Template:
    w, cut = nm.pick(WORD_NAMES), nm.pick(MISC_NAMES)
    word = _place(rng, 7)
    a = rng.randint(0, 2)
    k = rng.randint(1, 3)
    body = [f'{w} = "{word}"', f"{cut} = {w}[{a}:-{k}]"]
    return {"body": body, "num": [f"len({cut})"], "any": [cut, f"{cut}.upper()"]}


def t_div_slice(rng: random.Random, nm: _Names, control: bool) -> Template:
    w, h, part = nm.pick(WORD_NAMES), nm.pick(MISC_NAMES), nm.pick(OUT_NAMES)
    word = _place(rng, 7)
    d = rng.choice([2, 3])
    k = rng.randint(2, 3)
    body = [f'{w} = "{word}"', f"{h} = len({w}) // {d}", f"{part} = {w}[{h}:{h} + {k}]"]
    return {"body": body, "num": [f"len({part}) + {h}"], "any": [part, f"[{h}, {part}]"]}


# focus trap -> [(template, can build a control version)]
TEMPLATES: dict[str, list[tuple[Callable[[random.Random, _Names, bool], Template], bool]]] = {
    "aliasing": [(t_alias_append, True), (t_alias_func, True), (t_alias_dict, True), (t_alias_range, False)],
    "range_end": [(t_range_index, True), (t_range_word, True), (t_range_count, True), (t_range_sum, False)],
    "integer_division": [
        (t_div_trucks, True),
        (t_div_avg, True),
        (t_div_halving, True),
        (t_div_negative, True),
        (t_div_mid, True),
    ],
    "slicing": [
        (t_slice_code, True),
        (t_slice_split, True),
        (t_slice_step, True),
        (t_slice_negative, False),
        (t_div_slice, False),
    ],
}

# --------------------------------------------------------------------------------------------
# Noul comparison, choice distractors
# --------------------------------------------------------------------------------------------

COMPARE: dict[str, Callable[[int, int], bool]] = {
    ">=": lambda x, k: x >= k,
    ">": lambda x, k: x > k,
    "<=": lambda x, k: x <= k,
    "<": lambda x, k: x < k,
    "==": lambda x, k: x == k,
    "!=": lambda x, k: x != k,
}
OPS_WEIGHTED = [">=", ">=", ">", ">", "<=", "<=", "<", "<", "==", "!="]


def _pick_comparison(
    rng: random.Random, v: int, slips: list[int], focus: int | None, label: bool
) -> tuple[str, int] | None:
    """An (op, K) with ``v op K == label``; for a trap world (``focus`` set) the focus slip value
    gets the other boolean, for a control every slip value gets the same boolean."""
    for _ in range(200):
        op = rng.choice(OPS_WEIGHTED)
        k = v + rng.choice([0, 0, 1, -1, 1, -1, 2, -2, 3, -3, 5, -5, 8, -8])
        cmp = COMPARE[op]
        if cmp(v, k) != label:
            continue
        if focus is not None:
            if cmp(focus, k) == label:
                continue
        elif any(cmp(w, k) != label for w in slips):
            continue
        return op, k
    return None


def _perturb(obj: Any, literals: list[str]) -> list[str]:
    """Plausible wrong printed lines from small slips on the true printed object."""
    out: list[Any] = []
    if isinstance(obj, bool):
        return []
    if isinstance(obj, int):
        out = [obj + 1, obj - 1, obj + 2, obj - 2, obj * 2, obj + 10]
    elif isinstance(obj, str):
        for lit in literals:
            for variant in (lit, lit.upper(), lit.lower()):
                p = variant.find(obj)
                if p < 0 or not obj:
                    continue
                n = len(obj)
                out += [variant[p : p + n + 1], variant[p + 1 : p + n + 1], variant[p : p + n - 1]]
                if p > 0:
                    out.append(variant[p - 1 : p + n])
        out += [obj[:-1], obj[1:]]
    elif isinstance(obj, list) and obj:
        if all(isinstance(x, int) and not isinstance(x, bool) for x in obj):
            out = [obj[:-1], obj[1:], [*obj, obj[-1] + 1], [x + 1 for x in obj]]
            if len(obj) == 2:
                out += [
                    [obj[0] + 1, obj[1]],
                    [obj[0], obj[1] + 1],
                    [obj[0] - 1, obj[1]],
                    [obj[0], obj[1] - 1],
                ]
        else:
            out = [obj[:-1], obj[1:], obj[::-1]]
    texts: list[str] = []
    for item in out:
        text = str(item)
        if text and text not in texts:
            texts.append(text)
    return texts


# --------------------------------------------------------------------------------------------
# Stress inflation (equivalent longer program) and fair facts
# --------------------------------------------------------------------------------------------

CONST_RE = re.compile(r"^(\w+) = (-?\d+)$")
LIST_RE = re.compile(r"^(\w+) = (\[[-\d, ]*\])$")
STR_RE = re.compile(r'^(\w+) = ("[^"]*")$')
DICT_RE = re.compile(r"^(\w+) = (\{.*\})$")


def _const_expr(rng: random.Random, v: int) -> str:
    if v < 0:
        a = rng.randint(1, 9)
        return f"{a} - {a - v}"
    forms = []
    if v >= 6:
        a = rng.randint(2, max(2, min(9, v // 2)))
        b, c = divmod(v, a)
        forms.append(f"{a} * {b} + {c}" if c else f"{a} * {b}")
    if v >= 3:
        a = rng.randint(1, v - 1)
        forms.append(f"{a} + {v - a}")
    place = rng.choice([p for p in PLACES if len(p) <= v] or [""])
    if place:
        forms.append(f'len("{place}") + {v - len(place)}' if v > len(place) else f'len("{place}")')
    b = rng.randint(1, 9)
    forms.append(f"{v + b} - {b}")
    return rng.choice(forms)


def _noise(rng: random.Random, nm: _Names) -> list[str]:
    name = nm.pick(NOISE_NAMES)
    a, b, c = rng.randint(2, 40), rng.randint(2, 40), rng.randint(2, 40)
    place = rng.choice(PLACES)
    kind = rng.randrange(9)
    if kind == 0:
        return [f'{name} = "{place}".upper()']
    if kind == 1:
        return [f"{name} = [{a}, {b}, {c}]", f"{name}.reverse()"]
    if kind == 2:
        return [f"def {name}(v):", f"    return v * {a % 7 + 2} + {b}"]
    if kind == 3:
        other = rng.choice(PLACES)
        return [f'{name} = {{"{place}": {a}, "{other}": {b}}}']
    if kind == 4:
        return [f"{name} = max({a}, {b}) - min({a}, {b})"]
    if kind == 5:
        return [f"{name} = sorted([{a}, {b}, {c}])[0]"]
    if kind == 6:
        return [f'{name} = "{place}" + "-" + str({a})']
    if kind == 7:
        return [f"# reviewed by {rng.choice(PEOPLE)}, ticket {rng.choice(STATION_CODES)}-{a * 37}"]
    return [f"{name} = {a} * {b} > {c * 10}"]


def _stress_program(rng: random.Random, core: list[str], taken: set[str]) -> list[str]:
    """An equivalent, longer version of the core: hidden constants, built lists and noise lines."""
    nm = _Names(rng)
    nm.taken = set(taken) | {"v", "x"}
    lines: list[list[str]] = []  # top-level statements, each a block of lines
    for line in core:
        if line.startswith((" ", "\t")) and lines:
            lines[-1].append(line)
            continue
        block = [line]
        if m := CONST_RE.match(line):
            v = int(m.group(2))
            if abs(v) >= 2 and rng.random() < 0.8:
                block = [f"{m.group(1)} = {_const_expr(rng, v)}"]
        elif (m := LIST_RE.match(line)) and rng.random() < 0.6:
            vals = ast.literal_eval(m.group(2))
            if vals:
                off = rng.randint(1, max(1, min(vals)))
                if min(vals) >= off:
                    shifted = [x - off for x in vals]
                    block = [f"{m.group(1)} = [x + {off} for x in {shifted}]"]
        elif (m := STR_RE.match(line)) and rng.random() < 0.5:
            text = ast.literal_eval(m.group(2))
            if len(text) >= 4:
                cut = rng.randint(2, len(text) - 2)
                block = [f'{m.group(1)} = "{text[:cut]}" + "{text[cut:]}"']
        lines.append(block)
    body, last = lines[:-1], lines[-1]
    for _ in range(rng.randint(3, 6)):
        body.insert(rng.randint(0, len(body)), _noise(rng, nm))
    return [line for block in [*body, last] for line in block]


def _facts(core: list[str]) -> list[str]:
    facts: list[str] = []
    for number, line in enumerate(core, start=1):
        if m := CONST_RE.match(line):
            facts.append(f"Line {number} sets `{m.group(1)}` to {int(m.group(2))}.")
        elif m := LIST_RE.match(line):
            vals = ast.literal_eval(m.group(2))
            facts.append(
                f"Line {number} sets `{m.group(1)}` to a list of {len(vals)} items (sum {sum(vals)})."
            )
        elif m := STR_RE.match(line):
            text = ast.literal_eval(m.group(2))
            facts.append(f"Line {number} sets `{m.group(1)}` to a {len(text)}-character string.")
        elif m := DICT_RE.match(line):
            d = ast.literal_eval(m.group(2))
            facts.append(
                f"Line {number} sets `{m.group(1)}` to a dict with {len(d)} keys (values sum {sum(d.values())})."
            )
    return facts


def _string_literals(lines: list[str]) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse("\n".join(lines))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.append(node.value)
    return found


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class CodeTraceGenerator(Generator):
    spec = FamilySpec(
        code="G24",
        name="code_trace",
        version=1,
        domain="reasoning",
        title="Trace a fresh small Python program",
        skills=("code_tracing", "python_semantics"),
        default_count=150,
    )

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        kind = balanced_slot(name, index, 8, salt="kind")
        mode = "choice" if kind < 4 else "noul"
        position = kind if kind < 4 else None
        label = kind in (4, 5)
        focus = TRAPS[balanced_slot(name, index, 4, salt="focus")]
        control = balanced_slot(name, index, 20, salt="control") < 8

        for _ in range(500):
            built = self._build(rng, mode, focus, control, label, position)
            if built is not None:
                break
        else:  # pragma: no cover - every slot combination is reachable within a few tries
            raise RuntimeError(f"code_trace world {index}: no program found")
        template, program, options, taken = built
        stress = _stress_program(rng, program, taken)
        if output_of(stress) != output_of(program):  # pragma: no cover - construction guarantees it
            raise RuntimeError("stress program prints something else")
        qid = rng.choice(NOUL_IDS if mode == "noul" else CHOICE_IDS)
        return {
            "mode": mode,
            "focus": focus,
            "template": template,
            "program": program,
            "stress_program": stress,
            "facts": _facts(program),
            "question": {
                "id": qid,
                "style": rng.randrange(3),
                "criteria": mode == "noul" and rng.random() < 0.5,
            },
            "options": options,
            "surface": {
                "file": rng.choice(FILES),
                "team": rng.choice(TEAMS),
                "people": rng.sample(PEOPLE, 2),
            },
        }

    def _build(
        self,
        rng: random.Random,
        mode: str,
        focus: str,
        control: bool,
        label: bool,
        position: int | None,
    ) -> tuple[str, list[str], dict[str, str] | None, set[str]] | None:
        candidates = TEMPLATES[focus]
        shape_version = control and (mode == "choice" or rng.random() < 0.5)
        if shape_version:
            candidates = [c for c in candidates if c[1]]
        make, _ = rng.choice(candidates)
        nm = _Names(rng)
        tpl = make(rng, nm, shape_version)
        body: list[str] = tpl["body"]
        if mode == "noul":
            expr = rng.choice(tpl["num"])
            try:
                probe = trap_report([*body, f"print({expr})"])
            except Exception:
                return None
            if any(t is None for t in probe["slips"].values()):
                return None
            v = int(probe["out"])
            slips = {t: int(s) for t, s in probe["slips"].items() if s is not None}
            if control:
                pick = _pick_comparison(rng, v, list(slips.values()), None, label)
            else:
                if focus not in probe["fired"]:
                    return None
                pick = _pick_comparison(rng, v, [], slips[focus], label)
            if pick is None:
                return None
            op, k = pick
            program = [*body, f"print({expr} {op} {k})"]
            options = None
        else:
            expr = rng.choice(tpl["any"])
            program = [*body, f"print({expr})"]
            options = {}
        if len(program) > FAIR_MAX_LINES:
            return None
        try:
            report = trap_report(program)
            _, obj = run_program(program)
        except Exception:
            return None
        if any(t is None for t in report["slips"].values()):
            return None
        fired = report["fired"]
        if control and fired:
            return None
        if not control and focus not in fired:
            return None
        out = report["out"]
        if mode == "noul":
            if out != str(label):
                return None
            return make.__name__.removeprefix("t_"), program, None, nm.taken
        if not out.strip():
            return None
        distractors: list[str] = []
        for trap in TRAPS:
            text = report["slips"].get(trap)
            if text is not None and text != out and text not in distractors:
                distractors.append(text)
        extra = [t for t in _perturb(obj, _string_literals(program)) if t != out and t not in distractors]
        rng.shuffle(extra)
        distractors = (distractors + extra)[:3]
        if len(distractors) < 3 or any(not d.strip() for d in distractors):
            return None
        ids = list(rng.choice(OPTION_ID_SETS))
        assert position is not None
        gold_id = ids.pop(position)
        rng.shuffle(distractors)
        options = {gold_id: out, **dict(zip(ids, distractors, strict=True))}
        options = dict(sorted(options.items(), key=lambda _: rng.random()))
        return make.__name__.removeprefix("t_"), program, options, nm.taken

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        out = output_of(world["program"])
        qid = world["question"]["id"]
        if world["mode"] == "noul":
            return {qid: out == "True"}
        matches = [oid for oid, text in world["options"].items() if text == out]
        if len(matches) != 1:
            raise ValueError(f"printed line {out!r} matches {len(matches)} options")
        return {qid: matches[0]}

    def explain(self, world: dict[str, Any]) -> str | None:
        report = trap_report(world["program"])
        text = f"The core program prints {report['out']}"
        slips = [f"{t} reading gives {report['slips'][t]}" for t in report["fired"]]
        return text + ("; " + "; ".join(slips) if slips else "; no naive reading changes it (control)")

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        q = world["question"]
        if world["mode"] == "noul":
            question: dict[str, Any] = {"type": "noul", "instructions": NOUL_TEXT[q["style"]]}
            if q["criteria"]:
                question["criteria"] = {
                    "true": "The program prints True",
                    "false": "The program prints False",
                }
        else:
            question = {
                "type": "choice",
                "instructions": CHOICE_TEXT[q["style"]],
                "criteria": world["options"],
            }
        return {q["id"]: question}

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        lines = world["program"] if regime == "fair" else world["stress_program"]
        report = trap_report(lines)
        fired, shaped = report["fired"], report["shaped"]
        surface = world["surface"]
        intro = rng.choice(INTROS).format(
            file=surface["file"], team=surface["team"], person=surface["people"][0]
        )
        rule = rng.choice(RULES)
        facts = world["facts"] if regime == "fair" else []
        head = rng.choice(FACT_HEADS)
        code = "\n".join(lines)
        fmt: Format = rng.choice(["code", "code", "json", "messages"])
        state: Any
        if fmt == "code":
            state = f"{intro}\n\n```python\n{code}\n```\n\n{rule}"
            if facts:
                state += f"\n\n{head}\n" + "\n".join(f"- {f}" for f in facts)
        elif fmt == "json":
            state = {
                "context": intro,
                "file": surface["file"],
                "language": "python",
                "runtime": rule,
                "source": lines,
            }
            if facts:
                state["facts"] = facts
        else:
            first, second = surface["people"]
            reply = rule + (f" {head} " + " ".join(facts) if facts else "")
            state = [
                {"from": first, "text": f"{intro}\n```python\n{code}\n```"},
                {"from": second, "text": reply},
            ]
        difficulty = 2 if not fired else 3
        if len(fired) >= 2:
            difficulty += 1
        if regime == "stress":
            difficulty += 1
        tags = [f"shape:{t}" for t in shaped] if not fired else []
        tags.append(f"mode:{world['mode']}")
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(difficulty, 5),
            traps=list(fired),
            control=not fired,
            tags=tags,
        )


GENERATOR = CodeTraceGenerator()
