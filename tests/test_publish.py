"""The leak check, with a planted sample of everything it must catch. All private things here are invented."""

import base64
import gzip
import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import publish


@pytest.fixture(scope="module", autouse=True)
def gitleaks() -> None:
    """The leak check downloads a program for Linux on x64. A wrong checksum still fails."""
    try:
        subprocess.run([str(publish.gitleaks()), "version"], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError) as e:
        pytest.skip(f"gitleaks for Linux x64 cannot be downloaded or run here: {e!r}")


HANDWRITTEN = {
    "id": "hand.1",
    "request": {
        "state": "The ferry leaves at six unless the harbour master has raised the black cone.",
        "questions": {"sails": {"type": "noul", "instructions": "Will it sail with the cone raised?"}},
    },
    "provenance": {
        "rationale": "The black cone overrides the timetable, so the six o'clock ferry stays in port."
    },
}


def generated(kind: str) -> dict:
    state = {"kind": kind, "berths": [{"id": n, "depth_m": n * 1.5, "free": n % 2 == 0} for n in range(1, 9)]}
    question = {"type": "noul", "instructions": f"Is a berth of the {kind} harbour deep enough?"}
    return {"id": f"{kind}.1", "request": {"state": state, "questions": {"deep": question}}}


CASES = {"authored": HANDWRITTEN} | {kind: generated(kind) for kind in ("twins", "gen", "probes")}
DRAWN = b"\x89PNG\r\n\x1a\n" + bytes(range(200))
PHOTO = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 12
NETWORK = "10.20." + "30.40"  # in two pieces, or this very file would be caught
ME = ("Ada", "ada@users.example")


