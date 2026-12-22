"""The prompts the quality figures were measured with, byte for byte."""

import json
import os

import pytest
from frozen import EXAMPLES, GOLDEN, from_scripts, record

from decider.prompt import Pictures

golden = json.loads(GOLDEN.read_text())


@pytest.mark.parametrize("name", EXAMPLES)
def test_sends_and_answers_what_the_frozen_script_did(name, fake, start):
    client = start()
    ours = record(str(client.base_url).rstrip("/"), fake, EXAMPLES[name])
    assert ours["sent"] == golden[name]["sent"]
    assert ours["answers"] == golden[name]["answers"]


@pytest.mark.skipif("FROZEN_TEXT" not in os.environ, reason="the frozen scripts are not here")
def test_the_golden_file_is_what_the_frozen_scripts_do():
    assert from_scripts() == golden


def test_a_reference_that_begins_with_another_one():
    parts = Pictures("a cat1 and cat12", {"cat1": "one", "cat12": "twelve"}).parts()
    assert [p.get("text") or p["image_url"]["url"] for p in parts] == ["a ", "one", " and ", "twelve"]
