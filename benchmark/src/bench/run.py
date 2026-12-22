"""Sends the cases, one line of the answers file per case. A run that stopped goes on where it was."""

from __future__ import annotations

import base64
import hashlib
import json
import random
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from bench.data import IMAGES, lines

TRIES = 5
PHOTOS = "http://images.cocodataset.org/"


class Client:
    def __init__(self, url: str, model: str | None, key: str | None = None):
        self.url, self.model = url, model
        self.told = False  # of the first problem; five tries can take minutes
        self.http = httpx.Client(
            timeout=httpx.Timeout(600, connect=10), headers={"Authorization": f"Bearer {key}"} if key else {}
        )

    def ask(self, body: dict, headers: dict | None = None) -> tuple[dict | None, float, str | None]:
        """(answers, milliseconds of the last try, what went wrong). Overload and lost connections are tried again."""
        if self.model:
            body = {"model": self.model, **body}
        problem, took = "", 0.0
        for attempt in range(TRIES):
            began = time.perf_counter()
            wait = random.uniform(0, 2**attempt)
            try:
                reply = self.http.post(self.url, json=body, headers=headers)
                took = (time.perf_counter() - began) * 1000
                if reply.status_code == 200:
                    return reply.json()["answers"], took, None
                problem = f"HTTP {reply.status_code}: {reply.text[:200]}"
                if reply.status_code != 429 and reply.status_code < 500:
                    break
                wait = float(reply.headers.get("retry-after") or wait)
            except (httpx.TransportError, ValueError, KeyError) as e:
                problem = repr(e)[:200]
            if attempt < TRIES - 1:
                if not self.told:
                    self.told = True
                    print(f"first problem: {problem}\ntrying again, up to {TRIES} times per case", flush=True)
                time.sleep(min(wait, 300))
        return None, took, problem


def run(
    todo: list[dict], name: Callable[[dict], str], ask: Callable[[dict], dict], out: Path, at_once: int
) -> dict:
    """Ask for each item and append its line to ``out``. Failed items are tried again by the next run.
    Gives every good line in the file, by name."""
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {line["id"]: line for line in lines(out) if "error" not in line} if out.exists() else {}
    left = [item for item in todo if name(item) not in done]
    if done:
        print(f"{len(done)} are in {out} already, {len(left)} to go")
    failed, began = 0, time.monotonic()
    with out.open("a") as file, ThreadPoolExecutor(at_once) as pool:
        for n, line in enumerate(pool.map(lambda item: {"id": name(item)} | ask(item), left), 1):
            file.write(json.dumps(line, ensure_ascii=False) + "\n")
            file.flush()
            if "error" in line:
                failed += 1
                print(f"{line['id']}: {line['error']}")
            else:
                done[line["id"]] = line
            if n % 200 == 0:
                minutes = (time.monotonic() - began) / 60
                print(
                    f"{n} of {len(left)}, {minutes:.0f} min, about {minutes / n * (len(left) - n):.0f} to go"
                )
    if failed:
        print(f"{failed} failed; run the same command again to repeat only those")
    return done


def ask_text(client: Client) -> Callable[[dict], dict]:
    def ask(case: dict) -> dict:
        answers, ms, problem = client.ask(case["request"])
        return {"error": problem} if answers is None else {"ms": round(ms, 1), "answers": answers}

    return ask


def ask_image(client: Client) -> Callable[[dict], dict]:
    def ask(image: dict) -> dict:
        reference = str(uuid.uuid4())
        data = base64.b64encode(image_bytes(image)).decode()
        body = {
            "questions": image["questions"],
            "state": {"photo" if image["group"] == "coco" else "image": reference},
            "assets": {reference: {"type": "image", "format": "jpeg", "data_base64": data}},
        }
        answers, ms, problem = client.ask(body, {"TypeSafe-Danger-Zone-Images": "true"})
        if answers is None:
            return {"error": problem}
        there, absent, main = (answers[q] for q in ("there", "absent", "main"))
        return {"ms": round(ms, 1), "there": there["noul"], "absent": absent["noul"], "main": main["choice"],
                "confidence": main["confidence"]}  # fmt: skip

    return ask


def image_bytes(image: dict) -> bytes:
    """A drawn image from this repository, or a photo, fetched from COCO once and checked against its hash."""
    path = IMAGES / image["file"]
    if not path.exists():
        reply = httpx.get(PHOTOS + image["file"], timeout=60)
        reply.raise_for_status()
        if hashlib.sha256(reply.content).hexdigest() != image["sha256"]:
            raise SystemExit(f"{image['file']} is not the photo this test was made with")
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(reply.content)
    return path.read_bytes()


def fetch_photos(images: list[dict]) -> None:
    missing = [i for i in images if not (IMAGES / i["file"]).exists()]
    if missing:
        print(f"fetching {len(missing)} photos from {PHOTOS}")
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(image_bytes, missing))
