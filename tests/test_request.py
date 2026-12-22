"""What is refused before Basalt is asked anything."""

import json

import pytest
from conftest import BODY, ask, error
from examples import PNG, asset, choice, noul, score

ONE_IMAGE = {**BODY, "state": {"photo": "ref-1"}, "assets": {"ref-1": asset()}}


def with_question(q) -> dict:
    return {**BODY, "questions": {"q": q}}


@pytest.fixture
def client(start, fake):
    yield start()
    assert not fake.posts and not fake.looks


@pytest.mark.parametrize(
    "raw",
    [b"", b"{", b"[]", b'"text"', b"\xff\xfe", b'{"state": NaN}', b"[" * 100_000],
    ids=lambda r: repr(r[:9]),
)
def test_unreadable(client, raw):
    assert error(client.post("/v1/systemone", content=raw)) == (400, "unreadable")


@pytest.mark.parametrize(
    "body",
    [
        {**BODY, "questions": {}},
        {**BODY, "questions": None},
        {**BODY, "questions": {str(i): noul("Why?") for i in range(65)}},
        {**BODY, "state": None},
        {**BODY, "state": 7},
        {"questions": BODY["questions"]},
        with_question("Is it on?"),
        with_question({"type": "box", "instructions": "Where?"}),
        with_question({"type": "noul"}),
        with_question(noul(" ")),
        with_question({"type": "noul", "instructions": {"ask": "Is it on?"}}),
        with_question({"type": "noul", "instructions": "On?", "criteria": ["yes", "no"]}),
        with_question(noul("On?", yes="it glows", no="it is dark")),
        with_question(noul("On?", true="it glows", maybe="it flickers")),
        with_question(choice("Which?", {})),
        with_question(choice("Which?", {"only": "one"})),
        with_question(choice("Which?", {str(i): "" for i in range(256)})),
        with_question(choice("Which?", {"a": "", " ": ""})),
        with_question(score("How much?", ["one"])),
        with_question(score("How much?", [str(i) for i in range(11)])),
        {**BODY, "assets": ["ref-1"]},
        {**ONE_IMAGE, "state": "no picture named here"},
        {**ONE_IMAGE, "state": {"ref-1": "a name is not a place for an image", "n": 1}},
        {**ONE_IMAGE, "state": "ref-10, xref-1 and ref-1.png"},
        {**ONE_IMAGE, "questions": {"q": noul("Is ref-1 blue?")}},
        {**ONE_IMAGE, "questions": {"q": choice("Which is it like?", {"a": {"like": ["ref-1"]}, "b": ""})}},
        {**ONE_IMAGE, "assets": {"": asset()}},
        {**ONE_IMAGE, "assets": {"ref-1": {"type": "image", "part": "photo"}}},
        {**ONE_IMAGE, "assets": {"ref-1": {"type": "image", "data_base64": "not base64!"}}},
        {**ONE_IMAGE, "assets": {"ref-1": {"type": "image", "data_base64": PNG[:40]}}},
        {**ONE_IMAGE, "assets": {"ref-1": asset("gif")}},
        {**ONE_IMAGE, "assets": {"ref-1": asset(size=(279, 600))}},
        {**ONE_IMAGE, "assets": {"ref-1": asset(size=(300, 1569))}},
        {**ONE_IMAGE, "state": " ref-1" * 5},
    ],
)
def test_invalid(client, body):
    assert error(ask(client, body)) == (422, "invalid_request")


def test_the_message_names_the_question(client):
    body = {**BODY, "questions": {"fine": noul("Why?"), "broken": {"type": "noul"}}}
    assert "'broken'" in ask(client, body).json()["detail"]["message"]


def test_the_message_names_the_unknown_criterion(client):
    message = ask(client, with_question(noul("On?", yes="it glows"))).json()["detail"]["message"]
    assert "'true' and 'false'" in message and "'yes'" in message


def test_an_image_changes_nothing_else_in_the_state(start, fake):
    ask(start(), {**BODY, "state": {"order": 118, "photo": "1"}, "assets": {"1": asset()}})
    sent = fake.chats()[0]["messages"][1]["content"]
    assert [part.get("text", "IMAGE") for part in sent[1:4]] == ['{"order": 118, "photo": "', "IMAGE", '"}']


PHOTO = {"state": {"photo": "photo"}, "assets": {"photo": asset()}}


@pytest.mark.parametrize(
    "question",
    [
        noul("Is the mug in the photo full?"),
        noul("Is it full?", true="the photo shows a full mug"),
        choice("What is it?", {"photo": "", "drawing": None}),
    ],
)
def test_a_question_may_use_the_word_that_is_also_a_reference(start, fake, question):
    assert ask(start(), {**PHOTO, "questions": {"q": question}}).status_code == 200
    *_, last = fake.chats()[0]["messages"][1]["content"]
    assert question["instructions"] in last["text"]


@pytest.mark.parametrize(
    "body",
    [
        {**PHOTO, "questions": {"q": choice("What is it?", {"a": "photo", "b": "drawing"})}},  # a whole value
        {**PHOTO, "state": "no image here", "questions": {"q": noul("Is the mug in the photo full?")}},
    ],
)
def test_the_same_word_where_it_can_only_be_the_image(client, body):
    reply = ask(client, body)
    assert error(reply) == (422, "invalid_request") and "in a question" in reply.json()["detail"]["message"]


def test_too_large(start, fake):
    client = start(max_text=1000, max_body=100_000)
    assert error(ask(client, {**BODY, "state": "x" * 1000})) == (413, "too_large")
    assert error(client.post("/v1/systemone", content=b"x" * 100_001)) == (413, "too_large")
    assert not fake.posts
    assert ask(client, ONE_IMAGE).status_code == 200 and len(json.dumps(ONE_IMAGE)) > 1000


def test_file_parts_and_compression_are_refused(client):
    assert error(client.post("/v1/systemone", files={"request": b"{}"})) == (415, "unsupported_body")
    packed = client.post("/v1/systemone", content=b"x", headers={"content-encoding": "gzip"})
    assert error(packed) == (415, "unsupported_body")


def test_images_can_be_switched_off(start, fake):
    client = start(images=False)
    assert error(ask(client, ONE_IMAGE)) == (422, "images_off") and not fake.posts
    assert ask(client).status_code == 200


def test_the_real_image_format_wins_over_the_declared_one(start, fake):
    assert ask(start(), {**ONE_IMAGE, "assets": {"ref-1": asset() | {"format": "jpeg"}}}).status_code == 200
    part = fake.chats()[0]["messages"][1]["content"][2]
    assert part["image_url"]["url"].startswith("data:image/png;base64,")


def test_model_names(start):
    client = start(model_id="decider-x-1.0")
    for name in (None, "decider-latest", "decider-x-1.0-p2"):
        assert ask(client, {**BODY, "model": name}).json()["model"] == "decider-x-1.0-p2"
    assert error(ask(client, {**BODY, "model": "jev-latest"})) == (400, "unknown_model")
