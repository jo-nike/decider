"""The service in front of a fake Basalt: whose turn it is, model swaps, loading, and what is written down."""

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from conftest import BODY, ask, error, until
from examples import noul
from fake_basalt import OTHER, OURS

from decider.config import Config


def in_background(client, body=None):
    pool = ThreadPoolExecutor(1)
    return pool.submit(ask, client, body)


def metric(client, line: str) -> float:
    found = [x for x in client.get("/metrics").text.splitlines() if x.startswith(line + " ")]
    return float(found[0].split()[-1]) if found else 0.0


# ---- the normal case ----


def test_an_answer(start, fake):
    reply = ask(start())
    body = reply.json()
    assert reply.status_code == 200 and body["model"] == "decider-p2"
    assert body["answers"]["q"]["type"] == "noul" and 0 <= body["answers"]["q"]["noul"] <= 1
    assert body["usage"]["input_tokens"] > 0
    assert reply.headers["x-request-id"] == reply.headers["x-typesafe-request-id"]
    assert fake.chats()[0]["model"] == OURS and not fake.swaps


def test_one_request_at_a_time_in_order(start, fake):
    fake.answer_s = 0.1
    client = start()
    waiting = []
    for i in range(4):
        waiting.append(in_background(client, {**BODY, "state": f"number {i}"}))
        time.sleep(0.03)
    assert all(w.result().status_code == 200 for w in waiting)
    assert fake.most_running == 1
    order = [chat["messages"][0]["content"].split("number ")[1][0] for chat in fake.chats()]
    assert order == ["0", "1", "2", "3"]


def test_a_full_queue(start, fake):
    fake.hold = True
    client = start(max_waiting=2)
    waiting = [in_background(client) for _ in range(3)]
    until(lambda: metric(client, "decider_inside") == 3)
    reply = ask(client)
    assert error(reply) == (529, "queue_full") and reply.headers["retry-after"] == "5"
    fake.hold = False
    assert all(w.result().status_code == 200 for w in waiting)
    assert ask(client).status_code == 200


def test_a_full_queue_keeps_no_bodies(start, fake):
    """Refused before the body is looked at: a crowd of large requests must not fill the memory."""
    fake.hold = True
    client = start(max_waiting=0)
    running = in_background(client)
    until(lambda: fake.posts)
    assert error(client.post("/v1/systemone", content=b"not even JSON")) == (529, "queue_full")
    fake.hold = False
    assert running.result().status_code == 200


def test_a_timeout_counts_the_wait_and_frees_the_turn(start, fake):
    fake.hold = True
    client = start(timeout_s=0.4)
    first, second = in_background(client), in_background(client)
    assert error(first.result()) == error(second.result()) == (504, "timeout")
    until(lambda: fake.dropped == 1)
    assert len(fake.posts) == 1  # the second one never got its turn
    fake.hold = False
    assert ask(client).status_code == 200


def test_a_caller_who_leaves(start, fake):
    fake.hold = True
    client = start()
    for _ in range(2):  # one is running, one is waiting
        with pytest.raises(httpx.ReadTimeout):
            httpx.post(f"{client.base_url}/v1/systemone", json=BODY, timeout=0.3)
    until(lambda: metric(client, 'decider_requests_total{result="caller_left",status="499"}') == 2)
    until(lambda: fake.dropped >= 1)
    fake.hold = False
    assert ask(client).status_code == 200


# ---- never push out another model ----


def test_another_model_is_loaded(start, fake):
    fake.loaded = OTHER
    reply = ask(start())
    assert error(reply) == (503, "other_model") and "retry-after" in reply.headers
    assert not fake.posts and fake.loaded == OTHER


def test_another_model_is_on_its_way(start, fake):
    fake.loaded, fake.swapping_to = None, OTHER
    assert error(ask(start())) == (503, "other_model") and not fake.posts


def test_a_swap_that_starts_while_a_decision_waits(start, fake):
    """The dangerous one: our request is in Basalt's queue when another model takes over. Left there, it would
    make Basalt swap that model out again."""
    fake.hold = True
    client = start()
    decision = in_background(client)
    until(lambda: fake.posts)
    fake.loaded, fake.swapping_to = None, OTHER
    assert error(decision.result()) == (503, "other_model")
    until(lambda: fake.dropped == 1)
    fake.loaded, fake.swapping_to, fake.hold = OTHER, None, False
    time.sleep(0.2)
    assert fake.loaded == OTHER and not fake.swaps


def test_the_fake_does_swap_when_nobody_hangs_up(start, fake):
    """Proof that the test above can fail: without the watch, the same request pushes the other model out."""
    fake.hold = True
    client = start(poll_s=60)
    decision = in_background(client)
    until(lambda: fake.posts)
    fake.loaded, fake.hold = OTHER, False
    assert decision.result().status_code == 200
    assert fake.swaps == [(OTHER, OURS)]


