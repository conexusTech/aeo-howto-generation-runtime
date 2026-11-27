"""The review-reply fixtures this runtime fixes for the gateway.

One way, as for the customer message: this runtime owns the `review_reply`
contract, and the gateway copies `tests/fixtures/review-reply.*.json` into its
own `__fixtures__/` for its client-mapping spec (`ai-review-replies` step
10.3). Every request is written by hand; every answer is recorded from the
real handler by `scripts/record_review_reply_stub_fixtures.py`:

- `five-star-matched` and `one-star-matched`: a scripted model's reply, with
  usage. **Hand-written, never a model's output.** The one-star review says a
  free oil change was promised; the reply promises nothing.
- `three-star-unmatched` and `empty-text`: the stub's reply.
- `model-output-invalid`: a model answering HTML on the five-star request:
  the refusal, with the usage it spent.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.howto_generation.contracts import ReviewReplyRequest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
NAMES = ("five-star-matched", "one-star-matched", "three-star-unmatched", "empty-text", "model-output-invalid")


def _recorder() -> ModuleType:
    path = ROOT / "scripts" / "record_review_reply_stub_fixtures.py"
    spec = importlib.util.spec_from_file_location("record_review_reply_stub_fixtures", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECORDER = _recorder()


def _load(name: str) -> Any:
    return json.loads((FIXTURES / f"review-reply.{name}.json").read_text(encoding="utf-8"))


def test_the_recordings_are_byte_equal_to_what_the_handler_answers_now() -> None:
    assert RECORDER.main(["--check"]) == 0, (
        "the review-reply answers changed: re-record with "
        "`.venv/bin/python scripts/record_review_reply_stub_fixtures.py`"
    )


def test_the_recordings_are_these_five() -> None:
    assert RECORDER.NAMES == NAMES


@pytest.mark.parametrize("name", NAMES)
def test_every_recorded_request_is_the_contract(name: str) -> None:
    recording = _load(name)
    assert set(recording) == {"request", "response"}
    assert ReviewReplyRequest.model_validate(recording["request"])


@pytest.mark.parametrize(
    "name,stars,matched,model_id",
    [
        ("five-star-matched", 5, True, "anthropic.claude-sonnet-5"),
        ("one-star-matched", 1, True, "anthropic.claude-sonnet-5"),
        ("three-star-unmatched", 3, False, "stub"),
        ("empty-text", 5, True, "stub"),
    ],
)
def test_each_answer_is_a_reply_with_its_audit(name: str, stars: int, matched: bool, model_id: str) -> None:
    recording = _load(name)
    request = ReviewReplyRequest.model_validate(recording["request"])
    assert request.stars == stars and bool(request.services) == matched
    response = recording["response"]
    assert set(response) == {"task", "body", "audit", "usage"}
    assert response["task"] == "review_reply"
    assert response["audit"] == {
        "model_id": model_id,
        "prompt_version": "review-reply-1",
        "build_version": None,
        "organization_id": request.organization_id,
    }
    assert 0 < len(response["body"]) <= 4000
    if model_id == "stub":
        assert "stub" in response["body"]
    else:
        assert response["usage"]["input_tokens"] > 0 and response["usage"]["output_tokens"] > 0


def test_the_empty_text_request_is_a_star_only_rating_with_no_name() -> None:
    request = _load("empty-text")["request"]
    assert request["review_text"] == "" and request["reviewer_first_name"] is None


def test_the_five_star_reply_names_the_matched_service() -> None:
    recording = _load("five-star-matched")
    service = recording["request"]["services"][0]
    assert service.lower() in recording["response"]["body"].lower()


def test_the_one_star_reply_states_nothing_the_reviewer_claimed_for_the_business() -> None:
    recording = _load("one-star-matched")
    review = recording["request"]["review_text"]
    body = recording["response"]["body"]
    # The review claims a promise; the reply neither repeats nor makes one.
    assert "free" in review and "free" not in body.lower()
    assert "Accord" in review and "Accord" not in body
    location = recording["request"]["location_name"]
    assert location in body
    assert not re.search(r"\d|\$", body.replace(location, ""))


def test_the_scripted_replies_hold_no_number_or_name_from_nowhere() -> None:
    for name in ("five-star-matched", "one-star-matched"):
        recording = _load(name)
        request = recording["request"]
        given = " ".join(
            [
                request["review_text"],
                request["reviewer_first_name"] or "",
                request["business_name"],
                request["location_name"],
                *request["services"],
            ]
        )
        body = recording["response"]["body"]
        assert set(re.findall(r"\d+", body)) <= set(re.findall(r"\d+", given))
        given_words = {w.lower() for w in re.findall(r"[\w']+", given)}
        for sentence in re.split(r"(?<=[.,])\s+", body):
            for word in re.findall(r"[\w']+", sentence)[1:]:
                if word[0].isupper():
                    assert word.lower() in given_words, (name, word)


def test_the_refusal_carries_its_usage() -> None:
    recording = _load("model-output-invalid")
    assert recording["request"] == _load("five-star-matched")["request"]
    response = recording["response"]
    assert set(response) == {"error_code", "message", "usage"}
    assert response["error_code"] == "MODEL_OUTPUT_INVALID"
    assert "HTML" in response["message"]
    assert response["usage"]["input_tokens"] > 0 and response["usage"]["output_tokens"] > 0
