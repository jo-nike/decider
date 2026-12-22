"""Exact Clef-Flash token counts, and Jev budget estimates.

Clef's reference encoder (``joint_schema_model.encode_record``, Cloudflare/clef-flash) tokenizes
each prompt piece separately with ``tokenizer(text, add_special_tokens=False)`` and concatenates
the ids. This module replicates that template exactly with the ``tokenizers`` library and the
pinned ``tokenizer.json`` (``third_party/clef-flash/``; ``make tokenizer`` fetches it):

* prefix: ``"<|im_start|>system\\n{SYSTEM_PROMPT}<|im_end|>\\n<|im_start|>user\\nSTATE:\\n"``
* state: ``render(state)``; strings pass through, other JSON is
  ``json.dumps(ensure_ascii=False, separators=(",", ":"), sort_keys=True)``
* schema: ``"\\n\\nSCHEMA FIELDS:\\n"``, then per question (1-based index ``i``, in written order):
  ``"\\nFIELD {i}\\nID: {qid}\\nTYPE: {type}\\nINSTRUCTION: "``, ``render(instructions or qid)``,
  ``"\\nALLOWED OPTIONS:\\n"``, then per option (1-based ``j``) ``"OPTION {j}: "``,
  ``render({"option_id": id, "description": desc})`` (``description`` omitted when ``None``),
  ``"\\n"``; then ``"END FIELD\\n"``. Options: noul ``true``/``false`` with Clef's default
  descriptions overridden by any ``criteria``; choice sorted by option id; score ``"0".."n-1"``.
* suffix: ``"\\n<|im_end|>\\n<|im_start|>assistant\\n<think>\\n\\n</think>\\n\\nJOINT SCHEMA DECISIONS:"``

The reference truncates the **end** of the state so the whole input fits ``max_length`` (16,384
by default); ``TokenCount`` reports the untruncated total plus what would survive.

Jev's tokenizer is unknown: estimates are the Clef counts of the state and question blocks times
``JEV_TOKEN_FACTOR``, plus ``JEV_OVERHEAD_TOKENS`` per request. Reconciled against Jev's
``usage.input_tokens`` on the 30 fixtures (2026-10-01): a least-squares fit gave about
1.07 x state + 0.87 x schema + 285, so the factor is conservative for large states and the
overhead dominates small requests.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from s1bench.bank import REPO_ROOT

if TYPE_CHECKING:
    from tokenizers import Tokenizer

TOKENIZER_PATH = REPO_ROOT / "third_party" / "clef-flash" / "tokenizer.json"
TOKENIZER_SHA256 = "06b9509352d2af50381ab2247e083b80d32d5c0aba91c272ca9ff729b6a0e523"
TOKENIZER_REVISION = "17f0b0ad64efb65d273590632833508766b2aae6"  # Cloudflare/clef-flash commit
TOKENIZER_URL = f"https://huggingface.co/Cloudflare/clef-flash/resolve/{TOKENIZER_REVISION}/tokenizer.json"

SYSTEM_PROMPT = (
    "Read the complete state and schema. Decide every field jointly. Each answer "
    "must be exactly one of that field's allowed options."
)
NOUL_DEFAULT_CRITERIA = {
    "true": "The proposition is true or the answer is yes.",
    "false": "The proposition is false or the answer is no.",
}
CLEF_MAX_TOKENS = 16384
JEV_MAX_TOTAL_TOKENS = 64_000
JEV_MAX_STATE_PLUS_QUESTION = 32_000
JEV_TOKEN_FACTOR = 1.1
JEV_OVERHEAD_TOKENS = 200

LENGTH_BUCKETS: tuple[tuple[int, str], ...] = (
    (100, "<100"),
    (500, "100-500"),
    (2000, "500-2k"),
    (8192, "2k-8k"),
    (16384, "8k-16k"),
)
OVERFLOW_BUCKET = ">16k"


@dataclass(frozen=True)
class TokenCount:
    prefix: int
    state: int
    schema: int
    suffix: int
    per_question: dict[str, int]  # schema tokens of each question block, by question id

    @property
    def fixed(self) -> int:
        return self.prefix + self.schema + self.suffix

    @property
    def total(self) -> int:
        """Untruncated encoded length."""
        return self.fixed + self.state

    @property
    def state_budget(self) -> int:
        return CLEF_MAX_TOKENS - self.fixed

    @property
    def truncated(self) -> bool:
        return self.total > CLEF_MAX_TOKENS

    @property
    def kept_state(self) -> int:
        """State tokens that survive the reference truncation."""
        return max(0, min(self.state, self.state_budget))


@dataclass(frozen=True)
class JevEstimate:
    total: int  # estimated tokens for state plus every question
    state_plus_longest_question: int

    @property
    def fits(self) -> bool:
        return (
            self.total <= JEV_MAX_TOTAL_TOKENS
            and self.state_plus_longest_question <= JEV_MAX_STATE_PLUS_QUESTION
        )


def ensure_tokenizer(path: Path = TOKENIZER_PATH) -> Path:
    """Download the pinned tokenizer.json if missing; verify its sha256 either way."""
    if not path.exists():
        import httpx

        path.parent.mkdir(parents=True, exist_ok=True)
        response = httpx.get(TOKENIZER_URL, follow_redirects=True, timeout=120)
        response.raise_for_status()
        tmp = path.with_suffix(".part")
        tmp.write_bytes(response.content)
        tmp.replace(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != TOKENIZER_SHA256:
        raise ValueError(f"{path}: sha256 {digest} != pinned {TOKENIZER_SHA256}")
    return path


@cache
def _load(path: str) -> Tokenizer:
    from tokenizers import Tokenizer

    return Tokenizer.from_file(str(ensure_tokenizer(Path(path))))


def load_tokenizer(path: Path | None = None) -> Tokenizer:
    """Load (and cache) the pinned tokenizer, verifying the sha256."""
    return _load(str(path or TOKENIZER_PATH))


def render(value: Any) -> str:
    """Clef's ``render``: strings unchanged, other JSON compact with sorted keys."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _question_options(question: dict[str, Any]) -> list[tuple[str, Any]]:
    qtype = question["type"]
    if qtype == "noul":
        criteria = dict(NOUL_DEFAULT_CRITERIA)
        criteria.update(question.get("criteria") or {})
        return [(key, criteria[key]) for key in ("true", "false")]
    if qtype == "choice":
        return sorted((str(key), value) for key, value in question["criteria"].items())
    return [(str(index), value) for index, value in enumerate(question["criteria"])]


