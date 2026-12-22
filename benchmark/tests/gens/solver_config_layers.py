"""Independent solver for the `config_layers` family, written from specs/families/config_layers.md only."""

from __future__ import annotations

_UNSET = "<unset>"


def _apply(layer: dict, result: dict) -> dict:
    for k, v in layer.items():
        if v is None:
            result.pop(k, None)
        elif isinstance(v, dict):
            if isinstance(result.get(k), dict):
                _apply(v, result[k])
            else:
                result[k] = _apply(v, {})
        else:
            result[k] = list(v) if isinstance(v, list) else v
    return result


def _same(a: object, b: object) -> bool:
    """JSON equality: booleans are not numbers, lists compare element by element."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if type(a) is not type(b):
        return False
    return a == b


def _effective(world: dict) -> object:
    result: dict = {}
    for layer in sorted(world["layers"], key=lambda item: item["priority"]):
        _apply(layer["config"], result)
    section, leaf = world["key"].split(".")
    node = result.get(section)
    if not isinstance(node, dict) or leaf not in node:
        return _UNSET
    return node[leaf]


def solve(world: dict) -> dict:
    value = _effective(world)
    out: dict = {}
    if "value" in world["ask"]:
        matches = [oid for oid, v in world["value_options"].items() if _same(v, value)]
        assert len(matches) == 1, f"expected exactly one option for {value!r}, got {matches}"
        out["value"] = matches[0]
    if "claim" in world["ask"]:
        out["claim"] = _same(value, world["claimed"])
    return out
