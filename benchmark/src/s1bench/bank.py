"""Loading and writing case files, and freezing suites.

Case files are JSONL under ``cases/`` (one case per line). A suite is a frozen manifest of
``(id, hash, file)`` under ``suites/<name>.json``; runs pin to it.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from s1bench.canon import read_json, read_jsonl, sha256_hex, write_json, write_jsonl
from s1bench.schema import Case, SuiteEntry, SuiteManifest

REPO_ROOT = Path(__file__).resolve().parents[2]
CASES_DIR = REPO_ROOT / "cases"
SUITES_DIR = REPO_ROOT / "suites"


@dataclass(frozen=True)
class LoadError:
    file: str
    line: int
    message: str


def iter_case_files(paths: Iterable[str | Path]) -> list[Path]:
    """Expand files and directories into a sorted list of ``*.jsonl`` files.

    Directories are searched recursively; ``_dropped`` directories are skipped unless named
    explicitly.
    """
    found: set[Path] = set()
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            for candidate in path.rglob("*.jsonl"):
                if "_dropped" in candidate.relative_to(path).parts:
                    continue
                found.add(candidate)
        elif path.suffix == ".jsonl":
            found.add(path)
        else:
            raise FileNotFoundError(f"not a .jsonl file or directory: {path}")
    return sorted(found)


def load_case_file(path: str | Path) -> tuple[list[Case], list[LoadError]]:
    """Parse one JSONL file strictly. Bad lines become :class:`LoadError`, good lines cases."""
    cases: list[Case] = []
    errors: list[LoadError] = []
    path = Path(path)
    try:
        for line, value in read_jsonl(path):
            try:
                cases.append(Case.model_validate(value))
            except ValidationError as exc:
                first = exc.errors()[0]
                where = ".".join(str(p) for p in first.get("loc", ()))
                errors.append(
                    LoadError(str(path), line, f"{where}: {first['msg']}" if where else first["msg"])
                )
    except ValueError as exc:  # duplicate keys, NaN, malformed JSON
        errors.append(LoadError(str(path), -1, str(exc)))
    return cases, errors


def load_cases(paths: Iterable[str | Path]) -> tuple[list[Case], list[LoadError]]:
    """Load every case under ``paths``. Duplicate ids across files are reported as errors."""
    cases: list[Case] = []
    errors: list[LoadError] = []
    seen: dict[str, str] = {}
    for file in iter_case_files(paths):
        file_cases, file_errors = load_case_file(file)
        errors.extend(file_errors)
        for case in file_cases:
            if case.id in seen:
                errors.append(
                    LoadError(str(file), -1, f"duplicate case id {case.id} (also in {seen[case.id]})")
                )
                continue
            seen[case.id] = str(file)
            cases.append(case)
    return cases, errors


def load_cases_or_raise(paths: Iterable[str | Path]) -> list[Case]:
    cases, errors = load_cases(paths)
    if errors:
        shown = "\n".join(f"{e.file}:{e.line}: {e.message}" for e in errors[:20])
        raise ValueError(f"{len(errors)} case load errors:\n{shown}")
    return cases


def write_cases(path: str | Path, cases: Iterable[Case]) -> int:
    """Atomically replace ``path`` with the given cases, one per line."""
    return write_jsonl(path, (case.to_json_dict() for case in cases))


def case_file_index(paths: Iterable[str | Path]) -> dict[str, tuple[Case, str]]:
    """Map case id -> (case, file relative to the repo root when possible)."""
    index: dict[str, tuple[Case, str]] = {}
    for file in iter_case_files(paths):
        file_cases, file_errors = load_case_file(file)
        if file_errors:
            first = file_errors[0]
            raise ValueError(f"{first.file}:{first.line}: {first.message}")
        rel = _relative(file)
        for case in file_cases:
            index[case.id] = (case, rel)
    return index


def _relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def suite_fingerprint(entries: Sequence[SuiteEntry]) -> str:
    lines = "\n".join(f"{e.id} {e.hash}" for e in sorted(entries, key=lambda e: e.id))
    return "sha256:" + sha256_hex(lines.encode("utf-8"))


def freeze_suite(
    name: str,
    sources: Iterable[str | Path],
    *,
    description: str = "",
    where: Callable[[Case], bool] | None = None,
    out_dir: str | Path = SUITES_DIR,
) -> SuiteManifest:
    """Freeze the cases under ``sources`` (optionally filtered) into ``suites/<name>.json``."""
    index = case_file_index(sources)
    entries = [
        SuiteEntry(id=case.id, hash=case.hash, file=file)
        for case, file in sorted(index.values(), key=lambda pair: pair[0].id)
        if where is None or where(case)
    ]
    manifest = SuiteManifest(
        name=name,
        created=dt.date.today().isoformat(),
        description=description,
        entries=entries,
        fingerprint=suite_fingerprint(entries),
    )
    write_json(Path(out_dir) / f"{name}.json", manifest.model_dump(mode="json"))
    return manifest


def load_suite(name_or_path: str | Path) -> SuiteManifest:
    path = Path(name_or_path)
    if not path.suffix:
        path = SUITES_DIR / f"{name_or_path}.json"
    manifest = SuiteManifest.model_validate(read_json(path))
    if manifest.fingerprint != suite_fingerprint(manifest.entries):
        raise ValueError(f"suite {manifest.name}: fingerprint does not match its entries")
    return manifest


def resolve_suite_cases(manifest: SuiteManifest) -> tuple[dict[str, Case], dict[str, str]]:
    """Load the cases a suite names.

    Returns ``(cases, stale)``: ``cases`` maps id -> current case for entries whose hash still
    matches; ``stale`` maps id -> reason for entries whose case changed or disappeared. Stale
    entries are recorded as ``stale_case`` by the runner and never sent.
    """
    files = sorted({entry.file for entry in manifest.entries})
    current: dict[str, Case] = {}
    for file in files:
        path = Path(file) if Path(file).is_absolute() else REPO_ROOT / file
        if not path.exists():
            continue
        file_cases, file_errors = load_case_file(path)
        if file_errors:
            first = file_errors[0]
            raise ValueError(f"{first.file}:{first.line}: {first.message}")
        for case in file_cases:
            current[case.id] = case
    cases: dict[str, Case] = {}
    stale: dict[str, str] = {}
    for entry in manifest.entries:
        case = current.get(entry.id)
        if case is None:
            stale[entry.id] = "missing"
        elif case.hash != entry.hash:
            stale[entry.id] = f"hash changed ({entry.hash} -> {case.hash})"
        else:
            cases[entry.id] = case
    return cases, stale
