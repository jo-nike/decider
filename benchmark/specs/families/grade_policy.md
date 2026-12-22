# G37 `grade_policy`: a course mark under a syllabus

Domain `documents_policy`, category `G37_grade_policy`, default 250 cases (125 worlds, fair then
stress). Generator `src/s1bench/gens/g37_grade_policy.py`, version 1.

A syllabus has weighted components, a late penalty, a drop-lowest rule, grade bands and sometimes
a minimum mark on one component. One student's raw scores are given. The questions: the band of
the course mark, and whether the student passes.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `course`, `student` | str | *render only* |
| `components` | list of 4 objects | `{name, weight, drop_lowest, items}`; the weights are percentages summing to 100 |
| `components[i].items` | list | `{label, score, days_late}`: raw score 0-100 and whole days late (0 = on time); `label` is *render only* |
| `components[i].drop_lowest` | bool | drop the lowest item of this component before averaging (only set on components with at least 5 items); component names are unique |
| `late_penalty` | int | points taken off an item per day late |
| `bands` | list of 4 ints | ascending lower bounds `[b0, b1, b2, b3]` |
| `hurdle` | `{component, min}` or null | a minimum mark on the named component |
| `ask` | list | `["band"]`, `["pass"]` or `["band", "pass"]` |

## Gold rules

Use exact arithmetic (fractions); nothing is rounded at any step.

1. Item mark = `max(0, score - late_penalty * days_late)`.
2. If `drop_lowest`, remove one item with the lowest item mark (after step 1).
3. Component mark = the mean of the remaining item marks.
4. Course mark = sum over components of `weight / 100 * component mark`.

- `band` (score, 5 levels): the number of bounds in `bands` that are `<=` the course mark. So
  level 0 is a course mark below `b0`, level 1 is `b0 <=` mark `< b1`, ..., level 4 is mark
  `>= b3`. The band depends only on the course mark, never on the hurdle.
- `pass` (noul): `true` iff the course mark is `>= b0` and, when `hurdle` is not null, the
  component mark (step 3) of the component named `hurdle.component` is `>= hurdle.min`.

## Constraints written into cases

When both are asked: `implies(pass is true, band >= 1)`.

## Renderings

Both regimes state every rule. **fair** precomputes each component mark (penalties and drops
applied) and the course mark. **stress** gives raw scores and days late.

## Traps

`lowest_not_dropped`, `late_penalty_ignored` (both stress only), `hurdle_ignored`, `mark_rounded`
(the course mark rounded half up to a whole number before banding and before the pass test).
