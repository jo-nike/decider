"""Talks to Basalt without ever pushing out a model that someone else is using.

Basalt loads one model at a time, and a request that names another model makes it swap. It has no "only if
loaded" option, so every call here goes through ``_guarded``: look first, keep looking while waiting, and hang
up as soon as another model is on its way in. Basalt drops a waiting request when its client hangs up.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

import httpx

from decider.config import Config
from decider.errors import ApiError, no_answer

# Keeps every decision in one Basalt slot. Without both headers each decision takes the slot that was unused
# for longest, which wipes the cached conversations of other clients.
SESSION = {"x-session-id": "decider", "x-session-conversations": "1"}

LOST_LOOKS = 3  # status reads in a row that may fail while a call waits


class State(Enum):
    READY = "ready"
    LOADING = "loading"
    EMPTY = "empty"  # nothing is loaded
    OTHER = "other_model"
    HELD = "held"  # paused or put to sleep by hand, or still starting
    OFF = "off"
    REFUSED = "refused"  # it wants another API key or another host name


@dataclass(frozen=True)
class Seen:
    state: State
    card_used_mib: int | None = None
    at: float = 0.0


def read_status(status: dict, model: str) -> Seen:
    """What Basalt's /v1/status means for us."""
    rows = {row["id"]: row["status"]["value"] for row in status["models"]}
    if model not in rows:
        raise ApiError(503, "model_missing", "Basalt does not list this server's model")
    used = ((status.get("machine") or {}).get("gpu") or {}).get("used_mib")
    swap = status.get("swap")
    busy_others = [name for name, value in rows.items() if name != model and value in ("loaded", "loading")]
    if (swap and swap["to"] != model) or (busy_others and not swap):
        state = State.OTHER
    elif status.get("external_sleep") or status.get("paused") or rows[model] == "starting":
        state = State.HELD
    elif swap or rows[model] == "loading":
        state = State.LOADING
    elif rows[model] == "loaded":
        state = State.READY
    else:
        state = State.EMPTY
    return Seen(state, used, time.monotonic())


