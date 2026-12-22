"""Generator families, discovered automatically.

Each module ``gNN_<name>.py`` in this package defines ``GENERATOR = <Generator subclass>()``.
Nothing else needs editing to register a family, so parallel agents never touch a shared file.
"""

from __future__ import annotations

import importlib
import pkgutil
from functools import cache

from s1bench.gens.base import FamilySpec, Generator, Rendered

__all__ = ["FamilySpec", "Generator", "Rendered", "get_generator", "registry"]


@cache
def registry() -> dict[str, Generator]:
    """Family name -> generator, for every module in this package that defines ``GENERATOR``."""
    found: dict[str, Generator] = {}
    for module_info in pkgutil.iter_modules(__path__):
        if module_info.name in {"base"} or module_info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{module_info.name}")
        generator = getattr(module, "GENERATOR", None)
        if generator is None:
            continue
        name = generator.spec.name
        if name in found:
            raise ValueError(f"two generator modules register family {name!r}")
        found[name] = generator
    return dict(sorted(found.items(), key=lambda item: item[1].spec.code))


def get_generator(name_or_code: str) -> Generator:
    """Look a family up by name ("route_opt") or code ("G04", case-insensitive)."""
    families = registry()
    if name_or_code in families:
        return families[name_or_code]
    for generator in families.values():
        if generator.spec.code.lower() == name_or_code.lower():
            return generator
    raise KeyError(f"no generator family {name_or_code!r}; known: {', '.join(families)}")
