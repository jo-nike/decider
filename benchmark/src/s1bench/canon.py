"""Canonical bytes, hashing and strict JSON IO.

The case hash covers ``request`` exactly as written: compact separators, ``ensure_ascii=False``
and keys in written order. ``sort_keys`` is never used here: option order, question order and
state key order are things the benchmark varies on purpose, so a variant that only reorders them
must hash differently from its base.

Plain ``json.loads`` silently keeps the last of two duplicate keys, which would drop a question
or an option without a trace. Everything that reads case or response JSON goes through
:func:`loads_strict`, which rejects duplicate keys and the non-standard ``NaN``/``Infinity``
literals.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any, Literal

DEV_SHARE_PERCENT = 25


class DuplicateKeyError(ValueError):
    """A JSON object contained the same key twice."""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise DuplicateKeyError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-standard JSON number {name}")


def loads_strict(text: str | bytes) -> Any:
    """Parse JSON, rejecting duplicate keys and NaN/Infinity."""
    return json.loads(text, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant)


def dumps_compact(value: Any) -> str:
    """Compact JSON in written key order, UTF-8 characters kept as-is."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def request_bytes(request: dict[str, Any]) -> bytes:
    """The bytes the case hash covers. Raises on lone surrogates or non-finite floats."""
    return dumps_compact(request).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def request_hash(request: dict[str, Any]) -> str:
    """``sha256:<hex>`` of :func:`request_bytes`."""
    return "sha256:" + sha256_hex(request_bytes(request))


def wire_body(model: str, request: dict[str, Any]) -> dict[str, Any]:
    """The POST body for one case: ``model`` first, then the request exactly as written."""
    return {"model": model, **request}


def split_for_group(group: str) -> Literal["dev", "test"]:
    """Deterministic 25/75 dev/test split keyed on the metamorphic group.

    Every member of a group lands in the same split, so a variant never leaks its base's answer
    across the dev/test boundary.
    """
    bucket = int(sha256_hex(group.encode("utf-8"))[:8], 16) % 100
    return "dev" if bucket < DEV_SHARE_PERCENT else "test"


def read_jsonl(path: str | Path) -> Iterator[tuple[int, Any]]:
    """Yield ``(line_number, value)`` for each non-blank line, parsed strictly."""
    with Path(path).open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if line.strip():
                yield number, loads_strict(line)


def write_jsonl(path: str | Path, records: Iterable[Any]) -> int:
    """Atomically replace ``path`` with one compact JSON value per line. Returns the count."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            for record in records:
                handle.write(dumps_compact(record))
                handle.write("\n")
                count += 1
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return count


def write_json(path: str | Path, value: Any, *, indent: int | None = 2) -> None:
    """Atomically write one JSON document (human-readable by default)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=indent, allow_nan=False)
            handle.write("\n")
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_json(path: str | Path) -> Any:
    return loads_strict(Path(path).read_text(encoding="utf-8"))