def test_every_question_looks_again(start, fake):
    fake.answer_s = 0.15
    client = start(poll_s=60)
    decision = in_background(client, {**BODY, "questions": {str(i): noul("On?") for i in range(3)}})
    until(lambda: fake.posts)
    fake.loaded = OTHER  # right after the first question was let in
    assert error(decision.result()) == (503, "other_model")
    assert len(fake.posts) == 1 and not fake.swaps


# ---- loading ----


def test_an_empty_card_is_loaded_once(start, fake):
    fake.loaded, fake.card_used_mib, fake.load_s = None, 90, 0.4
    client = start()
    reply = ask(client)
    assert error(reply) == (529, "loading") and reply.headers["retry-after"] == "75"
    until(lambda: fake.swapping_to)
    assert error(ask(client)) == (529, "loading")
    until(lambda: fake.loaded == OURS)
    assert ask(client).status_code == 200
    assert [path for path, _, _ in fake.posts].count("/v1/load") == 1
    assert metric(client, 'decider_loads_total{result="loaded"}') == 1


@pytest.mark.parametrize("used", [1024, 9000, None])
def test_a_card_in_use_is_left_alone(start, fake, used):
    fake.loaded, fake.card_used_mib = None, used
    assert error(ask(start())) == (503, "card_in_use") and not fake.posts


def test_loading_can_be_forbidden(start, fake):
    fake.loaded, fake.card_used_mib = None, 0
    assert error(ask(start(load_model=False))) == (503, "not_loaded") and not fake.posts


def test_a_failed_load_is_not_tried_again_at_once(start, fake):
    fake.loaded, fake.card_used_mib, fake.load_fails, fake.load_s = None, 0, True, 0.05
    client = start(load_pause_s=0.6)
    assert error(ask(client)) == (529, "loading")
    until(lambda: metric(client, 'decider_loads_total{result="failed"}') == 1)
    assert error(ask(client)) == (503, "load_failed") and len(fake.posts) == 1
    time.sleep(0.6)
    fake.load_fails = False
    assert error(ask(client)) == (529, "loading")
    until(lambda: fake.loaded == OURS)


def test_a_load_gives_way_to_another_model(start, fake):
    fake.loaded, fake.card_used_mib, fake.hold = None, 0, True
    client = start()
    assert error(ask(client)) == (529, "loading")
    until(lambda: fake.posts)
    fake.swapping_to = OTHER
    until(lambda: metric(client, 'decider_loads_total{result="gave_way"}') == 1)
    until(lambda: fake.dropped == 1)
    fake.loaded, fake.swapping_to, fake.hold = OTHER, None, False
    time.sleep(0.1)
    assert fake.loaded == OTHER and not fake.swaps


def test_our_model_unloads_while_a_decision_waits(start, fake):
    fake.hold = True
    client = start()
    decision = in_background(client)
    until(lambda: fake.posts)
    fake.loaded, fake.swapping_to = None, OURS
    assert error(decision.result()) == (529, "loading")


# ---- Basalt in trouble ----


def test_basalt_is_off_and_comes_back(start, fake):
    client = start(basalt_url="http://127.0.0.1:9")
    assert error(ask(client)) == (503, "basalt_off")
    health = client.get("/health")
    assert health.status_code == 200 and health.json()["basalt"]["state"] == "off"
    client = start()
    fake.broken_status = True
    assert error(ask(client)) == (503, "basalt_off") and not fake.posts
    fake.broken_status = False
    assert ask(client).status_code == 200


def test_basalt_goes_quiet_while_a_decision_waits(start, fake):
    fake.hold = True
    client = start()
    decision = in_background(client)
    until(lambda: fake.posts)
    fake.broken_status = True  # without its status page a swap could not be noticed
    assert error(decision.result()) == (503, "basalt_off")


def test_basalt_was_paused_by_hand(start, fake):
    fake.paused = True
    assert error(ask(start())) == (503, "basalt_held") and not fake.posts


KEY = "sk-SECRET-key"


def test_basalt_with_an_api_key(start, fake):
    fake.api_key = KEY
    assert ask(start(basalt_api_key=KEY)).status_code == 200
    fake.loaded, fake.card_used_mib = None, 0
    assert error(ask(start(basalt_api_key=KEY))) == (529, "loading")
    until(lambda: fake.loaded == OURS)


def test_no_key_no_header(start, fake):
    ask(start())
    assert "authorization" not in fake.posts[0][1]


@pytest.mark.parametrize("ours", ["", "sk-SECRET-old"])
def test_basalt_wants_another_key(start, fake, ours):
    fake.api_key = KEY
    client = start(basalt_api_key=ours)
    reply = ask(client)
    assert error(reply) == (503, "basalt_refused") and "BASALT_API_KEY" in reply.json()["detail"]["message"]
    assert not fake.posts and client.get("/health").json()["basalt"]["state"] == "refused"


def test_basalt_refuses_the_host_name(start, fake):
    fake.refuses = 403
    reply = ask(start())
    assert error(reply) == (503, "basalt_refused") and "host name" in reply.json()["detail"]["message"]


