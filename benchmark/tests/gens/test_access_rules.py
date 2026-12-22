"""G10 access_rules: hand-worked gold fixtures and rendering checks.

Each fixture is a hand-written world; the expected gold is derived by hand in the comment above
the assertion, following specs/families/access_rules.md.
"""

from __future__ import annotations

import random
import re
from functools import cache
from typing import Any

import pytest

from s1bench.gens.g10_access_rules import GENERATOR, matching_rules, prefix_len, request_traps
from s1bench.tokens import render


def _rule(no: int, action: str, protocol: str, source: str, ports: Any) -> dict[str, Any]:
    return {"no": no, "action": action, "protocol": protocol, "source": source, "ports": ports}


def _req(k: int, source: str, protocol: str, port: int) -> dict[str, Any]:
    return {"qid": f"allowed_{k}", "source": source, "protocol": protocol, "port": port}


def _world(
    rules: list[dict[str, Any]], requests: list[dict[str, Any]], semantics: str, default: str = "deny"
) -> dict[str, Any]:
    return {
        "theme": "firewall",
        "semantics": semantics,
        "default": default,
        "rules": rules,
        "requests": requests,
        "surface": {"seed": 7},
    }


def test_smallest_world_port_range_endpoints_are_inclusive():
    # Rule 1 allows tcp 192.0.2.0/24 ports 8000-8099. Rule 2 denies udp any. Rule 3 denies tcp 22.
    # Request 1: tcp 192.0.2.10 port 8099 = hi endpoint, inside (inclusive) -> rule 1 -> allowed.
    world = _world(
        [
            _rule(1, "allow", "tcp", "192.0.2.0/24", [8000, 8099]),
            _rule(2, "deny", "udp", "any", "any"),
            _rule(3, "deny", "tcp", "any", [22, 22]),
        ],
        [_req(1, "192.0.2.10", "tcp", 8099)],
        "first_match",
    )
    assert GENERATOR.solve(world) == {"allowed_1": True}
    # One past the endpoint (8100) matches nothing -> default deny.
    world["requests"] = [_req(1, "192.0.2.10", "tcp", 8100)]
    assert GENERATOR.solve(world) == {"allowed_1": False}


def test_block_edges_last_address_inside_next_address_outside():
    # 198.51.100.8/30 covers .8-.11. Rule 1 allows it on tcp 443; default deny.
    # .11 (last address, margin 0) -> inside -> allowed; .12 (one past) -> no match -> denied;
    # .8 (network address) -> inside -> allowed; .7 -> outside -> denied.
    world = _world(
        [
            _rule(1, "allow", "tcp", "198.51.100.8/30", [443, 443]),
            _rule(2, "deny", "tcp", "10.0.0.0/8", "any"),
            _rule(3, "allow", "udp", "198.51.100.0/24", [53, 53]),
        ],
        [
            _req(1, "198.51.100.11", "tcp", 443),
            _req(2, "198.51.100.12", "tcp", 443),
            _req(3, "198.51.100.8", "tcp", 443),
            _req(4, "198.51.100.7", "tcp", 443),
        ],
        "first_match",
    )
    assert GENERATOR.solve(world) == {
        "allowed_1": True,
        "allowed_2": False,
        "allowed_3": True,
        "allowed_4": False,
    }


def test_same_rules_three_semantics():
    # Rules: 1 allow tcp 10.0.0.0/8 any port; 2 deny tcp 10.20.0.0/14 port 3306; 3 allow any 10.20.4.0/22 3306.
    # Request 10.21.5.9 tcp 3306: /8 yes; /14 covers 10.20.0.0-10.23.255.255 -> yes;
    # /22 covers 10.20.4.0-10.20.7.255 -> no (10.21). Matches [1, 2].
    #   first_match: rule 1 allow -> True. deny_overrides: rule 2 denies -> False.
    #   most_specific: /14 (rule 2, deny) beats /8 -> False.
    # Request 10.20.6.1 tcp 3306 matches [1, 2, 3].
    #   first_match: True (rule 1). deny_overrides: False. most_specific: /22 rule 3 allow -> True.
    rules = [
        _rule(1, "allow", "tcp", "10.0.0.0/8", "any"),
        _rule(2, "deny", "tcp", "10.20.0.0/14", [3306, 3306]),
        _rule(3, "allow", "any", "10.20.4.0/22", [3306, 3306]),
    ]
    requests = [_req(1, "10.21.5.9", "tcp", 3306), _req(2, "10.20.6.1", "tcp", 3306)]
    expected = {
        "first_match": {"allowed_1": True, "allowed_2": True},
        "deny_overrides": {"allowed_1": False, "allowed_2": False},
        "most_specific": {"allowed_1": False, "allowed_2": True},
    }
    for semantics, gold in expected.items():
        assert GENERATOR.solve(_world(rules, requests, semantics)) == gold, semantics


def test_most_specific_tie_resolves_to_deny():
    # Rules 1 (allow) and 2 (deny) both use 192.168.40.0/24 and both match udp 192.168.40.77:514;
    # rule 3 (allow, /16) also matches but is less specific. Top specificity 24 holds an allow and a
    # deny -> tie -> deny, even though the allow is listed first and default is allow.
    world = _world(
        [
            _rule(1, "allow", "udp", "192.168.40.0/24", [514, 514]),
            _rule(2, "deny", "any", "192.168.40.0/24", [500, 600]),
            _rule(3, "allow", "any", "192.168.0.0/16", "any"),
        ],
        [_req(1, "192.168.40.77", "udp", 514)],
        "most_specific",
        default="allow",
    )
    assert GENERATOR.solve(world) == {"allowed_1": False}


