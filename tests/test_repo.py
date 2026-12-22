"""This repository is public: nothing in it may point into anybody's network."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
# benchmark/ holds invented addresses on purpose; scripts/publish.py knows which
SKIP = {"benchmark", "results", ".venv", ".git", "__pycache__", ".pytest_cache", ".ruff_cache", "uv.lock"}
PRIVATE = re.compile(
    r"\b(?:10\.\d+|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b|/home/\w+|/Users/\w+|[\w.+-]+@(?![\w.-]+\.example\b)[\w-]+\.\w+"
)


def test_no_private_address_home_path_or_mail_address():
    files = [p for p in ROOT.rglob("*") if p.is_file() and not SKIP & set(p.relative_to(ROOT).parts)]
    assert len(files) > 15
    found = [(p.name, m) for p in files for m in PRIVATE.findall(p.read_text(errors="replace"))]
    assert not found
