"""G43 `cron_match`: does a five-field cron schedule run at a given time, and when does it run next?

A world is one job with a cron expression (minute, hour, day of month, month, day of week; each
field ``*``, a value, a list, a range, or a step), a year (2027) and candidate date-times. The
gold is whether the job runs at a named date-time (noul ``runs``) and which listed date-time is
its next run strictly after a reference time (choice ``next``). The full specification is
``specs/families/cron_match.md``.

Fair renderings expand every field into its value list and give the weekday of every date; stress
renderings give the raw expression, the field rules and one calendar anchor.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

from s1bench.gens._common import control_fields, letter_ids, md_table, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("day_fields_both_required", "weekday_starts_monday", "step_read_as_value", "range_end_excluded")
FIELDS = ("minute", "hour", "dom", "month", "dow")
RANGES = {"minute": (0, 59), "hour": (0, 23), "dom": (1, 31), "month": (1, 12), "dow": (0, 6)}
WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]  # cron numbering
POOLS = {
    "minute": ["0", "30", "15", "45", "*/15", "*/20", "0,30", "5-35/10", "10", "*/30"],
    "hour": ["*", "6", "8-17", "*/6", "9,13,17", "22", "0", "7-9", "*/8", "12"],
    "dom": ["*", "*", "*", "1", "15", "1,15", "1-7", "*/10", "28-31", "10-12"],
    "month": ["*", "*", "*", "*/3", "6-8", "1", "3,9", "10-12"],
    "dow": ["*", "*", "1-5", "0", "6,0", "1", "3", "2,4", "5", "0-2"],
}
JOBS = ["backup-nightly", "invoice-export", "cache-warmup", "cert-check", "report-digest", "log-rotate", "tide-sync", "meter-poll"]  # fmt: skip
FMT = "%Y-%m-%d %H:%M"
RULES = (
    "The five cron fields are, in order: minute (0-59), hour (0-23), day of month (1-31), month (1-12) "
    "and day of week (0-6, where 0 is Sunday and 6 is Saturday). In a field, '*' means every value, "
    "'a,b' lists values, 'a-b' is every value from a to b inclusive, '*/n' is every n-th value starting "
    "from the lowest value of the field, and 'a-b/n' is every n-th value from a up to b. The job runs at "
    "a given minute when the minute, hour and month fields all match and the day matches. Day rule: if "
    "both the day-of-month and the day-of-week fields are restricted (neither is exactly '*'; a list, a "
    "range or a step such as '*/10' counts as restricted), the day matches "
    "when either one matches; otherwise both must match. Times are local, 24-hour, year 2027."
)


def expand(field: str, text: str, mode: str = "") -> list[int]:
    lo, hi = RANGES[field]
    out: set[int] = set()
    for part in text.split(","):
        step = 1
        if "/" in part:
            part, raw = part.split("/")
            step = int(raw)
            if mode == "step_read_as_value" and part == "*":
                out.add(step)
                continue
        if part == "*":
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(x) for x in part.split("-"))
            if mode == "range_end_excluded":
                b -= 1
        else:
            a = b = int(part)
        out.update(range(a, b + 1, step))
    return sorted(v for v in out if lo <= v <= hi)


def cron_dow(moment: datetime, mode: str = "") -> int:
    return moment.weekday() if mode == "weekday_starts_monday" else (moment.weekday() + 1) % 7


def day_matches(expr: dict[str, str], moment: datetime, mode: str = "") -> bool:
    dom_ok = moment.day in expand("dom", expr["dom"], mode)
    dow_ok = cron_dow(moment, mode) in expand("dow", expr["dow"], mode)
    if expr["dom"] != "*" and expr["dow"] != "*" and mode != "day_fields_both_required":
        return dom_ok or dow_ok
    return dom_ok and dow_ok


def runs_at(expr: dict[str, str], moment: datetime, mode: str = "") -> bool:
    return (
        moment.minute in expand("minute", expr["minute"], mode)
        and moment.hour in expand("hour", expr["hour"], mode)
        and moment.month in expand("month", expr["month"], mode)
        and day_matches(expr, moment, mode)
    )


def next_run(expr: dict[str, str], after: datetime, mode: str = "") -> datetime | None:
    """First run strictly after ``after`` (searching 800 days)."""
    minutes, hours = expand("minute", expr["minute"], mode), expand("hour", expr["hour"], mode)
    months = expand("month", expr["month"], mode)
    day = after.replace(hour=0, minute=0)
    for _ in range(800):
        if day.month in months and day_matches(expr, day, mode):
            for hour in hours:
                for minute in minutes:
                    moment = day.replace(hour=hour, minute=minute)
                    if moment > after:
                        return moment
        day += timedelta(days=1)
    return None


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    expr = world["expr"]
    out: dict[str, Any] = {}
    if "runs" in world["ask"]:
        out["runs"] = runs_at(expr, datetime.strptime(world["probe"], FMT), mode)
    if "next" in world["ask"]:
        found = next_run(expr, datetime.strptime(world["after"], FMT), mode)
        out["next"] = found.strftime(FMT) if found else None
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = TRAPS[:1] if regime == "fair" else TRAPS  # fair expands the fields and names the weekdays
    return [t for t in modes if _answers(world, t) != truth]


def _shapes(world: dict[str, Any], regime: str) -> list[str]:
    expr = world["expr"]
    out = ["day_fields_both_required"] if expr["dom"] != "*" and expr["dow"] != "*" else []
    if regime == "stress":
        if expr["dow"] != "*":
            out.append("weekday_starts_monday")
        if any("/" in v for v in expr.values()):
            out.append("step_read_as_value")
    return out


def expr_text(expr: dict[str, str]) -> str:
    return " ".join(expr[f] for f in FIELDS)


def _with_day(text: str) -> str:
    moment = datetime.strptime(text, FMT)
    return f"{WEEKDAYS[cron_dow(moment)]} {text}"


class CronMatchGenerator(Generator):
    spec = FamilySpec(
        code="G43",
        name="cron_match",
        version=1,
        domain="ops_security",
        title="Cron schedules: does the job run now, and when next",
        skills=("formal_syntax", "calendar_weekday", "disjunctive_rule"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        expr = {field: rng.choice(POOLS[field]) for field in FIELDS}
        if rng.random() < 0.35 and expr["dom"] == "*":
            expr["dom"] = rng.choice(["1", "15", "1,15", "1-7"])
        if rng.random() < 0.35 and expr["dow"] == "*":
            expr["dow"] = rng.choice(["1-5", "0", "1", "5", "6,0"])
        start = datetime(2027, 1, 1) + timedelta(minutes=rng.randrange(0, 330 * 24 * 60))
        return {"job": rng.choice(JOBS), "expr": expr, "year": 2027, "_start": start}

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_runs = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["runs"], ["next"], ["runs", "next"])[balanced_slot(name, index, 3, salt="ask")]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(3000):
            world = self._draw(rng)
            expr, start = world["expr"], world.pop("_start")
            gold = next_run(expr, start)
            if gold is None or gold.year != 2027:
                continue
            naive = [next_run(expr, start, t) for t in TRAPS]
            world["ask"] = ask
            world["probe"] = world["after"] = world["next_options"] = None
            if "runs" in ask:
                if want_runs:
                    probe = gold
                else:
                    wrong = [n for n in naive if n and n.year == 2027 and not runs_at(expr, n)]
                    shifted = [gold + timedelta(days=d) for d in (1, -1, 7, 2)] + [
                        gold + timedelta(hours=1),
                        gold + timedelta(minutes=15),
                    ]
                    wrong += [m for m in shifted if m.year == 2027 and not runs_at(expr, m)]
                    if not wrong:
                        continue
                    probe = wrong[0] if rng.random() < 0.7 else rng.choice(wrong)
                world["probe"] = probe.strftime(FMT)
            if "next" in ask:
                after = start.replace(minute=rng.choice([0, 10, 20, 40, 50]))
                gold = next_run(expr, after)
                if gold is None or gold.year != 2027:
                    continue
                wrong = [
                    n for t in TRAPS for n in [next_run(expr, after, t)] if n and n != gold and n.year == 2027
                ]
                wrong += [
                    gold + timedelta(days=1),
                    gold - timedelta(days=1),
                    gold + timedelta(days=7),
                    gold + timedelta(hours=1),
                    gold - timedelta(hours=2),
                ]
                others = [
                    m.strftime(FMT)
                    for m in dict.fromkeys(wrong)
                    if m != gold and m > after and m.year == 2027
                ][:4]
                if len(others) < 3:
                    continue
                world["after"] = after.strftime(FMT)
                ids = letter_ids(rng, len(others) + 1)
                world["next_options"] = place(
                    rng, gold.strftime(FMT), others, ids, target_rank(name, index, len(ids))
                )
            if attempt < 400 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        answers = _answers(world)
        if "next" in answers:
            answers["next"] = next(oid for oid, v in world["next_options"].items() if v == answers["next"])
        return answers

    def explain(self, world: dict[str, Any]) -> str | None:
        expr = world["expr"]
        parts = [f"cron '{expr_text(expr)}'"]
        if world["probe"]:
            parts.append(
                f"{_with_day(world['probe'])} runs: {runs_at(expr, datetime.strptime(world['probe'], FMT))}"
            )
        if world["after"]:
            found = next_run(expr, datetime.strptime(world["after"], FMT))
            parts.append(
                f"next after {_with_day(world['after'])}: {_with_day(found.strftime(FMT)) if found else None}"
            )
        fired = fired_traps(world, "stress")
        return "; ".join(parts) + (f"; stress traps: {', '.join(fired)}" if fired else "")

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any], regime: Regime) -> dict[str, Any]:
        job = world["job"]
        questions: dict[str, Any] = {}
        if "runs" in world["ask"]:
            questions["runs"] = {
                "type": "noul",
                "instructions": f"Does the job {job} run at {world['probe']}?",
            }
        if "next" in world["ask"]:
            questions["next"] = {
                "type": "choice",
                "instructions": f"Which listed time is the first run of {job} strictly after {world['after']}?",
                "criteria": dict(sorted(world["next_options"].items())),
            }
        return questions

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        expr, job = world["expr"], world["job"]
        text = expr_text(expr)
        times = [t for t in [world["probe"], world["after"], *(world["next_options"] or {}).values()] if t]
        times = sorted(dict.fromkeys(times))
        fmt: Format
        state: Any
        if regime == "fair":
            expanded = {
                "minute": expand("minute", expr["minute"]),
                "hour": expand("hour", expr["hour"]),
                "day of month": "every day" if expr["dom"] == "*" else expand("dom", expr["dom"]),
                "month": "every month" if expr["month"] == "*" else expand("month", expr["month"]),
                "day of week": "every day"
                if expr["dow"] == "*"
                else [WEEKDAYS[d] for d in expand("dow", expr["dow"])],
            }
            fmt = rng.choice(["json", "table"])
            if fmt == "json":
                state = {
                    "job": job,
                    "cron": text,
                    "rules": RULES,
                    "fields_expanded_precomputed": expanded,
                    "weekdays_precomputed": {t: WEEKDAYS[cron_dow(datetime.strptime(t, FMT))] for t in times},
                }
            else:
                state = "\n".join(
                    [
                        f"Job {job}, schedule: {text}",
                        RULES,
                        "",
                        "Fields expanded (precomputed):",
                        md_table(
                            ["field", "matches"],
                            [
                                [k, v if isinstance(v, str) else ", ".join(map(str, v))]
                                for k, v in expanded.items()
                            ],
                        ),
                        "",
                        "Weekdays of the dates involved (precomputed):",
                        md_table(
                            ["date-time", "weekday"],
                            [[t, WEEKDAYS[cron_dow(datetime.strptime(t, FMT))]] for t in times],
                        ),
                    ]
                )
        else:
            anchor = "Calendar anchor: 1 January 2027 is a Friday; 2027 is not a leap year."
            fmt = rng.choice(["code", "json", "prose"])
            if fmt == "json":
                state = {"job": job, "cron": text, "rules": RULES, "calendar": anchor}
            elif fmt == "code":
                state = "\n".join(
                    [f"# {RULES}", f"# {anchor}", "# m h dom mon dow  command", f"{text}  /opt/jobs/{job}.sh"]
                )
            else:
                state = f"Job {job} is scheduled with the cron expression '{text}'. {RULES} {anchor}"
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world, regime))
        restricted = sum(expr[f] != "*" for f in ("dom", "month", "dow"))
        difficulty = 1 + 2 * (regime == "stress") + (restricted >= 2) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world, regime)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
        )


GENERATOR = CronMatchGenerator()
