"""The published cases and images are exactly what the published code makes."""

import hashlib
import json
from pathlib import Path

import pytest
from bench import data
from bench.draw import drawn, questions

from s1bench.gens import get_generator

SUITE = data.suite()


@pytest.mark.parametrize("family", SUITE["asked"])
def test_the_generator_makes_these_cases(family):
    if family == "needle":
        pytest.importorskip("tokenizers")
    made = get_generator(family).generate(SUITE["seed"], SUITE["asked"][family])
    published = data.lines(data.TEXT / f"{family}.jsonl.gz")
    assert [json.dumps(c.to_json_dict()) for c in made] == [json.dumps(c) for c in published]


def test_the_suite_is_complete():
    assert len(data.text_cases()) == SUITE["cases"] == 10_028  # text_cases checks the fingerprint


def test_the_drawing_code_makes_these_images(tmp_path):
    published = {i["file"]: i for i in data.image_questions() if i["group"] != "coco"}
    made = drawn(tmp_path / "drawn", 500)
    assert {i["file"] for i in made} == set(published)
    for image in made:
        ours = published[image["file"]]
        assert questions(image) == ours["questions"] and image["main"] == ours["gold"]["main"]
        for folder in (tmp_path, data.IMAGES):
            assert hashlib.sha256((folder / image["file"]).read_bytes()).hexdigest() == ours["sha256"]


def test_no_photo_is_here_but_each_can_be_found():
    photos = [i for i in data.image_questions() if i["group"] == "coco"]
    assert len(photos) == 500
    assert all(i["coco"]["flickr"].startswith("http") and i["coco"]["photo_licence"] for i in photos)
    ignored = (data.HOME / ".gitignore").read_text().splitlines()
    assert "images/val2017/" in ignored and Path(photos[0]["file"]).parts[0] == "val2017"