def _schema_pieces(request: dict[str, Any]) -> list[tuple[str | None, str]]:
    """Schema pieces tagged with their question id (None for the header)."""
    pieces: list[tuple[str | None, str]] = [(None, "\n\nSCHEMA FIELDS:\n")]
    for index, (qid, question) in enumerate(request["questions"].items()):
        pieces.append((qid, f"\nFIELD {index + 1}\nID: {qid}\nTYPE: {question['type']}\nINSTRUCTION: "))
        instructions = question.get("instructions")
        if instructions is None or instructions == "":
            instructions = str(qid)
        pieces.append((qid, render(instructions)))
        pieces.append((qid, "\nALLOWED OPTIONS:\n"))
        for option_index, (option_id, description) in enumerate(_question_options(question)):
            pieces.append((qid, f"OPTION {option_index + 1}: "))
            semantics: dict[str, Any] = {"option_id": option_id}
            if description is not None:
                semantics["description"] = description
            pieces.append((qid, render(semantics)))
            pieces.append((qid, "\n"))
        pieces.append((qid, "END FIELD\n"))
    return pieces


PREFIX = f"<|im_start|>system\n{SYSTEM_PROMPT}<|im_end|>\n<|im_start|>user\nSTATE:\n"
SUFFIX = "\n<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nJOINT SCHEMA DECISIONS:"


def clef_pieces(request: dict[str, Any]) -> list[tuple[str, str]]:
    """The prompt pieces in encode order as ``(part, text)``; part is prefix/state/schema/suffix.

    Schema pieces are emitted one per tokenizer call in the reference, so token counts must sum
    per piece, never over the concatenated string.
    """
    pieces = [("prefix", PREFIX), ("state", render(request["state"]))]
    pieces.extend(("schema", text) for _, text in _schema_pieces(request))
    pieces.append(("suffix", SUFFIX))
    return pieces


def _counts(texts: list[str], tokenizer: Tokenizer | None) -> dict[str, int]:
    tok = tokenizer or load_tokenizer()
    unique = list(dict.fromkeys(texts))
    encodings = tok.encode_batch(unique, add_special_tokens=False)
    return {text: len(encoding.ids) for text, encoding in zip(unique, encodings, strict=True)}


def count_text(text: str, tokenizer: Tokenizer | None = None) -> int:
    """Token count of one piece of text, ``add_special_tokens=False``."""
    return len((tokenizer or load_tokenizer()).encode(text, add_special_tokens=False).ids)


def count_clef(request: dict[str, Any], tokenizer: Tokenizer | None = None) -> TokenCount:
    """Exact Clef-Flash token counts for a request (wire body minus ``model``)."""
    state = render(request["state"])
    schema = _schema_pieces(request)
    counts = _counts([PREFIX, SUFFIX, state, *(text for _, text in schema)], tokenizer)
    per_question: dict[str, int] = {}
    schema_total = 0
    for qid, text in schema:
        n = counts[text]
        schema_total += n
        if qid is not None:
            per_question[qid] = per_question.get(qid, 0) + n
    return TokenCount(
        prefix=counts[PREFIX],
        state=counts[state],
        schema=schema_total,
        suffix=counts[SUFFIX],
        per_question=per_question,
    )


def jev_estimate(request: dict[str, Any], tokenizer: Tokenizer | None = None) -> JevEstimate:
    """Jev budget estimate: Clef counts for state and question blocks times JEV_TOKEN_FACTOR, plus overhead."""
    count = count_clef(request, tokenizer)
    blocks = list(count.per_question.values()) or [0]
    return JevEstimate(
        total=math.ceil((count.state + sum(blocks)) * JEV_TOKEN_FACTOR) + JEV_OVERHEAD_TOKENS,
        state_plus_longest_question=math.ceil((count.state + max(blocks)) * JEV_TOKEN_FACTOR)
        + JEV_OVERHEAD_TOKENS,
    )


def length_bucket(tokens: int) -> str:
    """Bucket label for a total token count (see ``LENGTH_BUCKETS``)."""
    for bound, label in LENGTH_BUCKETS[:-1]:
        if tokens < bound:
            return label
    return LENGTH_BUCKETS[-1][1] if tokens <= CLEF_MAX_TOKENS else OVERFLOW_BUCKET
