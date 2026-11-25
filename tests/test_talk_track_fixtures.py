"""The talk-track fixtures this runtime fixes for the gateway (decision TT-2).

Unlike the campaign-email fixtures, the direction is one way: this runtime owns
the `talk_track` contract, and the gateway copies `tests/fixtures/talk-track.*.json`
into its own `__fixtures__/` for its client-mapping spec.

- `talk-track.request.json` is the contract's request, written by hand.
- `talk-track.stub.json`, `talk-track.success.json` and
  `talk-track.model-output-invalid.json` are `{"request", "response"}` pairs
  that `scripts/record_talk_track_stub_fixtures.py` records from the real
  handler: the stub's answer, a scripted model's answer, and a refusal carrying
  its usage. A change to the stub, the handler or the response shape fails
  this suite until they are re-recorded.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.howto_generation.contracts import TalkTrackRequest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _recorder() -> ModuleType:
    path = ROOT / "scripts" / "record_talk_track_stub_fixtures.py"
    spec = importlib.util.spec_from_file_location("record_talk_track_stub_fixtures", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECORDER = _recorder()


def _load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class TestTheRequest:
    def test_the_request_fixture_is_the_contract(self) -> None:
        request = TalkTrackRequest.model_validate(_load("talk-track.request.json"))
        assert request.task == "talk_track"
        assert (request.limits.min_words, request.limits.max_words) == (40, 200)
        assert request.context.customer.relationship == "customer"

    def test_the_request_carries_no_value(self) -> None:
        text = (FIXTURES / "talk-track.request.json").read_text(encoding="utf-8")
        assert "value" not in text


class TestTheRecordings:
    def test_the_recordings_are_byte_equal_to_what_the_handler_answers_now(self) -> None:
        assert RECORDER.main(["--check"]) == 0, (
            "the talk-track answers changed: re-record with "
            "`.venv/bin/python scripts/record_talk_track_stub_fixtures.py`"
        )

    @pytest.mark.parametrize("name", RECORDER.NAMES)
    def test_every_recording_answers_the_request_fixture(self, name: str) -> None:
        recording = _load(f"talk-track.{name}.json")
        assert set(recording) == {"request", "response"}
        assert recording["request"] == _load("talk-track.request.json")

    def test_the_stub_recording_is_a_stub_success(self) -> None:
        response = _load("talk-track.stub.json")["response"]
        assert set(response) == {"task", "talk_track", "audit", "usage"}
        assert response["task"] == "talk_track"
        assert response["audit"] == {
            "model_id": "stub",
            "prompt_version": "talk-track-1",
            "build_version": None,
            "organization_id": _load("talk-track.request.json")["organization_id"],
        }
        assert "stub" in response["talk_track"]
        assert not any(ch.isdigit() for ch in response["talk_track"])
        assert 40 <= len(response["talk_track"].split()) <= 200

    def test_the_success_recording_is_a_model_s_answer_with_usage(self) -> None:
        response = _load("talk-track.success.json")["response"]
        assert set(response) == {"task", "talk_track", "audit", "usage"}
        assert response["audit"]["model_id"] == "anthropic.claude-sonnet-5"
        assert response["audit"]["prompt_version"] == "talk-track-1"
        assert response["usage"]["input_tokens"] > 0
        assert response["usage"]["output_tokens"] > 0
        assert 40 <= len(response["talk_track"].split()) <= 200

    def test_the_refusal_recording_carries_its_usage(self) -> None:
        response = _load("talk-track.model-output-invalid.json")["response"]
        assert set(response) == {"error_code", "message", "usage"}
        assert response["error_code"] == "MODEL_OUTPUT_INVALID"
        assert response["usage"]["input_tokens"] > 0
