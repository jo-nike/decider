"""Where the tests, their answers and the published results are."""

from __future__ import annotations

import gzip
import hashlib
import json
import random
from pathlib import Path

HOME = Path(__file__).resolve().parents[2]  # the benchmark folder
TEXT, IMAGES = HOME / "cases" / "fresh10k", HOME / "images"
RESULTS = HOME.parent / "results"


def lines(path: Path) -> list[dict]:
    data = path.read_bytes()
    text = (gzip.decompress(data) if path.suffix == ".gz" else data).decode()
    return [json.loads(line) for line in text.split("\n") if line]


def suite() -> dict:
    return json.loads((TEXT / "suite.json").read_text())


def text_cases() -> list[dict]:
    """All cases, in the order they are sent: shuffled once, so that a slow hour does not hit one family."""
    cases = sorted((c for f in TEXT.glob("*.jsonl.gz") for c in lines(f)), key=lambda c: c["id"])
    if fingerprint(cases) != suite()["fingerprint"]:
        raise SystemExit("the cases are not the published ones: their fingerprint differs")
    random.Random(0).shuffle(cases)
    return cases


def request_hash(request: dict) -> str:
    """Covers the request as written, the order of its keys included."""
    text = json.dumps(request, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def fingerprint(cases: list[dict]) -> str:
    """One hash over every case's id and request."""
    text = "\n".join(f"{c['id']} {request_hash(c['request'])}" for c in sorted(cases, key=lambda c: c["id"]))
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def image_questions() -> list[dict]:
    return lines(IMAGES / "questions.jsonl")