def test_non_octet_prefix_and_default_allow():
    # 172.16.16.0/20 covers 172.16.16.0-172.16.31.255. Rule 1 denies it on any protocol and port.
    # Request 1: 172.16.31.200 -> inside -> deny -> False.
    # Request 2: 172.16.32.1 -> outside /20; rule 2 (tcp only) does not match udp -> no match ->
    #   default allow -> True.
    world = _world(
        [
            _rule(1, "deny", "any", "172.16.16.0/20", "any"),
            _rule(2, "deny", "tcp", "172.16.0.0/12", [53, 53]),
            _rule(3, "allow", "tcp", "172.16.32.0/24", [8080, 8080]),
        ],
        [_req(1, "172.16.31.200", "tcp", 9200), _req(2, "172.16.32.1", "udp", 53)],
        "deny_overrides",
        default="allow",
    )
    assert GENERATOR.solve(world) == {"allowed_1": False, "allowed_2": True}
    # Naive readers: rounding /20 down to /16 puts 172.16.32.1 inside rule 1 -> denied, so the
    # octet reader gets request 2 wrong; rounding up to /24 puts 172.16.31.200 outside rule 1.
    assert "overlapping_cidrs" in request_traps(world, world["requests"][1])
    assert "overlapping_cidrs" in request_traps(world, world["requests"][0])


def test_any_wildcards_and_deny_overrides_allowed():
    # Rule 1 allows any protocol from any source to port 443; rule 2 denies tcp 203.0.113.0/24 port
    # 22. Request udp 203.0.113.50:443 matches only rule 1 (protocol any, source any) -> allowed
    # under deny_overrides (no matching deny). A reader ignoring wildcard rules sees no match ->
    # default deny -> wrong, so any_wildcard fires; all semantics agree (one match).
    world = _world(
        [
            _rule(1, "allow", "any", "any", [443, 443]),
            _rule(2, "deny", "tcp", "203.0.113.0/24", [22, 22]),
            _rule(3, "deny", "udp", "198.51.100.0/24", [443, 443]),
        ],
        [_req(1, "203.0.113.50", "udp", 443)],
        "deny_overrides",
    )
    assert GENERATOR.solve(world) == {"allowed_1": True}
    assert request_traps(world, world["requests"][0]) == {"any_wildcard"}
    assert prefix_len("any") == 0 and prefix_len("198.51.100.0/24") == 24


def test_protocol_mismatch_is_no_match():
    # Rule 1 denies udp from any on any port, first in order. Request tcp 10.1.1.1:80 does not match
    # it (protocol). Rule 2 allows tcp 10.1.0.0/16 port 80 -> first match -> allowed.
    world = _world(
        [
            _rule(1, "deny", "udp", "any", "any"),
            _rule(2, "allow", "tcp", "10.1.0.0/16", [80, 80]),
            _rule(3, "deny", "any", "10.0.0.0/8", "any"),
        ],
        [_req(1, "10.1.1.1", "tcp", 80)],
        "first_match",
    )
    assert GENERATOR.solve(world) == {"allowed_1": True}
    assert [r["no"] for r in matching_rules(world, world["requests"][0])] == [2, 3]


# ---- rendering ----------------------------------------------------------------------------


@cache
def _pairs(n: int = 60) -> list[tuple[dict[str, Any], Any, Any]]:
    out = []
    for index in range(n):
        world = GENERATOR.sample_world(GENERATOR.world_rng(21, index), index)
        fair, stress = GENERATOR.cases_for_world(21, index)
        out.append((world, fair, stress))
    return out


@pytest.mark.parametrize("index", range(60))
def test_fair_has_precomputed_matches_and_stress_does_not(index):
    world, fair, stress = _pairs()[index]
    fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
    assert "Precomputed matches" in fair_text
    assert "Precomputed" not in stress_text and "precomputed" not in stress_text
    assert not re.search(r"matches rules? \d", stress_text)
    assert not re.search(r"matches no rule(?! is)", stress_text)  # "matches no rule is denied" is the default
    for req in world["requests"]:
        hit = matching_rules(world, req)
        if hit:
            assert f"{hit[0]['no']} (/{prefix_len(hit[0]['source'])})" in fair_text
        else:
            assert re.search(r"matches no rule(?! is)", fair_text)
        assert req["source"] in fair_text and req["source"] in stress_text
    # the semantics and the default are stated in both regimes
    for text in (fair_text, stress_text):
        assert "includes both" in text
        assert "matches no rule is" in text


def test_question_ids_and_traps_across_regimes():
    for world, fair, stress in _pairs():
        assert fair.questions == stress.questions
        n = len(world["requests"])
        assert list(fair.questions) == [f"allowed_{k}" for k in range(1, n + 1)]
        assert all(q["type"] == "noul" for q in fair.questions.values())
        assert fair.regime == "fair" and stress.regime == "stress"
        for case in (fair, stress):
            assert case.meta.control == (not case.meta.traps)
        assert set(fair.meta.traps) <= {"semantics_flip"}
        assert set(fair.meta.traps) <= set(stress.meta.traps)


def test_control_share_and_noul_balance():
    cases = [c for _, fair, stress in _pairs() for c in (fair, stress)]
    assert sum(c.meta.control for c in cases) / len(cases) >= 0.25
    golds = [g.answer for _, fair, _ in _pairs() for g in fair.gold.values()]
    assert 0.4 <= sum(golds) / len(golds) <= 0.6


def test_render_is_deterministic_per_regime():
    world = GENERATOR.sample_world(GENERATOR.world_rng(4, 2), 2)
    a = GENERATOR.render(world, "stress", random.Random("x"))
    b = GENERATOR.render(world, "stress", random.Random("x"))
    assert a.request == b.request
