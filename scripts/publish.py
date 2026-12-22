#!/usr/bin/env python3
"""Checks this repository for things that must stay private, and pushes main to GitHub if it finds none.

    scripts/publish.py              check every commit on main
    scripts/publish.py --files      check the files as they are now, before committing them
    scripts/publish.py --publish    check every commit on main, ask, then push exactly what was checked

The whole history is checked each time, because all of it is public. The clone has no GitHub remote on
purpose: this script is the only way there.

What to look for is private itself, so it is kept outside the repository, in ~/.config/decider (or the folder
in DECIDER_PRIVATE). Without it the script refuses to run:

    publish.toml       github, author_name, author_email, private_cases (a folder), pictures (a folder)
    forbidden.txt      one per line, any letter case; "re:" starts a regular expression, "#" a comment
    addresses_ok.txt   sha256sum lines of files whose invented private network addresses are fine
    gitleaks.toml      optional: settings for gitleaks

Standard library only, plus gitleaks, which is downloaded once and checked against a fixed checksum.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

GITLEAKS = "8.30.1"
GITLEAKS_SHA256 = "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"
GITLEAKS_URL = (
    f"https://github.com/gitleaks/gitleaks/releases/download/v{GITLEAKS}/gitleaks_{GITLEAKS}_linux_x64.tar.gz"
)

RUN = 8  # words in a row that no public file may share with a handwritten case
SHORT = 40  # characters: a smaller private state ("", "yes") says nothing about where it came from
MAX_BYTES = 5_000_000
PRIVATE_FOLDERS = ("authored", "twins", "gen", "probes")
IN_BASE64 = re.compile(r"(?:iVBORw0KGgo|/9j/|R0lGOD|UklGR)[A-Za-z0-9+/=]{2000,}")
ADDRESS = re.compile(
    r"(?<![\d.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))"
    r"\.\d{1,3}\.\d{1,3}(?![\d.]*\d)|(?<![\w:])f[cd][0-9a-f]{2}:[0-9a-f:]+",
    re.I,
)
WORD = re.compile(r"\w+")


class Refused(SystemExit):
    """The check cannot be done. Never treated as "nothing found"."""

    def __init__(self, why: str):
        super().__init__(f"refused: {why}")


# ---- what must stay private ----


@dataclass
class Private:
    github: str
    author: tuple[str, str]
    forbidden: list[re.Pattern]
    addresses_ok: set[str]
    pictures: set[str]  # sha256 of each picture that may be published
    contents: dict[str, str] = field(default_factory=dict)  # sha256 of a request or state -> its case
    texts: dict[tuple, list[tuple[tuple, str]]] = field(
        default_factory=dict
    )  # first words -> all words, case
    runs: dict[tuple, str] = field(default_factory=dict)  # 8 words of a handwritten case -> the case
    gitleaks_config: Path | None = None

    @classmethod
    def read(cls, folder: Path) -> Private:
        try:
            settings = tomllib.loads((folder / "publish.toml").read_text())
            words = (folder / "forbidden.txt").read_text().splitlines()
            addresses = (folder / "addresses_ok.txt").read_text().splitlines()
            github, name, email = (settings[k] for k in ("github", "author_name", "author_email"))
            cases, pictures = (Path(settings[k]).expanduser() for k in ("private_cases", "pictures"))
        except (OSError, KeyError, tomllib.TOMLDecodeError) as e:
            raise Refused(f"the private settings are incomplete: {e!r}") from None
        words = [w.strip() for w in words if w.strip() and not w.startswith("#")]
        if not words:
            raise Refused("forbidden.txt is empty")
        out = cls(
            github=github,
            author=(name, email),
            forbidden=[re.compile(w[3:] if w.startswith("re:") else re.escape(w), re.I) for w in words],
            addresses_ok={line.split()[0] for line in addresses if line.strip()},
            pictures={sha256(p.read_bytes()) for p in pictures.glob("*") if p.is_file()},
        )
        if not out.pictures:
            raise Refused(f"no pictures in {pictures}")
        for kind in PRIVATE_FOLDERS:
            files = sorted((cases / kind).rglob("*.jsonl"))
            lines = [line for f in files for line in f.read_text().splitlines() if line.strip()]
            if not lines:
                raise Refused(f"no private cases in {cases / kind}")
            for line in lines:
                out.add_case(json.loads(line), handwritten=kind == "authored")
        config = folder / "gitleaks.toml"
        out.gitleaks_config = config if config.exists() else None
        return out

    def add_case(self, case: dict, handwritten: bool) -> None:
        request, name = case["request"], case["id"]
        for value in (request, request["state"]):
            text = canonical(value)
            if len(text) >= SHORT:
                self.contents[sha256(text.encode())] = name
        state = tuple(words_of(request["state"]))
        if len(state) >= 2 * RUN:
            self.texts.setdefault(state[:RUN], []).append((state, name))
        if handwritten:
            for text in strings_in(case):
                self.runs.update(dict.fromkeys(runs_of(words_of(text)), name))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value) -> str:
    """The same text for the same content, whatever the order of its keys."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def words_of(value) -> list[str]:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return WORD.findall(text.lower())


