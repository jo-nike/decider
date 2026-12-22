# G38 `check_digit`: identifier validation against a format and a check digit

Domain `core_skills`, category `G38_check_digit`, default 250 cases (125 worlds, fair then
stress). Generator `src/s1bench/gens/g38_check_digit.py`, version 1.

An identifier scheme fixes a prefix list, a number of body digits and a weighted check digit. The
questions: is an identifier valid, which of four identifiers is the only valid one, and which
check digit completes a stem.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `kind` | str | *render only* |
| `scheme.prefixes` | list of 2-3 str | allowed two-letter prefixes (capital letters) |
| `scheme.digits` | int `n` (5-8) | number of body digits |
| `scheme.weights` | list of ints | weight pattern, repeated over the body digits from left to right |
| `scheme.formula` | `"complement"` or `"plain"` | how the check digit is derived |
| `ask` | list | one of `["valid"]`, `["which"]`, `["digit"]`, `["valid", "which"]`, `["valid", "digit"]` |
| `probe` | str or null | when `valid` is asked: the identifier asked about |
| `listed` | list of 4 str or null | when `which` is asked: the four identifiers (exactly one is valid) |
| `which_options` | object or null | when `which` is asked: option id -> identifier (the same four) |
| `stem` | str or null | when `digit` is asked: a well-formed prefix plus `n` body digits, check digit missing |

## Gold rules

**Check digit of a body** (a string of `n` digits): `S` = sum over positions `i` (0-based, left
to right) of `digit_i * weights[i mod len(weights)]`. With `formula == "plain"` the check digit
is `S mod 10`; with `"complement"` it is `(10 - S mod 10) mod 10`.

An identifier is **valid** iff all of:

1. its length is exactly `n + 3`;
2. its first two characters are one of `scheme.prefixes`, exactly (case matters);
3. every other character is an ASCII digit `0-9`;
4. its last digit equals the check digit of the `n` digits between the prefix and the last digit.

- `valid` (noul): `true` iff `probe` is valid.
- `which` (choice): the option id whose identifier is valid.
- `digit` (choice; options `"0"` .. `"9"`): the check digit of `stem`'s body, as a one-character
  string.

## Constraints written into cases

When `valid` and `which` are both asked and `probe` is one of the listed identifiers:
`equiv(which is <probe's option>, valid is true)`.

## Renderings

Both regimes state the format and the check-digit rule. **fair** adds the precomputed weighted
sum of the characters between the first two and the last, whenever they are all digits (whatever
their number).
**stress** gives the identifiers only.

## Traps

`format_only` (accepts any well-formed identifier), `check_digit_only` (accepts any two-letter
prefix when the check digit fits), `weights_ignored` (stress only: plain digit sum),
`formula_swapped` (complement and plain exchanged).
