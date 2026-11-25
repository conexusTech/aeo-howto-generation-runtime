"""The campaign-email fixtures this runtime shares with the gateway.

Two directions, both read from `tests/fixtures/` and never across repos:

- **The gateway's request, accepted here.** `campaign-email.request.json` is a
  COPY of aeo-backend's
  `src/backend/campaigns/drafting/__fixtures__/campaign-email.request.json`,
  the request its `RuntimeCampaignDrafter` spec sends. If the gateway's
  request stops being this runtime's contract, this test says so.
- **The stub's answers, recorded for the gateway.** `campaign-email.stub.*.json`
  are what `scripts/record_campaign_stub_fixtures.py` wrote, here and into the
  gateway's `__fixtures__`, where its checker spec runs every campaign rule on
  them (review round 1, Q-B1). Replaying them here means a stub change fails
  this suite until the fixtures are re-recorded, in both repos at once.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.howto_generation.contracts import CampaignEmailRequest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _recorder() -> ModuleType:
    path = ROOT / "scripts" / "record_campaign_stub_fixtures.py"
    spec = importlib.util.spec_from_file_location("record_campaign_stub_fixtures", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECORDER = _recorder()


def _load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _recording(name: str) -> dict[str, Any]:
    return _load(f"campaign-email.stub.{name}.json")


class TestTheGatewayRequest:
    def test_the_gateway_s_request_fixture_is_this_runtime_s_contract(self) -> None:
        request = CampaignEmailRequest.model_validate(_load("campaign-email.request.json"))
        assert request.task == "campaign_email"
        assert (request.workflow, request.step) == ("new_prospect", "first")


class TestTheRecordedStubAnswers:
    @pytest.mark.parametrize("name", RECORDER.NAMES)
    def test_the_stub_still_answers_exactly_what_was_recorded(self, name: str) -> None:
        recording = _recording(name)
        assert set(recording) == {"request", "response"}
        assert RECORDER.respond(recording["request"]) == recording["response"], (
            "the stub changed: re-record with "
            "`.venv/bin/python scripts/record_campaign_stub_fixtures.py`"
        )

    def test_the_requests_are_derived_from_the_gateway_s_request(self) -> None:
        derived = RECORDER.requests(_load("campaign-email.request.json"))
        assert set(derived) == set(RECORDER.NAMES)
        for name, request in derived.items():
            assert _recording(name)["request"] == request, name

    def test_the_first_request_is_the_gateway_s_own(self) -> None:
        assert _recording("first")["request"] == _load("campaign-email.request.json")

    def test_the_follow_up_follows_the_first_stub_email(self) -> None:
        request = _recording("follow-up")["request"]
        assert request["step"] == "not_opened"
        assert request["limits"]["body_max_words"] == 100
        prior = request["context"]["sequence"]["prior"]
        first = _recording("first")["response"]
        assert len(prior) == 1
        assert (prior[0]["step"], prior[0]["subject"], prior[0]["body"]) == (
            "first",
            first["subject"],
            first["body"],
        )
        assert _recording("follow-up")["response"]["body"] != first["body"]

    def test_the_customer_email_asks_for_a_call(self) -> None:
        recording = _recording("customer-email")
        request = recording["request"]
        assert (request["workflow"], request["step"]) == ("existing_customer", "customer_email")
        assert request["context"]["cta"]["kind"] == "call"
        phone = request["context"]["seller"]["location"]["phone"]
        assert recording["response"]["body"].count(phone) == 1

    @pytest.mark.parametrize("name", RECORDER.NAMES)
    def test_every_recording_is_a_stub_success(self, name: str) -> None:
        response = _recording(name)["response"]
        assert response["task"] == "campaign_email"
        assert response["audit"]["model_id"] == "stub"
        assert response["audit"]["build_version"] is None