@pytest.fixture
def private(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "private"
    for kind, case in CASES.items():
        (folder / "cases" / kind).mkdir(parents=True)
        (folder / "cases" / kind / "a.jsonl").write_text(json.dumps(case) + "\n")
    (folder / "drawn").mkdir()
    (folder / "drawn" / "one.png").write_bytes(DRAWN)
    settings = {"github": tmp_path / "github.git", "author_name": ME[0], "author_email": ME[1],
                "private_cases": folder / "cases", "pictures": folder / "drawn"}  # fmt: skip
    (folder / "publish.toml").write_text("".join(f'{k} = "{v}"\n' for k, v in settings.items()))
    (folder / "forbidden.txt").write_text("# names\nQuillfeather\nre:\\bnas-\\d+\\b\n")
    (folder / "addresses_ok.txt").write_text("")
    monkeypatch.setenv("DECIDER_PRIVATE", str(folder))
    return folder


class Repo:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.add(
            "README.md", b"A small service. It listens on 127.0.0.1 or 203.0.113.9, version 1.10.20.30.\n"
        )

    def git(self, *args: str, who: tuple[str, str] = ME) -> str:
        identity = ["-c", f"user.name={who[0]}", "-c", f"user.email={who[1]}", "-c", "commit.gpgsign=false"]
        done = subprocess.run(["git", "-C", str(self.root), *identity, *args], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def add(self, name: str, data: bytes, message: str = "a change", who: tuple[str, str] = ME) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, who=who)


@pytest.fixture
def repo(tmp_path) -> Repo:
    return Repo(tmp_path / "repo")


def run(repo: Repo, capsys, *args: str) -> tuple[int, str]:
    code = publish.main(list(args), root=repo.root)
    return code, capsys.readouterr().out


def reordered(value):
    if isinstance(value, dict):
        return {k: reordered(value[k]) for k in reversed(value)}
    return [reordered(v) for v in value] if isinstance(value, list) else value


def as_json(value, **kw) -> bytes:
    return json.dumps(value, **kw).encode()


HAND, GEN = HANDWRITTEN["request"], CASES["gen"]["request"]
KEY = "ghp_" + base64.b64encode(hashlib.sha256(b"not a real token").digest()).decode().replace("/", "a")[:36]
SAMPLES = {
    "a key": (as_json({"token": KEY}), "key or password"),
    "a key inside gzip": (gzip.compress(f"token = '{KEY}'\n".encode()), "key or password"),
    "a key marked as fine": (f"token = '{KEY}'  # gitleaks:allow\n".encode(), "key or password"),
    "a forbidden word": (b"ask QUILLFEATHER about it\n", "forbidden word 'Quillfeather'"),
    "a forbidden pattern": (b"mounted from nas-7\n", "forbidden word"),
    "a forbidden word inside gzip": (gzip.compress(b"quillfeather\n"), "forbidden word"),
    "a forbidden word behind an escape": (b'{"a": "quill\\u0066eather"}\n', "forbidden word"),
    "a private address": (f"BASALT_URL=http://{NETWORK}:80\n".encode(), "private network address"),
    "an IPv6 address": (b"listen on fd" + b"12:3456:789a::1\n", "private network address"),
    "a whole private case": (as_json(CASES["authored"]), "content of private case hand.1"),
    "a private state alone": (as_json({"input": GEN["state"]}), "content of private case gen.1"),
    "a private request, keys in another order": (as_json(reordered(GEN), indent=2), "private case gen.1"),
    "a twin inside gzip lines": (
        gzip.compress(b'{"x": 1}\n' + as_json(CASES["twins"]) + b"\n"),
        "content of private case twins.1",
    ),
    "a probe in JSON inside a string": (
        as_json({"sent": json.dumps({"body": json.dumps(CASES["probes"]["request"])})}),
        "content of private case probes.1",
    ),
    "a private state inside a prompt": (
        f"<state>\n{json.dumps(GEN['state'])}\n</state>".encode(),
        "content of private case gen.1",
    ),
    "words of a handwritten case": (
        b"# Note: unless the harbour\n# master has raised the black cone, go.\n",
        "words in a row from handwritten case hand.1",
    ),
    "words of its explanation": (
        b"since the black cone overrides the timetable so the six\n",
        "words in a row from handwritten case hand.1",
    ),
    "a photo": (PHOTO, "picture"),
    "a photo inside gzip": (gzip.compress(PHOTO), "picture"),
    "a photo in base64": (
        as_json({"data_base64": base64.b64encode(PHOTO).decode()}),
        "picture written as text",
    ),
    "an archive": (b"PK\x03\x04" + bytes(40), "binary file"),
    "gzip in gzip": (gzip.compress(gzip.compress(b"quillfeather")), "inside a compressed file"),
    "a large file": (b"x\n" * 2_600_000, "unexpectedly large"),
}


@pytest.mark.parametrize("sample", SAMPLES)
def test_catches(sample, repo, private, capsys):
    data, expected = SAMPLES[sample]
    repo.add("notes/a.txt", data)
    code, out = run(repo, capsys)
    assert code == 1 and "notes/a.txt" in out and expected in out
    if "key" not in sample:
        assert "key or password" not in out


def test_catches_it_in_an_older_commit(repo, private, capsys):
    repo.add("a.txt", b"quillfeather\n")
    repo.add("a.txt", b"nothing\n")
    code, out = run(repo, capsys)
    assert code == 1 and "forbidden word" in out
    assert run(repo, capsys, "--files")[0] == 0


def test_catches_it_before_the_commit(repo, private, capsys):
    (repo.root / "new.txt").write_text("quillfeather\n")
    assert run(repo, capsys)[0] == 0
    code, out = run(repo, capsys, "--files")
    assert code == 1 and "new.txt" in out


def test_catches_a_file_name(repo, private, capsys):
    repo.add("for-quillfeather.txt", b"hello\n")
    code, out = run(repo, capsys)
    assert code == 1 and "in its name" in out


def test_catches_a_commit_message(repo, private, capsys):
    repo.add("a.txt", b"hello\n", message=f"now talks to {NETWORK}")
    code, out = run(repo, capsys)
    assert code == 1 and "(message)" in out and "private network address" in out


@pytest.mark.parametrize("who", [("Ada", "ada@home.example"), ("ada", ME[1])])
def test_catches_another_author(repo, private, capsys, who):
    repo.add("a.txt", b"hello\n", who=who)
    code, out = run(repo, capsys)
    assert code == 1 and "the author is" in out and "the committer is" in out


def test_catches_a_link_that_points_home(repo, private, capsys):
    (repo.root / "link").symlink_to("/srv/quillfeather")
    repo.add("a.txt", b"hello\n")
    assert run(repo, capsys)[0] == run(repo, capsys, "--files")[0] == 1


def test_lets_the_allowed_ones_pass(repo, private, capsys):
    invented = f"allow {NETWORK}/16\n".encode()
    (private / "addresses_ok.txt").write_text(f"{hashlib.sha256(invented).hexdigest()}  rules.txt\n")
    repo.add("rules.txt", invented)
    repo.add("picture.png", DRAWN)
    short = {
        "state": "",
        "questions": {"q": {"type": "noul", "instructions": "Will the ferry leave at six?"}},
    }
    repo.add("ok.jsonl.gz", gzip.compress(as_json(short)))
    code, out = run(repo, capsys)
    assert code == 0, out
    repo.add("rules.txt", invented + b"one more line\n")
    assert run(repo, capsys)[0] == 1  # allowed by content, not by name


@pytest.mark.parametrize(
    "missing", ["publish.toml", "forbidden.txt", "addresses_ok.txt", "cases/twins", "drawn"]
)
def test_refuses_without_its_private_inputs(repo, private, missing):
    path = private / missing
    for file in [path] if path.is_file() else list(path.iterdir()):
        file.unlink()
    with pytest.raises(publish.Refused):
        publish.main([], root=repo.root)


def test_refuses_an_empty_word_list(repo, private):
    (private / "forbidden.txt").write_text("# nothing yet\n")
    with pytest.raises(publish.Refused):
        publish.main([], root=repo.root)


# ---- pushing ----


@pytest.fixture
def github(private, tmp_path) -> Path:
    path = tmp_path / "github.git"
    subprocess.run(["git", "init", "-q", "--bare", str(path)], check=True)
    return path


def branches(github: Path) -> list[str]:
    listing = ["git", "-C", str(github), "for-each-ref", "--format=%(refname) %(objectname)"]
    return subprocess.run(listing, capture_output=True, text=True, check=True).stdout.splitlines()


def test_pushes_only_main_and_only_after_a_yes(repo, github, capsys, monkeypatch):
    repo.git("branch", "idea")
    repo.git("tag", "v1")
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    assert run(repo, capsys, "--publish")[0] == 1 and not branches(github)
    monkeypatch.setattr("builtins.input", lambda prompt: "publish")
    assert run(repo, capsys, "--publish")[0] == 0
    assert branches(github) == [f"refs/heads/main {repo.git('rev-parse', 'main')}"]


def test_pushes_nothing_after_a_hit_or_without_the_flag(repo, github, capsys, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("it asked"))
    assert run(repo, capsys)[0] == 0
    repo.add("a.txt", b"quillfeather\n")
    assert run(repo, capsys, "--publish")[0] == 1
    assert not branches(github)


def test_pushes_what_was_checked_even_if_main_moved(repo, github, capsys, monkeypatch):
    checked = repo.git("rev-parse", "main")

    def say_yes_late(prompt: str) -> str:
        repo.add("a.txt", b"quillfeather\n")
        return "publish"

    monkeypatch.setattr("builtins.input", say_yes_late)
    assert run(repo, capsys, "--publish")[0] == 0
    assert branches(github) == [f"refs/heads/main {checked}"]


def test_never_overwrites_github(repo, github, capsys, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "publish")
    run(repo, capsys, "--publish")
    before = branches(github)
    repo.git("commit", "-q", "--amend", "-m", "rewritten")
    with pytest.raises(publish.Refused):
        publish.main(["--publish"], root=repo.root)
    assert branches(github) == before


def test_the_pieces_of_a_generated_case_are_not_a_leak(private):
    """Generated cases share their templates with public ones, so only whole contents count."""
    ours = publish.Private.read(private)
    other = generated("gen")["request"]
    other["state"]["berths"][3]["free"] = random.Random(1).random() > 2
    assert not list(publish.problems(as_json(other), ours))
