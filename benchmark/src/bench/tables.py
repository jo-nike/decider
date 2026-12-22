"""Writes the tables of both README files from the result files. Standard library only.

``bench tables`` fills what is between ``<!-- NAME -->`` and ``<!-- /NAME -->``; a test fails when a README differs
from its result files.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

SERVICE, SCRIPT = "qwen4-service-p2", "qwen4-script-p1"
FIRST_NEW = 28  # families G28 to G47 were written for this test
KINDS = {"noul": "yes/no", "choice": "choice", "score": "score"}


def load(folder: Path) -> dict[str, dict]:
    """Result files by name: "fresh10k/jev-1.16", "images/jev-1.16", "speed"."""
    files = [*folder.glob("*/*.json"), *folder.glob("*.json")]
    return {
        str(f.relative_to(folder).with_suffix("")).replace("\\", "/"): json.loads(f.read_text())
        for f in files
    }


def fill(text: str, blocks: dict[str, str]) -> str:
    for name, block in blocks.items():
        pattern = re.compile(rf"(<!-- {name} -->\n).*?(<!-- /{name} -->)", re.S)
        if len(pattern.findall(text)) != 1:
            raise SystemExit(f"the README needs exactly one place for {name}")
        text = pattern.sub(lambda m, block=block: m[1] + "\n" + block.strip() + "\n\n" + m[2], text)
    return text


def percent(tally: list[int], bold: bool = False) -> str:
    value = f"{100 * tally[0] / tally[1]:.1f}"
    return f"**{value}**" if bold else value


def table(head: list[str], rows: list[list[str]]) -> str:
    line = "|" + "---|" * len(head)
    return "\n".join(["| " + " | ".join(head) + " |", line, *("| " + " | ".join(row) + " |" for row in rows)])


def times(s: dict) -> list[str]:
    return [f"{s['median']:.2f}", f"{s['p95']:.2f}", f"{s['worst']:.1f}"]


def ours(results: dict) -> str:
    """The run that speaks for this service: its own, or the test script's until there is one."""
    return SERVICE if f"fresh10k/{SERVICE}" in results else SCRIPT


def setup(r: dict) -> str:
    version = f" v{r['model_version']}" if "model_version" in r else ""
    where = "" if r["hardware"] == "not known" else f", {r['hardware']}"
    return f"{r['model']}{version}, {r['server']}{where}"


def quality(results: dict) -> str:
    """For the main README."""
    name = ours(results)
    mine, script = results[f"fresh10k/{name}"], results[f"fresh10k/{SCRIPT}"]
    columns = {"decider" if name == SERVICE else "Qwen4, test script": name}
    others = {
        "Qwen4 without thinking": "qwen4-script-p1-no-thinking",
        "Jev 1.16": "jev-1.16",
        "Jev 1.13": "jev-1.13",
    }
    columns |= {title: run for title, run in others.items() if f"fresh10k/{run}" in results}
    rows = []
    for regime in ("fair", "stress"):
        tallies = [
            results[f"fresh10k/{run}"]["totals"]["scores"][regime]["questions"] for run in columns.values()
        ]
        rows.append(
            [
                f"Text, {regime}: {tallies[0][1]:,} questions",
                *(percent(t, i == 0) for i, t in enumerate(tallies)),
            ]
        )
    for part, title in (("photos", "Photos"), ("drawn", "Drawn images")):
        cells = []
        for run in columns.values():
            r = results.get(f"images/{SCRIPT if run == SERVICE else run}")
            cells.append(percent(r["totals"][part]["questions"], not cells) if r else "not run")
        asked = results[f"images/{SCRIPT}"]["totals"][part]["questions"][1]
        rows.append([f"{title}: {asked:,} questions", *cells])
    note = f"{setup(mine)}. Text measured {mine['date']}, images {results[f'images/{SCRIPT}']['date']}, one run each."
    if name == SERVICE:
        fair, stress = (percent(script["totals"]["scores"][r]["questions"]) for r in ("fair", "stress"))
        note += (
            f" Text went through this service (version {mine['service']}, prompt {mine['prompt']}). Images, and the column"
            " without thinking, went through the test script the service was built from, with prompt p1. That script's own"
            f" text run got {fair} and {stress}."
        )
    else:
        note += " All of it went through the test script this service was built from, not yet through the service itself."
    return table(["% of questions right", *columns], rows) + "\n\n" + note


def speed(results: dict) -> str:
    """For the main README: seconds per request, and what the requests went through."""
    mine, rows = results[f"fresh10k/{ours(results)}"], results["speed"]["rows"]
    beside = {(r["what"], r["beside"], r["through"].split(",")[0]): r["seconds"] for r in rows}
    agent = "one coding agent working on the same server"
    four = "four coding agents working on the same server"
    alone = "this service" if ours(results) == SERVICE else "test script"
    lines = [
        ["Text, nobody else on the server", alone, *times(mine["totals"]["seconds"])],
        ["Text, beside a working coding agent", "this service", *times(beside["text", agent, "this service"])],
        ["Text, beside four of them", "test script", *times(beside["text", four, "test script"])],
        ["Image, nobody else on the server", "test script", *times(results[f"images/{SCRIPT}"]["totals"]["all"]["seconds"])],
        ["Image, beside a working coding agent", "this service", *times(beside["images", agent, "this service"])],
    ]  # fmt: skip
    if "fresh10k/jev-1.16" in results:
        jev = results["fresh10k/jev-1.16"]["totals"]["seconds"]
        lines.append(["*Jev 1.16, text*", "the internet", *times(jev)])
    if "images/jev-1.16" in results:
        jev = results["images/jev-1.16"]["totals"]["all"]["seconds"]
        lines.append(["*Jev 1.16, image*", "the internet", *times(jev)])
    return table(["Seconds per request", "through", "median", "slowest 5% over", "worst"], lines)


