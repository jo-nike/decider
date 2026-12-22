"""The prompts the quality figures were measured with, byte for byte."""

import json
import os

import pytest
from frozen import EXAMPLES, GOLDEN, from_scripts, record

from decider.prompt import Pictures, ask, cut_state, messages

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


def test_json_values_are_json():
    state = {"late": True, "by": None, "où": "quai 4", "times": [1.5, 2]}
    sent = messages(state, "Q")[0]["content"]
    assert sent.endswith('<state>\n{"late": true, "by": null, "où": "quai 4", "times": [1.5, 2]}\n</state>')
    q = {
        "type": "choice",
        "instructions": "Which?",
        "criteria": {"a": {"open": False}, "b": None, "c": "'text'"},
    }
    assert "A. a: {\"open\": false}\nB. b\nC. c: 'text'\n" in ask(q).text


def test_plain_text_is_untouched():
    for state in ("", "{'late': True}", ' "quoted" \\n é \n'):
        assert messages(state, "Q")[0]["content"].endswith(f"<state>\n{state}\n</state>")


def shown(state, *refs: str) -> str:
    """The state as sent, with <ref> for each image."""
    parts = Pictures(state, {ref: f"<{ref}>" for ref in refs}).parts()
    return "".join(p["text"] if p["type"] == "text" else p["image_url"]["url"] for p in parts)


def test_a_reference_in_json_is_a_text_value():
    """Never a key, a number or a part of one."""
    assert shown({"order": 118, "photo": "1"}, "1") == '{"order": 118, "photo": "<1>"}'
    assert shown({"photo": "photo"}, "photo") == '{"photo": "<photo>"}'
    assert shown([1, "1", {"1": ["1", None]}], "1") == '[1, "<1>", {"1": ["<1>", null]}]'
    assert shown({"true": True, "x": "true"}, "true") == '{"true": true, "x": "<true>"}'


def test_a_reference_inside_a_longer_text():
    assert shown("Before: cat, after: dog.", "cat", "dog") == "Before: <cat>, after: <dog>."
    assert shown({"note": "the photo's edge (photo)"}, "photo") == '{"note": "the <photo>\'s edge (<photo>)"}'
    assert shown("请看photo中的灯, photo에서", "photo") == "请看<photo>中的灯, <photo>에서"
    assert shown("x[img:1][img:2]y", "[img:1]", "[img:2]") == "x<[img:1]><[img:2]>y"


@pytest.mark.parametrize(
    ("text", "ref"),
    [("category, scat, cat_2, Cat, cat-like, bob-cat, cat.jpg, my.cat", "cat"),
     ("118, 21, 1.5, 0.1, -1, 1,000, 12:1, 1/2, 2026-1-3, 1st, v1", "1")],
)  # fmt: skip
def test_a_part_of_a_word_or_number_is_no_reference(text, ref):
    for state in (text, {"text": text}):
        assert len(cut_state(state, [ref])) == 1
        both = cut_state([state, ref], [ref])
        assert both[1::2] == [ref]


def test_json_around_an_image_stays_json():
    """Quotes, escapes and line breaks beside a reference are written as they are without one."""
    state = {'a "key": x': 'said "photo"\nphoto\\', "b\\": ["\\", "é\u2028photo", "\ud800"], "c": {}}
    assert shown(state, "photo").replace("<photo>", "photo") == json.dumps(state, ensure_ascii=False)
    assert cut_state(state, ["photo"])[1::2] == ["photo"] * 3
    assert cut_state({"x": 'say "hi"'}, ['"hi"'])[1::2] == ['"hi"']


def test_a_deep_state_holds_images_too():
    state: object = "photo"
    for _ in range(3000):
        state = [state]
    assert cut_state(state, ["photo"]) == ["[" * 3000 + '"', "photo", '"' + "]" * 3000]


def test_a_reference_that_begins_with_another_one():
    parts = Pictures("a cat1 and cat12", {"cat1": "one", "cat12": "twelve"}).parts()
    assert [p.get("text") or p["image_url"]["url"] for p in parts] == ["a ", "one", " and ", "twelve"]
