"""bench fresh10k | images | score | verify | tables | generate"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from bench import data, run, tables
from bench.score import score_images, score_text, seconds


def percent(tally: list[int]) -> str:
    return f"{100 * tally[0] / tally[1]:5.1f}%  ({tally[0]} of {tally[1]})" if tally[1] else "-"


def show_text(totals: dict) -> None:
    for regime, t in totals.items():
        print(f"\n{regime}: {t['cases'][1]} cases, questions right {percent(t['questions'])}")
        for kind, tally in t["types"].items():
            print(f"  {kind:8}{percent(tally)}")
        weakest = sorted(t["families"].items(), key=lambda kv: kv[1][0] / kv[1][1])[:5]
        print("  weakest: " + ", ".join(f"{name} {100 * a / b:.0f}%" for name, (a, b) in weakest))


def show_images(totals: dict) -> None:
    for name in ("all", "photos", "drawn"):
        t = totals[name]
        print(
            f"{name:7}{t['images']:5} images, questions right {percent(t['questions'])}, seconds {t['seconds']}"
        )


def text(args) -> None:
    cases = data.text_cases()[: args.limit]
    client = run.Client(args.url, args.model, os.environ[args.key_env] if args.key_env else None)
    lines = run.run(cases, lambda c: c["id"], run.ask_text(client), args.out, args.at_once)
    if lines:
        print("\nseconds per case:", seconds(line["ms"] for line in lines.values()))
    # not sent is not wrong, but failed is
    show_text(score_text(cases, lines, args.part))


def images(args) -> None:
    todo = data.image_questions()[: args.limit]
    run.fetch_photos(todo)
    client = run.Client(args.url, args.model, os.environ[args.key_env] if args.key_env else None)
    lines = run.run(todo, lambda i: i["file"], run.ask_image(client), args.out, args.at_once)
    show_images(score_images(todo, lines))


def score(args) -> None:
    lines = {line["id"]: line for line in data.lines(args.answers) if "error" not in line}
    if any(name.startswith(("drawn/", "val2017/")) for name in lines):
        show_images(score_images([i for i in data.image_questions() if i["file"] in lines], lines))
    else:
        show_text(score_text([c for c in data.text_cases() if c["id"] in lines], lines, args.part))


def recount(totals_file: Path) -> dict:
    """A published result's totals, worked out again from its answers."""
    lines = {line["id"]: line for line in data.lines(totals_file.with_suffix(".answers.jsonl.gz"))}
    if totals_file.parent.name == "images":
        return score_images(data.image_questions(), lines)
    scores = score_text(data.text_cases(), lines)
    return {"scores": scores, "seconds": seconds(line["ms"] for line in lines.values())}


def verify(args) -> None:
    files = sorted(f for test in ("fresh10k", "images") for f in (data.RESULTS / test).glob("*.json"))
    for file in files:
        same = json.loads(file.read_text())["totals"] == json.loads(json.dumps(recount(file)))
        print(f"{'ok  ' if same else 'WRONG'} {file.relative_to(data.RESULTS)}")
        if not same:
            raise SystemExit(1)
    print("the published totals follow from the published answers")


def write_tables(args) -> None:
    results = tables.load(data.RESULTS)
    for path, blocks in (
        (data.HOME.parent / "README.md", tables.main_blocks),
        (data.HOME / "README.md", tables.benchmark_blocks),
    ):
        path.write_text(tables.fill(path.read_text(), blocks(results)))
        print(f"wrote the tables of {path}")


def generate(args) -> None:
    from s1bench.gens import get_generator, registry

    args.out.mkdir(parents=True, exist_ok=True)
    for name in args.families or list(registry()):
        cases = get_generator(name).generate(args.seed, args.count or data.suite()["asked"][name])
        path = args.out / f"{name}.s{args.seed}.jsonl"
        path.write_text("".join(json.dumps(c.to_json_dict(), ensure_ascii=False) + "\n" for c in cases))
        print(f"{name}: {len(cases)} cases -> {path}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="bench")
    commands = parser.add_subparsers(required=True)
    for name, do, about in (
        ("fresh10k", text, "send the 10,028 text cases"),
        ("images", images, "send the 1,000 images"),
    ):
        p = commands.add_parser(name, help=about + " and score the answers")
        p.add_argument("--url", required=True, help="for example http://localhost:47850/v1/systemone")
        p.add_argument("--model", help="the model name to send")
        p.add_argument(
            "--out",
            type=Path,
            default=Path(f"{name}.answers.jsonl"),
            help="answers file; an existing one is continued",
        )
        p.add_argument("--limit", type=int, help="only the first N, for a quick try")
        p.add_argument("--at-once", type=int, default=1, help="requests at the same time")
        p.add_argument("--key-env", help="environment variable that holds an API key")
        p.set_defaults(do=do, part="test")
        if name == "fresh10k":
            p.add_argument("--part", choices=("test", "dev"), default="test", help="which part to score")
    p = commands.add_parser("score", help="score an answers file")
    p.add_argument("answers", type=Path)
    p.add_argument("--part", choices=("test", "dev"), default="test")
    p.set_defaults(do=score)
    p = commands.add_parser("verify", help="work out the published totals again from the published answers")
    p.set_defaults(do=verify)
    p = commands.add_parser("tables", help="write the tables of both README files from the results")
    p.set_defaults(do=write_tables)
    p = commands.add_parser("generate", help="make text cases with another seed (needs: --extra generate)")
    p.add_argument("families", nargs="*", help="default: all 47")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--count", type=int, help="cases per family, default as in fresh10k")
    p.add_argument("--out", type=Path, default=Path("generated"))
    p.set_defaults(do=generate)
    args = parser.parse_args()
    args.do(args)


if __name__ == "__main__":
    main()
