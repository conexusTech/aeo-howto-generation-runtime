"""The design fixtures this runtime fixes for the gateway.

This runtime owns the `design` contract, and the gateway copies
`tests/fixtures/design.*.json` into its own fixtures for its client spec
(`design-drafted-on-request`). Every answer is recorded from the real handler
by `scripts/record_design_stub_fixtures.py`; no recording is a model's output.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.howto_generation.contracts import DesignRequest, DesignResponse

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
NAMES = (
    "example-header",
    "new-section",
    "unmatched",
    "model-output-invalid",
    "decline",
    "deadline",
    "page-scope",
    "more-than-six",
    "anchors",
    "initial-content",
    "new-sections-unavailable",
)


def _recorder() -> ModuleType:
    path = ROOT / "scripts" / "record_design_stub_fixtures.py"
    spec = importlib.util.spec_from_file_location("record_design_stub_fixtures", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECORDER = _recorder()


def _load(name: str) -> Any:
    return json.loads((FIXTURES / f"design.{name}.json").read_text(encoding="utf-8"))


def test_the_recordings_are_byte_equal_to_what_the_handler_answers_now() -> None:
    assert RECORDER.main(["--check"]) == 0, (
        "the design answers changed: re-record with `.venv/bin/python scripts/record_design_stub_fixtures.py`"
    )


def test_the_recordings_are_these() -> None:
    assert RECORDER.NAMES == NAMES


@pytest.mark.parametrize("name", NAMES)
def test_every_recorded_request_is_the_contract(name: str) -> None:
    recording = _load(name)
    assert set(recording) == {"request", "response"}
    assert DesignRequest.model_validate(recording["request"])


@pytest.mark.parametrize("name", ["example-header", "new-section", "unmatched", "page-scope", "more-than-six"])
def test_each_stub_answer_is_the_contract_with_its_audit(name: str) -> None:
    recording = _load(name)
    response = DesignResponse.model_validate(recording["response"])
    assert response.audit.model_id == "stub"
    assert response.audit.prompt_version == "design-5"
    assert response.audit.organization_id == recording["request"]["organization_id"]
    assert recording["response"]["usage"]["estimated"] is False
    # Every success says whether the ask needs more, true or false (Q1).
    assert recording["response"]["needs_more"] is (name == "more-than-six")


def test_a_decline_is_a_design_answer_with_no_part_a_note_and_its_usage() -> None:
    recording = _load("decline")
    response = DesignResponse.model_validate(recording["response"])
    assert (response.parts, len(response.notes)) == ([], 1)
    assert response.usage.input_tokens > 0 and response.usage.output_tokens > 0
    assert response.audit.model_id == "anthropic.claude-sonnet-5"


def test_the_refusal_carries_its_usage() -> None:
    recording = _load("model-output-invalid")
    assert recording["request"] == _load("unmatched")["request"]
    response = recording["response"]
    assert set(response) == {"error_code", "message", "usage", "cause"}
    assert response["error_code"] == "MODEL_OUTPUT_INVALID"
    assert response["cause"] == "unknown_part"
    assert "(unknown_part)" in response["message"]
    assert response["usage"]["input_tokens"] > 0


def test_the_deadline_failure_carries_every_calls_usage() -> None:
    recording = _load("deadline")
    assert recording["request"]["timeout_seconds"] == 480
    response = recording["response"]
    assert set(response) == {"error_code", "message", "usage"}
    assert response["error_code"] == "TIMED_OUT"
    # The plan's, the part that answered, and the part stopped mid-call,
    # whose output is an estimate (B1).
    assert response["usage"]["input_tokens"] == 41200 + 9000 + 8000
    assert response["usage"]["estimated"] is True


def _answer(name: str) -> tuple[dict[str, Any], DesignResponse]:
    recording = _load(name)
    return recording["request"], DesignResponse.model_validate(recording["response"])


def test_a_page_scope_draft_covers_the_page_with_the_layout_header_and_footer() -> None:
    request, response = _answer("page-scope")
    assert request["scope"] == "page" and len(request["pages"]) == 1
    on_page = [s["id"] for s in request["pages"][0]["sections"]]
    assert [p.label for p in response.parts] == ["layout", "header", "footer", *on_page]
    assert [c.call for c in response.audit.calls] == ["plan"] + ["part"] * len(response.parts)


def test_more_than_six_candidates_draft_six_and_say_so_in_needs_more_alone() -> None:
    request, response = _answer("more-than-six")
    assert len(request["parts"]) > 6
    assert len(response.parts) == 6 and response.needs_more is True
    assert response.notes == ["This is a stub design, written without a model."]


def test_new_sections_asked_for_together_are_anchored_to_each_other() -> None:
    request, response = _answer("anchors")
    news = [p.new_section for p in response.parts if p.new_section is not None]
    hero = request["parts"][0]["section_id"]
    assert [(n.key, n.after) for n in news] == [("story", hero), ("team", "new:story")]
    assert {n.page_id for n in news} == {request["pages"][0]["id"]}


LONGTEXT_HOSTS = {"div", "section", "article", "aside", "li", "dd", "blockquote", "td", "figure"}


def _strings(value: Any) -> Any:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


@pytest.mark.parametrize("name", NAMES)
def test_longtext_is_only_marked_on_a_block_container(name: str) -> None:
    """The design rules (`tests/fixtures/design/CLAUDE.md`): never a `<p>`, heading or inline element."""
    tags = [
        match.group(1).lower()
        for text in _strings(_load(name))
        for match in re.finditer(r"<([a-zA-Z][a-zA-Z0-9-]*)\b[^>]*data-mw-kind=\"longtext\"", text)
    ]
    assert set(tags) <= LONGTEXT_HOSTS, f"longtext marked on {sorted(set(tags) - LONGTEXT_HOSTS)}"


def test_a_new_section_carries_its_initial_content() -> None:
    request, response = _answer("initial-content")
    (part,) = response.parts
    assert part.new_section is not None
    content = _load("initial-content")["response"]["parts"][0]["new_section"]["content"]
    assert isinstance(content["heading"], str)
    assert content["photo"] == {"media": request["media"][0]["id"]}
    assert [set(entry) for entry in content["points"]] == [{"point"}] * 3
    # A link to a page the request lists is kept, exactly (design-5).
    assert {"title": "Contact us", "path": "/contact"} in request["site_links"]
    assert content["visit"] == "/contact"
    # The model's own line is dropped (D7): the intro starts empty, with a note.
    assert "intro" not in content
    assert response.notes[0] == (
        'The new section "Front desk" starts with 1 empty field: a draft keeps only words from the ask.'
    )


def test_an_ask_for_new_sections_where_none_can_go_is_refused_before_any_call() -> None:
    recording = _load("new-sections-unavailable")
    assert recording["request"]["can_add_sections"] is False
    assert set(recording["response"]) == {"error_code", "message"}
    assert recording["response"]["error_code"] == "NEW_SECTIONS_UNAVAILABLE"
