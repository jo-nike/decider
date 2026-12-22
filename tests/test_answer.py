import math

import pytest

from decider.answer import label_probs, match_name, name_probs
from decider.errors import ApiError


def first_token(**weights: float) -> list[dict]:
    return [{"token": "x", "logprob": 0.0, "top_logprobs": [
        {"token": token, "logprob": math.log(w)} for token, w in weights.items()]}]  # fmt: skip


def test_only_the_labels_share_the_probability():
    assert label_probs(first_token(A=0.6, B=0.2, x=0.2), ["A", "B"]) == pytest.approx([0.75, 0.25])


def test_yes_in_any_letter_case_is_one_answer():
    assert label_probs(first_token(yes=0.6, YES=0.1, No=0.2), ["Yes", "No"]) == pytest.approx([0.75, 0.25])


def test_a_missing_label_gets_the_lowest_value():
    assert label_probs(first_token(A=0.8, x=0.1), ["A", "B"]) == pytest.approx([8 / 9, 1 / 9])


@pytest.mark.parametrize("content", [None, [], first_token(maybe=0.9, x=0.1)])
def test_no_label_is_an_error_not_an_even_split(content):
    with pytest.raises(ApiError) as e:
        label_probs(content, ["Yes", "No"])
    assert (e.value.status, e.value.code) == (502, "no_answer")


def test_a_written_name_gets_the_probability_of_its_tokens():
    tokens = [{"token": t, "logprob": math.log(0.9)} for t in ("drill", "_7", "\n")]
    probs = name_probs("drill_7\n", tokens, [f"drill_{i}" for i in range(60)])
    assert probs[7] == pytest.approx(0.81) and sum(probs) == pytest.approx(1)
    with pytest.raises(ApiError):
        name_probs("a hammer", tokens, ["drill", "saw"])


def test_match_name():
    keys = ["saw", "saw_blade", "zz_other"]
    assert match_name("saw", keys) == 0
    assert match_name(" `Saw_Blade`.\n", keys) == 1
    assert match_name("saw_blade: for wood", keys) == 1
    assert match_name("The answer is zz_other.", keys) == 2
    assert match_name("either zz_other or saw", keys) is None
    assert match_name("", keys) is None
