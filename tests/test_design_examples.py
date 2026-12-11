"""`task: "design"`: the local stub against the worked examples, and the
Bedrock path with a fake client (Phase MS-4 `design-drafting`).

No test here calls a real model. The stub proves the plumbing: an ask drafted
as the worked example it describes, re-keyed to the request's part; an
unmatched ask as a minimal design per part marking every field it must; no
copy written. Whether a real model's drafts pass the gateway's check is the
main session's real-model proof, not this file's.
"""

from __future__ import annotations

import contextlib
import copy
import json
import re
import subprocess
import sys
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.config import Settings
from app.howto_generation import design, design_prompt
from app.howto_generation import model as model_module
from app.howto_generation.contracts import DesignResponse, ErrorResponse
from app.howto_generation.model import FakeChatModel, ModelCallFailed, stub_design
from tests.test_design_contract import (
    ABOUT,
    EXAMPLE_TARGETS,
    HERO_ID,
    HOME,
    example,
    hero_part,
    pages,
    request,
    site_parts,
    text,
)

SETTINGS = Settings(HOWTO_GENERATION_MODEL_ID="anthropic.claude-sonnet-5", HOWTO_GENERATION_BUILD_VERSION="")
CUSTOM_ID = "7d1c2b3a-0000-4000-8000-0000000000cc"


def asked(name: str) -> str:
    """A worked example's own ask, from its about.md."""
    about = example(name)["about"]
    return about[about.index("**Asked:**") :].split("\n\n", 1)[0]


def drafted(**overrides: Any) -> DesignResponse:
    result = design.handle(request(**overrides), model=FakeChatModel(), settings=SETTINGS)
    assert isinstance(result, DesignResponse), result
    return result


class _Fields(HTMLParser):
    """Every element carrying `data-mw-field`, with its attributes and any text
    written inside it."""

    VOID = frozenset({"img", "br", "hr", "input", "meta", "link", "source", "wbr"})

    def __init__(self) -> None:
        super().__init__()
        self.fields: list[dict[str, Any]] = []
        self._open: list[dict[str, Any] | None] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        entry = {"key": found["data-mw-field"], "attrs": found, "text": ""} if "data-mw-field" in found else None
        if entry is not None:
            self.fields.append(entry)
        if tag not in self.VOID:
            self._open.append(entry)

    def handle_endtag(self, tag: str) -> None:
        if tag not in self.VOID and self._open:
            self._open.pop()

    def handle_data(self, data: str) -> None:
        for entry in self._open:
            if entry is not None:
                entry["text"] += data


def fields_of(markup: str) -> list[dict[str, Any]]:
    parser = _Fields()
    parser.feed(markup)
    return parser.fields


def _top_level_text_fields(markup: str) -> list[dict[str, Any]]:
    """Text and long text fields outside any `data-mw-group`."""
    outside = re.sub(r"<(ul|ol|div)[^>]*data-mw-group[\s\S]*?</\1>", "", markup)
    return [f for f in fields_of(outside) if f["attrs"].get("data-mw-kind") in ("text", "longtext")]


# --- the worked examples ----------------------------------------------------------


class TestEachWorkedExampleFromItsOwnAsk:
    @pytest.mark.parametrize("name", sorted(EXAMPLE_TARGETS))
    def test_is_drafted_as_that_example_on_its_part(self, name: str) -> None:
        result = drafted(ask=asked(name))
        assert len(result.parts) == 1
        got, want = result.parts[0], example(name)
        assert (got.html, got.css, got.js) == (want["html"], want["css"], want["js"])
        part, template = EXAMPLE_TARGETS[name]
        assert got.part == part
        if template == "hero_split":
            assert got.section_id == HERO_ID
        if template == "custom_code":
            # No Custom code section in scope: a new one, last on the first page.
            assert got.new_section is not None
            assert (got.new_section.page_id, got.new_section.position) == (HOME, 2)

    def test_a_custom_code_example_restyles_a_custom_code_section_in_scope(self) -> None:
        custom = hero_part(section_id=CUSTOM_ID, template="custom_code", fields=[], name="Story")
        result = drafted(ask=asked("history-timeline"), parts=[custom])
        assert (result.parts[0].section_id, result.parts[0].new_section) == (CUSTOM_ID, None)

    def test_an_example_whose_part_is_not_in_scope_is_not_drafted(self) -> None:
        # The header example's ask, but only the hero is in scope: the hero
        # gets a minimal design, and no header is drafted.
        result = drafted(ask=asked("redesigned-header"), parts=[hero_part()])
        assert [(p.part, p.section_id) for p in result.parts] == [("section", HERO_ID)]
        assert result.parts[0].html != example("redesigned-header")["html"]

    def test_the_stub_is_deterministic_and_says_it_is_a_stub(self) -> None:
        a, b = drafted(ask=asked("restyled-split-hero")), drafted(ask=asked("restyled-split-hero"))
        assert a.parts == b.parts
        assert a.notes == ["This is a stub design, written without a model."]
        assert a.audit.model_id == "stub"


