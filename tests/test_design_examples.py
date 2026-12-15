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
import threading
import time
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.config import Settings
from app.howto_generation import design, design_prompt
from app.howto_generation import model as model_module
from app.howto_generation.contracts import DesignPartDraft, DesignResponse, DesignUsage, ErrorResponse
from app.howto_generation.design_prompt import PlannedPart
from app.howto_generation.model import (
    CallControl,
    FakeChatModel,
    ModelCallFailed,
    ModelCallStopped,
    stub_design_part,
    stub_design_plan,
)
from tests.test_design_contract import (
    EXAMPLE_TARGETS,
    FAQ_ID,
    HERO_ID,
    HOME,
    example,
    hero_part,
    new_draft,
    pages,
    request,
    site_parts,
    text,
)

SETTINGS = Settings(HOWTO_GENERATION_MODEL_ID="anthropic.claude-sonnet-5", HOWTO_GENERATION_BUILD_VERSION="")
CUSTOM_ID = "7d1c2b3a-0000-4000-8000-0000000000cc"
FEED_ID = "7d1c2b3a-0000-4000-8000-0000000000fe"


def feed_part() -> dict[str, Any]:
    """A placed collection feed, which draws records, with a design of its own."""
    return hero_part(
        section_id=FEED_ID,
        template="collection_feed",
        variant="Cards",
        name="Collection feed",
        fields=[text("heading")],
        records=True,
    )


def scope_for(template: str | None) -> dict[str, Any]:
    """The default request, plus a section of the example's type when none in it has one."""
    return {"parts": [*site_parts(), feed_part()]} if template == "collection_feed" else {}


def asked(name: str) -> str:
    """A worked example's own ask, from its about.md."""
    about = example(name)["about"]
    return about[about.index("**Asked:**") :].split("\n\n", 1)[0]


def drafted(**overrides: Any) -> DesignResponse:
    result = design.handle(request(**overrides), model=FakeChatModel(), settings=SETTINGS)
    assert isinstance(result, DesignResponse), result
    return result


def labelled(result: DesignResponse) -> dict[str, DesignPartDraft]:
    return {p.label: p for p in result.parts}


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
        part, template = EXAMPLE_TARGETS[name]
        result = drafted(ask=asked(name), **scope_for(template))
        assert len(result.parts) == 1
        got, want = result.parts[0], example(name)
        assert (got.html, got.css, got.js) == (want["html"], want["css"], want["js"])
        assert got.part == part
        if template == "hero_split":
            assert got.section_id == HERO_ID
        if template == "collection_feed":
            assert got.section_id == FEED_ID
        if template == "custom_code":
            # No Custom code section in scope: a new one, keyed by the
            # example's name, after the last section of the first page.
            assert got.new_section is not None
            assert (got.new_section.key, got.new_section.page_id, got.new_section.after) == (name, HOME, FAQ_ID)

    def test_a_custom_code_example_restyles_a_custom_code_section_in_scope(self) -> None:
        custom = hero_part(section_id=CUSTOM_ID, template="custom_code", fields=[], name="Story")
        result = drafted(ask=asked("history-timeline"), parts=[custom])
        assert (result.parts[0].section_id, result.parts[0].new_section) == (CUSTOM_ID, None)

    def test_a_custom_code_example_is_not_added_where_the_site_takes_no_new_section(self) -> None:
        # The example's own ask says "Add a section": refused before any call (D8).
        refused = design.handle(
            request(ask=asked("history-timeline"), parts=[hero_part()], can_add_sections=False),
            model=FakeChatModel(),
            settings=SETTINGS,
        )
        assert isinstance(refused, ErrorResponse) and refused.error_code == "NEW_SECTIONS_UNAVAILABLE"
        # Asked without saying so, the stub restyles what is in scope instead.
        ask = "Our history as a timeline, year by year, with photos"
        assert design.asks_for_new_sections(ask) is False
        result = drafted(ask=ask, parts=[hero_part()], can_add_sections=False)
        assert [p.label for p in result.parts] == [HERO_ID]
        assert result.parts[0].html != example("history-timeline")["html"]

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
        assert [(c.call, c.part) for c in a.audit.calls] == [("plan", None), ("part", HERO_ID)]


# --- an unmatched ask ---------------------------------------------------------------


