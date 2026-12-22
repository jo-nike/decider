"""Independent solver for the `access_rules` family, written from specs/families/access_rules.md only."""

from __future__ import annotations


def _ip(addr: str) -> int:
    a, b, c, d = (int(part) for part in addr.split("."))
    return (a << 24) | (b << 16) | (c << 8) | d


def _specificity(rule: dict) -> int:
    if rule["source"] == "any":
        return 0
    return int(rule["source"].split("/")[1])


def _matches(rule: dict, req: dict) -> bool:
    if rule["protocol"] != "any" and rule["protocol"] != req["protocol"]:
        return False
    if rule["source"] != "any":
        net, plen = rule["source"].split("/")
        p = int(plen)
        mask = ((1 << p) - 1) << (32 - p)
        if _ip(req["source"]) & mask != _ip(net):
            return False
    if rule["ports"] != "any":
        lo, hi = rule["ports"]
        if not lo <= req["port"] <= hi:
            return False
    return True


def _allowed(world: dict, req: dict) -> bool:
    matched = [rule for rule in world["rules"] if _matches(rule, req)]
    if not matched:
        return world["default"] == "allow"
    semantics = world["semantics"]
    if semantics == "first_match":
        return matched[0]["action"] == "allow"
    if semantics == "deny_overrides":
        return all(rule["action"] == "allow" for rule in matched)
    if semantics == "most_specific":
        top = max(_specificity(rule) for rule in matched)
        return all(rule["action"] == "allow" for rule in matched if _specificity(rule) == top)
    raise ValueError(f"unknown semantics {semantics!r}")


def solve(world: dict) -> dict:
    return {req["qid"]: _allowed(world, req) for req in world["requests"]}
