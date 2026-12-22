"""Shared helpers for the G28-G47 families.

Not a family: the registry skips modules whose name starts with ``_``. Nothing here computes a
gold answer; the helpers only place options, build distractors and format text.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from typing import Any

from s1bench.gens.base import balanced_slot

LETTER_SETS = ("ABCDEFGHJK", "PQRSTUVWXY", "KLMNOPQRST", "FGHJKLMNPQ", "MNPQRSTUVW")

PEOPLE = [
    "Amélie", "Bastien", "Camille", "Damien", "Élodie", "Fabrice", "Gaëlle", "Hugo", "Inès", "Jérôme",
    "Karine", "Loïc", "Maude", "Nathan", "Océane", "Pascal", "Quentin", "Rosalie", "Simon", "Tania",
    "Ulysse", "Valérie", "William", "Xavier", "Yasmine", "Zacharie", "Anouk", "Bruno", "Clara", "Denis",
    "Esther", "Florent", "Gisèle", "Henri", "Irène", "Jacob", "Léonie", "Marius", "Noémie", "Olivier",
]  # fmt: skip
TOWNS = [
    "Rimouski", "Lévis", "Drummondville", "Granby", "Victoriaville", "Joliette", "Shawinigan", "Magog",
    "Alma", "Baie-Comeau", "Val-d'Or", "Matane", "Montmagny", "La Tuque", "Gaspé", "Roberval", "Sept-Îles",
    "Saguenay", "Sherbrooke", "Trois-Rivières", "Terrebonne", "Repentigny", "Chambly", "Mirabel",
]  # fmt: skip


def target_rank(family: str, index: int, n: int, salt: str = "pos") -> int:
    """Balanced target for the gold's position among ``n`` sorted option ids."""
    return balanced_slot(family, index, 60, salt=salt) % n


def letter_ids(rng: random.Random, n: int) -> list[str]:
    """``n`` opaque capital-letter option ids, already in sorted order."""
    return list(rng.choice(LETTER_SETS)[:n])


def place(
    rng: random.Random, gold: Any, others: Sequence[Any], ids: Sequence[str], rank: int
) -> dict[str, Any]:
    """Option id -> value, with ``gold`` at sorted position ``rank`` and the others shuffled."""
    values = list(others)
    rng.shuffle(values)
    values.insert(rank, gold)
    return dict(zip(sorted(ids), values, strict=True))


def numeric_options(
    rng: random.Random,
    gold: int,
    baits: Iterable[int],
    n: int,
    *,
    lo: int = 0,
    hi: int | None = None,
    step: int = 1,
) -> list[int]:
    """``n - 1`` distinct wrong values: the baits first (naive answers), then near misses of the gold."""
    out: list[int] = []
    top = gold + 1000 * step if hi is None else hi
    for value in baits:
        if value != gold and lo <= value <= top and value not in out:
            out.append(value)
    out = out[: n - 1]
    deltas = [step, -step, 2 * step, -2 * step, 3 * step, 5 * step, -3 * step, 10 * step, 4 * step, 6 * step]
    rng.shuffle(deltas)
    for delta in [*deltas, *range(7 * step, 40 * step, step)]:
        if len(out) == n - 1:
            break
        value = gold + delta
        if lo <= value <= top and value != gold and value not in out:
            out.append(value)
    return out


def md_table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def control_fields(fired: Sequence[str], shapes: Sequence[str]) -> tuple[list[str], bool, list[str]]:
    """``(traps, control, tags)``: a control lists no trap and tags the trap shapes it imitates."""
    traps = list(fired)
    control = not traps
    return traps, control, ([f"shape:{s}" for s in shapes] if control else [])


def clock(minutes: int) -> str:
    """Minutes after midnight as ``HH:MM`` (24-hour)."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"