class TestAnUnmatchedAsk:
    ASK = "Make it calmer."

    def test_every_part_in_scope_gets_a_minimal_design_marking_what_it_must(self) -> None:
        by = labelled(drafted(ask=self.ASK))
        assert list(by) == ["layout", "header", "footer", HERO_ID, FAQ_ID]
        layout = by["layout"].html
        for slot in ("header", "sections", "footer"):
            assert layout.count(f'data-mw-slot="{slot}"') == 1
        header = by["header"].html
        assert 'data-mw-menu="main"' in header
        # The header's own enhancer is required; the announcement only when the bar is shown.
        assert 'data-mw-enhance="header"' in header and 'data-mw-enhance="announcement"' not in header
        assert {f["key"] for f in fields_of(header)} == {"label", "link"}
        footer = by["footer"].html
        assert 'data-mw-slot="forms"' in footer
        assert 'data-mw-group="links"' in footer
        assert {f["key"] for f in fields_of(footer)} == {"label", "link"}
        hero = fields_of(by[HERO_ID].html)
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
        assert 'data-mw-group="bullets"' in by[HERO_ID].html
        assert 'data-mw-enhance="accordion"' in by[FAQ_ID].html

    def test_more_parts_in_scope_than_one_draft_changes_drafts_six_and_says_so_in_needs_more_alone(self) -> None:
        sections = [hero_part(section_id=f"7d1c2b3a-0000-4000-8000-00000000020{i}") for i in range(8)]
        result = drafted(ask=self.ASK, parts=sections)
        assert len(result.parts) == 6
        assert result.needs_more is True
        assert result.notes == ["This is a stub design, written without a model."]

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

    def test_nothing_in_scope_adds_a_minimal_custom_code_section_that_starts_empty(self) -> None:
        result = drafted(ask=self.ASK, parts=[])
        new = result.parts[0].new_section
        assert new is not None and (new.key, new.page_id, new.after) == ("new-section", HOME, FAQ_ID)
        assert [f["key"] for f in fields_of(result.parts[0].html)] == ["heading", "body"]
        assert new.content == {}

    def test_nothing_in_scope_on_a_site_that_takes_no_new_section_is_a_decline(self) -> None:
        result = drafted(ask=self.ASK, parts=[], can_add_sections=False)
        assert result.parts == [] and len(result.notes) == 1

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
        new = result.parts[0].new_section
        assert new is not None and "calmer" not in json.dumps(new.content)

    def test_draft_marks_every_field_for_a_predefined_hero(self) -> None:
        result = drafted(ask="a hero with the photo full-bleed and the headline over it", parts=[hero_part()])
        keys = {f["key"] for f in fields_of(result.parts[0].html)}
        assert {"eyebrow", "headline", "subhead", "image", "primaryHref"} <= keys


class TestRevising:
    def test_the_waiting_draft_reaches_its_part_call(self) -> None:
        waiting = {
            "part": "section",
            "section_id": HERO_ID,
            "html": "<div>WAITING-SENTINEL</div>",
            "css": "",
            "description": "d",
        }
        model = FakeChatModel()
        design.handle(request(waiting=[waiting], ask="Bigger headline"), model=model, settings=SETTINGS)
        (prompt,) = [p for p in model.design_part_calls if p.target is not None and p.target.label == HERO_ID]
        data = json.loads(prompt.user.split(f"<data-{prompt.nonce}>")[1].split(f"</data-{prompt.nonce}>")[0])
        assert (data["from"], data["current"]["html"]) == ("waiting", "<div>WAITING-SENTINEL</div>")

    def test_waiting_new_sections_are_known_by_key_and_not_sent_back_unchanged(self) -> None:
        # design-4: the gateway lays an answer over the waiting draft by key,
        # so a waiting new section the answer does not hold stays as it is.
        result = drafted(ask="Make it calmer.", parts=[], waiting=[new_draft("story")])
        assert [p.label for p in result.parts] == ["new:new-section"]


# --- the Bedrock path, with a fake client ---------------------------------------------


def _usage(input_tokens: int = 7, output_tokens: int = 3) -> SimpleNamespace:
    return SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_input_tokens=None,
        cache_creation_input_tokens=None,
    )


def _tool(tool_input: Any, name: str = "emit_design") -> SimpleNamespace:
    """An answer through the tool `name`: the part's unless named."""
    block = SimpleNamespace(type="tool_use", name=name, input=tool_input)
    return SimpleNamespace(stop_reason="tool_use", content=[block], usage=_usage())


