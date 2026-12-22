"""Reads and checks a request body. Everything wrong with it is found here, before Basalt is asked."""

from __future__ import annotations

import base64
import binascii
import io
import json
from dataclasses import dataclass
from typing import Any

from PIL import Image

from decider.config import KIB, MIB, Config
from decider.errors import ApiError, invalid
from decider.prompt import Pictures, value_text


@dataclass(frozen=True)
class Request:
    state: Any  # str, dict, list, or Pictures
    questions: dict[str, dict]
    images: int


def parse(raw: bytes, cfg: Config) -> Request:
    try:
        body = json.loads(raw.decode("utf-8"), parse_constant=_not_a_number)
    except (ValueError, RecursionError):
        raise ApiError(400, "unreadable", "the body is not valid JSON in UTF-8") from None
    if not isinstance(body, dict):
        raise ApiError(400, "unreadable", "the body must be a JSON object")
    _check_model(body.get("model"), cfg)
    assets = body.get("assets") or {}
    if not isinstance(assets, dict) or not all(isinstance(a, dict) for a in assets.values()):
        raise invalid("assets must map each reference to an object")
    encoded = sum(len(a["data_base64"]) for a in assets.values() if isinstance(a.get("data_base64"), str))
    if len(raw) - encoded > cfg.max_text:
        raise ApiError(413, "too_large", f"over {cfg.max_text // KIB} KB of text")
    questions = body.get("questions")
    if not isinstance(questions, dict) or not 1 <= len(questions) <= 64:
        raise invalid("questions must be an object with 1 to 64 questions")
    for name, q in questions.items():
        problem = _question_problem(q)
        if problem:
            raise invalid(f"question {name!r}: {problem}")
    state = body.get("state")
    if not isinstance(state, str | dict | list):
        raise invalid("state must be text, an object or a list")
    if assets:
        state = _pictures(state, assets, questions, cfg)
    return Request(state, questions, len(assets))


def _not_a_number(name: str) -> None:
    raise ValueError(name)


def _check_model(model: Any, cfg: Config) -> None:
    if model not in (None, "decider-latest", cfg.full_id):
        raise ApiError(400, "unknown_model", f"this server answers as {cfg.full_id!r} or 'decider-latest'")


def _question_problem(q: Any) -> str | None:
    if not isinstance(q, dict):
        return "must be an object"
    kind, criteria = q.get("type"), q.get("criteria")
    if kind not in ("noul", "choice", "score"):
        return "type must be noul, choice or score"
    if not isinstance(q.get("instructions"), str) or not q["instructions"].strip():
        return "instructions must be text"
    if kind == "noul" and criteria is not None and not isinstance(criteria, dict):
        return "criteria must be an object with true and false"
    if kind == "choice":
        if not isinstance(criteria, dict) or not 2 <= len(criteria) <= 255:
            return "criteria must be an object with 2 to 255 options"
        if not all(name.strip() for name in criteria):
            return "an option's name is empty"
    if kind == "score" and (not isinstance(criteria, list) or not 2 <= len(criteria) <= 10):
        return "criteria must be a list of 2 to 10 levels"
    return None


def _pictures(state: Any, assets: dict[str, dict], questions: dict, cfg: Config) -> Pictures:
    if not cfg.images:
        raise ApiError(422, "images_off", "images are switched off on this server")
    text = value_text(state)
    asked = json.dumps(list(questions.values()), ensure_ascii=False)
    urls = {}
    for ref, asset in assets.items():
        if not ref.strip():
            raise invalid("an asset's reference is empty")
        if ref in asked:
            raise invalid(f"asset {ref!r}: images inside a question are not supported, only in the state")
        if ref not in text:
            raise invalid(f"asset {ref!r} is not named in the state")
        urls[ref] = _data_url(ref, asset, cfg)
    pictures = Pictures(text, urls)
    if sum(part["type"] == "image_url" for part in pictures.parts()) > cfg.max_images:
        raise invalid(f"at most {cfg.max_images} images per request, counting each place one is shown")
    return pictures


def _data_url(ref: str, asset: dict, cfg: Config) -> str:
    data = asset.get("data_base64")
    if not isinstance(data, str) or not data:
        raise invalid(
            f"asset {ref!r}: send the image as data_base64; uploads as file parts are not supported"
        )
    try:
        # opens the header only, the pixels are not read
        with Image.open(io.BytesIO(base64.b64decode(data, validate=True)), formats=("PNG", "JPEG")) as image:
            kind, size = str(image.format).lower(), image.size
    except (binascii.Error, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise invalid(f"asset {ref!r} is not a readable PNG or JPEG in base64") from None
    low, high = cfg.image_side
    if min(size) < low or max(size) > high:
        raise invalid(f"asset {ref!r} is {size[0]}x{size[1]}: each side must be {low} to {high} pixels")
    return f"data:image/{kind};base64,{data}"


def too_large(cfg: Config) -> ApiError:
    return ApiError(413, "too_large", f"the body is over {cfg.max_body // MIB} MB")