# --- an unmatched ask ---------------------------------------------------------------


class TestAnUnmatchedAsk:
    ASK = "Make it calmer."

    def test_every_part_in_scope_gets_a_minimal_design_marking_what_it_must(self) -> None:
        result = drafted(ask=self.ASK)
        by_part = {p.part: p for p in result.parts}
        assert list(by_part) == ["layout", "header", "footer", "section"]
        layout = by_part["layout"].html
        for slot in ("header", "sections", "footer"):
            assert layout.count(f'data-mw-slot="{slot}"') == 1
        header = by_part["header"].html
        assert 'data-mw-menu="main"' in header
        # The header's own enhancer is required; the announcement only when the bar is shown.
        assert 'data-mw-enhance="header"' in header and 'data-mw-enhance="announcement"' not in header
        assert {f["key"] for f in fields_of(header)} == {"label", "link"}
        footer = by_part["footer"].html
        assert 'data-mw-slot="forms"' in footer
        assert 'data-mw-group="links"' in footer
        assert {f["key"] for f in fields_of(footer)} == {"label", "link"}
        hero = fields_of(by_part["section"].html)
        # Every field of a predefined section, never its setting (variant).
        assert {f["key"]: f["attrs"]["data-mw-kind"] for f in hero} == {
            "eyebrow": "text",
            "headline": "text",
            "subhead": "text",
            "text": "text",
            "primaryHref": "link",
            "primaryLabel": "text",
            "secondaryHref": "link",
            "secondaryLabel": "text",
            "image": "image",
        }
        assert 'data-mw-group="bullets"' in by_part["section"].html

    def test_a_date_and_an_icon_are_marked_with_their_own_kinds(self) -> None:
        fields = [
            text("heading", required=True),
            {"key": "endsOn", "kind": "date", "required": False},
            {"key": "icon", "kind": "icon", "required": False},
        ]
        html = drafted(ask=self.ASK, parts=[hero_part(template="offer_card", fields=fields)]).parts[0].html
        assert '<time data-mw-field="endsOn" data-mw-kind="date"></time>' in html
        assert '<span data-mw-field="icon" data-mw-kind="icon"></span>' in html

    def test_a_records_section_keeps_its_records_slot(self) -> None:
        part = hero_part(template="testimonials", fields=[], records=True, enhancers=["slider"])
        result = drafted(ask=self.ASK, parts=[part])
        assert 'data-mw-slot="records"' in result.parts[0].html
        assert 'data-mw-enhance="slider"' in result.parts[0].html

    def test_a_custom_code_section_keeps_every_field_it_holds(self) -> None:
        fields = [
            {"key": "title", "kind": "text", "label": "Title", "required": True},
            {"key": "photo", "kind": "image", "label": "Photo"},
            {"key": "cards", "kind": "group", "label": "Cards", "fields": [{"key": "body", "kind": "longtext"}]},
        ]
        part = hero_part(section_id=CUSTOM_ID, template="custom_code", fields=fields)
        html = drafted(ask=self.ASK, parts=[part]).parts[0].html
        assert [f["key"] for f in fields_of(html)] == ["title", "photo", "body"]
        assert 'data-mw-group="cards" data-mw-label="Cards"' in html
        # The required title starts empty for its owner; no placeholder.
        title = fields_of(html)[0]["attrs"]
        assert "data-mw-required" in title and "data-mw-placeholder" not in title

    def test_nothing_in_scope_adds_a_minimal_custom_code_section(self) -> None:
        result = drafted(ask=self.ASK, parts=[])
        new = result.parts[0].new_section
        assert new is not None and (new.page_id, new.position) == (HOME, 2)
        assert [f["key"] for f in fields_of(result.parts[0].html)] == ["heading", "body"]

    def test_a_tenant_label_is_escaped_into_its_attribute(self) -> None:
        fields = [{"key": "title", "kind": "text", "label": '"><script>x</script>'}]
        part = hero_part(section_id=CUSTOM_ID, template="custom_code", fields=fields)
        html = drafted(ask=self.ASK, parts=[part]).parts[0].html
        assert "<script>" not in html
        assert fields_of(html)[0]["attrs"]["data-mw-label"] == '"><script>x</script>'


# --- QA: draft-writes-no-copy and draft-marks-every-field (stub) --------------------