def test_the_key_is_never_shown(start, fake, caplog):
    caplog.set_level(logging.DEBUG)
    fake.api_key = KEY
    replies = []
    for ours in (KEY, "sk-SECRET-old"):
        client = start(basalt_api_key=ours)
        replies += [ask(client), client.get("/health"), client.get("/metrics")]
    assert replies[0].status_code == 200
    assert not any("SECRET" in r.text + str(r.headers) for r in replies) and "SECRET" not in caplog.text
    assert "SECRET" not in repr(Config(basalt_api_key=KEY))


def test_the_key_setting():
    env = {"BASALT_MODEL": OURS}
    assert Config.from_env(env).basalt_api_key == ""
    assert Config.from_env(env | {"BASALT_API_KEY": f"{KEY}\n"}).basalt_api_key == KEY
    with pytest.raises(SystemExit) as e:
        Config.from_env(env | {"BASALT_API_KEY": "SECRET\nkey"})
    assert "SECRET" not in str(e.value)


def test_a_model_basalt_does_not_know(start, fake):
    assert error(ask(start(basalt_model="Model C"))) == (503, "model_missing") and not fake.posts


@pytest.mark.parametrize(
    ("status", "ours"),
    [
        (400, (422, "refused_by_model")),
        (401, (503, "basalt_refused")),
        (429, (503, "basalt_busy")),
        (503, (503, "basalt_busy")),
        (500, (502, "basalt_error")),
    ],
)
def test_basalt_answers_with_an_error(start, fake, status, ours):
    fake.reply, fake.reply_status = {"error": {"message": "the reason"}}, status
    assert error(ask(start())) == ours


@pytest.mark.parametrize(
    "reply",
    [{}, {"choices": []}, {"choices": [{"message": {"content": ""}, "logprobs": {"content": []}}]},
     {"choices": [{"message": {"content": "x"}, "logprobs": None}]}],
)  # fmt: skip
def test_no_usable_answer(start, fake, reply):
    fake.reply = reply
    assert error(ask(start())) == (502, "no_answer")


# ---- health, metrics, log ----


def test_health_asks_basalt_nothing(start, fake):
    client = start(version="1.2.3")
    assert client.get("/health").json() == {
        "status": "ok",
        "version": "1.2.3",
        "model": "decider-p2",
        "basalt": None,
    }
    assert fake.looks == 0
    ask(client)
    looks = fake.looks
    assert client.get("/health").json()["basalt"]["state"] == "ready" and fake.looks == looks


def test_metrics(start):
    client = start()
    ask(client)
    ask(client, {**BODY, "questions": {}})
    assert metric(client, 'decider_requests_total{result="ok",status="200"}') == 1
    assert metric(client, 'decider_requests_total{result="invalid_request",status="422"}') == 1
    assert metric(client, 'decider_questions_total{type="noul"}') == 1
    assert metric(client, 'decider_tokens_total{direction="in"}') > 0
    assert metric(client, "decider_request_seconds_count") == 2


def test_nothing_a_caller_or_the_model_wrote_is_logged(start, fake, caplog):
    caplog.set_level(logging.DEBUG)
    logging.getLogger("decider").setLevel(logging.INFO)
    client = start()
    secret = {
        "state": "SECRET-state",
        "questions": {"SECRET-id": {"type": "choice", "instructions": "SECRET-question",
                                    "criteria": {"SECRET-option": "SECRET-text", "other": ""}}},
    }  # fmt: skip
    ask(client, secret)
    ask(client, {**secret, "state": None})
    ask(client, {**secret, "model": "SECRET-model"})
    token = {"token": "SECRET", "logprob": 0.0}
    said = {
        "message": {"content": "SECRET-reply"},
        "logprobs": {"content": [token | {"top_logprobs": [token]}]},
    }
    fake.reply = {"choices": [said]}
    ask(client, secret)
    fake.reply, fake.reply_status = {"error": {"message": "SECRET-reason"}}, 400
    ask(client, secret)
    fake.reply = {"choices": [{"message": {}, "logprobs": {"content": [{"SECRET-key": 1}]}}]}
    fake.reply_status = 200
    assert error(ask(client, secret)) == (500, "internal")
    ours = [r.getMessage() for r in caplog.records]
    assert sum("result=" in line for line in ours) == 6
    assert "SECRET" not in caplog.text and "SECRET" not in client.get("/metrics").text


def test_the_callers_address(start, caplog):
    logging.getLogger("decider").setLevel(logging.INFO)
    client = start()
    client.post("/v1/systemone", json=BODY, headers={"x-real-ip": "203.0.113.7"})
    client.post("/v1/systemone", json=BODY, headers={"x-real-ip": "forged result=ok"})
    assert "caller=203.0.113.7 " in caplog.text and "caller=127.0.0.1 " in caplog.text
    assert "forged" not in caplog.text


def test_text_that_utf8_cannot_carry(start):
    q = {"type": "choice", "instructions": "?", "criteria": {"\ud800": "", "b": ""}}
    body = json.dumps({"state": "\ud800", "questions": {"q": q}}).encode()
    reply = start().post("/v1/systemone", content=body)
    assert reply.status_code == 200 and b"\\ud800" in reply.content
