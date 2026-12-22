"""Independent solver for the `reconcile` family, written from specs/families/reconcile.md only."""

from __future__ import annotations


def _totals(lines: list[dict]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for line in lines:
        totals[line["sku"]] = totals.get(line["sku"], 0) + line["qty"]
    return totals


def solve(world: dict) -> dict:
    first = _totals(world["first"])
    second = _totals(world["second"])
    out: dict = {}
    for qid in world["ask"]:
        if qid == "same":
            probe = world["probe"]
            out["same"] = probe in first and probe in second and first[probe] == second[probe]
        elif qid == "level":
            d = sum(
                1
                for sku in set(first) | set(second)
                if sku not in first or sku not in second or first[sku] != second[sku]
            )
            out["level"] = 0 if d == 0 else 1 if d == 1 else 2 if d <= 3 else 3
        elif qid == "absent":
            missing = [line["sku"] for line in world["first"] if line["sku"] not in second]
            assert len(missing) <= 1, f"expected at most one absent SKU, got {missing}"
            target = missing[0] if missing else None
            matches = [oid for oid, sku in world["absent_options"].items() if sku == target]
            assert len(matches) == 1, f"expected exactly one option for {target!r}, got {matches}"
            out["absent"] = matches[0]
        else:
            raise ValueError(f"unknown question {qid!r}")
    return out