class TestQaOnTheStub:
    @pytest.mark.parametrize("ask", ["a timeline of our history with photos", "Make it calmer."])
    def test_draft_writes_no_copy(self, ask: str) -> None:
        # A new Custom code section asked for with no text from the person.
        result = drafted(ask=ask, parts=[])
        markup = result.parts[0].html
        assert all(f["text"].strip() == "" for f in fields_of(markup)), "a field holds text"
        top = _top_level_text_fields(markup)
        optional = [f for f in top if "data-mw-required" not in f["attrs"]]
        assert optional and all("data-mw-placeholder" in f["attrs"] for f in optional)
        assert all("data-mw-placeholder" not in f["attrs"] for f in top if "data-mw-required" in f["attrs"])
        assert "calmer" not in markup and "history with photos" not in markup

    def test_draft_marks_every_field_for_a_predefined_hero(self) -> None:
        result = drafted(ask="a hero with the photo full-bleed and the headline over it", parts=[hero_part()])
        keys = {f["key"] for f in fields_of(result.parts[0].html)}
        assert {"eyebrow", "headline", "subhead", "image", "primaryHref"} <= keys


class TestRevising:
    def test_the_waiting_draft_reaches_the_model(self) -> None:
        waiting = {
            "part": "section",
            "section_id": HERO_ID,
            "html": "<div>WAITING-SENTINEL</div>",
            "css": "",
            "description": "d",
        }
        model = FakeChatModel()
        design.handle(request(waiting=[waiting], ask="Bigger headline"), model=model, settings=SETTINGS)
        prompt = model.design_calls[0]
        inside = prompt.user.split(f"<data-{prompt.nonce}>")[1].split(f"</data-{prompt.nonce}>")[0]
        assert json.loads(inside)["waiting"][0]["html"] == "<div>WAITING-SENTINEL</div>"

    @staticmethod
    def _new(page: str, position: int, name: str) -> dict[str, Any]:
        return {
            "part": "section",
            "new_section": {"page_id": page, "position": position, "name": name},
            "html": '<div><p data-mw-field="title" data-mw-kind="text"></p></div>',
            "css": "",
            "description": f"The waiting {name}.",
        }

    @pytest.mark.parametrize("ask", [asked("history-timeline"), "Make it calmer."])
    def test_an_answer_with_a_new_section_on_a_page_holds_every_waiting_one_there(self, ask: str) -> None:
        # The contract: a page the answer adds to keeps only what the answer
        # holds, so the stub hands back the waiting new sections on it; the
        # about page, which it adds nothing to, keeps its own at the gateway.
        waiting = [self._new(HOME, 1, "Our history"), self._new(ABOUT, 0, "Our values"), self._new(HOME, 2, "Our team")]
        result = drafted(ask=ask, parts=[], waiting=waiting)
        on = [(p.new_section.page_id, p.new_section.name) for p in result.parts if p.new_section is not None]
        assert on[:2] == [(HOME, "Our history"), (HOME, "Our team")]
        assert len(on) == 3 and on[2][0] == HOME and on[2][1] not in ("Our history", "Our team")
        assert result.parts[0].html == waiting[0]["html"]

    def test_an_answer_with_no_new_section_leaves_every_waiting_one_out(self) -> None:
        waiting = [self._new(HOME, 1, "Our history")]
        result = drafted(ask="Make it calmer.", parts=[hero_part()], waiting=waiting)
        assert [p.new_section for p in result.parts] == [None]


# --- the Bedrock path, with a fake client ---------------------------------------------


def _usage(input_tokens: int = 7, output_tokens: int = 3) -> SimpleNamespace:
    return SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_input_tokens=None,
        cache_creation_input_tokens=None,
    )


def _tool(tool_input: Any) -> SimpleNamespace:
    return SimpleNamespace(stop_reason="tool_use", content=[SimpleNamespace(type="tool_use", input=tool_input)], usage=_usage())


def _prose() -> SimpleNamespace:
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="PROSE-SENTINEL")], usage=_usage())


def _bedrock_with(responses: list[Any]) -> tuple[model_module.BedrockChatModel, list[dict[str, Any]]]:
    """A `BedrockChatModel` whose client only streams: no SDK, no network."""
    calls: list[dict[str, Any]] = []
    queue = list(responses)

    @contextlib.contextmanager
    def stream(**kwargs: Any) -> Iterator[Any]:
        calls.append(kwargs)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        yield SimpleNamespace(get_final_message=lambda: answer)

    def create(**kwargs: Any) -> Any:
        raise AssertionError("a design is streamed")

    instance = object.__new__(model_module.BedrockChatModel)
    vars(instance).update(
        _client=SimpleNamespace(messages=SimpleNamespace(create=create, stream=stream)),
        _model_id="anthropic.claude-sonnet-5",
        _max_tokens=32000,
    )
    return instance, calls