def text_details(results: dict) -> str:
    runs = {k.split("/")[1]: r for k, r in sorted(results.items()) if k.startswith("fresh10k/")}
    order = [SERVICE, SCRIPT, "qwen4-script-p1-two-calls", "qwen4-script-p1-no-thinking"]
    names = [n for n in order if n in runs] + sorted((n for n in runs if n not in order), reverse=True)
    out = []
    for regime in ("fair", "stress"):
        first = runs[names[0]]["totals"]["scores"][regime]
        head = [f"{regime.capitalize()}, {first['cases'][1]:,} cases", f"all {first['questions'][1]:,}"]
        head += [f"{KINDS[k]} {first['types'][k][1]:,}" for k in KINDS] + ["whole cases"]
        rows = []
        for n in names:
            s = runs[n]["totals"]["scores"][regime]
            rows.append(
                [
                    runs[n]["title"],
                    *(percent(t) for t in (s["questions"], *(s["types"][k] for k in KINDS), s["cases"])),
                ]
            )
        out.append(table(head, rows))
    rows = []
    for n in names:
        r = runs[n]
        how = r["through"] + (f", prompt {r['prompt']}" if "prompt" in r else "")
        how += f", version {r['service']}" if "service" in r else ""
        rows.append([r["title"], r["date"], how, str(r["at_once"]), *times(r["totals"]["seconds"])])
    out.append(table(["Run", "date", "through", "at once", "median s", "5% over", "worst"], rows))
    out.append(f"Every Qwen4 run: {setup(runs[SCRIPT])}.")
    return "\n\n".join(out)


def old_and_new(results: dict) -> str:
    """Families G01 to G27, which existed before this test, apart from G28 to G47, written for it."""
    runs = [results[f"fresh10k/{ours(results)}"]]
    runs += [results["fresh10k/jev-1.16"]] if "fresh10k/jev-1.16" in results else []
    rows = []
    for regime in ("fair", "stress"):
        for title, new in (("older families", False), ("new families", True)):
            tallies = []
            for r in runs:
                families = r["totals"]["scores"][regime]["families"]
                picked = [tally for name, tally in families.items() if (int(name[1:3]) >= FIRST_NEW) == new]
                tallies.append([sum(column) for column in zip(*picked, strict=True)])
            rows.append([f"{regime.capitalize()}, {title}", f"{tallies[0][1]:,}", *map(percent, tallies)])
    return table(["", "questions", *(r["title"] for r in runs)], rows)


def weakest(results: dict) -> str:
    mine, jev = results[f"fresh10k/{ours(results)}"], results.get("fresh10k/jev-1.16")
    out = []
    for regime in ("fair", "stress"):
        families = mine["totals"]["scores"][regime]["families"]
        rows = []
        for name in sorted(families, key=lambda f: families[f][0] / families[f][1])[:6]:
            row = [f"`{name.split('_', 1)[1]}`", str(families[name][1]), percent(families[name])]
            rows.append(row + ([percent(jev["totals"]["scores"][regime]["families"][name])] if jev else []))
        out.append(
            table([f"Weakest, {regime}", "questions", mine["title"], *(["Jev 1.16"] if jev else [])], rows)
        )
    return "\n\n".join(out)


def image_details(results: dict) -> str:
    runs = {k: r for k, r in sorted(results.items(), reverse=True) if k.startswith("images/")}
    first = next(iter(runs.values()))["totals"]
    head = ["", "questions", *(r["title"] for r in runs.values())]
    rows = [[title, f"{first[part]['questions'][1]:,}", *(percent(r["totals"][part]["questions"]) for r in runs.values())]
            for part, title in (("all", "All"), ("photos", "Photos"), ("drawn", "Drawn"))]  # fmt: skip
    rows += [[f"drawn: {kind}", str(tally[1]), *(percent(r["totals"]["kinds"][kind]) for r in runs.values())]
             for kind, tally in first["kinds"].items()]  # fmt: skip
    rows.append(["*seconds, median*", "", *(times(r["totals"]["all"]["seconds"])[0] for r in runs.values())])
    rows.append(["*date*", "", *(r["date"] for r in runs.values())])
    return table(head, rows)


def speed_details(results: dict) -> str:
    rows = [
        [r["what"], r["beside"], r["through"], f"{r['cases']:,}", *times(r["seconds"])]
        for r in results["speed"]["rows"]
    ]
    return table(["What", "beside", "through", "cases", "median s", "5% over", "worst"], rows)


def main_blocks(results: dict) -> dict[str, str]:
    return {"quality": quality(results), "speed": speed(results)}


def benchmark_blocks(results: dict) -> dict[str, str]:
    return {"text": text_details(results), "old and new": old_and_new(results), "weakest": weakest(results),
            "images": image_details(results), "beside others": speed_details(results)}  # fmt: skip