def _prose() -> SimpleNamespace:
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="PROSE-SENTINEL")], usage=_usage())


class _Stream:
    """A streamed answer as the SDK gives it (`anthropic.lib.streaming`):
    `message_start` reports the input and one output token, the content
    arrives as deltas (thinking, then the tool's JSON) while the snapshot's
    output count stays at that one token, and only `message_delta` reports
    the output, before `message_stop`. `on_event` runs as each event
    arrives; `after` once the final message is read. `closed` says whether
    the stream was closed."""

    def __init__(self, answer: Any, on_event: Any = None, after: Any = None) -> None:
        self._answer, self._on_event, self._after = answer, on_event, after
        self.current_message_snapshot: Any = None
        self.closed = False

    def _events(self) -> Iterator[Any]:
        final = self._answer.usage
        started = SimpleNamespace(**vars(final))
        started.output_tokens = 1
        self.current_message_snapshot = SimpleNamespace(usage=started)
        yield SimpleNamespace(type="message_start")
        for delta in _deltas(self._answer):
            yield SimpleNamespace(type="content_block_delta", index=0, delta=delta)
            # The SDK's derived event, beside the raw one: not counted twice.
            yield SimpleNamespace(type=delta.type.removesuffix("_delta"), snapshot="")
        yield SimpleNamespace(type="content_block_delta", index=0, delta=SimpleNamespace(type="signature_delta", signature="s" * 400))
        self.current_message_snapshot = SimpleNamespace(usage=final)
        yield SimpleNamespace(type="message_delta", usage=final)
        yield SimpleNamespace(type="message_stop")

    def __iter__(self) -> Iterator[Any]:
        for event in self._events():
            if self._on_event is not None:
                self._on_event(event)
            yield event

    def get_final_message(self) -> Any:
        if self._after is not None:
            self._after()
        return self._answer


#: The characters of thinking every fake answer streams before its content.
THOUGHT = "t" * 400


def _deltas(answer: Any) -> list[Any]:
    """What a fake answer streams: its thinking, then each block's text or
    tool JSON in 100-character pieces."""
    pieces = [SimpleNamespace(type="thinking_delta", thinking=THOUGHT)]
    for block in answer.content:
        if block.type == "tool_use":
            raw, kind, key = json.dumps(block.input), "input_json_delta", "partial_json"
        else:
            raw, kind, key = block.text, "text_delta", "text"
        pieces += [SimpleNamespace(type=kind, **{key: raw[i : i + 100]}) for i in range(0, len(raw), 100)]
    return pieces


def _streamed(answer: Any) -> int:
    """The characters a fake answer streams: thinking, text and tool JSON."""
    return sum(len(getattr(d, {"thinking_delta": "thinking", "text_delta": "text"}.get(d.type, "partial_json"))) for d in _deltas(answer))


def _bedrock_with(
    responses: list[Any], on_event: Any = None, after: Any = None
) -> tuple[model_module.BedrockChatModel, list[dict[str, Any]], list[_Stream]]:
    """A `BedrockChatModel` whose client only streams: no SDK, no network."""
    calls: list[dict[str, Any]] = []
    streams: list[_Stream] = []
    queue = list(responses)
    lock = threading.Lock()

    @contextlib.contextmanager
    def stream(**kwargs: Any) -> Iterator[Any]:
        with lock:
            calls.append(kwargs)
            answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            # A provider that answers late: the call waits inside the opening.
            answer = answer()
        opened = _Stream(answer, on_event, after)
        streams.append(opened)
        try:
            yield opened
        finally:
            opened.closed = True

    def create(**kwargs: Any) -> Any:
        raise AssertionError("a design is streamed")

    instance = object.__new__(model_module.BedrockChatModel)
    vars(instance).update(
        _client=SimpleNamespace(messages=SimpleNamespace(create=create, stream=stream)),
        _model_id="anthropic.claude-sonnet-5",
        _max_tokens=32000,
        _design_max_tokens=64000,
    )
    return instance, calls, streams


PLAN = {"direction": "Calm.", "parts": [{"part": "section", "section_id": HERO_ID, "brief": "Bolder."}]}
PLAN_TOOL = "emit_design_plan"
#: Both design tools, in this order, in every design call (S4).
DESIGN_TOOLS = [model_module._DESIGN_PLAN_TOOL, model_module._DESIGN_PART_TOOL]
PART = {"html": "<div></div>", "css": "", "description": "d"}