GOOD = {"parts": [{"part": "section", "section_id": HERO_ID, "html": "<div></div>", "css": "", "description": "d"}]}


class TestTheBedrockPath:
    def test_one_streamed_unforced_call_with_the_rules_cached_and_the_data_in_the_user_turn(self) -> None:
        bedrock, calls = _bedrock_with([_tool(GOOD)])
        prompt = design_prompt.compose(request())
        result = bedrock.draft_design(prompt=prompt)
        assert (result.tool_called, result.parts) == (True, GOOD["parts"])
        assert result.usage is not None and result.usage.output_tokens == 3
        (call,) = calls
        assert call["max_tokens"] == 32000
        assert "tool_choice" not in call
        assert call["tools"] == [model_module._DESIGN_TOOL]
        assert call["system"][0] == {"type": "text", "text": prompt.stable, "cache_control": {"type": "ephemeral"}}
        assert call["system"][1] == {"type": "text", "text": prompt.volatile}
        assert call["messages"] == [{"role": "user", "content": prompt.user}]

    def test_prose_then_a_tool_call_retries_once_forced_and_sums_the_usage(self) -> None:
        bedrock, calls = _bedrock_with([_prose(), _tool(GOOD)])
        result = bedrock.draft_design(prompt=design_prompt.compose(request()))
        assert calls[1]["tool_choice"] == {"type": "tool", "name": "emit_designs"}
        assert result.usage is not None and result.usage.input_tokens == 14

    def test_no_tool_call_twice_answers_generation_failed_with_both_calls_spent(self, caplog: pytest.LogCaptureFixture) -> None:
        bedrock, _ = _bedrock_with([_prose(), _prose()])
        result = design.handle(request(), model=bedrock, settings=SETTINGS)
        assert isinstance(result, ErrorResponse)
        assert result.error_code == "GENERATION_FAILED"
        assert result.usage is not None and result.usage.input_tokens == 14
        assert "PROSE-SENTINEL" not in caplog.text

    def test_a_forced_retry_that_raises_carries_the_first_call_spent(self) -> None:
        bedrock, _ = _bedrock_with([_prose(), RuntimeError("throttled")])
        with pytest.raises(ModelCallFailed) as exc:
            bedrock.draft_design(prompt=design_prompt.compose(request()))
        assert exc.value.usage.input_tokens == 7

    def test_a_first_call_that_raises_is_raised_as_it_is(self) -> None:
        bedrock, _ = _bedrock_with([RuntimeError("throttled")])
        with pytest.raises(RuntimeError, match="throttled"):
            bedrock.draft_design(prompt=design_prompt.compose(request()))

    def test_the_answer_goes_through_the_same_shape_and_scope_checks(self) -> None:
        stray = copy.deepcopy(GOOD)
        stray["parts"][0]["section_id"] = "not-in-scope"
        bedrock, _ = _bedrock_with([_tool(stray)])
        result = design.handle(request(), model=bedrock, settings=SETTINGS)
        assert isinstance(result, ErrorResponse) and result.error_code == "MODEL_OUTPUT_INVALID"
        assert "(unknown_part)" in result.message

    def test_an_answer_cut_off_at_max_tokens_is_refused_as_truncated_with_its_usage(self) -> None:
        cut = _tool(GOOD)
        cut.stop_reason = "max_tokens"
        bedrock, _ = _bedrock_with([cut])
        result = design.handle(request(), model=bedrock, settings=SETTINGS)
        assert isinstance(result, ErrorResponse) and result.error_code == "MODEL_OUTPUT_INVALID"
        assert "(truncated)" in result.message
        assert result.usage is not None and result.usage.output_tokens == 3


class TestNoNetwork:
    def test_importing_the_design_task_and_the_server_does_not_import_the_sdk(self) -> None:
        # The same subprocess probe as `test_model.TestImportBoundary`, for the
        # modules this task adds; its control lives there.
        probe = (
            "import sys; import app.howto_generation.design, app.howto_generation.server; "
            "print('anthropic' in sys.modules)"
        )
        result = subprocess.run(
            [sys.executable, "-c", probe],
            capture_output=True,
            text=True,
            cwd=Path(__file__).resolve().parent.parent,
            check=True,
        )
        assert result.stdout.strip() == "False"

    def test_the_stub_needs_nothing(self) -> None:
        prompt = design_prompt.compose(request(parts=site_parts(), pages=pages()))
        assert stub_design(prompt).tool_called
