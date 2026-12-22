from __future__ import annotations

import time
from collections.abc import Callable, Iterator

import httpx
import pytest
from fake_basalt import OURS, FakeBasalt, serve

from decider.app import build
from decider.config import Config

SESSION = {"x-session-id": "decider", "x-session-conversations": "1"}
QUESTION = {"q": {"type": "noul", "instructions": "Is the lamp on?"}}
BODY = {"state": "The lamp is on.", "questions": QUESTION}


@pytest.fixture
def fake() -> Iterator[FakeBasalt]:
    """Whatever a test does, nothing may reach Basalt outside our slot."""
    fake = FakeBasalt()
    yield fake
    for path, headers, _ in fake.posts:
        sent = {name: headers.get(name) for name in SESSION}
        assert sent == SESSION, f"a call to {path} left without its session headers"


@pytest.fixture
def start(fake: FakeBasalt) -> Iterator[Callable[..., httpx.Client]]:
    """start(setting=value, ...) runs the service in front of the fake and gives a client for it."""
    open_things = []

    def start(**settings) -> httpx.Client:
        basalt = serve(fake.app())
        url = basalt.__enter__()
        open_things.append(basalt)
        cfg = Config(**{"basalt_url": url, "basalt_model": OURS, "poll_s": 0.05} | settings)
        service = serve(build(cfg))
        client = httpx.Client(base_url=service.__enter__(), timeout=20)
        open_things.extend([service, client])
        return client

    yield start
    for thing in reversed(open_things):
        thing.__exit__(None, None, None)


def ask(client: httpx.Client, body: dict | None = None) -> httpx.Response:
    return client.post("/v1/systemone", json=BODY if body is None else body)


def error(reply: httpx.Response) -> tuple[int, str]:
    return reply.status_code, reply.json()["detail"]["code"]


def until(condition: Callable[[], object], seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.01)
