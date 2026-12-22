# G24 `code_trace`: trace a fresh small Python program

Domain `reasoning`, category `G24_code_trace`, default 150 cases (75 worlds, each rendered fair
then stress). Generator `src/s1bench/gens/g24_code_trace.py`, version 1.

Each world is a freshly generated Python program of a few lines (lists, dicts, strings, loops,
conditionals, small functions, integer arithmetic) that ends in exactly one `print`. The question
is what it prints: either a noul ("Does this program print True?", the last line prints a
comparison) or a four-way choice among printed lines. The gold is obtained by **executing** the
program.

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `mode` | `"noul"` \| `"choice"` | the question type |
| `focus` | `"aliasing"` \| `"range_end"` \| `"integer_division"` \| `"slicing"` | *render only*: the trap the program was built around |
| `template` | str | *render only*: name of the program template (e.g. `alias_append`, `div_trucks`) |
| `program` | list of str | the core program, one source line per entry (indentation is 4 spaces per level), 2 to 8 lines; **the gold is defined on this program** |
| `stress_program` | list of str | *render only*: an equivalent longer version (about 8 to 20 lines) shown in the stress rendering. It prints exactly the same text as `program` |
| `facts` | list of str | *render only*: precomputed facts shown in the fair rendering (`Line 1 sets ...`) |
| `question.id` | str | the question id (one of `verdict`, `check`, `result`, `flag`, `outcome` for noul; `output`, `printed`, `line`, `answer`, `shown` for choice) |
| `question.style` | int 0-2 | *render only*: instruction wording |
| `question.criteria` | bool | *render only*: whether the noul question carries `true`/`false` descriptions |
| `options` | object or null | choice only: option id -> the exact printed line that option claims (a str). Exactly 4 entries. null for noul |
| `surface.file`, `surface.team`, `surface.people` | str, str, list of 2 str | *render only*: fictional file name, team and people |

## Executing a program

1. Join `program` with `"\n"` and append a final `"\n"`. The result is a Python 3.12 module.
2. Execute it once, as a fresh module, with this builtins namespace and nothing else: `abs`, `all`,
   `any`, `bool`, `dict`, `enumerate`, `float`, `int`, `isinstance`, `len`, `list`, `max`, `min`,
   `range`, `reversed`, `round`, `set`, `sorted`, `str`, `sum`, `tuple`, `zip`, and `print`
   (standard semantics: arguments converted with `str`, joined by `sep=" "`, followed by
   `end="\n"`). Programs never import, read input or touch files.
3. Every program calls `print` exactly once, with one argument. The **printed line** is the text
   that call writes, without the trailing newline. That is exactly `str(value)` of the printed
   value: Python's own formatting, so lists print as `[1, 2, 3]`, strings print without quotes,
   lists of strings print as `['Matane', 'Gaspé']` and booleans print as `True` / `False`.
4. Programs are small and terminate within a few hundred executed lines; the generator enforces a
   limit of 20,000 executed line events, which no world comes near.

Standard Python 3 semantics apply everywhere, in particular the four that the traps target:

- **aliasing**: `b = a` binds a second name to the same object; mutating it through either name
  (`append`, `extend`, `insert`, `pop`, item assignment, `+=` on a list, item assignment on a dict)
  is visible through both. A function that mutates its list parameter mutates the caller's list.
  Rebinding (`b = b + [x]`, `b = sorted(...)`, `b = b | {...}`, `b = dict(b)`) creates a new object
  and leaves the other name unchanged.
- **range_end**: `range(a, b)` and `range(a, b, s)` stop **before** `b`; `range(n)` is `0..n-1`.
- **integer_division**: `a // b` is floor division (rounds toward negative infinity, so
  `-16 // 6 == -3`); `%` is the matching non-negative remainder for a positive divisor.
- **slicing**: `s[a:b]` stops **before** index `b`; negative indices count from the end; a slice
  end past the length is clamped (`"RMK-12"[2:40] == "K-12"`); `s[a:b:s]` takes every `s`-th item
  from `a` while below `b`.

## Gold rules

Let `out` be the printed line of `program` (see above).

### noul (`mode == "noul"`)

