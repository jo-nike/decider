"""Settings, read from the environment once at the start."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from decider.prompt import PROMPT_VERSION

KIB, MIB = 1024, 1024 * 1024


@dataclass(frozen=True)
class Config:
    basalt_url: str = "http://localhost:8080"
    basalt_model: str = ""  # the model's name as Basalt lists it
    basalt_api_key: str = field(default="", repr=False)
    model_id: str = (
        "decider"  # what answers report, without the prompt version; name the model's version in it
    )
    load_model: bool = True  # may a decision load the model onto an empty card?
    images: bool = True
    host: str = "0.0.0.0"
    port: int = 47850
    version: str = "dev"

    # Limits. Not read from the environment; the tests shorten the times.
    max_waiting: int = 8  # requests waiting while one runs
    timeout_s: float = 60.0  # per request, waiting included
    max_body: int = 10 * MIB
    max_text: int = 256 * KIB  # the body without its images
    max_images: int = 4
    image_side: tuple[int, int] = (280, 1568)
    card_free_below_mib: int = 1024  # "nearly empty": less than this in use
    load_s: float = 75.0  # what a caller is told to wait for a load
    load_limit_s: float = 900.0
    load_pause_s: float = 300.0  # after a failed load
    poll_s: float = 1.0  # how often a waiting call looks for a model swap

    @property
    def full_id(self) -> str:
        return f"{self.model_id}-{PROMPT_VERSION}"

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Config:
        def pick(name: str, default: str, allowed: tuple[str, str]) -> str:
            value = env.get(name) or default
            if value not in allowed:
                raise SystemExit(f"{name} is {' or '.join(allowed)}, not {value!r}")
            return value

        model = env.get("BASALT_MODEL", "")
        if not model:
            raise SystemExit("BASALT_MODEL is not set: the model's name as Basalt's /v1/models lists it")
        key = env.get("BASALT_API_KEY", "").strip()
        if not (key.isascii() and key.isprintable()):
            raise SystemExit("BASALT_API_KEY holds characters that cannot be sent in a header")
        return cls(
            basalt_url=(env.get("BASALT_URL") or cls.basalt_url).rstrip("/"),
            basalt_model=model,
            basalt_api_key=key,
            model_id=env.get("MODEL_ID") or cls.model_id,
            load_model=pick("LOAD_MODEL", "if_free", ("if_free", "never")) == "if_free",
            images=pick("IMAGES", "on", ("on", "off")) == "on",
            host=env.get("HOST") or cls.host,
            port=int(env.get("PORT") or cls.port),
            version=env.get("APP_VERSION") or cls.version,
        )
