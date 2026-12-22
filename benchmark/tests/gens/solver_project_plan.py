"""Independent solver for the `project_plan` family, written from specs/families/project_plan.md only."""

from __future__ import annotations


def _project_finish(tasks: list[dict], extra: str | None = None) -> int:
    by_id = {t["id"]: t for t in tasks}
    finish: dict[str, int] = {}

    def fin(tid: str) -> int:
        if tid not in finish:
            task = by_id[tid]
            start = max((fin(p) for p in task["after"]), default=0)
            finish[tid] = start + task["days"] + (1 if tid == extra else 0)
        return finish[tid]

    return max(fin(t["id"]) for t in tasks)


def solve(world: dict) -> dict:
    tasks = world["tasks"]
    f = _project_finish(tasks)
    out: dict = {}
    for qid in world["ask"]:
        if qid == "finish":
            matches = [oid for oid, day in world["finish_options"].items() if day == f]
            assert len(matches) == 1, f"expected exactly one option for finish {f}, got {matches}"
            out["finish"] = matches[0]
        elif qid == "meets":
            out["meets"] = f <= world["deadline"]
        elif qid == "crit":
            out["crit"] = _project_finish(tasks, extra=world["probe"]) > f
        else:
            raise ValueError(f"unknown question {qid!r}")
    return out
