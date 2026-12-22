"""G35 `glob_match`: hand-worked gold fixtures and rendering checks (spec: specs/families/glob_match.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g35_glob_match import fired_traps, glob_match
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("glob_match")
RULES = [("*.py", "qa"), ("src/*.py", "platform"), ("src/**", "infra"), ("docs/?.md", "docs_team")]


def world(path: str, precedence: str, ask: list[str], probe: int | None = None) -> dict[str, Any]:
    return {
        "repo": "quai-web",
        "rules": [{"pattern": p, "owner": o} for p, o in RULES],
        "precedence": precedence,
        "default": "triage",
        "path": path,
        "ask": ask,
        "probe": probe,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # src/api/user.py: "*.py" cannot cross "/"; "src/*.py" neither ("api/user" has a "/"); "src/**"
        # matches; "docs/?.md" no. Only rule 3 -> infra. Rule 2 does not match.
        "single_star_does_not_cross_a_slash",
        world("src/api/user.py", "first", ["owner", "hit"], 2),
        {"owner": "infra", "hit": False},
    ),
    (
        # src/main.py: rules 2 and 3 match (rule 1 does not: the path has a "/"). First match: platform.
        "first_match_wins",
        world("src/main.py", "first", ["owner", "hit"], 1),
        {"owner": "platform", "hit": False},
    ),
    # Same path, last match wins: rule 3 -> infra.
    ("last_match_wins", world("src/main.py", "last", ["owner", "hit"], 3), {"owner": "infra", "hit": True}),
    # docs/ab.md: "?" is exactly one character, "ab" is two. Nothing matches -> default owner.
    (
        "question_mark_is_one_character",
        world("docs/ab.md", "first", ["owner", "hit"], 4),
        {"owner": "triage", "hit": False},
    ),
    # SRC/main.py: matching is case-sensitive, so no "src/..." rule applies.
    ("case_sensitive", world("SRC/main.py", "last", ["owner"]), {"owner": "triage"}),
    # main.py at the root: "*.py" matches the whole path.
    (
        "root_file_matches_bare_star",
        world("main.py", "first", ["owner", "hit"], 1),
        {"owner": "qa", "hit": True},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("**/*.md", "docs/guide/intro.md", True),
        ("**/*.md", "intro.md", False),  # the literal "/" must be present
        ("docs/*", "docs/guide/intro.md", False),
        ("docs/**", "docs/", True),  # "**" may match nothing
        ("docs", "docs/intro.md", False),  # whole path, not a prefix
        ("a?c", "a/c", False),
        ("*", "", True),
        ("src/*/test_?.py", "src/unit/test_a.py", True),
        ("src/*/test_?.py", "src/unit/test_ab.py", False),
    ],
)
def test_matcher(pattern, path, expected):
    assert glob_match(pattern, path) is expected


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert "star_crosses_slash" in fired_traps(by_name["single_star_does_not_cross_a_slash"], "stress")
    assert fired_traps(by_name["first_match_wins"], "fair") == ["precedence_swapped"]
    assert "case_ignored" in fired_traps(by_name["case_sensitive"], "stress")


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
