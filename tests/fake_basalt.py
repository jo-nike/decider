"""A stand-in for Basalt: its status page, its one loaded model, its swaps and its waiting requests.

It copies the behaviour this service must survive: a request that names a model which is not loaded makes the
server unload the current one and load the named one, however politely everybody else was using it. ``swaps``
lists each time that happened because of a request, so a test can prove that a decision never caused it.

Run it alone with ``python tests/fake_basalt.py [port]``.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import math
import random
import re
import sys
import threading
from dataclasses import dataclass, field

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

OURS, OTHER = "Model A", "Model B"


@dataclass
class FakeBasalt:
    loaded: str | None = OURS
    swapping_to: str | None = None
    card_used_mib: int | None = 15000
    paused: bool = False
    broken_status: bool = False  # /v1/status answers 500
    api_key: str = ""  # wanted from every request, as Basalt does with --api-key
    refuses: int = 0  # answer everything with this status
    load_s: float = 0.2
    load_fails: bool = False
    answer_s: float = 0.0
    hold: bool = False  # requests wait and are not answered
    reply: dict | None = None  # instead of the made-up answer
    reply_status: int = 200

    posts: list[tuple[str, dict, bytes]] = field(default_factory=list)  # path, headers, body
    looks: int = 0
    dropped: int = 0  # requests whose client hung up while waiting
    swaps: list[tuple[str | None, str]] = field(default_factory=list)
    running: int = 0
    most_running: int = 0

    def chats(self) -> list[dict]:
        return [json.loads(body) for path, _, body in self.posts if path == "/v1/chat/completions"]

    # ---- the server's side ----

    async def status(self, request: Request) -> Response:
        self.looks += 1
        if refused := self._refused(request):
            return refused
        if self.broken_status:
            return Response(status_code=500)

        def value(name: str) -> str:
            if name == self.swapping_to:
                return "loading"
            return "loaded" if name == self.loaded else "unloaded"

        swap = None
        if self.swapping_to:
            swap = {
                "from": self.loaded,
                "to": self.swapping_to,
                "phase": "loading",
                "elapsed_s": 1,
                "waiting": 1,
            }
        gpu = None if self.card_used_mib is None else {"name": "card", "used_mib": self.card_used_mib}
        body = {
            "service": "basalt",
            "models": [{"id": name, "status": {"value": value(name)}} for name in (OURS, OTHER)],
            "swap": swap,
            "machine": {"gpu": gpu},
            "external_sleep": False,
        }
        return JSONResponse(body | ({"paused": True} if self.paused else {}))

    def _refused(self, request: Request) -> Response | None:
        if self.api_key and request.headers.get("authorization") != f"Bearer {self.api_key}":
            return JSONResponse({"error": {"message": "missing or wrong API key"}}, 401)
        return JSONResponse({"error": {"message": "refused"}}, self.refuses) if self.refuses else None

    async def _turn(self, request: Request, model: str) -> bool:
        """Wait until ``model`` is loaded, swapping it in if needed. False: the client left."""
        while self.hold or self.swapping_to or self.loaded != model:
            if await request.is_disconnected():
                self.dropped += 1
                return False
            if not (self.hold or self.swapping_to):
                self.swaps.append((self.loaded, model))
                self.swapping_to, self.loaded = model, None
                await asyncio.sleep(self.load_s)
                self.swapping_to = None
                if self.load_fails:
                    return True
                self.loaded = model
            await asyncio.sleep(0.01)
        return True

    async def chat(self, request: Request) -> Response:
        raw = await request.body()
        self.posts.append((request.url.path, dict(request.headers), raw))
        if refused := self._refused(request):
            return refused
        if not await self._turn(request, json.loads(raw)["model"]):
            return Response(status_code=499)
        self.running += 1
        self.most_running = max(self.most_running, self.running)
        try:
            await asyncio.sleep(self.answer_s)
        finally:
            self.running -= 1
        return JSONResponse(self.reply if self.reply is not None else made_up_reply(raw), self.reply_status)

    async def load(self, request: Request) -> Response:
        raw = await request.body()
        self.posts.append((request.url.path, dict(request.headers), raw))
        if refused := self._refused(request):
            return refused
        if not await self._turn(request, json.loads(raw)["model"]):
            return Response(status_code=499)
        if self.load_fails:
            return JSONResponse({"error": {"message": "did not load"}}, 503)
        return JSONResponse({"status": "loaded"})

    def app(self) -> Starlette:
        return Starlette(
            routes=[
                Route("/v1/status", self.status),
                Route("/v1/chat/completions", self.chat, methods=["POST"]),
                Route("/v1/load", self.load, methods=["POST"]),
            ]
        )


def made_up_reply(raw: bytes) -> dict:
    """Depends on nothing but the request, so two clients that send the same bytes get the same answer."""
    body = json.loads(raw)
    rng = random.Random(hashlib.sha256(raw).digest())
    question = body["messages"][-1]["content"]
    if isinstance(question, list):
        question = question[-1]["text"]
    usage = {"prompt_tokens": rng.randrange(50, 900), "completion_tokens": rng.randrange(1, 60)}
    message: dict = {"content": "", "reasoning_content": f"because of reason {rng.randrange(1000)}\n"}
    choice: dict = {"message": message}
    if "Reply with the option's name only" in question:
        if body.get("logprobs"):
            options = question.split("Options:\n")[1].split("\n\nReply with")[0].splitlines()
            message["content"] = rng.choice(options).split(":")[0] + "\n"
            pieces = re.findall(r"(?s).{1,4}", message["content"])
            choice["logprobs"] = {"content": [{"token": p, "logprob": -rng.random() / 5} for p in pieces]}
    else:
        if "Yes or No" in question:
            tokens = ["Yes", "No", " yes", "NO", "Maybe"]
        elif "one digit" in question:
            tokens = list("0123456789")
        else:
            tokens = [chr(65 + i) for i in range(18)] + ["a", "The"]
        rng.shuffle(tokens)
        weights = [rng.random() ** 4 + 1e-6 for _ in tokens]
        top = [
            {"token": t, "logprob": math.log(w / sum(weights))} for t, w in zip(tokens, weights, strict=True)
        ]
        top.sort(key=lambda e: -e["logprob"])
        choice["logprobs"] = {"content": [top[0] | {"top_logprobs": top}]}
        message["content"] = top[0]["token"]
    return {"choices": [choice], "usage": usage}


@contextlib.contextmanager
def serve(app: Starlette, host: str = "127.0.0.1", port: int = 0):
    """The app on a real socket in a thread; gives its base URL."""
    config = uvicorn.Config(
        app, host=host, port=port, log_config=None, access_log=False, timeout_graceful_shutdown=1
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("the test server did not start")
    try:
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(10)


if __name__ == "__main__":
    uvicorn.run(FakeBasalt().app(), port=int(sys.argv[1]) if len(sys.argv) > 1 else 8080)