def _target() -> PlannedPart:
    return PlannedPart(part="section", section_id=HERO_ID, brief="Bolder.")


def _part_prompt() -> design_prompt.DesignPrompt:
    req = request()
    return design_prompt.compose_part(req, _target(), direction="Calm.", stable=design_prompt.stable_half(req))


class TestTheBedrockPath:
    def test_the_plan_is_one_streamed_unforced_call_with_the_rules_cached_and_the_data_in_the_user_turn(self) -> None:
        bedrock, calls, _ = _bedrock_with([_tool(PLAN, PLAN_TOOL)])
        prompt = design_prompt.compose_plan(request())
        control = CallControl()
        result = bedrock.plan_design(prompt=prompt, control=control)
        assert (result.tool_called, result.answer) == (True, PLAN)
        assert result.usage is not None and result.usage.output_tokens == 3
        assert control.spent == DesignUsage(input_tokens=7, output_tokens=3)
        (call,) = calls
        assert call["max_tokens"] == 64000 and "tool_choice" not in call and "timeout" not in call
        assert call["tools"] == DESIGN_TOOLS
        assert call["system"][0] == {"type": "text", "text": prompt.stable, "cache_control": {"type": "ephemeral"}}
        assert call["system"][1] == {"type": "text", "text": prompt.volatile}
        assert call["messages"] == [{"role": "user", "content": prompt.user}]

    def test_a_part_is_one_streamed_call_through_the_part_tool(self) -> None:
        bedrock, calls, _ = _bedrock_with([_tool(PART)])
        prompt = _part_prompt()
        result = bedrock.draft_design_part(prompt=prompt, control=CallControl())
        assert result.answer == PART
        (call,) = calls
        assert call["tools"] == DESIGN_TOOLS and call["max_tokens"] == 64000
        assert call["system"][0]["text"] == prompt.stable and call["messages"][0]["content"] == prompt.user

    def test_every_design_call_bounds_its_thinking_by_effort_and_keeps_its_whole_budget(self) -> None:
        # B2 `design-answer-always-has-room`. Sonnet 5 refuses `budget_tokens`
        # (a 400), so effort is the bound on thinking; at the default `high`
        # drafts spent the whole budget thinking and answered nothing. The
        # budget itself is never cut: all 64000 tokens stay the answer's room.
        bedrock, calls, _ = _bedrock_with([_prose(), _tool(PLAN, PLAN_TOOL), _tool(PART)])
        bedrock.plan_design(prompt=design_prompt.compose_plan(request()), control=CallControl())
        bedrock.draft_design_part(prompt=_part_prompt(), control=CallControl())
        assert [c["output_config"] for c in calls] == [{"effort": "medium"}] * 3
        assert [c["thinking"] for c in calls] == [{"type": "adaptive"}] * 3
        assert [c["max_tokens"] for c in calls] == [64000] * 3

    def test_the_plan_tool_caps_its_parts_at_six(self) -> None:
        assert model_module._DESIGN_PLAN_TOOL["input_schema"]["properties"]["parts"]["maxItems"] == 6

    def test_prose_then_a_tool_call_retries_once_forced_and_sums_the_usage(self) -> None:
        bedrock, calls, _ = _bedrock_with([_prose(), _tool(PLAN, PLAN_TOOL)])
        control = CallControl()
        result = bedrock.plan_design(prompt=design_prompt.compose_plan(request()), control=control)
        assert calls[1]["tool_choice"] == {"type": "tool", "name": "emit_design_plan"}
        assert [c["max_tokens"] for c in calls] == [64000, 64000]
        assert result.usage is not None and result.usage.input_tokens == 14
        assert control.spent.input_tokens == 14

    def test_no_tool_call_twice_answers_generation_failed_with_both_calls_spent(self, caplog: pytest.LogCaptureFixture) -> None:
        bedrock, _, _ = _bedrock_with([_prose(), _prose()])
        result = design.handle(request(), model=bedrock, settings=SETTINGS)
        assert isinstance(result, ErrorResponse)
        assert result.error_code == "GENERATION_FAILED"
        assert result.usage is not None and result.usage.input_tokens == 14
        assert "PROSE-SENTINEL" not in caplog.text

    def test_a_forced_retry_that_raises_carries_what_was_spent(self) -> None:
        bedrock, _, _ = _bedrock_with([_prose(), RuntimeError("throttled")])
        with pytest.raises(ModelCallFailed) as exc:
            bedrock.plan_design(prompt=design_prompt.compose_plan(request()), control=CallControl())
        assert exc.value.usage.input_tokens == 7

    def test_a_first_call_that_raises_is_raised_as_it_is_and_answered_with_what_was_measured(self) -> None:
        bedrock, _, _ = _bedrock_with([RuntimeError("throttled")])
        with pytest.raises(RuntimeError, match="throttled"):
            bedrock.plan_design(prompt=design_prompt.compose_plan(request()), control=CallControl())
        bedrock, _, _ = _bedrock_with([RuntimeError("throttled")])
        result = design.handle(request(), model=bedrock, settings=SETTINGS)
        assert isinstance(result, ErrorResponse) and result.error_code == "GENERATION_FAILED"
        assert result.usage is not None and result.usage.input_tokens == 0

    def test_a_plan_then_its_parts_end_to_end(self) -> None:
        bedrock, calls, _ = _bedrock_with([_tool(PLAN, PLAN_TOOL), _tool(PART)])
        result = design.handle(request(), model=bedrock, settings=SETTINGS)
        assert isinstance(result, DesignResponse), result
        assert [p.label for p in result.parts] == [HERO_ID]
        assert [c["tools"] for c in calls] == [DESIGN_TOOLS, DESIGN_TOOLS]
        assert result.usage.input_tokens == 14 and [c.call for c in result.audit.calls] == ["plan", "part"]

    def test_the_answer_goes_through_the_same_shape_and_scope_checks(self) -> None:
        stray = copy.deepcopy(PLAN)
        stray["parts"][0]["section_id"] = "not-in-scope"
        bedrock, _, _ = _bedrock_with([_tool(stray, PLAN_TOOL)])
        result = design.handle(request(), model=bedrock, settings=SETTINGS)
        assert isinstance(result, ErrorResponse) and result.error_code == "MODEL_OUTPUT_INVALID"
        assert "(unknown_part)" in result.message

    def test_an_answer_cut_off_at_max_tokens_is_refused_as_truncated_with_its_usage(self) -> None:
        cut = _tool(PART)
        cut.stop_reason = "max_tokens"
        bedrock, _, _ = _bedrock_with([_tool(PLAN, PLAN_TOOL), cut])
        result = design.handle(request(), model=bedrock, settings=SETTINGS)
        assert isinstance(result, ErrorResponse) and result.error_code == "MODEL_OUTPUT_INVALID"
        assert "(truncated)" in result.message
        assert result.usage is not None and result.usage.output_tokens == 6


