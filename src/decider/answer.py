"""How the model's tokens become probabilities, and probabilities an answer."""

from __future__ import annotations

import math
import re

from decider.errors import no_answer


def label_probs(content: list[dict] | None, labels: list[str]) -> list[float]:
    """The labels' shares at the first token of the answer. A label missing from the returned alternatives
    gets the lowest one's value, an upper bound; with no label among them there is no answer."""
    if not content:
        raise no_answer("the model gave no answer after its reasoning")
    first = content[0]
    top = first.get("top_logprobs") or [first]
    words = {label.lower(): label for label in labels if len(label) > 1}  # Yes / yes / YES are one answer
    best: dict[str, float] = {}
    for entry in top:
        token = entry["token"].strip()
        token = words.get(token.lower(), token)
        if token in labels:
            best[token] = max(best.get(token, -math.inf), entry["logprob"])
    if not best:
        raise no_answer("the model answered with something other than the options")
    floor = min(entry["logprob"] for entry in top)
    logs = [best.get(label, floor) for label in labels]
    highest = max(logs)
    shares = [math.exp(x - highest) for x in logs]
    total = sum(shares)
    return [x / total for x in shares]


def name_probs(text: str, content: list[dict] | None, keys: list[str]) -> list[float]:
    """For an answer written out as the option's name: that option gets the probability of the tokens that
    spell it, the others share the rest."""
    i = match_name(text, keys)
    if i is None:
        raise no_answer("the model named none of the options")
    logprob, written = 0.0, ""
    for entry in content or []:
        written, logprob = written + entry["token"], logprob + entry["logprob"]
        if keys[i].casefold() in written.casefold():
            break
    # the written option always leads, however unsure its tokens were
    p = min(1.0, max(math.exp(logprob), 2 / (len(keys) + 1)))
    rest = (1 - p) / (len(keys) - 1)
    return [p if j == i else rest for j in range(len(keys))]


def match_name(text: str, keys: list[str]) -> int | None:
    """The option the model wrote: its first line as given, else the longest name that line starts with, else
    the one name that the reply holds as a whole word."""

    def norm(x: str) -> str:
        return x.strip().strip("`'\"*.:,; ").casefold()

    def ends_word(line: str, name: str) -> bool:
        return len(line) == len(name) or not (line[len(name)].isalnum() or line[len(name)] in "_-")

    wanted = [norm(k) for k in keys]
    lines = [norm(x) for x in text.splitlines() if norm(x)]
    if not lines:
        return None
    if lines[0] in wanted:
        return wanted.index(lines[0])
    starts = [i for i, k in enumerate(wanted) if lines[0].startswith(k) and ends_word(lines[0], k)]
    if starts:
        return max(starts, key=lambda i: len(wanted[i]))
    words = set(re.findall(r"[\w-]+", text.casefold()))
    inside = [i for i, k in enumerate(wanted) if k in words]
    return inside[0] if len(inside) == 1 else None


def answer(q: dict, probs: list[float], keys: list[str]) -> dict:
    rounded = [round(p, 4) for p in probs]
    if q["type"] == "noul":
        return {"type": "noul", "noul": rounded[0]}
    i = max(range(len(probs)), key=probs.__getitem__)
    table = dict(zip(keys, rounded, strict=True))
    if q["type"] == "choice":
        return {"type": "choice", "choice": keys[i], "confidence": rounded[i], "probabilities": table}
    return {
        "type": "score",
        "score": round(sum(level * p for level, p in enumerate(probs)), 4),
        "confidence": rounded[i],
        "legend": {str(level): text for level, text in enumerate(q["criteria"])},
        "probabilities": table,
    }
