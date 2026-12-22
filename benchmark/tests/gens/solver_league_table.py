"""Independent solver for the `league_table` family, written from specs/families/league_table.md only."""

from __future__ import annotations


def solve(world: dict) -> dict:
    win = world["points"]["win"]
    draw = world["points"]["draw"]
    points = {team: 0 for team in world["teams"]}
    scored = {team: 0 for team in world["teams"]}
    conceded = {team: 0 for team in world["teams"]}
    for match in world["matches"]:
        home, away = match["home"], match["away"]
        hg, ag = match["home_goals"], match["away_goals"]
        scored[home] += hg
        conceded[home] += ag
        scored[away] += ag
        conceded[away] += hg
        if hg > ag:
            points[home] += win
        elif hg < ag:
            points[away] += win
        else:
            points[home] += draw
            points[away] += draw

    standings = sorted(
        world["teams"],
        key=lambda t: (-points[t], -(scored[t] - conceded[t]), -scored[t], t),
    )
    out: dict = {}
    if "top" in world["ask"]:
        out["top"] = standings[0]
    if "ahead" in world["ask"]:
        a, b = world["pair"]
        out["ahead"] = standings.index(a) < standings.index(b)
    return out
