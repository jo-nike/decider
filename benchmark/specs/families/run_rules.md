# G40 `run_rules`: run rules over an ordered series of readings

Domain `ops_security`, category `G40_run_rules`, default 250 cases (125 worlds, fair then stress).
Generator `src/s1bench/gens/g40_run_rules.py`, version 1.

A series of 12-24 integer readings in time order, a centre line, an upper limit and one alarm
rule. The questions: does the rule fire, at which reading does it first fire, and how long is the
longest run above the centre line.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `site`, `metric`, `unit` | str | *render only* |
| `centre`, `limit` | int | centre line and upper limit (`limit > centre`) |
| `readings` | list of ints | in time order; reading numbers are 1-based positions |
| `rule` | object | `{kind: "above_centre_run", k}`, `{kind: "rising_run", k}` or `{kind: "m_of_w", m, w}` |
| `ask` | list | one of `["alarm"]`, `["first"]`, `["alarm", "first"]`, `["streak"]`, `["alarm", "streak"]` |
| `first_options` | object or null | when `first` is asked: option id -> reading number (int), or `null` for "the rule never fires" |

## Gold rules

All comparisons are strict: a reading equal to the centre line or the limit is not above it, and
a reading equal to the previous one is not higher.

The rule **fires at reading i** (1-based) when the pattern is completed by reading i:

- `above_centre_run`, `k`: readings `i-k+1 .. i` are all `> centre`.
- `rising_run`, `k`: readings `i-k+1 .. i` are strictly increasing (each of the last `k-1`
  readings is higher than the one before it; `k` readings, `k-1` increases).
- `m_of_w`: among the `w` consecutive readings `i-w+1 .. i` (a full window, so `i >= w`), at
  least `m` are `> limit`.

The **first fire** is the smallest such `i`, or none.

- `alarm` (noul): `true` iff the rule fires at some reading.
- `first` (choice): the option id whose value is the first-fire reading number; the option whose
  value is `null` when the rule never fires.
- `streak` (score, 4 levels): let `L` be the length of the longest run of consecutive readings
  `> centre` (0 when there is none). Level 0: `L` is 0 or 1; level 1: 2 or 3; level 2: 4 or 5;
  level 3: 6 or more. `streak` never depends on `rule`.

## Constraints written into cases

When `alarm` and `first` are both asked: for each option, `implies(first is <id>, alarm is <the
option is a reading number>)`.

## Renderings

Both regimes state the centre line, the limit, the rule and the strictness convention. **fair**
annotates each reading with precomputed comparisons (above / at / below centre, above / at / not
above limit, higher / same / lower than the previous reading). **stress** gives raw values.

## Traps

`equal_counts` (stress only: `>=` in place of `>` everywhere), `not_consecutive` (counts
qualifying readings anywhere in the series instead of in a run or window),
`rising_needs_k_increases` (a rising run of `k` read as `k` increases, i.e. `k+1` readings).
