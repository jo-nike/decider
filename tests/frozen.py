"""Runs the two scripts this service was ported from, against the fake Basalt.

The scripts are not part of this repository. ``python tests/frozen.py``, with their paths in FROZEN_TEXT and
FROZEN_IMAGES, writes what they sent and answered to tests/golden.json. The tests compare with that file, and
with the scripts themselves when the two paths are set.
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
                n: record(f"http://127.0.0.1:{server.server_address[1]}", fake, EXAMPLES[n]) for n in names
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
