"""G44 `config_layers`: what is the effective value of a setting after layered overrides?

A world is a service with 3-4 configuration layers (each a nested map with a priority number), a
merge policy (higher priority wins, maps merge key by key, lists are replaced whole, ``null``
removes a key) and one dotted key path. The gold is the effective value of the key (choice
``value``, with a "not set" option) and whether it equals a stated value or is set at all (noul
``claim``). The full specification is ``specs/families/config_layers.md``.

Fair renderings list the layers in the order they apply; stress renderings list them in file
order with their priority numbers.
"""

from __future__ import annotations

import copy
import json
import random
from typing import Any

from s1bench.gens._common import control_fields, letter_ids, place, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = (
    "lowest_priority_wins",
    "lists_combined",
    "null_ignored",
    "maps_replaced_whole",
    "file_order_applied",
)
UNSET = "<unset>"
LAYER_NAMES = ["defaults", "environment", "region", "tenant", "instance", "hotfix"]
SERVICES = [
    "quai-gateway",
    "boreal-mailer",
    "castor-queue",
    "harfang-search",
    "sapin-billing",
    "outarde-sync",
]
SCHEMA: dict[str, dict[str, list[Any]]] = {
    "db": {"host": ["db-a.internal.test", "db-b.internal.test", "db-c.internal.test"], "pool_size": [5, 10, 20, 40], "ssl": [True, False], "replicas": [["r1"], ["r1", "r2"], ["r3"], ["r2", "r4"]]},
    "cache": {"ttl_seconds": [30, 60, 300, 900], "backend": ["memory", "redis", "disk"], "enabled": [True, False]},
    "http": {"port": [8080, 8443, 9000], "timeout_ms": [500, 1500, 3000, 10000], "allowed_origins": [["app.example"], ["app.example", "admin.example"], ["partner.example"]]},
    "logging": {"level": ["debug", "info", "warn", "error"], "sinks": [["stdout"], ["stdout", "file"], ["syslog"]], "sample_rate": [1, 10, 100]},
    "retry": {"max_attempts": [1, 3, 5, 8], "backoff_ms": [100, 250, 1000], "jitter": [True, False]},
}  # fmt: skip
RULES = (
    "Layers apply from the lowest priority number to the highest; a layer with a higher number overrides "
    "the result so far. Maps (objects) are merged key by key, at every depth, so keys a layer does not "
    "mention keep their earlier value. A list is replaced as a whole, never combined with an earlier "
    "list. A value of null removes that key, and everything under it, from the result so far; a later "
    "layer may set it again."
)


def merge(base: dict[str, Any], layer: dict[str, Any], mode: str = "") -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in layer.items():
        if value is None:
            if mode != "null_ignored":
                out.pop(key, None)
        elif isinstance(value, dict) and isinstance(out.get(key), dict) and mode != "maps_replaced_whole":
            out[key] = merge(out[key], value, mode)
        elif isinstance(value, list) and isinstance(out.get(key), list) and mode == "lists_combined":
            out[key] = out[key] + [v for v in value if v not in out[key]]
        elif isinstance(value, dict):
            out[key] = merge({}, value, mode)
        else:
            out[key] = copy.deepcopy(value)
    return out


def effective(world: dict[str, Any], mode: str = "") -> Any:
    """Effective value at the asked key path (``UNSET`` when absent)."""
    layers = world["layers"]
    if mode == "lowest_priority_wins":
        layers = sorted(layers, key=lambda layer: -layer["priority"])
    elif mode != "file_order_applied":
        layers = sorted(layers, key=lambda layer: layer["priority"])
    result: dict[str, Any] = {}
    for layer in layers:
        result = merge(result, layer["config"], mode)
    node: Any = result
    for part in world["key"].split("."):
        if not isinstance(node, dict) or part not in node:
            return UNSET
        node = node[part]
    return node


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    value = effective(world, mode)
    out: dict[str, Any] = {}
    if "value" in world["ask"]:
        out["value"] = value
    if "claim" in world["ask"]:
        out["claim"] = value == world["claimed"]
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    modes = TRAPS[:4] if regime == "fair" else TRAPS  # fair lists the layers in the order they apply
    return [t for t in modes if _answers(world, t) != truth]


def show(value: Any) -> str:
    return "not set" if value == UNSET else json.dumps(value, ensure_ascii=False)


