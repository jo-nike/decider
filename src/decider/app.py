"""POST /v1/systemone, GET /health, GET /metrics."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import logging
import math
import time
import uuid
from collections import Counter as Tally
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import Any

import uvicorn
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from starlette.applications import Starlette
from starlette.requests import ClientDisconnect
from starlette.requests import Request as HttpRequest
from starlette.responses import Response
from starlette.routing import Route

from decider import request
from decider.answer import answer, label_probs, name_probs
from decider.basalt import Basalt
from decider.config import Config
from decider.errors import ApiError, no_answer
from decider.prompt import ask, messages, with_reasoning

log = logging.getLogger("decider")

THINK_TOKENS = 1024  # most reasoning per question
NAME_TOKENS = 48  # room for an option's name written out
SECONDS = (0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 40, 60)


class Metrics:
    def __init__(self) -> None:
        r = self.registry = CollectorRegistry()
        self.requests = Counter("decider_requests", "Requests by result", ["status", "result"], registry=r)
        self.questions = Counter("decider_questions", "Questions asked, by type", ["type"], registry=r)
        self.images = Counter("decider_images", "Images received", registry=r)
        self.wait = Histogram("decider_wait_seconds", "Waiting in line", registry=r, buckets=SECONDS)
        self.total = Histogram("decider_request_seconds", "Whole request", registry=r, buckets=SECONDS)
        self.tokens = Counter("decider_tokens", "Tokens Basalt counted", ["direction"], registry=r)
        self.loads = Counter("decider_loads", "Model loads started here, by result", ["result"], registry=r)
        self.inside = Gauge("decider_inside", "Requests read, waiting or running now", registry=r)


@dataclass
class Record:
    """What is logged about a request. Never its content."""

    id: str
    caller: str
    began: float = field(default_factory=time.monotonic)
    bytes: int = 0
    types: Tally = field(default_factory=Tally)
    images: int = 0
    waited: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0


class Decider:
    def __init__(self, cfg: Config):
        self.cfg, self.metrics = cfg, Metrics()
        self.basalt = Basalt(cfg, on_load=lambda result: self.metrics.loads.labels(result).inc())
        self._turn = asyncio.Lock()  # one request at a time, first come first served
        self._inside = 0  # requests being read, waiting or running

    @contextlib.contextmanager
    def place(self):
        """A place in line, taken before the body is read so that few bodies are in memory at once.
        Gives False when the line is full."""
        if self._inside > self.cfg.max_waiting:
            yield False
            return
        self._inside += 1
        self.metrics.inside.set(self._inside)
        try:
            yield True
        finally:
            self._inside -= 1
            self.metrics.inside.set(self._inside)

    async def decide(self, req: request.Request, record: Record) -> dict:
        began = time.monotonic()
        try:
            await self._turn.acquire()
        finally:
            record.waited = time.monotonic() - began
        try:
            answers = {name: await self._answer(req.state, q, record) for name, q in req.questions.items()}
        finally:
            self._turn.release()
        return {
            "model": self.cfg.full_id,
            "answers": answers,
            "usage": {"input_tokens": record.tokens_in, "output_tokens": record.tokens_out},
        }

    async def _answer(self, state: Any, q: dict, record: Record) -> dict:
        a = ask(q)
        thinking = {"reasoning_effort": "low", "chat_template_kwargs": {"enable_thinking": True}}
        if not a.by_name:  # one call: the label is the first token after the model's own reasoning
            choice = await self._chat(
                messages(state, a.text),
                {"max_tokens": THINK_TOKENS + 4, "temperature": 0, "logprobs": True, "top_logprobs": 20},
                thinking,
                record,
            )
            return answer(q, label_probs(_content(choice), a.labels), a.keys)
        choice = await self._chat(
            messages(state, a.text), {"max_tokens": THINK_TOKENS, "temperature": 0}, thinking, record
        )
        said = choice["message"]
        thought = (said.get("reasoning_content") or said.get("reasoning") or "").strip()
        choice = await self._chat(
            messages(state, with_reasoning(a.text, thought)),
            {"max_tokens": NAME_TOKENS, "temperature": 0, "logprobs": True},
            {"chat_template_kwargs": {"enable_thinking": False}},
            record,
        )
        return answer(q, name_probs(choice["message"].get("content") or "", _content(choice), a.keys), a.keys)

    async def _chat(self, msgs: list[dict], sampling: dict, thinking: dict, record: Record) -> dict:
        reply = await self.basalt.chat({"messages": msgs, **sampling, **thinking})
        try:
            usage, choice = reply.get("usage") or {}, reply["choices"][0]
            choice["message"].get("content")
            record.tokens_in += int(usage.get("prompt_tokens") or 0)
            record.tokens_out += int(usage.get("completion_tokens") or 0)
            return choice
        except (KeyError, IndexError, TypeError, AttributeError):
            raise no_answer("Basalt's reply has an unexpected shape") from None


def _content(choice: dict) -> list[dict] | None:
    return (choice.get("logprobs") or {}).get("content")


def build(cfg: Config) -> Starlette:
    decider = Decider(cfg)
    metrics = decider.metrics

    async def systemone(http: HttpRequest) -> Response:
        record = Record(f"req_{uuid.uuid4().hex[:24]}", _caller(http))
        status, result, headers, body = 200, "ok", {}, {}
        try:
            async with asyncio.timeout(cfg.timeout_s):
                with decider.place() as has_place:
                    raw = await _read(http, cfg, record, keep=has_place)
                    if not has_place:
                        raise ApiError(
                            529, "queue_full", f"{cfg.max_waiting} requests are waiting already", 5
                        )
                    req = request.parse(raw, cfg)
                    del raw
                    record.types = Tally(q["type"] for q in req.questions.values())
                    record.images = req.images
                    body = await _unless_gone(http, decider.decide(req, record))
        except TimeoutError:
            status, result = 504, "timeout"
            body = {"detail": {"code": result, "message": f"no answer within {cfg.timeout_s:g} seconds"}}
        except ApiError as e:
            status, result = e.status, e.code
            body = {"detail": {"code": e.code, "message": e.message}}
            if e.retry_after is not None:
                headers["Retry-After"] = str(math.ceil(e.retry_after))
        except ClientDisconnect:
            status, result = 499, "caller_left"
        except Exception as e:  # its text may hold content, so only its kind is logged
            status, result = 500, "internal"
            body = {"detail": {"code": "internal", "message": f"unexpected error, see log entry {record.id}"}}
            log.error("id=%s unexpected %s at %s", record.id, type(e).__name__, _where(e))
        _account(metrics, record, status, result)
        headers |= {"x-request-id": record.id, "x-typesafe-request-id": record.id}
        return _json(body, status, headers)

    async def health(http: HttpRequest) -> Response:
        """Alive, and what the last request saw of Basalt. Asks Basalt nothing."""
        seen = decider.basalt.seen
        last = {"state": seen.state.value, "seconds_ago": round(time.monotonic() - seen.at)} if seen else None
        return _json({"status": "ok", "version": cfg.version, "model": cfg.full_id, "basalt": last})

    async def show_metrics(http: HttpRequest) -> Response:
        return Response(generate_latest(metrics.registry), media_type="text/plain; version=0.0.4")

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette):
        yield
        await decider.basalt.close()

    routes = [
        Route("/v1/systemone", systemone, methods=["POST"]),
        Route("/health", health),
        Route("/metrics", show_metrics),
    ]
    return Starlette(routes=routes, lifespan=lifespan)


async def _read(http: HttpRequest, cfg: Config, record: Record, keep: bool) -> bytes:
    """The body. Without ``keep`` it is only taken off the wire, so that the caller can read the refusal."""
    kind = http.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind.startswith("multipart/"):
        raise ApiError(415, "unsupported_body", "send JSON; images go into it as base64, not as file parts")
    if http.headers.get("content-encoding", "identity").lower() != "identity":
        raise ApiError(415, "unsupported_body", "compressed bodies are not supported")
    parts, size = [], 0
    async for part in http.stream():
        size += len(part)
        if size > cfg.max_body:
            raise request.too_large(cfg)
        if keep:
            parts.append(part)
    record.bytes = size
    return b"".join(parts)


async def _unless_gone(http: HttpRequest, decision: Coroutine[Any, Any, dict]) -> dict:
    """The decision, given up as soon as the caller hangs up."""

    async def gone() -> None:
        while (await http.receive())["type"] != "http.disconnect":
            pass

    work, left = asyncio.create_task(decision), asyncio.create_task(gone())
    try:
        await asyncio.wait({work, left}, return_when=asyncio.FIRST_COMPLETED)
        if not work.done():
            raise ClientDisconnect
        return work.result()
    finally:
        work.cancel()
        left.cancel()
        await asyncio.gather(work, left, return_exceptions=True)


def _account(metrics: Metrics, r: Record, status: int, result: str) -> None:
    took = time.monotonic() - r.began
    metrics.requests.labels(str(status), result).inc()
    for kind, n in r.types.items():
        metrics.questions.labels(kind).inc(n)
    metrics.images.inc(r.images)
    metrics.wait.observe(r.waited)
    metrics.total.observe(took)
    metrics.tokens.labels("in").inc(r.tokens_in)
    metrics.tokens.labels("out").inc(r.tokens_out)
    types = ",".join(f"{kind}:{n}" for kind, n in sorted(r.types.items())) or "-"
    log.info(
        "id=%s caller=%s status=%d result=%s questions=%s images=%d bytes=%d tokens=%d/%d "
        "waited=%.2f took=%.2f",
        *(
            r.id,
            r.caller,
            status,
            result,
            types,
            r.images,
            r.bytes,
            r.tokens_in,
            r.tokens_out,
            r.waited,
            took,
        ),
    )


def _caller(http: HttpRequest) -> str:
    """The caller's address, for the log only: a proxy's header if it holds an address."""
    with contextlib.suppress(ValueError):
        return str(ipaddress.ip_address(http.headers.get("x-real-ip", "")))
    return http.client.host if http.client else "-"


def _where(e: Exception) -> str:
    tb = e.__traceback__
    while tb and tb.tb_next:
        tb = tb.tb_next
    return f"{tb.tb_frame.f_code.co_name}:{tb.tb_lineno}" if tb else "-"


def _json(body: dict, status: int = 200, headers: dict[str, str] | None = None) -> Response:
    # json.dumps' ASCII output also carries lone surrogates, which UTF-8 cannot
    return Response(json.dumps(body), status, headers, media_type="application/json")


def main() -> None:
    cfg = Config.from_env()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log.setLevel(logging.INFO)
    log.info("version=%s model=%s images=%s load=%s", cfg.version, cfg.full_id, cfg.images, cfg.load_model)
    # no access log: this service writes its own line per request
    uvicorn.run(build(cfg), host=cfg.host, port=cfg.port, access_log=False, log_config=None,
                timeout_graceful_shutdown=5)  # fmt: skip


if __name__ == "__main__":
    main()