class Basalt:
    def __init__(self, cfg: Config, on_load: Callable[[str], None] = lambda result: None):
        self.cfg, self.on_load = cfg, on_load
        self.seen: Seen | None = None  # the last look, for /health
        self._load: asyncio.Task | None = None
        self._load_began = 0.0
        self._pause_until = 0.0
        self._http = httpx.AsyncClient(
            base_url=cfg.basalt_url,
            headers={"Authorization": f"Bearer {cfg.basalt_api_key}"} if cfg.basalt_api_key else {},
            timeout=httpx.Timeout(None, connect=5.0),
            # a fresh connection per call: hanging up must reach Basalt, and none can have gone stale
            limits=httpx.Limits(max_keepalive_connections=0),
            trust_env=False,
        )

    async def close(self) -> None:
        if self._load:
            self._load.cancel()
            await asyncio.gather(self._load, return_exceptions=True)
        await self._http.aclose()

    async def chat(self, body: dict) -> dict:
        """One chat completion, only while our model is the loaded one."""
        self._require_ready(await self.look())
        reply = await self._guarded("/v1/chat/completions", {"model": self.cfg.basalt_model, **body})
        self._check_let_in(reply)
        if reply.status_code == 400:
            raise ApiError(422, "refused_by_model", f"Basalt refused the request: {_reason(reply)}")
        if reply.status_code in (409, 429, 503):
            raise ApiError(503, "basalt_busy", f"Basalt cannot answer now: {_reason(reply)}", 10)
        if reply.status_code != 200:
            raise ApiError(502, "basalt_error", f"Basalt answered with HTTP {reply.status_code}")
        try:
            return reply.json()
        except ValueError:
            raise no_answer("Basalt's reply was not JSON") from None

    async def look(self) -> Seen:
        try:
            reply = await self._http.get("/v1/status", timeout=httpx.Timeout(5.0, connect=2.0))
            self._check_let_in(reply)
            reply.raise_for_status()
            self.seen = read_status(reply.json(), self.cfg.basalt_model)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            self.seen = Seen(State.OFF, at=time.monotonic())
        return self.seen

    def _check_let_in(self, reply: httpx.Response) -> None:
        if reply.status_code not in (401, 403):
            return
        self.seen = Seen(State.REFUSED, at=time.monotonic())
        if reply.status_code == 403:
            why = "check BASALT_API_KEY, and that Basalt answers to the host name in BASALT_URL"
        elif self.cfg.basalt_api_key:
            why = "it does not accept the key in BASALT_API_KEY"
        else:
            why = "it wants an API key; set BASALT_API_KEY"
        raise ApiError(503, "basalt_refused", f"Basalt refuses this server (HTTP {reply.status_code}): {why}")

    def _require_ready(self, seen: Seen) -> None:
        if seen.state is State.READY:
            return
        if seen.state is State.EMPTY:
            self._start_load(seen)
        _refuse(seen.state, self._load_left())

    # ---- loading ----

    def _start_load(self, seen: Seen) -> None:
        """Begin loading our model onto an empty card, or say why not. The caller is told to come back."""
        if self._load and not self._load.done():
            return
        if not self.cfg.load_model:
            raise ApiError(503, "not_loaded", "the model is not loaded and this server may not load it", 60)
        pause = self._pause_until - time.monotonic()
        if pause > 0:
            raise ApiError(503, "load_failed", "the model did not load; trying again later", pause)
        if seen.card_used_mib is None or seen.card_used_mib >= self.cfg.card_free_below_mib:
            raise ApiError(503, "card_in_use", "something else is using the graphics card", 60)
        self._load_began = time.monotonic()
        self._load = asyncio.create_task(self._run_load())

    async def _run_load(self) -> None:
        result = "failed"
        try:
            async with asyncio.timeout(self.cfg.load_limit_s):
                reply = await self._guarded("/v1/load", {"model": self.cfg.basalt_model}, loading_ok=True)
            # 409: it is loaded already and answering someone
            result = "loaded" if reply.status_code in (200, 409) else "failed"
        except ApiError as e:
            result = "gave_way" if e.code == "other_model" else "failed"
        except TimeoutError:
            pass
        if result == "failed":
            self._pause_until = time.monotonic() + self.cfg.load_pause_s
        self.on_load(result)

    def _load_left(self) -> float:
        if self._load and not self._load.done():
            return max(5.0, self.cfg.load_s - (time.monotonic() - self._load_began))
        return self.cfg.load_s

    # ---- calls ----

    async def _guarded(self, path: str, body: dict, loading_ok: bool = False) -> httpx.Response:
        """The only place that posts to Basalt."""
        content = json.dumps(body).encode()
        headers = {"Content-Type": "application/json", **SESSION}
        call = asyncio.create_task(self._http.post(path, content=content, headers=headers))
        watch = asyncio.create_task(self._watch(loading_ok))
        try:
            await asyncio.wait({call, watch}, return_when=asyncio.FIRST_COMPLETED)
            if not call.done():
                watch.result()  # raises the reason to hang up
            return await call
        except httpx.HTTPError:
            raise ApiError(503, "basalt_off", "the connection to Basalt broke", 30) from None
        finally:
            call.cancel()
            watch.cancel()
            await asyncio.gather(call, watch, return_exceptions=True)

    async def _watch(self, loading_ok: bool) -> None:
        """Returns never; raises when the call must be given up."""
        lost = 0
        while True:
            await asyncio.sleep(self.cfg.poll_s)
            state = (await self.look()).state
            lost = lost + 1 if state is State.OFF else 0
            if state is State.OTHER or lost >= LOST_LOOKS or (state is State.LOADING and not loading_ok):
                _refuse(state, self._load_left())


def _refuse(state: State, load_left: float) -> None:
    if state is State.OTHER:
        raise ApiError(503, "other_model", "another model is in use on this Basalt server", 30)
    if state is State.OFF:
        raise ApiError(503, "basalt_off", "Basalt does not answer", 30)
    if state is State.HELD:
        raise ApiError(503, "basalt_held", "Basalt is starting, or was paused by hand", 30)
    raise ApiError(529, "loading", "the model is being loaded", load_left)


def _reason(reply: httpx.Response) -> str:
    try:
        return str(reply.json()["error"]["message"])[:300]
    except (ValueError, KeyError, TypeError):
        return f"HTTP {reply.status_code}"
