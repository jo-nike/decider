# G47 `descriptive_stats`: median, mean and simple flags over a short list

Domain `reasoning`, category `G47_descriptive_stats`, default 250 cases (125 worlds, fair then
stress). Generator `src/s1bench/gens/g47_descriptive_stats.py`, version 1.

7-14 whole-number observations in recording order. The questions: the median, and one yes/no
check.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `site`, `topic`, `unit` | str | *render only* |
| `values` | list of 7-14 ints | the observations, in recording order (not sorted) |
| `ask` | list | `["median"]`, `["check"]` or `["median", "check"]` |
| `median_options` | object or null | when `median` is asked: option id -> the value as text, a whole number (`"12"`) or a half (`"12.5"`) |
| `check` | object or null | when `check` is asked: `{kind: "mean_gt_median"}`, `{kind: "median_at_least", value}` or `{kind: "exceeds_multiple", factor}` |

## Gold rules

Use exact arithmetic. Sort the values ascending. With an odd count the **median** is the middle
value; with an even count it is the average of the two middle values (a whole number or a half).
The **mean** is the sum divided by the count.

- `median` (choice): the option id whose text equals the median written as a whole number when
  it is whole (`"12"`), otherwise with `.5` (`"12.5"`).
- `check` (noul):
  - `mean_gt_median`: `true` iff mean `>` median (strictly);
  - `median_at_least`: `true` iff median `>= value`;
  - `exceeds_multiple`: `true` iff at least one observation is strictly greater than
    `factor * median`.

## Renderings

Both regimes state the definitions of median and mean and that nothing is rounded. **fair** gives
the values sorted, with their count and sum. **stress** gives the values in recording order only.

## Traps

`middle_of_unsorted` (stress only: the middle of the list as recorded), `even_count_lower_middle`
(with an even count, the lower of the two middle values), `mean_used_as_median`.