One question, id `question.id`. The program's last line is `print(<expr> <op> <K>)` with `op` one
of `>=`, `>`, `<=`, `<`, `==`, `!=` and an integer `K`, so `out` is `True` or `False`.

Gold: `true` iff `out == "True"`.

Boundaries follow Python exactly: `12 >= 12` is `True`, `12 > 12` is `False`.

### choice (`mode == "choice"`)

One question, id `question.id`, options = the keys of `options`.

Gold: the unique option id whose value equals `out` exactly (string equality, case and spacing
included). Exactly one option matches by construction; the other three are distinct wrong lines.

## Question text

- noul: one of "Does this program print True?", "Is the line this script prints exactly True?",
  "When it runs, does the program output True rather than False?". Optional criteria:
  `true` = "The program prints True", `false` = "The program prints False".
- choice: one of "What does the program print?", "Which option is exactly the line this script
  prints?", "What line does the program write to standard output?". Each option's description is
  the printed line it claims. Option ids come from one of the sets `a-d`, `p-s`, `opt_1-opt_4`,
  `w-z`, `k1-k4`.

Fair and stress renderings of one world ask the same question (id, instructions, criteria).

## Renderings

Both regimes state the execution rule (Python 3.12, runs once, no input, exactly one print) in the
state. The surface is one of: a prose line plus a fenced code block (`format: code`), a JSON object
with `context`, `file`, `language`, `runtime`, `source` (list of lines) and, in fair, `facts`
(`format: json`), or a two-message thread (`format: messages`).

- **fair**: shows `program` (at most 8 lines) and the precomputed `facts`: for each top-level line
  that assigns an integer, list, string or dict literal, its value or its size (list length and
  sum, string length, dict key count and value sum), e.g. "Line 1 sets `stops` to a list of 4
  items (sum 31)." Facts describe initial values only; they never state the output.
- **stress**: shows `stress_program`, the same logic made longer and rawer: integer constants
  rewritten as arithmetic (`crates = 5 * 9 + 2`), list literals rebuilt by a comprehension
  (`[x + 3 for x in [...]]`), strings split by concatenation, and 3-6 unused noise statements
  (an unused function, a reversed scratch list, a dict, a comment). No facts.

## Traps, controls, difficulty

A trap is a naive reader, defined as a rewrite of the program, and is checked by running the
rewritten program in the same sandbox:

| Trap | Naive reading |
|---|---|
| `aliasing` | every `name = other_name` assignment, and every bare-name argument to a function defined in the program, receives a copy of a list, dict or set |
| `range_end` | `range` includes its end: `range(n)` -> `0..n`, `range(a, b)` -> `a..b`, a step includes `b` when it lands on it |
| `integer_division` | `a // b` rounds the exact quotient to the nearest integer (halves up) when non-negative and truncates toward zero when negative |
| `slicing` | a slice's end index is inclusive (`s[a:b]` read as `s[a:b+1]`, `s[a:-1]` as `s[a:]`) |

In each rendering a trap **fires** when its rewrite changes a value that is actually used at run
time (a copy of a mutable object, a range call, a slice with an end, a floor division) and the
rewritten program prints a different line (for a noul, the other boolean). `meta.traps` lists the
traps that fire; `meta.control` is true exactly when none fires, and then every trap whose rewrite
ran without changing the output is recorded as a `shape:<trap>` tag. Each case also carries a
`mode:<noul|choice>` tag.

Construction: the mode and label are fixed first (`balanced_slot`, salt `kind`, k=8: choice gold
at each of the 4 sorted positions once, noul true twice, noul false twice). The focus trap uses
salt `focus` (k=4) and controls salt `control` (k=20, 8 slots, so 40% of worlds). For a noul the
comparison operator and `K` are chosen after computing `<expr>`, within 8 of its value (often
exactly at it), so that the focus trap's naive value lands on the other side (trap worlds) or every
naive value lands on the same side (controls). For a choice the distractors are the naive readers'
printed lines first, then small slips of the true value (+-1, +-2, x2, a list missing or gaining an
item, a string one character longer or shorter).

Difficulty: 2 for a control, 3 when a trap fires, +1 when two or more traps fire, +1 in stress
(capped at 5).
