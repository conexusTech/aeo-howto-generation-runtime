"""The customer-message fixtures this runtime fixes for the gateway.

One way, as for the talk track: this runtime owns the `customer_message`
contract, and the gateway copies `tests/fixtures/customer-message.*.json` into
its own `__fixtures__/` for its client-mapping spec.

- `customer-message.sms.json` and `customer-message.email.json` hold the
  contract's requests, written by hand (one per channel), and the stub's
  answer to each.
- `customer-message.success.json` is a scripted model's answer to the email
  request, with usage; `customer-message.model-output-invalid.json` is the
  refusal a model that never called the tool gets on the text request, with
  the usage it spent.
- `customer-message.knowledge.json` holds an email request carrying the
  business's writing brief and its knowledge on file, and a scripted model's
  answer stating the warranty exactly as its knowledge fact states it, and
  a pinned `offers_note` line it writes nothing from.

`scripts/record_customer_message_stub_fixtures.py` records every answer from
the real handler; a change to the stub, the handler or the response shape
fails this suite until they are re-recorded.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.howto_generation.contracts import CustomerMessageRequest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _recorder() -> ModuleType:
    path = ROOT / "scripts" / "record_customer_message_stub_fixtures.py"
    spec = importlib.util.spec_from_file_location("record_customer_message_stub_fixtures", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECORDER = _recorder()


def _load(name: str) -> Any:
    return json.loads((FIXTURES / f"customer-message.{name}.json").read_text(encoding="utf-8"))


def test_the_recordings_are_byte_equal_to_what_the_handler_answers_now() -> None:
    assert RECORDER.main(["--check"]) == 0, (
        "the customer-message answers changed: re-record with "
        "`.venv/bin/python scripts/record_customer_message_stub_fixtures.py`"
    )


def test_the_recordings_are_these_five() -> None:
    assert RECORDER.NAMES == ("sms", "email", "success", "model-output-invalid", "knowledge")


@pytest.mark.parametrize("name", ["sms", "email", "success", "model-output-invalid", "knowledge"])
def test_every_recorded_request_is_accepted(name: str) -> None:
    # The four recorded before the brief and the knowledge existed prove the
    # requests additive: a request valid then is valid now.
    assert CustomerMessageRequest.model_validate(_load(name)["request"])


@pytest.mark.parametrize("name", ["sms", "email"])
def test_each_channel_s_request_is_the_contract_and_its_answer_a_stub_success(name: str) -> None:
    recording = _load(name)
    assert set(recording) == {"request", "response"}
    request = CustomerMessageRequest.model_validate(recording["request"])
    assert request.channel == name
    assert "note" not in recording["request"]
    response = recording["response"]
    assert set(response) == {"task", "subject", "body", "audit", "usage"}
    assert response["task"] == "customer_message"
    assert response["audit"] == {
        "model_id": "stub",
        "prompt_version": "customer-message-4",
        "build_version": None,
        "organization_id": request.organization_id,
    }
    assert (response["subject"] is None) == (name == "sms")
    assert "2019 Honda Civic" in response["body"] and "October 3, 2026" in response["body"]
    assert "stub" in response["body"]


def test_the_success_is_a_model_s_email_with_usage() -> None:
    recording = _load("success")
    assert recording["request"] == _load("email")["request"]
    response = recording["response"]
    assert set(response) == {"task", "subject", "body", "audit", "usage"}
    assert response["audit"]["model_id"] == "anthropic.claude-sonnet-5"
    assert response["audit"]["prompt_version"] == "customer-message-4"
    assert response["subject"] and "\n" not in response["subject"]
    assert response["usage"]["input_tokens"] > 0 and response["usage"]["output_tokens"] > 0


def test_the_refusal_carries_its_usage() -> None:
    recording = _load("model-output-invalid")
    assert recording["request"] == _load("sms")["request"]
    response = recording["response"]
    assert set(response) == {"error_code", "message", "usage"}
    assert response["error_code"] == "MODEL_OUTPUT_INVALID"
    assert response["usage"]["input_tokens"] > 0 and response["usage"]["output_tokens"] > 0


def test_the_knowledge_recording_states_the_warranty_only_as_its_fact_does() -> None:
    recording = _load("knowledge")
    assert set(recording) == {"request", "response"}
    request = CustomerMessageRequest.model_validate(recording["request"])
    sections = {s.section: s.facts for s in request.pack}
    assert {"brief", "knowledge"} <= set(sections) and "voice" not in sections
    assert {f.source for f in sections["brief"]} == {"brief"}
    assert {f.source for f in sections["knowledge"]} == {"knowledge"}
    response = recording["response"]
    assert set(response) == {"task", "subject", "body", "audit", "usage"}
    assert response["audit"]["model_id"] == "anthropic.claude-sonnet-5"
    assert response["audit"]["prompt_version"] == "customer-message-4"
    assert response["usage"]["input_tokens"] > 0 and response["usage"]["output_tokens"] > 0
    # The scripted body states the policy exactly as its fact does, writes
    # nothing from the pinned note, and holds no number outside the pack.
    warranty = next(f.value for f in sections["knowledge"] if f.field == "policy")
    assert warranty == RECORDER.SCRIPTED_WARRANTY and warranty in response["body"]
    note = [f.value for f in sections["brief"] if f.field.endswith("_note")]
    assert len(note) == 1 and note[0] not in response["body"]
    pack_text = " ".join(f.value for s in request.pack for f in s.facts)
    numbers = r"\d+(?:,\d{3})*"
    # "3" is the declined day, 2026-10-03, written as people read it.
    assert set(re.findall(numbers, response["body"])) <= set(re.findall(numbers, pack_text)) | {"3"}


@pytest.mark.parametrize("name", ["success", "knowledge"])
def test_a_scripted_email_puts_its_link_on_its_own_line_after_a_lead_in(name: str) -> None:
    lines = _load(name)["response"]["body"].split("\n")
    linked = [i for i, line in enumerate(lines) if "https://" in line]
    assert linked, "the scripted email has no link"
    for i in linked:
        assert lines[i] == "https://book.example.com/store-101"
        assert lines[i - 1].endswith(":") and len(lines[i - 1].split()) <= 4
