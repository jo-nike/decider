"""Base class for procedural generator families.

A family samples a **structured world** (plain JSON data), computes the gold answers from that
world with :meth:`Generator.solve`, and renders the world into a SystemOne request with
:meth:`Generator.render`, once per regime. The gold never comes from the rendered text, so an
independent re-implementation of ``solve`` written from ``specs/families/<name>.md`` can audit it.

Determinism: every random draw comes from an ``rng`` seeded from (family, seed, index[, regime]),
so the same seed always gives byte-identical cases.

Each world becomes one metamorphic group ``gen.<name>.s<seed>.<index>``. The first regime in
``regimes_for(world)`` is the base; every later rendering is a variant with a ``same`` relation
on every question, which is how the fair-minus-stress dividend is measured.
"""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

from s1bench.schema import Answer, Case, Domain, Format, Regime, TargetFamily, build_case


def balanced_slot(family: str, index: int, k: int, salt: str = "") -> int:
    """Slot ``0..k-1`` for world ``index``: each block of ``k`` consecutive indices gets every slot
    exactly once, in a pseudo-random order per block.

    Balance labels with this instead of ``index % k``. Plain moduli line up with each other (a
    ``% 6`` truth cycle and a ``% 8`` scenario cycle share every even index) and with index parity,
    which index-based samplers such as ``bench gen-sample`` see. Give each balanced attribute its
    own ``salt`` so the attributes stay independent of each other.
    """
    if k < 1:
        raise ValueError(f"k must be at least 1, got {k}")
    block, position = divmod(index, k)
    order = list(range(k))
    random.Random(f"{family}:{salt}:{block}").shuffle(order)
    return order[position]


@dataclass(frozen=True)
class FamilySpec:
    code: str  # taxonomy code, "G04"
    name: str  # short name, "route_opt"; used in case ids and the module name gNN_<name>.py
    version: int  # bump whenever rendering or gold logic changes
    domain: Domain
    title: str
    skills: tuple[str, ...] = ()
    regimes: tuple[Regime, ...] = ("fair", "stress")  # renderings per world; the first is the base
    default_count: int = 150  # cases (not worlds) `bench gen` emits by default

    @property
    def category(self) -> str:
        return f"{self.code}_{self.name}"


@dataclass
class Rendered:
    """One rendering of a world. ``request`` must ask exactly the questions ``solve`` answers."""

    request: dict[str, Any]
    format: Format
    difficulty: int  # 1 surface match .. 5 careful expert read (see docs/AUTHORING_GUIDE.md)
    traps: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)  # added to the family's skills
    control: bool = False  # no trap fires; the plain reading is right
    tags: list[str] = field(default_factory=list)
    constraints: list[dict[str, Any]] = field(default_factory=list)
    targets: list[TargetFamily] = field(default_factory=lambda: ["clef", "jev"])
    lang: str = "en"


class Generator(ABC):
    spec: ClassVar[FamilySpec]

    @abstractmethod
    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        """Sample one structured world (JSON-serialisable). All randomness must come from ``rng``.

        ``index`` lets a family cycle target labels (noul truth, the gold's sorted option position,
        the score level) so label balance holds by construction: use :func:`balanced_slot`, not
        ``index % k``.
        """

    @abstractmethod
    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        """Gold answer per question id, computed from the world alone."""

    @abstractmethod
    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        """Render the world for one regime. Must not change any answer ``solve`` returns."""

    def regimes_for(self, world: dict[str, Any]) -> tuple[Regime, ...]:
        """Regimes to emit for this world; override when a world only makes sense in one."""
        return self.spec.regimes

    def tolerances(self, world: dict[str, Any]) -> dict[str, int]:
        """Score tolerance (in levels) per question id; default exact."""
        return {}

    def explain(self, world: dict[str, Any]) -> str | None:
        """One-line rationale naming the decisive fact (stored in provenance)."""
        return None

    # ---------------------------------------------------------------------------------------

    def group_id(self, seed: int, index: int) -> str:
        return f"gen.{self.spec.name}.s{seed}.{index:04d}"

    def world_rng(self, seed: int, index: int) -> random.Random:
        return random.Random(f"{self.spec.name}:{seed}:{index}")

    def render_rng(self, seed: int, index: int, regime: str) -> random.Random:
        return random.Random(f"{self.spec.name}:{seed}:{index}:{regime}")

    def cases_for_world(self, seed: int, index: int) -> list[Case]:
        """All renderings of world ``index`` under ``seed``, base first."""
        spec = self.spec
        world = self.sample_world(self.world_rng(seed, index), index)
        gold = self.solve(world)
        tolerances = self.tolerances(world)
        group = self.group_id(seed, index)
        regimes = self.regimes_for(world)
        cases: list[Case] = []
        for position, regime in enumerate(regimes):
            rendered = self.render(world, regime, self.render_rng(seed, index, regime))
            asked = list(rendered.request["questions"])
            if set(asked) != set(gold):
                raise ValueError(f"{spec.name}: render asks {asked} but solve answers {list(gold)}")
            if position == 0:
                metamorphic: dict[str, Any] = {"group": group, "role": "base"}
            else:
                metamorphic = {
                    "group": group,
                    "role": "variant",
                    "base": f"{group}.{regimes[0]}",
                    "transform": f"{regimes[0]}_to_{regime}",
                    "relations": [{"q": "*", "type": "same"}],
                }
            gold_entries: dict[str, Any] = {
                qid: ({"answer": answer, "tolerance": tolerances[qid]} if qid in tolerances else answer)
                for qid, answer in gold.items()
            }
            cases.append(
                build_case(
                    id=f"{group}.{regime}",
                    request=rendered.request,
                    gold=gold_entries,
                    regime=regime,
                    meta={
                        "domain": spec.domain,
                        "category": spec.category,
                        "skills": sorted(set(spec.skills) | set(rendered.skills)),
                        "traps": rendered.traps,
                        "difficulty": rendered.difficulty,
                        "format": rendered.format,
                        "lang": rendered.lang,
                        "targets": rendered.targets,
                        "control": rendered.control,
                        "tags": rendered.tags,
                    },
                    provenance={
                        "source": "generated",
                        "generator": f"{spec.name}@{spec.version}",
                        "seed": seed,
                        "world": world,
                        "rationale": self.explain(world),
                    },
                    constraints=rendered.constraints,
                    metamorphic=metamorphic,
                )
            )
        return cases

    def generate(self, seed: int, count: int | None = None, start: int = 0) -> list[Case]:
        """Emit at least ``count`` cases (whole worlds; may overshoot by one world's variants)."""
        target = self.spec.default_count if count is None else count
        cases: list[Case] = []
        index = start
        while len(cases) < target:
            cases.extend(self.cases_for_world(seed, index))
            index += 1
        return cases
