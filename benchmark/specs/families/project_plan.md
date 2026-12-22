# G33 `project_plan`: earliest finish of a project with task dependencies

Domain `reasoning`, category `G33_project_plan`, default 250 cases (125 worlds, fair then stress).
Generator `src/s1bench/gens/g33_project_plan.py`, version 1.

A project has 5-9 tasks with durations and prerequisites. The questions: the earliest day the
whole project is finished, whether it meets a deadline, and whether one more day on a named task
would delay the project.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `project`, `style` | | *render only* |
| `tasks` | list of 5-9 objects | `{id, name, days, after}`: `days` is a positive integer; `after` lists the ids of the tasks that must be finished first (possibly empty). The graph has no cycle; `name` is *render only* |
| `ask` | list | one of `["finish"]`, `["meets"]`, `["crit"]`, `["finish", "crit"]`, `["finish", "meets"]`, `["meets", "crit"]` |
| `deadline` | int or null | when `meets` is asked |
| `probe` | str or null | when `crit` is asked: a task id |
| `finish_options` | object or null | when `finish` is asked: option id -> day (int) |

## Gold rules

Work starts at day 0. Each task starts as early as possible: `start(t) = max(finish(p) for p in
t.after)`, or 0 when `after` is empty; `finish(t) = start(t) + t.days`. Any number of tasks may
run at once. The project finish `F` is the largest `finish(t)`.

- `finish` (choice): the option id whose value equals `F`.
- `meets` (noul): `true` iff `F <= deadline`.
- `crit` (noul): `true` iff the project finish would be later than `F` if the duration of task
  `probe`, and only that task, were one day longer.

## Constraints written into cases

When `finish` and `meets` are both asked: for each option, `implies(finish is <id>, meets is
<value <= deadline>)`.

## Renderings

Both regimes state the scheduling rules. **fair** adds, per task, the precomputed earliest
start, earliest finish and the latest finish that does not delay the project. **stress** gives
durations and prerequisites only, tasks in shuffled order.

## Traps (stress only)

`serial_sum` (adds every duration, as if tasks ran one after another), `first_prerequisite_only`
(waits only for the first listed prerequisite).