def runs_of(words: list[str]) -> Iterator[tuple]:
    return (tuple(words[i : i + RUN]) for i in range(len(words) - RUN + 1))


def strings_in(value) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from strings_in(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings_in(v)


# ---- looking at one file ----


def problems(data: bytes, private: Private, depth: int = 0) -> Iterator[str]:
    """Everything in one file that must not be public, in a few words each. ``data`` is all there is to go by:
    names and folders prove nothing."""
    if sha256(data) in private.pictures:
        return
    if data.startswith(b"\x1f\x8b"):
        if depth:
            yield "a compressed file inside a compressed file"
            return
        try:
            inner = gzip.decompress(data)
        except (OSError, EOFError):
            yield "a damaged gzip file"
            return
        yield from problems(inner, private, depth + 1)
        return
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = "\0"
    if "\0" in text:
        yield "a picture or other binary file that is not one of the drawn pictures"
        return
    yield from text_problems(text, private, sha256(data) in private.addresses_ok)


def text_problems(text: str, private: Private, addresses_ok: bool = False) -> Iterator[str]:
    parsed = parse(text)
    pieces = [text, *(s for value in parsed for s in all_strings(value))]
    for pattern in private.forbidden:
        if any(pattern.search(piece) for piece in pieces):
            yield f"the forbidden word {pattern.pattern!r}"
    if not addresses_ok and (found := next((m for piece in pieces for m in ADDRESS.findall(piece)), None)):
        yield f"the private network address {found}"
    if any(IN_BASE64.search(piece) for piece in pieces):
        yield "a picture written as text"
    named = {case for value in parsed for case in private_contents(value, private)}
    shared = set()
    for piece in pieces:
        words = words_of(piece)
        for i, run in enumerate(runs_of(words)):
            if run in private.runs:
                shared.add(private.runs[run])
            for whole, case in private.texts.get(run, ()):
                if tuple(words[i : i + len(whole)]) == whole:
                    named.add(case)
    yield from (f"the content of private case {case}" for case in sorted(named)[:5])
    yield from (f"{RUN} words in a row from handwritten case {case}" for case in sorted(shared - named)[:5])


def parse(text: str) -> list:
    """The JSON values of a file: a whole document or one per line. Nothing for other text."""
    if not text.lstrip().startswith(("{", "[")):
        return []
    try:
        return [json.loads(text)]
    except (ValueError, RecursionError):
        pass
    out = []
    for line in text.splitlines():
        try:
            if line.lstrip().startswith(("{", "[")):
                out.append(json.loads(line))
        except (ValueError, RecursionError):
            continue
    return out


def all_strings(value) -> Iterator[str]:
    """Every string in a JSON value, also in JSON that is itself written inside a string."""
    for s in strings_in(value):
        yield s
        for inner in parse(s):
            yield from all_strings(inner)


def private_contents(value, private: Private) -> Iterator[str]:
    """The private cases whose request or state is in this JSON value, at any depth."""

    def visit(node) -> Iterator[str]:
        if isinstance(node, str):
            for inner in parse(node):
                yield from visit(inner)
        elif isinstance(node, dict):
            for child in node.values():
                yield from visit(child)
        elif isinstance(node, list):
            for child in node:
                yield from visit(child)
        text = canonical(node)
        if len(text) >= SHORT and (case := private.contents.get(sha256(text.encode()))):
            yield case

    yield from visit(value)


# ---- the repository ----


def git(*args: str, root: Path) -> bytes:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if done.returncode:
        raise Refused(f"git {args[0]} failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def files_now(root: Path) -> Iterator[tuple[str, bytes]]:
    for name in git("ls-files", "-coz", "--exclude-standard", root=root).decode().split("\0"):
        path = root / name
        if name and path.is_symlink():
            yield name, os.readlink(path).encode()
        elif name and path.is_file():
            yield name, path.read_bytes()


def files_ever(root: Path, tip: str) -> Iterator[tuple[str, bytes]]:
    """Every version of every file in the history of ``tip``, each content once."""
    seen = set()
    for commit in git("rev-list", "--reverse", tip, root=root).decode().split():
        listing = git("ls-tree", "-rz", "--full-tree", commit, root=root).decode(errors="replace")
        for entry in filter(None, listing.split("\0")):
            meta, name = entry.split("\t", 1)
            _, kind, blob = meta.split()
            if (blob, name) in seen:
                continue
            seen.add((blob, name))
            where = f"{commit[:7]}:{name}"
            yield where, git("cat-file", "blob", blob, root=root) if kind == "blob" else b"\0submodule"


def commit_problems(root: Path, tip: str, private: Private) -> Iterator[tuple[str, str]]:
    form = "%H%x00%an%x00%ae%x00%cn%x00%ce%x00%B%x01"
    for record in git("log", f"--format={form}", tip, root=root).decode(errors="replace").split("\x01"):
        if not record.strip():
            continue
        commit, name, email, by_name, by_email, message = record.strip("\n").split("\0")
        for role, who in (("author", (name, email)), ("committer", (by_name, by_email))):
            if who != private.author:
                yield commit[:7], f"the {role} is {who[0]} <{who[1]}>"
        for problem in text_problems(message, private):
            yield f"{commit[:7]} (message)", problem


def check(files: Iterable[tuple[str, bytes]], private: Private) -> Iterator[tuple[str, str]]:
    """Problems in names and contents, and what gitleaks finds in all of it, unpacked."""
    known: dict[str, list[str]] = {}
    with tempfile.TemporaryDirectory(prefix="leakcheck-") as tmp:
        names = {}
        for where, data in files:
            name = where.split(":", 1)[-1]
            for pattern in private.forbidden:
                if pattern.search(name):
                    yield where, f"the forbidden word {pattern.pattern!r} in its name"
            if len(data) > MAX_BYTES:
                yield where, f"unexpectedly large: {len(data) / 1e6:.1f} MB"
            digest = sha256(data)
            if digest not in known:
                known[digest] = list(problems(data, private))
                copy = Path(tmp) / f"{len(names):06}{Path(name).suffix.removesuffix('.gz')}"
                names[copy.name] = where
                copy.write_bytes(unpacked(data))
            yield from ((where, problem) for problem in known[digest])
        if not names:
            raise Refused("there are no files to check")
        yield from secrets_in(Path(tmp), names, private.gitleaks_config)


def unpacked(data: bytes) -> bytes:
    try:
        return gzip.decompress(data) if data.startswith(b"\x1f\x8b") else data
    except (OSError, EOFError):
        return data


def secrets_in(folder: Path, names: dict[str, str], config: Path | None) -> Iterator[tuple[str, str]]:
    report = folder / "report.json"
    command = [str(gitleaks()), "dir", str(folder), "--no-banner", "--redact", "--exit-code", "0"]
    command += ["--ignore-gitleaks-allow"]  # a comment in a file must not switch the check off
    command += ["--report-format", "json", "--report-path", str(report)]
    done = subprocess.run(
        command + (["--config", str(config)] if config else []), capture_output=True, text=True
    )
    if done.returncode or not report.exists():
        raise Refused(f"gitleaks failed: {done.stderr[-500:]}")
    for hit in json.loads(report.read_text() or "[]"):
        where = names.get(Path(hit["File"]).name, hit["File"])
        yield where, f"what looks like a key or password ({hit['RuleID']}, line {hit['StartLine']})"


def gitleaks() -> Path:
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "decider"
    program = cache / f"gitleaks-{GITLEAKS}"
    if not program.exists():
        with urllib.request.urlopen(GITLEAKS_URL, timeout=120) as reply:
            archive = reply.read()
        if sha256(archive) != GITLEAKS_SHA256:
            raise Refused("the downloaded gitleaks does not have the expected checksum")
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            member = tar.extractfile("gitleaks")
            assert member
            cache.mkdir(parents=True, exist_ok=True)
            part = program.with_suffix(".part")
            part.write_bytes(member.read())
        part.chmod(0o755)
        part.rename(program)
    return program


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--files", action="store_true", help="check the files as they are now, not the commits")
    mode.add_argument("--publish", action="store_true", help="push main to GitHub if the check finds nothing")
    args = parser.parse_args(argv)

    folder = os.environ.get("DECIDER_PRIVATE") or Path.home() / ".config" / "decider"
    private = Private.read(Path(folder))
    if args.files:
        found = list(check(files_now(root), private))
        what = "the files as they are now"
    else:
        tip = git("rev-parse", "--verify", "refs/heads/main", root=root).decode().strip()
        found = [*commit_problems(root, tip, private), *check(files_ever(root, tip), private)]
        what = f"main up to {tip[:7]}"
    for where, problem in dict.fromkeys(found):
        print(f"{where}: {problem}")
    if found:
        print(f"\n{len(set(found))} problems in {what}. Nothing was pushed.")
        if not args.files:
            print("The history is public too: repair the commits themselves, a new commit does not help.")
        return 1
    print(f"Nothing private found in {what}.")
    if args.publish:
        if (
            input(f"Push {tip[:7]} to {private.github} as main, for everyone to see? Type 'publish': ")
            != "publish"
        ):
            print("Nothing was pushed.")
            return 1
        # the checked commit, not whatever main is by now; never forced
        git("push", private.github, f"{tip}:refs/heads/main", root=root)
        print("Published.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