class TestTheCache:
    """S4: the plan writes the cache and every part reads it. A cached
    prefix is the tools, then the system blocks up to the breakpoint, so
    both are byte-identical for the plan and every part: the same two tools,
    then the rules and the worked examples as the one cached block, each
    call's task in a later block."""

    def test_the_rules_and_examples_come_first_as_the_one_cached_block_and_each_calls_task_after(self) -> None:
        req = request()
        bedrock, calls, _ = _bedrock_with([_tool(PLAN, PLAN_TOOL), _tool(PART)])
        assert isinstance(design.handle(req, model=bedrock, settings=SETTINGS), DesignResponse)
        plan, part = calls
        for call, task in ((plan, design_prompt.PLAN_SYSTEM), (part, design_prompt.PART_SYSTEM)):
            cached, rest = call["system"]
            assert cached["cache_control"] == {"type": "ephemeral"} and "cache_control" not in rest
            assert cached["text"].startswith("THE DESIGN RULES") and req.rules in cached["text"]
            assert task not in cached["text"] and rest["text"].startswith(task)
            assert all(e.html in cached["text"] for e in req.examples)
        assert plan["system"][0] == part["system"][0]
        assert plan["tools"] == part["tools"] == DESIGN_TOOLS

    def test_an_answer_through_the_other_tool_is_retried_forced_to_its_own(self) -> None:
        # Both tools are offered so the prefix is shared; the plan answering
        # through the part's tool is a wrong channel, retried once forced.
        bedrock, calls, _ = _bedrock_with([_tool(PART), _tool(PLAN, PLAN_TOOL)])
        result = bedrock.plan_design(prompt=design_prompt.compose_plan(request()), control=CallControl())
        assert result.answer == PLAN
        assert calls[1]["tool_choice"] == {"type": "tool", "name": PLAN_TOOL}
        assert calls[1]["tools"] == calls[0]["tools"] == DESIGN_TOOLS


