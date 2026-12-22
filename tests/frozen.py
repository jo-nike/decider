"""Runs the two scripts this service was ported from, against the fake Basalt.

The scripts are not part of this repository. ``python tests/frozen.py``, with their paths in FROZEN_TEXT and
FROZEN_IMAGES, writes what they sent and answered to tests/golden.json. The tests compare with that file, and
with the scripts themselves when the two paths are set.

The scripts wrote JSON values as Python prints them, which was prompt p1. They put any text in unchanged, so
they get each JSON value as JSON text here, and then send what p2 has to send. Plain text is not converted.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
from examples import IMAGES, TEXT
from fake_basalt import OURS, FakeBasalt, serve

GOLDEN = Path(__file__).with_name("golden.json")
EXAMPLES = TEXT | IMAGES


def record(url: str, fake: FakeBasalt, example: dict) -> dict:
    """What a decision server at ``url`` sent to the fake for one example, and what it answered."""
    fake.posts.clear()
    reply = httpx.post(url + "/v1/systemone", json=example, timeout=60)
    reply.raise_for_status()
    return {"sent": [raw.decode() for _, _, raw in fake.posts], "answers": reply.json()["answers"]}


def as_text(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def for_script(example: dict) -> dict:
    """The example with its JSON values as text. Empty descriptions stay: they mean "none"."""
    questions = {}
    for name, q in example["questions"].items():
        criteria = q.get("criteria")
        if isinstance(criteria, dict):
            q = q | {"criteria": {k: as_text(v) if v else v for k, v in criteria.items()}}
        elif criteria:
            q = q | {"criteria": [as_text(v) for v in criteria]}
        questions[name] = q
    return example | {"state": as_text(example["state"]), "questions": questions}


def ask_script(url: str, fake: FakeBasalt, example: dict) -> dict:
    out = record(url, fake, for_script(example))
    for name, given in out["answers"].items():
        if "legend" in given:  # it repeats the levels as the caller sent them
            given["legend"] = {str(i): v for i, v in enumerate(example["questions"][name]["criteria"])}
    return out


def run_script(path: str, names: list[str]) -> dict:
    sys.dont_write_bytecode = True  # leave nothing next to the script
    spec = importlib.util.spec_from_file_location("frozen_script", path)
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    fake, features = FakeBasalt(), frozenset({"yn", "data", "sys"})
    with serve(fake.app()) as basalt:
        prompt = script.system_prompt("v1", features)
        upstream = script.Upstream(basalt, OURS, None, prompt, 60.0, features, 1, "low", 1024)
        upstream.inline = True
        server = ThreadingHTTPServer(("127.0.0.1", 0), script.make_handler(upstream))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            return {
                n: ask_script(f"http://127.0.0.1:{server.server_address[1]}", fake, EXAMPLES[n])
                for n in names
            }
        finally:
            server.shutdown()


def from_scripts() -> dict:
    text, images = os.environ["FROZEN_TEXT"], os.environ["FROZEN_IMAGES"]
    out = run_script(text, list(TEXT))
    assert run_script(images, list(TEXT)) == out, "the two scripts disagree on text"
    return out | run_script(images, list(IMAGES))


if __name__ == "__main__":
    GOLDEN.write_text(json.dumps(from_scripts(), indent=1) + "\n")
