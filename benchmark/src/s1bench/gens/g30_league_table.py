"""G30 `league_table`: who leads a league after the listed matches, under stated tie-breakers?

A world is a small league (4-6 teams), the matches played so far with their scores, a points
scheme (3 or 2 points for a win, 1 for a draw) and a fixed ranking rule: points, then goal
difference, then goals scored, then team name in alphabetical order. The gold is the team in
first place (choice ``top``) and whether one named team is ranked above another (noul ``ahead``).
The full specification is ``specs/families/league_table.md``.

Fair renderings precompute each team's record (played, won, drawn, lost, goals, points) in no
particular order; stress renderings list the raw match results only.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import TOWNS, control_fields, md_table, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("wins_before_points", "goals_scored_before_difference", "three_points_assumed")
TEAMS = {
    "aigles": "Aigles", "bisons": "Bisons", "castors": "Castors", "draveurs": "Draveurs", "faucons": "Faucons",
    "grizzlis": "Grizzlis", "harfangs": "Harfangs", "lynx": "Lynx", "marmottes": "Marmottes",
    "nordiques": "Nordiques", "orignaux": "Orignaux", "pirates": "Pirates", "renards": "Renards",
    "tornades": "Tornades", "voltigeurs": "Voltigeurs", "zephyrs": "Zephyrs",
}  # fmt: skip
SPORTS = ["soccer", "futsal", "ball hockey", "handball", "water polo"]


def records(world: dict[str, Any], win_points: int | None = None) -> dict[str, dict[str, int]]:
    """Per-team record from the listed matches."""
    win = world["points"]["win"] if win_points is None else win_points
    draw = world["points"]["draw"]
    table = {t: {"p": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "pts": 0} for t in world["teams"]}
    for match in world["matches"]:
        home, away = table[match["home"]], table[match["away"]]
        hg, ag = match["home_goals"], match["away_goals"]
        home["p"] += 1
        away["p"] += 1
        home["gf"] += hg
        home["ga"] += ag
        away["gf"] += ag
        away["ga"] += hg
        if hg == ag:
            home["d"] += 1
            away["d"] += 1
            home["pts"] += draw
            away["pts"] += draw
        else:
            winner, loser = (home, away) if hg > ag else (away, home)
            winner["w"] += 1
            loser["l"] += 1
            winner["pts"] += win
    return table


def ranking(world: dict[str, Any], mode: str = "") -> list[str]:
    """Team ids from first to last. ``mode`` selects a naive reading (traps only)."""
    table = records(world, 3 if mode == "three_points_assumed" else None)

    def key(team: str) -> tuple[Any, ...]:
        r = table[team]
        gd = r["gf"] - r["ga"]
        if mode == "wins_before_points":
            return (-r["w"], -r["pts"], -gd, -r["gf"], team)
        if mode == "goals_scored_before_difference":
            return (-r["pts"], -r["gf"], -gd, team)
        return (-r["pts"], -gd, -r["gf"], team)

    return sorted(world["teams"], key=key)


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    order = ranking(world, mode)
    out: dict[str, Any] = {}
    if "top" in world["ask"]:
        out["top"] = order[0]
    if "ahead" in world["ask"]:
        first, second = world["pair"]
        out["ahead"] = order.index(first) < order.index(second)
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = [t for t in TRAPS if not (regime == "fair" and t == "three_points_assumed")]
    return [t for t in modes if _answers(world, t) != truth]


def _shapes(world: dict[str, Any]) -> list[str]:
    table = records(world)
    points = [r["pts"] for r in table.values()]
    out = []
    if len(set(points)) < len(points):
        out += ["wins_before_points", "goals_scored_before_difference"]
    if world["points"]["win"] != 3:
        out.append("three_points_assumed")
    return out


def _signed(value: int) -> str:
    return "0" if value == 0 else f"{value:+d}"


def _rules(world: dict[str, Any]) -> str:
    pts = world["points"]
    return (
        f"A win is worth {pts['win']} points, a draw {pts['draw']} point and a loss 0. Only the listed "
        "matches have been played. Standings order: most points first; teams level on points are "
        "separated by goal difference (goals scored minus goals conceded, higher first), then by goals "
        "scored (higher first), then by team name in alphabetical order (A first)."
    )


class LeagueTableGenerator(Generator):
    spec = FamilySpec(
        code="G30",
        name="league_table",
        version=1,
        domain="everyday",
        title="League standings from match results with ordered tie-breakers",
        skills=("aggregation", "tie_breaking", "multi_key_ranking"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        teams = rng.sample(sorted(TEAMS), rng.choice([4, 4, 5, 5, 6]))
        pairs = [(a, b) for i, a in enumerate(teams) for b in teams[i + 1 :]]
        rng.shuffle(pairs)
        played = pairs[: rng.randint(max(len(teams), len(pairs) - 3), len(pairs))]
        matches = []
        for a, b in played:
            home, away = (a, b) if rng.random() < 0.5 else (b, a)
            matches.append(
                {
                    "home": home,
                    "away": away,
                    "home_goals": rng.choice([0, 0, 1, 1, 1, 2, 2, 3, 4]),
                    "away_goals": rng.choice([0, 0, 1, 1, 1, 2, 2, 3]),
                }
            )
        return {
            "league": f"{rng.choice(TOWNS)} {rng.choice(SPORTS)} league",
            "teams": teams,
            "points": {"win": rng.choice([3, 3, 2]), "draw": 1},
            "matches": matches,
        }

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_ahead = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["top"], ["ahead"], ["top", "ahead"], ["top", "ahead"])[
            balanced_slot(name, index, 4, salt="ask")
        ]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(8000):
            world = self._draw(rng)
            order = ranking(world)
            if "top" in ask and sorted(world["teams"]).index(order[0]) != target_rank(
                name, index, len(order)
            ):
                continue
            table = records(world)
            close = [
                (a, b)
                for i, a in enumerate(order)
                for b in order[i + 1 :]
                if table[a]["pts"] - table[b]["pts"] <= 1
            ] or [(order[0], order[1])]
            a, b = rng.choice(close)
            world["ask"] = ask
            world["pair"] = ([a, b] if want_ahead else [b, a]) if "ahead" in ask else None
            world["style"] = rng.randrange(6)
            if attempt < 6000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _answers(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        table = records(world)
        parts = [
            f"{TEAMS[t]} {table[t]['pts']} pts (GD {table[t]['gf'] - table[t]['ga']:+d}, GF {table[t]['gf']})"
            for t in ranking(world)
        ]
        fired = fired_traps(world, "stress")
        return "standings: " + "; ".join(parts) + (f"; traps: {', '.join(fired)}" if fired else "")

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        questions: dict[str, Any] = {}
        if "top" in world["ask"]:
            questions["top"] = {
                "type": "choice",
                "instructions": "Which team is in first place in the standings after the listed matches?",
                "criteria": {t: TEAMS[t] for t in sorted(world["teams"])},
            }
        if "ahead" in world["ask"]:
            first, second = world["pair"]
            questions["ahead"] = {
                "type": "noul",
                "instructions": f"Are the {TEAMS[first]} ranked above the {TEAMS[second]} in the standings?",
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["top", "ahead"]:
            return []
        first, second = world["pair"]
        return [
            {"kind": "implies", "a": {"q": "top", "is": second}, "b": {"q": "ahead", "is": False}},
            {"kind": "implies", "a": {"q": "top", "is": first}, "b": {"q": "ahead", "is": True}},
        ]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        rules, league = _rules(world), world["league"]
        fmt: Format
        state: Any
        if regime == "fair":
            table = records(world)
            teams = list(world["teams"])
            rng.shuffle(teams)
            fmt = rng.choice(["table", "json", "prose"])
            if fmt == "json":
                state = {
                    "league": league,
                    "rules": rules,
                    "records_precomputed": [
                        {
                            "team": TEAMS[t],
                            "played": table[t]["p"],
                            "won": table[t]["w"],
                            "drawn": table[t]["d"],
                            "lost": table[t]["l"],
                            "goals_scored": table[t]["gf"],
                            "goals_conceded": table[t]["ga"],
                            "goal_difference": table[t]["gf"] - table[t]["ga"],
                            "points": table[t]["pts"],
                        }
                        for t in teams
                    ],
                }
            elif fmt == "table":
                rows = [
                    [
                        TEAMS[t],
                        r["p"],
                        r["w"],
                        r["d"],
                        r["l"],
                        r["gf"],
                        r["ga"],
                        _signed(r["gf"] - r["ga"]),
                        r["pts"],
                    ]
                    for t in teams
                    for r in [table[t]]
                ]
                state = "\n".join(
                    [
                        f"{league}. {rules}",
                        "Records computed from the listed matches (rows in no particular order):",
                        "",
                        md_table(
                            [
                                "team",
                                "played",
                                "won",
                                "drawn",
                                "lost",
                                "scored",
                                "conceded",
                                "difference",
                                "points",
                            ],
                            rows,
                        ),
                    ]
                )
            else:
                lines = [
                    f"{TEAMS[t]}: won {r['w']}, drawn {r['d']}, lost {r['l']}, goals scored {r['gf']}, "
                    f"goals conceded {r['ga']} (difference {_signed(r['gf'] - r['ga'])}), points {r['pts']}"
                    for t in teams
                    for r in [table[t]]
                ]
                state = (
                    f"{league}. {rules} Records computed from the matches, in no particular order: "
                    + "; ".join(lines)
                    + "."
                )
        else:
            matches = world["matches"]
            fmt = rng.choice(["prose", "json", "table", "log"])
            if fmt == "json":
                state = {
                    "league": league,
                    "rules": rules,
                    "results": [
                        {
                            "home": TEAMS[m["home"]],
                            "away": TEAMS[m["away"]],
                            "score": f"{m['home_goals']}-{m['away_goals']}",
                        }
                        for m in matches
                    ],
                }
            elif fmt == "table":
                rows = [
                    [TEAMS[m["home"]], m["home_goals"], m["away_goals"], TEAMS[m["away"]]] for m in matches
                ]
                state = "\n".join(
                    [f"{league}. {rules}", "", md_table(["home", "home goals", "away goals", "away"], rows)]
                )
            elif fmt == "log":
                state = "\n".join(
                    [f"# {league}", f"# {rules}"]
                    + [
                        f"match={i + 1:02d} FT {TEAMS[m['home']]} {m['home_goals']} - {m['away_goals']} {TEAMS[m['away']]}"
                        for i, m in enumerate(matches)
                    ]
                )
            else:
                results = "; ".join(
                    f"{TEAMS[m['home']]} {m['home_goals']}-{m['away_goals']} {TEAMS[m['away']]}"
                    for m in matches
                )
                state = f"{league}. {rules} Results so far (home team first): {results}."
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world))
        difficulty = 1 + (regime == "stress") + (len(world["teams"]) >= 6) + min(2, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )


GENERATOR = LeagueTableGenerator()
