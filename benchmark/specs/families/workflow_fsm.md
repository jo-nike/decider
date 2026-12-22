# G32 `workflow_fsm`: final state of an item after a sequence of workflow events

Domain `core_skills`, category `G32_workflow_fsm`, default 250 cases (125 worlds, fair then
stress). Generator `src/s1bench/gens/g32_workflow_fsm.py`, version 1.

A workflow is a set of states and a transition table. An item starts in a start state and
receives events. The questions: the final state, and whether the item was ever in a named state.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `theme`, `item` | str | *render only* (workflow name, item id) |
| `states` | list of str | the workflow's state ids |
| `start` | str | the start state |
| `transitions` | list | `{from, event, to}`; at most one entry per `(from, event)` pair |
| `undefined` | `"ignore"` or `"halt"` | what happens to an event with no transition from the current state |
| `events` | list | the item's events `{seq, event}`, **in arrival order, which is not sequence order**; `seq` values are distinct integers |
| `noise` | list | *render only*: events of other items `{seq, item, event}` (stress renderings mix them in) |
| `ask` | list | `["final"]`, `["reached"]` or `["final", "reached"]` |
| `probe` | str or null | when `reached` is asked: a state id |

## Gold rules

Sort `events` by `seq` ascending and apply them one at a time, starting from `start`:

- if `transitions` has an entry with `from` = the current state and `event` = the event, the item
  moves to its `to` state;
- otherwise, with `undefined == "ignore"` the state does not change; with `undefined == "halt"`
  the item moves to the extra state `suspended`. `suspended` has no transitions, so under `halt`
  every later event keeps it in `suspended`.

- `final` (choice; options are the sorted set of `states`, plus `suspended` when `undefined` is
  `halt`): the state after the last event.
- `reached` (noul): `true` iff `probe` is the start state, the final state or any state in
  between (the item was in it at some point).

## Constraints written into cases

When both are asked: `implies(final is <probe>, reached is true)`.

## Renderings

Both regimes state the start state, that events apply in ascending `seq` order, that a
transition applies only from the exact state shown, and the policy for undefined events. **fair**
lists the item's own events already sorted by `seq`. **stress** lists the event feed in arrival
order, mixed with events of other items of the same workflow.

## Traps

`event_implies_target` (an event with no transition from the current state is applied anyway,
using that event's first transition in the table), `policy_swapped` (ignore read as halt and the
reverse), `listed_order` (stress only: events applied in the listed order, not by `seq`).