class ConfigLayersGenerator(Generator):
    spec = FamilySpec(
        code="G44",
        name="config_layers",
        version=1,
        domain="ops_security",
        title="Layered configuration: effective value after overrides, merges and removals",
        skills=("override_precedence", "nested_merge", "null_removal"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        sections = rng.sample(sorted(SCHEMA), rng.choice([2, 3]))
        section = sections[0]
        leaf = rng.choice(sorted(SCHEMA[section]))
        n = rng.choice([3, 3, 4])
        names = sorted(rng.sample(LAYER_NAMES[1:], n - 1), key=LAYER_NAMES.index)
        priorities = sorted(rng.sample(range(10, 100, 10), n))
        layers = []
        for i, name in enumerate(["defaults", *names]):
            config: dict[str, Any] = {}
            for sec in sections:
                if i == 0 or rng.random() < 0.6:
                    keys = (
                        sorted(SCHEMA[sec]) if i == 0 else rng.sample(sorted(SCHEMA[sec]), rng.randint(1, 2))
                    )
                    config[sec] = {k: rng.choice(SCHEMA[sec][k]) for k in keys}
            if i > 0:
                roll = rng.random()
                if roll < 0.45:
                    config.setdefault(section, {})[leaf] = rng.choice(SCHEMA[section][leaf])
                elif roll < 0.6:
                    config.setdefault(section, {})[leaf] = None
                elif roll < 0.68:
                    config[section] = None
                elif roll < 0.85:
                    other = rng.choice([k for k in sorted(SCHEMA[section]) if k != leaf])
                    config[section] = {other: rng.choice(SCHEMA[section][other])}
            if config:
                layers.append({"name": name, "priority": priorities[i], "config": config})
        rng.shuffle(layers)
        return {"service": rng.choice(SERVICES), "layers": layers, "key": f"{section}.{leaf}"}

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_claim = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["value"], ["claim"], ["value", "claim"], ["value", "claim"])[
            balanced_slot(name, index, 4, salt="ask")
        ]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(5000):
            world = self._draw(rng)
            if len(world["layers"]) < 3:
                continue
            gold = effective(world)
            section, leaf = world["key"].split(".")
            naive = [effective(world, t) for t in TRAPS]
            wrong = [v for v in naive if v != gold]
            wrong += [v for v in SCHEMA[section][leaf] if v != gold]
            wrong += [UNSET] if gold != UNSET else []
            others: list[Any] = []
            for v in wrong:
                if v not in others and not isinstance(v, dict):
                    others.append(v)
            if isinstance(gold, dict) or len(others) < 2:
                continue
            others = others[:4] if UNSET in others[:4] or gold == UNSET else [*others[:3], UNSET]
            world["ask"] = ask
            world["claimed"] = world["value_options"] = None
            if "claim" in ask:
                world["claimed"] = (
                    gold if want_claim else others[0] if rng.random() < 0.7 else rng.choice(others)
                )
            if "value" in ask:
                ids = letter_ids(rng, len(others) + 1)
                world["value_options"] = place(rng, gold, others, ids, target_rank(name, index, len(ids)))
            if attempt < 3500 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        answers = _answers(world)
        if "value" in answers:
            answers["value"] = next(oid for oid, v in world["value_options"].items() if v == answers["value"])
        return answers

    def explain(self, world: dict[str, Any]) -> str | None:
        order = [layer["name"] for layer in sorted(world["layers"], key=lambda layer: layer["priority"])]
        fired = fired_traps(world, "stress")
        return f"apply order {' < '.join(order)}; {world['key']} = {show(effective(world))}" + (
            f"; stress traps: {', '.join(fired)}" if fired else ""
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        key = world["key"]
        questions: dict[str, Any] = {}
        if "value" in world["ask"]:
            questions["value"] = {
                "type": "choice",
                "instructions": f"What is the effective value of {key} after all layers are applied?",
                "criteria": {
                    oid: (f"{key} is not set" if v == UNSET else f"{key} = {show(v)}")
                    for oid, v in sorted(world["value_options"].items())
                },
            }
        if "claim" in world["ask"]:
            claimed = world["claimed"]
            questions["claim"] = {
                "type": "noul",
                "instructions": (
                    f"After all layers are applied, is {key} left without any value (not set)?"
                    if claimed == UNSET
                    else f"After all layers are applied, is the effective value of {key} exactly {show(claimed)}?"
                ),
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["value", "claim"]:
            return []
        return [
            {
                "kind": "implies",
                "a": {"q": "value", "is": oid},
                "b": {"q": "claim", "is": v == world["claimed"]},
            }
            for oid, v in sorted(world["value_options"].items())
        ]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        service = world["service"]
        fmt: Format
        state: Any
        if regime == "fair":
            ordered = sorted(world["layers"], key=lambda layer: layer["priority"])
            fmt = rng.choice(["json", "code"])
            if fmt == "json":
                state = {
                    "service": service,
                    "merge_policy": RULES,
                    "layers_in_apply_order": [
                        {
                            "applied": f"step {i + 1}",
                            "layer": layer["name"],
                            "priority": layer["priority"],
                            "config": layer["config"],
                        }
                        for i, layer in enumerate(ordered)
                    ],
                }
            else:
                blocks = [
                    f"# step {i + 1}: layer '{layer['name']}' (priority {layer['priority']})\n{json.dumps(layer['config'], ensure_ascii=False, indent=2)}"
                    for i, layer in enumerate(ordered)
                ]
                state = (
                    f"# {service}: configuration layers, already sorted in the order they apply\n# {RULES}\n\n"
                    + "\n\n".join(blocks)
                )
        else:
            layers = world["layers"]
            fmt = rng.choice(["json", "code", "mixed"])
            if fmt == "json":
                state = {
                    "service": service,
                    "merge_policy": RULES,
                    "layer_files": [
                        {
                            "file": f"{layer['name']}.json",
                            "priority": layer["priority"],
                            "config": layer["config"],
                        }
                        for layer in layers
                    ],
                }
            elif fmt == "code":
                blocks = [
                    f"# file {layer['name']}.json, priority {layer['priority']}\n{json.dumps(layer['config'], ensure_ascii=False, indent=2)}"
                    for layer in layers
                ]
                state = f"# {service}: configuration layer files\n# {RULES}\n\n" + "\n\n".join(blocks)
            else:
                blocks = [
                    f"{layer['name']}.json (priority {layer['priority']}): {json.dumps(layer['config'], ensure_ascii=False)}"
                    for layer in layers
                ]
                state = f"Configuration of {service}. {RULES}\n" + "\n".join(blocks)
        traps, control, tags = control_fields(fired_traps(world, regime), ["lowest_priority_wins"])
        difficulty = 2 + (regime == "stress") + (len(world["layers"]) >= 4) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )


GENERATOR = ConfigLayersGenerator()