class TestAStoppedCall:
    def test_what_a_call_spends_is_kept_as_it_streams_and_counted_once_the_provider_reports_it(self) -> None:
        seen: list[DesignUsage] = []
        control = CallControl()
        bedrock, _, _ = _bedrock_with([_tool(PART)], on_event=lambda event: seen.append(control.spent))
        bedrock.draft_design_part(prompt=_part_prompt(), control=control)
        # Each event's usage is read after it arrives: nothing counted before
        # the first but marked estimated (the call is open), then the input
        # reported and the output estimated, then the provider's own count
        # once `message_delta` arrived.
        assert seen[0] == DesignUsage(estimated=True)
        assert seen[1] == DesignUsage(input_tokens=7, output_tokens=1, estimated=True)
        assert all(u.estimated and u.input_tokens == 7 for u in seen[1:-1])
        assert control.spent == DesignUsage(input_tokens=7, output_tokens=3)

    def test_a_call_stopped_before_the_provider_reports_its_output_estimates_it_from_what_streamed(self) -> None:
        # B1: the SDK's usage holds the output at one token until
        # `message_delta`, which a stopped call never reads.
        control = CallControl()
        answer = _tool(PART)

        def stop_after_the_content(event: Any) -> None:
            if event.type == "content_block_delta" and event.delta.type == "signature_delta":
                control.stop.set()

        bedrock, _, streams = _bedrock_with([answer], on_event=stop_after_the_content)
        with pytest.raises(ModelCallStopped) as exc:
            bedrock.draft_design_part(prompt=_part_prompt(), control=control)
        counted = -(-_streamed(answer) // model_module.STREAMED_CHARS_PER_TOKEN)
        assert counted > 100
        assert exc.value.usage == DesignUsage(input_tokens=7, output_tokens=counted, estimated=True)
        assert control.spent == exc.value.usage and streams[0].closed

    def test_a_stop_mid_stream_closes_it_and_carries_what_was_spent(self) -> None:
        control = CallControl()
        bedrock, _, streams = _bedrock_with([_tool(PART)], on_event=lambda event: control.stop.set())
        with pytest.raises(ModelCallStopped) as exc:
            bedrock.draft_design_part(prompt=_part_prompt(), control=control)
        assert exc.value.usage == DesignUsage(input_tokens=7, output_tokens=1, estimated=True)
        assert control.spent == exc.value.usage
        assert streams[0].closed

    def test_a_draft_stopped_at_its_deadline_answers_with_the_estimate_marked(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # The plan answers; the part is still streaming at the deadline.
        monkeypatch.setattr(design, "_deadline", lambda req, settings: time.monotonic() + 0.3)
        starts: list[Any] = []

        def slow_part(event: Any) -> None:
            starts.extend([event] if event.type == "message_start" else [])
            if len(starts) == 2 and event.type == "content_block_delta" and event.delta.type == "signature_delta":
                time.sleep(1)

        bedrock, _, _ = _bedrock_with([_tool(PLAN, PLAN_TOOL), _tool(PART)], on_event=slow_part)
        result = design.handle(request(), model=bedrock, settings=SETTINGS)
        assert isinstance(result, ErrorResponse) and result.error_code == "TIMED_OUT"
        counted = -(-_streamed(_tool(PART)) // model_module.STREAMED_CHARS_PER_TOKEN)
        assert result.usage == DesignUsage(input_tokens=14, output_tokens=3 + counted, estimated=True)
        assert result.model_dump(mode="json")["usage"]["estimated"] is True

    def test_a_call_with_no_outcome_after_the_grace_marks_the_draft_estimated(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Fix 2, item 1: the part's request is still waiting for the provider
        # (no event yet) past the deadline and the grace. Its input may be
        # billed, so the answer's usage is a lower bound, marked.
        monkeypatch.setattr(design, "_deadline", lambda req, settings: time.monotonic() + 0.3)
        monkeypatch.setattr(design, "STOP_GRACE_SECONDS", 0.1)
        release = threading.Event()

        def late() -> Any:
            release.wait(5)
            return _tool(PART)

        bedrock, _, _ = _bedrock_with([_tool(PLAN, PLAN_TOOL), late])
        try:
            result = design.handle(request(), model=bedrock, settings=SETTINGS)
        finally:
            release.set()
        assert isinstance(result, ErrorResponse) and result.error_code == "TIMED_OUT"
        assert result.usage == DesignUsage(input_tokens=7, output_tokens=3, estimated=True)

    def test_a_call_the_provider_reported_is_not_estimated_and_its_retry_is_until_reported(self) -> None:
        seen: list[DesignUsage] = []
        control = CallControl()
        starts: list[Any] = []

        def at_the_retrys_start(event: Any) -> None:
            starts.extend([event] if event.type == "message_start" else [])
            if len(starts) == 2 and event.type == "message_start":
                seen.append(control.spent)

        bedrock, _, _ = _bedrock_with([_prose(), _tool(PLAN, PLAN_TOOL)], on_event=at_the_retrys_start)
        bedrock.plan_design(prompt=design_prompt.compose_plan(request()), control=control)
        # Opened on the first call's reported usage, marked until it reports.
        assert seen == [DesignUsage(input_tokens=7, output_tokens=3, estimated=True)]
        assert control.spent == DesignUsage(input_tokens=14, output_tokens=6)

    def test_a_stop_during_the_forced_retry_is_a_stop_not_a_failure(self) -> None:
        # S1: the retry's own stop is raised as it is, never turned into
        # ModelCallFailed, which the draft would answer as its own failure.
        control = CallControl()
        starts: list[Any] = []

        def stop_in_the_retry(event: Any) -> None:
            starts.extend([event] if event.type == "message_start" else [])
            if len(starts) == 2:
                control.stop.set()

        bedrock, calls, streams = _bedrock_with([_prose(), _tool(PLAN, PLAN_TOOL)], on_event=stop_in_the_retry)
        with pytest.raises(ModelCallStopped) as exc:
            bedrock.plan_design(prompt=design_prompt.compose_plan(request()), control=control)
        assert type(exc.value) is ModelCallStopped and len(calls) == 2 and streams[1].closed
        # The first call as reported, the retry as far as it got.
        assert exc.value.usage == DesignUsage(input_tokens=14, output_tokens=4, estimated=True)

    def test_a_call_told_to_stop_before_its_retry_opens_no_retry(self) -> None:
        # S1: told to stop while the prose answer was read, the call stops
        # there and sends nothing more.
        control = CallControl()
        bedrock, calls, _ = _bedrock_with([_prose(), _tool(PLAN, PLAN_TOOL)], after=control.stop.set)
        with pytest.raises(ModelCallStopped) as exc:
            bedrock.plan_design(prompt=design_prompt.compose_plan(request()), control=control)
        assert len(calls) == 1
        assert exc.value.usage == DesignUsage(input_tokens=7, output_tokens=3)

    def test_a_call_with_a_deadline_waits_for_the_model_no_longer_than_the_time_left(self) -> None:
        bedrock, calls, _ = _bedrock_with([_prose(), _tool(PART)])
        before = time.monotonic()
        bedrock.draft_design_part(prompt=_part_prompt(), control=CallControl(deadline=before + 100))
        assert [round(c["timeout"]) for c in calls] == [100, 100]
        assert all(c["timeout"] <= 100 for c in calls)

    def test_a_call_told_to_stop_before_it_starts_sends_nothing(self) -> None:
        control = CallControl()
        control.stop.set()
        bedrock, calls, _ = _bedrock_with([_tool(PART)])
        with pytest.raises(ModelCallStopped):
            bedrock.draft_design_part(prompt=_part_prompt(), control=control)
        assert calls == []

    def test_the_article_path_still_reads_the_final_message_whole(self) -> None:
        # No control: the article and section copy read as before.
        bedrock, _, streams = _bedrock_with([_tool({"title": "t", "sections": []})])
        data, usage, _, _ = bedrock._stream_tool_call(stable="s", volatile="v", user_text="u", tool={"name": "x"}, label="article")
        assert usage.input_tokens == 7 and streams[0].current_message_snapshot is None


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
        req = request(parts=site_parts(), pages=pages())
        plan = stub_design_plan(design_prompt.compose_plan(req))
        assert plan.tool_called
        part = design_prompt.compose_part(req, _target(), direction="d", stable=design_prompt.stable_half(req))
        assert stub_design_part(part).tool_called
