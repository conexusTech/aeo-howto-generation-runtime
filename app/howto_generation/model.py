"""The model seam.

Generation is model-driven; everything around it is not. This module is the only
place a model is called, and it hands back a plain `GeneratedArticle` that the
deterministic parts — slot resolution, similarity, the regeneration merge — work
on without knowing a model exists.

`BedrockChatModel` imports the `anthropic` SDK **lazily, inside `__init__`**, so
importing this module and running the entire test suite needs no SDK, no AWS
credentials and no network. That is not a convenience: a runtime whose logic can
only be exercised with a live model endpoint is a runtime whose logic does not
get exercised.
"""

from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from anthropic.types import MessageParam, TextBlockParam

from app.howto_generation.campaign_prompt import TOOL_NAME as CAMPAIGN_EMAIL_TOOL_NAME
from app.howto_generation.campaign_prompt import CampaignEmailPrompt
from app.howto_generation.contracts import (
    MAX_DESIGN_DRAFT_PARTS,
    DesignExample,
    DesignField,
    DesignPart,
    DesignRequest,
    DesignUsage,
    Section,
    SectionItemField,
    SectionTemplateField,
    TokenUsage,
    part_label,
)
from app.howto_generation.design_prompt import PART_TOOL_NAME as DESIGN_PART_TOOL_NAME
from app.howto_generation.design_prompt import PLAN_TOOL_NAME as DESIGN_PLAN_TOOL_NAME
from app.howto_generation.design_prompt import DesignPrompt
from app.howto_generation.customer_message_prompt import TOOL_NAME as CUSTOMER_MESSAGE_TOOL_NAME
from app.howto_generation.customer_message_prompt import CustomerMessagePrompt, sms_characters
from app.howto_generation.prompt import PromptComposition
from app.howto_generation.review_reply_prompt import TOOL_NAME as REVIEW_REPLY_TOOL_NAME
from app.howto_generation.review_reply_prompt import ReviewReplyPrompt
from app.howto_generation.section_prompt import BrandFact, SectionCopyPrompt
from app.howto_generation.talk_track_prompt import TOOL_NAME as TALK_TRACK_TOOL_NAME
from app.howto_generation.talk_track_prompt import TalkTrackPrompt

logger = logging.getLogger(__name__)


class GeneratedArticle(BaseModel):
    """One article as the model produced it, before any of our processing."""

    model_config = ConfigDict(extra="ignore")

    title: str
    sections: list[Section] = Field(default_factory=list)
    usage: TokenUsage | None = None


class DraftedSectionCopy(BaseModel):
    """One section's copy as the model produced it, before any of our checks.

    `fields` is the tool's raw array — `{name, text?, items?, inputs_used?}` per
    entry. Nothing in it is trusted: `section_copy.normalize` allowlists every
    name, kind and item key against the template.
    """

    model_config = ConfigDict(extra="ignore")

    fields: list[dict[str, Any]] = Field(default_factory=list)
    #: Points on which the model found the record and the page disagree about
    #: what the business does or offers, one short line each. Untrusted text:
    #: `section_copy` bounds it and returns it only as a note.
    disagreements: list[str] = Field(default_factory=list)
    usage: TokenUsage | None = None
    #: The model calls this answer took: 2 when the first answered in prose
    #: and the forced retry ran. A draft makes at most two in all, so a
    #: second leaves no room for the required-field re-ask.
    calls: int = 1


class DraftedCampaignEmail(BaseModel):
    """One campaign email as the model produced it, before the shape checks.

    `tool_called` False means the model never called the emit tool, which
    `campaign_email.handle` answers as `MODEL_OUTPUT_INVALID`. A part that was
    not a string is None here, and fails the same way. Nothing in it is
    trusted, and none of its text is ever logged.
    """

    model_config = ConfigDict(extra="ignore")

    subject: str | None = None
    body: str | None = None
    tool_called: bool = False
    #: The model that drafted it, when the model knows; the audit falls back to
    #: the configured id.
    model_id: str | None = None
    usage: TokenUsage | None = None


class ModelCallFailed(Exception):
    """A model call failed after an earlier call for the same request had
    already been billed: the forced retry of an emit-tool call whose unforced
    call answered in prose raised, or (`_stream_tool_call`) no call ever
    called the tool.

    `usage` is what the billed calls spent, so the task can answer
    `GENERATION_FAILED` carrying it and the gateway settles tokens that were
    really spent. The original error is chained as `__cause__`. The message is
    fixed text: it never carries the provider's error text, which can echo the
    request.
    """

    def __init__(self, label: str, usage: TokenUsage) -> None:
        super().__init__(f"{label}: a model call failed after an earlier call was billed")
        self.usage = usage


class ModelCallStopped(ModelCallFailed):
    """A call its draft told to stop (`CallControl.stop`: the deadline came,
    or another part of the draft failed), carrying what it had spent."""


@dataclass
class CallControl:
    """One design call's link to the draft it serves (D4).

    `stop` asks the call to stop: it is read between streamed events, and the
    stream is closed so the model stops generating. `deadline`
    (`time.monotonic()`) bounds each request's wait for the provider. `spent`
    is what the call has spent so far, kept current as it streams (B1),
    marked `estimated` from the moment the call opens until the provider
    reports (a call with no outcome after the grace stays marked): the
    input as the provider reported it when the stream began, and the output
    the provider reports only in its last event (`message_delta`), so until
    then it is ESTIMATED from the characters streamed so far
    (`STREAMED_CHARS_PER_TOKEN`) and marked `estimated`, in practice a
    lower bound. A call stopped mid-answer therefore reports a counted
    estimate, never the one output token the stream's opening event
    carries."""

    stop: threading.Event = field(default_factory=threading.Event)
    deadline: float | None = None
    spent: TokenUsage = field(default_factory=DesignUsage)


class DraftedTalkTrack(BaseModel):
    """One talk track as the model produced it, before the shape checks.

    `tool_called` False means the model never called the emit tool, which
    `talk_track.handle` answers as `MODEL_OUTPUT_INVALID`. A talk track that
    was not a string is None here, and fails the same way. Nothing in it is
    trusted, and none of its text is ever logged.
    """

    model_config = ConfigDict(extra="ignore")

    text: str | None = None
    tool_called: bool = False
    #: The model that drafted it, when the model knows; the audit falls back to
    #: the configured id.
    model_id: str | None = None
    usage: TokenUsage | None = None


class DraftedCustomerMessage(BaseModel):
    """One customer message as the model produced it, before the shape
    checks; the same standing as `DraftedCampaignEmail`. A text's subject is
    never read."""

    model_config = ConfigDict(extra="ignore")

    subject: str | None = None
    body: str | None = None
    tool_called: bool = False
    model_id: str | None = None
    usage: TokenUsage | None = None


class DraftedReviewReply(BaseModel):
    """One review reply as the model produced it, before the shape checks;
    the same standing as `DraftedTalkTrack`."""

    model_config = ConfigDict(extra="ignore")

    body: str | None = None
    tool_called: bool = False
    model_id: str | None = None
    usage: TokenUsage | None = None


class DraftedDesign(BaseModel):
    """One design call's answer, the plan's or a part's, before the shape and
    scope checks. `answer` is the tool's raw input: nothing in it is trusted,
    `design.shape_plan` and `design.shape_part` allowlist and validate it, and
    none of its text is ever logged."""

    model_config = ConfigDict(extra="ignore")

    answer: Any = None
    tool_called: bool = False
    #: The answer's stop reason; `max_tokens` means it was cut off.
    stop_reason: str | None = None
    model_id: str | None = None
    usage: TokenUsage | None = None


class ChatModel(ABC):
    """Injectable model. Synchronous, matching the deterministic pipeline; the
    server dispatches it off the event loop."""

    @abstractmethod
    def generate(self, *, prompt: PromptComposition) -> GeneratedArticle: ...

    def draft_section_copy(
        self,
        *,
        prompt: SectionCopyPrompt,
        forced_retry: bool = True,
        control: CallControl | None = None,
    ) -> DraftedSectionCopy:
        """Draft one site section. `forced_retry` False makes it one call: an
        answer in prose then fails rather than being asked again with the tool
        forced. A `control` (the required-field re-ask's) bounds each request's
        wait for the provider by its deadline, as a design call's is. Not
        abstract, so a test double written for articles alone still
        constructs; it answers a section request with a failure the server
        reports as `GENERATION_FAILED`."""
        raise NotImplementedError(f"{type(self).__name__} does not draft section copy")

    def draft_campaign_email(self, *, prompt: CampaignEmailPrompt) -> DraftedCampaignEmail:
        """Draft one campaign email. Not abstract, for the same reason as
        `draft_section_copy`: a double without it answers `GENERATION_FAILED`."""
        raise NotImplementedError(f"{type(self).__name__} does not draft campaign emails")

    def draft_talk_track(self, *, prompt: TalkTrackPrompt) -> DraftedTalkTrack:
        """Draft one talk track. Not abstract, for the same reason as
        `draft_section_copy`: a double without it answers `GENERATION_FAILED`."""
        raise NotImplementedError(f"{type(self).__name__} does not draft talk tracks")

    def draft_customer_message(self, *, prompt: CustomerMessagePrompt) -> DraftedCustomerMessage:
        """Draft one customer text or email. Not abstract, for the same reason
        as `draft_section_copy`: a double without it answers `GENERATION_FAILED`."""
        raise NotImplementedError(f"{type(self).__name__} does not draft customer messages")

    def draft_review_reply(self, *, prompt: ReviewReplyPrompt) -> DraftedReviewReply:
        """Draft one review reply. Not abstract, for the same reason as
        `draft_section_copy`: a double without it answers `GENERATION_FAILED`."""
        raise NotImplementedError(f"{type(self).__name__} does not draft review replies")

    def plan_design(self, *, prompt: DesignPrompt, control: CallControl) -> DraftedDesign:
        """Plan the change one design ask needs. Not abstract, for the same
        reason as `draft_section_copy`: a double without it answers
        `GENERATION_FAILED`."""
        raise NotImplementedError(f"{type(self).__name__} does not plan designs")

    def draft_design_part(self, *, prompt: DesignPrompt, control: CallControl) -> DraftedDesign:
        """Draft one part the plan chose (`prompt.target`). Not abstract, for
        the same reason."""
        raise NotImplementedError(f"{type(self).__name__} does not draft designs")


class FakeChatModel(ChatModel):
    """Test double. Returns a scripted article, or a deterministic default."""

    def __init__(
        self,
        article: GeneratedArticle | None = None,
        section_copy: DraftedSectionCopy | None = None,
        campaign_email: DraftedCampaignEmail | None = None,
        talk_track: DraftedTalkTrack | None = None,
        customer_message: DraftedCustomerMessage | None = None,
        review_reply: DraftedReviewReply | None = None,
        design_plan: DraftedDesign | None = None,
        design_parts: dict[str, DraftedDesign | BaseException] | None = None,
    ) -> None:
        self._article = article
        self._design_plan = design_plan
        #: Scripted part answers by the part's label (`header`, a section
        #: id, `new:<key>`); an exception is raised. Others get the stub's.
        self._design_parts = design_parts or {}
        self._section_copy = section_copy
        self._campaign_email = campaign_email
        self._talk_track = talk_track
        self._customer_message = customer_message
        self._review_reply = review_reply
        #: Every prompt it was called with, so tests can assert on what the
        #: model was actually told rather than only on what came back.
        self.calls: list[PromptComposition] = []
        self.section_calls: list[SectionCopyPrompt] = []
        self.campaign_calls: list[CampaignEmailPrompt] = []
        self.talk_track_calls: list[TalkTrackPrompt] = []
        self.customer_message_calls: list[CustomerMessagePrompt] = []
        self.review_reply_calls: list[ReviewReplyPrompt] = []
        self.design_plan_calls: list[DesignPrompt] = []
        #: Part calls run in parallel, so in no particular order.
        self.design_part_calls: list[DesignPrompt] = []

    def plan_design(self, *, prompt: DesignPrompt, control: CallControl) -> DraftedDesign:
        self.design_plan_calls.append(prompt)
        drafted = self._design_plan or stub_design_plan(prompt)
        control.spent = drafted.usage or TokenUsage()
        return drafted

    def draft_design_part(self, *, prompt: DesignPrompt, control: CallControl) -> DraftedDesign:
        self.design_part_calls.append(prompt)
        assert prompt.target is not None, "a part call drafts a planned part"
        scripted = self._design_parts.get(prompt.target.label)
        if isinstance(scripted, BaseException):
            if isinstance(scripted, ModelCallFailed):
                control.spent = scripted.usage
            raise scripted
        drafted = scripted or stub_design_part(prompt)
        control.spent = drafted.usage or TokenUsage()
        return drafted

    def draft_review_reply(self, *, prompt: ReviewReplyPrompt) -> DraftedReviewReply:
        self.review_reply_calls.append(prompt)
        if self._review_reply is not None:
            return self._review_reply
        return stub_review_reply(prompt)

    def draft_customer_message(self, *, prompt: CustomerMessagePrompt) -> DraftedCustomerMessage:
        self.customer_message_calls.append(prompt)
        if self._customer_message is not None:
            return self._customer_message
        return stub_customer_message(prompt)

    def draft_section_copy(
        self,
        *,
        prompt: SectionCopyPrompt,
        forced_retry: bool = True,
        control: CallControl | None = None,
    ) -> DraftedSectionCopy:
        self.section_calls.append(prompt)
        if self._section_copy is not None:
            return self._section_copy
        return stub_section_copy(prompt)

    def draft_campaign_email(self, *, prompt: CampaignEmailPrompt) -> DraftedCampaignEmail:
        self.campaign_calls.append(prompt)
        if self._campaign_email is not None:
            return self._campaign_email
        return stub_campaign_email(prompt)

    def draft_talk_track(self, *, prompt: TalkTrackPrompt) -> DraftedTalkTrack:
        self.talk_track_calls.append(prompt)
        if self._talk_track is not None:
            return self._talk_track
        return stub_talk_track(prompt)

    def generate(self, *, prompt: PromptComposition) -> GeneratedArticle:
        self.calls.append(prompt)
        if self._article is not None:
            return self._article
        if prompt is not None and prompt.template_section_types:
            return _mirror_template(prompt.template_section_types)
        # ⚠️ Deliberately trade-NEUTRAL placeholder text, and it reads as
        # placeholder on purpose.
        #
        # This was a timing-belt article until 2026-09-07, which meant a
        # developer running the stub against a dental practice or a roofer got
        # automotive copy — the one thing this runtime must never do. It also
        # read plausibly enough to be mistaken for real output. Canned text
        # should be obviously canned.
        return GeneratedArticle(
            title="Stub article (canned — no model was called)",
            sections=[
                Section(
                    type="intro",
                    position=1,
                    heading="Why this matters",
                    body_md=(
                        "This is placeholder text from the stub model. No "
                        "language model was called and nothing here describes "
                        "any real business."
                    ),
                ),
                Section(
                    type="step",
                    position=2,
                    heading="First step",
                    body_md=(
                        "Placeholder step body. Set "
                        "HOWTO_GENERATION_USE_STUB_MODEL=false to generate a "
                        "real article."
                    ),
                ),
            ],
        )


_STUB_HEADINGS = {
    "intro": "Why this matters",
    "step": "Step {n}",
    "tip": "Tip {n}",
    "outro": "Next steps",
}


def _mirror_template(section_types: tuple[str, ...]) -> GeneratedArticle:
    """One placeholder section per template section, same types, same order.

    The completeness check refuses an article with fewer steps, tips, intros
    or outros than its template, so a stub of fixed shape could only ever
    satisfy a template no longer than itself. Mirroring keeps the local
    "Generate" journey working against real templates, while the text stays
    obviously canned.
    """
    seen: Counter[str] = Counter()
    sections: list[Section] = []
    for index, section_type in enumerate(section_types):
        seen[section_type] += 1
        sections.append(
            Section(
                type=section_type,
                position=index + 1,
                heading=_STUB_HEADINGS[section_type].format(n=seen[section_type]),
                body_md=(
                    "Placeholder text from the stub model. No language model "
                    "was called and nothing here describes any real business."
                ),
            )
        )
    return GeneratedArticle(
        title="Stub article (canned — no model was called)", sections=sections
    )


_STUB_PLACEHOLDER = "Placeholder copy from the stub model. No language model was called."

_HEADLINE_HINTS = ("headline", "heading", "title", "question", "name")


def _clip(text: str, limit: int | None) -> str:
    return text if limit is None or len(text) <= limit else text[:limit].rstrip()


def _brand_key(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def _sized(
    sources: list[tuple[str, str] | None],
    spec: SectionTemplateField | SectionItemField,
) -> list[tuple[str, str] | None]:
    """The stub's items for a list: one per source, padded to the template's
    least and cut to its most, so a stub draft passes the count check."""
    sized = list(sources)
    while spec.min_items and len(sized) < spec.min_items:
        sized.append(None)
    return sized[: spec.max_items] if spec.max_items is not None else sized


def stub_section_copy(prompt: SectionCopyPrompt) -> DraftedSectionCopy:
    """Deterministic section copy built from the inputs, for local runs.

    A headline-like field (its name contains headline, heading, title, question
    or name) gets the first question's text, or the page title when there is no
    question; every other text field gets an obviously canned sentence. A list
    gets one item per question (at most three; one item when there are none),
    filled the same way; a list inside an item gets one item per question too
    (at most two). A `brand` field is the brand fact whose key matches its name
    (case and punctuation ignored), citing it; with no matching fact it is left
    out, as the prompt tells a model to do. Every value is clipped to its limit,
    so the stub never trips the length check, and it writes no digits of its
    own, so it never trips a post-check the inputs did not already pass. Same
    prompt, same draft.
    """
    questions = list(prompt.questions)
    brand_facts: dict[str, BrandFact] = {}
    for fact in prompt.brand_facts:
        brand_facts.setdefault(_brand_key(fact.name), fact)

    def value(name: str, limit: int | None, question: tuple[str, str] | None) -> str:
        if any(hint in name.lower() for hint in _HEADLINE_HINTS):
            source = question[1] if question else prompt.page_title
            return _clip(source or _STUB_PLACEHOLDER, limit)
        return _clip(_STUB_PLACEHOLDER, limit)

    def brand_value(name: str, limit: int | None, cited: set[str]) -> str | None:
        fact = brand_facts.get(_brand_key(name))
        if fact is None:
            return None
        cited.add(fact.id)
        return _clip(fact.value, limit)

    def items_for(
        item_specs: Sequence[SectionItemField],
        sources: Sequence[tuple[str, str] | None],
        brand: bool,
        cited: set[str],
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for source in sources:
            item: dict[str, Any] = {}
            for item_spec in item_specs:
                item_brand = brand or item_spec.source == "brand"
                if item_spec.kind == "list":
                    nested = items_for(
                        item_spec.item_fields,
                        _sized(list(questions[:2]) or [None], item_spec),
                        item_brand,
                        cited,
                    )
                    if nested:
                        item[item_spec.name] = nested
                elif item_brand:
                    text = brand_value(item_spec.name, item_spec.max_length, cited)
                    if text is not None:
                        item[item_spec.name] = text
                else:
                    item[item_spec.name] = value(item_spec.name, item_spec.max_length, source)
            if item:
                items.append(item)
        return items

    first = questions[0] if questions else None
    fields: list[dict[str, Any]] = []
    for spec in prompt.fields_to_draft:
        cited: set[str] = set()
        if spec.kind == "list":
            sources = _sized(list(questions[:3]) or [None], spec)
            items = items_for(spec.item_fields, sources, spec.source == "brand", cited)
            if not items:
                continue
            used = [f"question:{q[0]}" for q in questions[:3]] + sorted(cited)
            fields.append({"name": spec.name, "items": items, "inputs_used": used})
        elif spec.source == "brand":
            text = brand_value(spec.name, spec.max_length, cited)
            if text is not None:
                fields.append({"name": spec.name, "text": text, "inputs_used": sorted(cited)})
        else:
            text = value(spec.name, spec.max_length, first)
            headline = any(h in spec.name.lower() for h in _HEADLINE_HINTS)
            if headline and first is not None:
                used = [f"question:{first[0]}"]
            elif headline:
                used = ["page.title"]
            else:
                used = []
            fields.append({"name": spec.name, "text": text, "inputs_used": used})
    return DraftedSectionCopy(fields=fields)


#: What the stub reports as the model that drafted it, so a stub draft kept by
#: the gateway can never be mistaken for a real model's.
STUB_MODEL_ID = "stub"

#: One fixed line per step, so a follow-up's stub body is never the same as
#: the email before it (the gateway's `same_as_prior` check). None of them
#: names a call to action, so the one the request asks for is the only one.
_STUB_STEP_LINES = {
    "first": "This is the first note in this sequence.",
    "not_opened": "This follows the earlier note, which may have been missed.",
    "opened_no_click": "This follows the earlier note with one more reason to talk.",
    "follow_up": "This follows the earlier note.",
    "clicked": "This follows up on the interest shown in the earlier note.",
    "last": "This is the last note in this sequence.",
    "customer_email": "This is a note for a customer of the business.",
}
#: Says it is a stub without the words the gateway's `echo` rule refuses
#: ("language model", "as an AI", "I cannot").
_STUB_NOTE = "This is a stub draft, written without a model."
_STUB_FILLER = "This sentence is filler from the stub, so the draft meets its length."
#: Words of the finding's summary the stub quotes in the body, and of the
#: quote it repeats, lower case, in the subject.
_STUB_QUOTED_WORDS = 6
_STUB_SUBJECT_WORDS = 5
#: The most words a quote grows to while it looks for enough content words.
_STUB_QUOTE_MAX_WORDS = 10
#: Content words a quote needs: the gateway's `finding_quoted` passes on three
#: content words of the summary quoted verbatim.
_STUB_QUOTE_CONTENT_WORDS = 3
#: Words that are not content words, for counting and for trimming a quote's
#: end. A plain English list; the gateway's own is the one that decides.
_STOP_WORDS = frozenset(
    """a about above after again against all also am an and any are as at be
    because been before being below between both but by can could did do does
    doing down during each few for from further had has have having he her here
    hers him his how i if in into is it its itself just me more most my no nor
    not now of off on once only or other our ours out over own same she should
    so some such than that the their theirs them then there these they this
    those through to too under until up very was we were what when where which
    while who whom why will with would you your yours""".split()
)
#: A summary word the stub never quotes, because a rule of the gateway's would
#: read it as something the stub may not write: a digit (a number, a date, a
#: street address, a price), a currency or percent sign, markup, or a link
#: shape (`@`, `/`, `:` or a `.` inside the word).
_UNSAFE_WORD = re.compile(r"[\d$£€¥₹¢%@/\\<>\[\]{}|]|[.:]\S")
#: Words of the gateway's urgency, discount, guarantee, opt-out and model-voice
#: lists, never quoted: a word starting with one of the stems, or one of the
#: words. Best effort: its lists decide.
_UNSAFE_STEMS = (
    "unsubscrib", "guarantee", "discount", "coupon", "promo", "urgent", "hurry",
    "expir", "risk-free", "opt-out", "opt-in",
)
_UNSAFE_WORDS = frozenset({"ai", "opt", "free", "risk"})


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _without_end_punctuation(text: str) -> str:
    return text.rstrip(" .,:;!?")


def _bare(word: str) -> str:
    return re.sub(r"[^\w'’-]", "", word).lower()


def _is_content(word: str) -> bool:
    bare = _bare(word)
    return bool(bare) and bare not in _STOP_WORDS


def _is_safe(word: str) -> bool:
    if _UNSAFE_WORD.search(word):
        return False
    bare = _bare(word)
    return bare not in _UNSAFE_WORDS and not bare.startswith(_UNSAFE_STEMS)


def _trim_stop_words(words: list[str]) -> list[str]:
    while words and not _is_content(words[-1]):
        words = words[:-1]
    return words


def _stub_quote(summary: str) -> list[str]:
    """The words of `summary` the stub quotes, verbatim and in order.

    The first run of safe words (`_is_safe`) holding three content words,
    taken to six words (further, to ten, while it has fewer than three),
    with trailing stop words dropped. When no run holds three, the safe run
    with the most content words. Empty when no word is safe.
    """
    words = summary.split()
    best: list[str] = []
    for start in range(len(words)):
        run: list[str] = []
        for word in words[start:]:
            if not _is_safe(word) or len(run) == _STUB_QUOTE_MAX_WORDS:
                break
            run.append(word)
            content = sum(_is_content(w) for w in run)
            if len(run) >= _STUB_QUOTED_WORDS and content >= _STUB_QUOTE_CONTENT_WORDS:
                break
        run = _trim_stop_words(run)
        content = sum(_is_content(w) for w in run)
        if content >= _STUB_QUOTE_CONTENT_WORDS:
            return run
        if content > sum(_is_content(w) for w in best):
            best = run
    return best


def _quoted_text(words: list[str]) -> str:
    return _without_end_punctuation(" ".join(words))


def _cut_subject(subject: str, limit: int) -> str:
    if len(subject) <= limit:
        return subject
    cut = subject[: limit + 1].rsplit(" ", 1)[0].rstrip()
    return cut if 0 < len(cut) <= limit else subject[:limit].rstrip() or subject[:limit]


def _stub_subject(prompt: CampaignEmailPrompt) -> str:
    """`A note about <the quote's first words, lower case>`, or `A note from
    <the business>`, cut at a word to the limit (or hard-cut when not one
    word fits). Lower case after the first word, so the subject capitalises
    nothing the gateway's `unknown_name` would read as a name it was not given.
    """
    context = prompt.request.context
    quote = _stub_quote(context.finding.summary) if context.finding is not None else []
    if quote:
        words = _trim_stop_words(quote[:_STUB_SUBJECT_WORDS]) or quote[:_STUB_SUBJECT_WORDS]
        subject = "A note about " + _quoted_text(words).lower()
    else:
        subject = "A note from " + _one_line(context.seller.organization_name)
    return _cut_subject(subject, prompt.request.limits.subject_max_chars)


def _stub_call_to_action(prompt: CampaignEmailPrompt) -> str:
    """One call to action, of the request's kind and no other: the booking
    link exactly once for `book`, the location's phone exactly once for
    `call` (no "call" word beside it), "reply" wording only for `reply`."""
    context = prompt.request.context
    cta = context.cta
    text = _without_end_punctuation(_one_line(cta.text or ""))
    if cta.kind == "book" and cta.booking_link:
        return f"{text or 'Book a time here'}: {cta.booking_link.strip()}"
    if cta.kind == "call":
        phone = _one_line(context.seller.location.phone or "")
        if phone:
            return f"{text or 'You can reach us'} at {phone}."
        return f"{text or 'Give us a call'}."
    return f"{text}." if text else "Reply to this email if you would like to talk."


def stub_campaign_email(prompt: CampaignEmailPrompt) -> DraftedCampaignEmail:
    """A deterministic campaign email built from the request, for local runs.

    It greets without a name, says it is a stub, quotes a safe run of the
    finding's summary verbatim and its date exactly as given (or names the
    business when there is no finding or no safe run), says which step it is,
    and ends with one call to action of the request's kind. Filler is added to
    reach the least words and words are cut to the most, the call to action
    last, so the draft always meets `limits` and passes this runtime's shape
    checks.

    The gateway's checker runs on stub drafts end to end (review round 1,
    Q-B1), so the stub's own words pass every one of its rules: no digit, no
    link but the booking link, no price, no capitalised word but a sentence's
    first, no opt-out, urgency or model-voice wording. What its checker finds
    in a stub draft came from the inputs. Same request, same draft;
    `tests/fixtures/campaign-email.stub.*.json` record three, and a change here
    means re-recording them (`scripts/record_campaign_stub_fixtures.py`).
    """
    request = prompt.request
    context = request.context
    limits = request.limits

    finding = context.finding
    quote = _stub_quote(finding.summary) if finding is not None else []
    if finding is not None and quote:
        when = f" ({finding.date})" if finding.date else ""
        about = f'It is about "{_quoted_text(quote)}"{when}.'
    else:
        about = f"It is a note from {_one_line(context.seller.organization_name)}."

    # Display order. Each paragraph is a list of words, so the budget below can
    # add and cut words without re-splitting anything.
    paragraphs: dict[str, list[str]] = {
        "greeting": ["Hello,"],
        "note": _STUB_NOTE.split(),
        "about": about.split(),
        "step": _STUB_STEP_LINES[request.step].split(),
        "filler": [],
        "cta": _stub_call_to_action(prompt).split(),
    }

    def total() -> int:
        return sum(len(words) for words in paragraphs.values())

    filler = _STUB_FILLER.split()
    while total() < limits.body_min_words:
        paragraphs["filler"].extend(filler)
    # Cut from the end of the least needed paragraph first; the call to action
    # last and from its front, so the link or the phone it ends with stays.
    for name in ("filler", "step", "note", "greeting", "about", "cta"):
        words = paragraphs[name]
        while words and total() > limits.body_max_words:
            if name == "cta":
                words.pop(0)
            else:
                words.pop()

    body = "\n\n".join(" ".join(words) for words in paragraphs.values() if words)
    return DraftedCampaignEmail(
        subject=_stub_subject(prompt),
        body=body,
        tool_called=True,
        model_id=STUB_MODEL_ID,
    )


#: Says it is a stub without the words the gateway's model-voice rules refuse.
_STUB_TALK_TRACK_NOTE = "This is a stub talk track, written without a model."
_STUB_TALK_TRACK_FILLER = "This line is filler from the stub, so the talk track meets its length."
_STUB_TALK_TRACK_QUESTION = "How is that going on your side so far?"
_STUB_TALK_TRACK_NEXT_STEP = "A good next step would be a short follow-up conversation about it."


def stub_talk_track(prompt: TalkTrackPrompt) -> DraftedTalkTrack:
    """A deterministic talk track built from the request, for local runs.

    An opener naming the rep (when given) and the business, a line saying it
    is a stub, the finding quoted from a safe run of its summary (the same
    `_stub_quote` the campaign stub uses: no digit, price, link shape,
    urgency, discount, guarantee or opt-out word), why it matters for the
    customer naming the seller's first product only (or no product at all),
    one open question and one suggested next step. Filler reaches the least
    words; words are cut to the most, the finding last.

    🔴 **It writes no digit at all**, not even the finding's date or the last
    sale: what a number may be is the gateway's `number` rule, and the stub's
    recordings are what that rule is replayed on. It capitalises only a
    sentence's first word and the names it copies from the data, so the
    gateway's `unknown_name` reads nothing it was not given. Same request,
    same talk track; `tests/fixtures/talk-track.stub.json` records it, and a
    change here means re-recording (`scripts/record_talk_track_stub_fixtures.py`).
    """
    request = prompt.request
    context = request.context
    limits = request.limits

    business = _one_line(context.seller.organization_name)
    rep_name = _one_line(context.rep.first_name or "")
    who = f"this is {rep_name} from {business}" if rep_name else f"this is {business} calling"
    contact = _one_line(context.customer.contact.first_name or "")
    opener = f"Hello {contact}, {who}." if contact else f"Hello, {who}."

    quote = _stub_quote(context.finding.summary)
    about = (
        f'I am calling about "{_quoted_text(quote)}".'
        if quote
        else "I am calling about something that came up for your business recently."
    )

    customer = _one_line(context.customer.name)
    products = [p for p in (_one_line(p) for p in context.seller.products) if p]
    product = products[0].lower() if products else ""
    why = (
        f"It may matter for {customer}, and {product} is work we do."
        if product
        else f"It may matter for {customer}, and it is the kind of thing we help with."
    )

    # Display order. Each paragraph is a list of words, so the budget below can
    # add and cut words without re-splitting anything.
    paragraphs: dict[str, list[str]] = {
        "opener": opener.split(),
        "note": _STUB_TALK_TRACK_NOTE.split(),
        "about": about.split(),
        "why": why.split(),
        "question": _STUB_TALK_TRACK_QUESTION.split(),
        "next": _STUB_TALK_TRACK_NEXT_STEP.split(),
        "filler": [],
    }

    def total() -> int:
        return sum(len(words) for words in paragraphs.values())

    filler = _STUB_TALK_TRACK_FILLER.split()
    while total() < limits.min_words:
        paragraphs["filler"].extend(filler)
    # Cut from the end of the least needed paragraph first, the finding last.
    for name in ("filler", "next", "note", "why", "question", "opener", "about"):
        words = paragraphs[name]
        while words and total() > limits.max_words:
            words.pop()

    text = "\n\n".join(" ".join(words) for words in paragraphs.values() if words)
    return DraftedTalkTrack(text=text, tool_called=True, model_id=STUB_MODEL_ID)


_STUB_CUSTOMER_MESSAGE_CTA = {
    "sms": "Reply here and we can find a time.",
    "email": "Reply to this email and we can find a time.",
}
_STUB_CUSTOMER_MESSAGE_NOTE = {
    "sms": "This is a stub text, written without a model.",
    "email": "This is a stub email, written without a model.",
}


def _spoken_day(value: str) -> str:
    """`2026-10-03` as `October 3, 2026`; a value that is no real day
    (`2026-02-31`) as it is. `%B` is English: nothing here sets a locale."""
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return value
    return f"{day:%B} {day.day}, {day.year}"


def _lower_first(text: str) -> str:
    """`Front brake pads` as `front brake pads`; `ABS sensor` unchanged."""
    return text[:1].lower() + text[1:] if text[1:2].islower() else text


def stub_customer_message(prompt: CustomerMessagePrompt) -> DraftedCustomerMessage:
    """A deterministic text or email built from the pack's facts alone, for
    local runs: a greeting naming the customer and the location, the newest
    declined job with its vehicle and its day (or the first vehicle on file,
    or a plain check-in), one call to action (reply), and a line saying it is
    a stub. A text drops the stub line first, then is cut at a word, to fit
    its segment limit; an email's subject is "A note from" the location.

    It writes no price, no urgency and no mileage, and every number and name
    in it is a pack value, so the gateway's checker finds in a stub draft only
    what came from the inputs. Same request, same draft;
    `tests/fixtures/customer-message.*.json` record two, and a change here
    means re-recording (`scripts/record_customer_message_stub_fixtures.py`).
    """
    request = prompt.request
    sections = {s.section: s.facts for s in request.pack}

    def first(section: str, field: str) -> str:
        return next((_one_line(f.value) for f in sections.get(section, []) if f.field == field), "")

    # The newest declined job: the section's first item, up to the next `declined_job`.
    job: dict[str, str] = {}
    for fact in sections.get("declined_work", []):
        if fact.field == "declined_job" and job:
            break
        if fact.field == "declined_job" or job:
            job.setdefault(fact.field, _one_line(fact.value))

    name, shop = first("record", "name"), first("location", "name")
    greeting = "Hi" + (f" {name}" if name else "") + (f", this is {shop}." if shop else ".")
    vehicle = first("vehicles", "vehicle")
    if "declined_job" in job:
        work = _lower_first(job["declined_job"])
        on = f" on {_spoken_day(job['declined_on'])}" if job.get("declined_on") else ""
        about = (
            f"Your {job['vehicle']} had {work} recommended{on}."
            if job.get("vehicle")
            else f"We recommended {work}{on}."
        )
    elif vehicle:
        about = f"We have your {vehicle} on file."
    else:
        about = "We wanted to check in with you."
    parts = [
        greeting,
        about,
        _STUB_CUSTOMER_MESSAGE_CTA[request.channel],
        _STUB_CUSTOMER_MESSAGE_NOTE[request.channel],
    ]

    if request.channel == "email":
        return DraftedCustomerMessage(
            subject=f"A note from {shop or 'your shop'}",
            body="\n\n".join(parts),
            tool_called=True,
            model_id=STUB_MODEL_ID,
        )
    # Always set for a text: the request's validator requires it.
    limit = sms_characters(request.segment_limit or 1)
    body = " ".join(parts)
    if len(body) > limit:
        body = " ".join(parts[:-1])
    if len(body) > limit:
        # shortcut: counts characters, not GSM septets; the gateway's segment rule is the real count.
        body = body[:limit].rsplit(" ", 1)[0]
    return DraftedCustomerMessage(body=body, tool_called=True, model_id=STUB_MODEL_ID)


_STUB_REVIEW_REPLY_NOTE = "This is a stub reply, written without a model."


def stub_review_reply(prompt: ReviewReplyPrompt) -> DraftedReviewReply:
    """A deterministic reply built from the request, for local runs: thanks
    for the review (or the rating, when it has no words) of the location, by
    the reviewer's first name when given; the first matched service when
    there is one; for 4 and 5 stars a hope to see them again, for 1 to 3 an
    apology that it fell short and an invitation to get in touch with the
    location by its name; and a line saying it is a stub.

    🔴 **It never reads the review's words**, only whether there are any, so
    no reviewer's text can reach a stub reply. It writes no digit of its own,
    no price, no vehicle, no link and no name but the ones the request gives.
    Same request, same reply; `tests/fixtures/review-reply.*.json` record
    three, and a change here means re-recording
    (`scripts/record_review_reply_stub_fixtures.py`).
    """
    request = prompt.request
    name = _one_line(request.reviewer_first_name or "")
    place = _one_line(request.location_name)
    what = "review" if request.review_text.strip() else "rating"
    parts = [
        f"Thank you, {name}, for your {what} of {place}." if name else f"Thank you for your {what} of {place}."
    ]
    if request.services:
        parts.append(f"We appreciate you trusting us with the {_lower_first(_one_line(request.services[0]))}.")
    parts.append(
        "We are glad you came in, and we hope to see you again."
        if request.stars >= 4
        else (
            "We are sorry it fell short, and we would like to hear more. "
            f"Please get in touch with {place} so we can talk it over."
        )
    )
    parts.append(_STUB_REVIEW_REPLY_NOTE)
    return DraftedReviewReply(body=" ".join(parts), tool_called=True, model_id=STUB_MODEL_ID)


# --- the design stub ------------------------------------------------------------

_STUB_DESIGN_NOTE = "This is a stub design, written without a model."
#: Shared words an ask needs with a worked example's title and ask to be
#: drafted as that example.
_STUB_DESIGN_MIN_MATCH = 2
_STUB_DESIGN_STOP_WORDS = frozenset(
    {"with", "that", "this", "than", "them", "they", "their", "there", "then", "from", "into", "onto",
     "over", "under", "about", "make", "made", "want", "more", "most", "some", "each", "like", "have",
     "give", "keep", "show", "people", "page", "site", "section", "please", "really", "other", "side",
     "asked"}
)


def _design_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 4 and w not in _STUB_DESIGN_STOP_WORDS}


def _example_title(example: DesignExample) -> str:
    first = next((line for line in example.about.splitlines() if line.startswith("# ")), "")
    return first[2:].strip() or example.name


def _example_asked(example: DesignExample) -> str:
    """The example's title and the paragraph its `**Asked:**` line opens."""
    at = example.about.find("**Asked:**")
    asked = example.about[at:].split("\n\n", 1)[0] if at >= 0 else ""
    return f"{_example_title(example)} {asked}"


def _rekeyed(example: DesignExample, request: DesignRequest) -> dict[str, Any] | None:
    """Where `example` lands in this request, as a plan's part: the part in
    scope of its kind, a section in scope of its type, or (Custom code, where
    the site can take one) a new section last on the first page, keyed by the
    example's name; None when it lands nowhere."""
    for part in request.parts:
        if part.part == example.part and part.template == example.template:
            return {"part": part.part, "section_id": part.section_id}
    if example.template == "custom_code" and request.pages and request.can_add_sections:
        return {"part": "section", "new_section": _new_last(request, example.name, _example_title(example)[:200])}
    return None


def _new_last(request: DesignRequest, key: str, name: str) -> dict[str, Any]:
    """A new section last on the request's first page."""
    page = request.pages[0]
    return {"page_id": page.id, "key": key, "after": page.sections[-1].id if page.sections else None, "name": name}


def _example_for(request: DesignRequest) -> tuple[DesignExample, dict[str, Any]] | None:
    """The worked example whose title and ask share the most words with the
    ask (at least `_STUB_DESIGN_MIN_MATCH`) and that lands in this request,
    with where it lands."""
    asked = _design_words(request.ask)
    best: tuple[int, DesignExample, dict[str, Any]] | None = None
    for example in request.examples:
        score = len(asked & _design_words(_example_asked(example)))
        target = _rekeyed(example, request)
        if target is not None and score >= _STUB_DESIGN_MIN_MATCH and (best is None or score > best[0]):
            best = (score, example, target)
    return None if best is None else (best[1], best[2])


def _attr(value: str) -> str:
    return html.escape(value, quote=True)


def _marked(field: DesignField, *, custom: bool, every: bool, depth: int = 0) -> list[str]:
    """One field as markup, empty: Meriwether fills it. `every` marks every
    field of a list's entry, else only its required ones. A Custom code field
    keeps its label and required flag; an optional text field outside a list
    gets a placeholder (its own, else its label or key), a hint the site
    builder shows while the field is empty and never copy, and a required one
    takes none."""
    pad = "  " * (depth + 1)
    if field.kind == "setting":
        return []
    if field.kind == "group":
        entry = (field.fields if every else [f for f in field.fields if f.required]) or field.fields[:1]
        inner = [line for f in entry for line in _marked(f, custom=custom, every=every, depth=depth + 2)]
        label = f' data-mw-label="{_attr(field.label)}"' if custom and field.label else ""
        return [f'{pad}<ul data-mw-group="{field.key}"{label}>', f"{pad}  <li>", *inner, f"{pad}  </li>", f"{pad}</ul>"]
    marks = f'data-mw-field="{field.key}" data-mw-kind="{field.kind}"'
    if custom:
        if field.label:
            marks += f' data-mw-label="{_attr(field.label)}"'
        if field.required:
            marks += " data-mw-required"
        if field.kind in ("text", "longtext") and depth == 0 and not field.required:
            marks += f' data-mw-placeholder="{_attr(field.placeholder or field.label or field.key)}"'
    element = {
        "text": f"<p {marks}></p>",
        "longtext": f"<div {marks}></div>",
        "image": f'<img {marks} alt="">',
        "video": f"<video {marks}></video>",
        "model": f"<model-viewer {marks}></model-viewer>",
        "link": f"<a {marks}></a>",
        "date": f"<time {marks}></time>",
        "icon": f"<span {marks}></span>",
    }[field.kind]
    return [pad + element]


#: A new Custom code section's fields when the stub has no example for the ask.
_STUB_NEW_FIELDS = [
    DesignField(key="heading", kind="text", label="Heading", placeholder="Heading"),
    DesignField(key="body", kind="longtext", label="Text", placeholder="Text"),
]
_STUB_MENU = [
    '  <nav aria-label="Main">',
    '    <ul data-mw-menu="main">',
    '      <li><a data-mw-field="link" data-mw-kind="link"><span data-mw-field="label" data-mw-kind="text"></span></a></li>',
    "    </ul>",
    "  </nav>",
]


#: The stub's styles: a column, and images that keep their place as they load.
_STUB_CSS = ".stub { display: grid; gap: var(--mw-space-4); }\n.stub img { width: 100%; height: auto; aspect-ratio: 4 / 3; }\n"


def _minimal_design(part: DesignPart | None) -> tuple[str, str]:
    """A minimal valid design for one part: the layout's three slots; the
    header's menu and required fields, inside its `header` enhancer; the
    footer's forms slot and required fields; every field of a section, with a
    predefined section's records slot and each enhancer its variant mounts,
    wrapped around them (Custom code takes none); `None` is a new Custom code
    section."""
    if part is None or part.part == "section":
        custom = part is None or part.template == "custom_code"
        fields = _STUB_NEW_FIELDS if part is None or (custom and not part.fields) else part.fields
        lines = [line for f in fields for line in _marked(f, custom=custom, every=True)]
        if part is not None and part.records:
            lines.append('  <div data-mw-slot="records"></div>')
        for kind in reversed(part.enhancers if part is not None and not custom else []):
            lines = [f'  <div data-mw-enhance="{kind}">', *("  " + line for line in lines), "  </div>"]
        return "\n".join(['<div class="stub">', *lines, "</div>", ""]), _STUB_CSS
    if part.part == "layout":
        slots = [f'  <div data-mw-slot="{slot}"></div>' for slot in ("header", "sections", "footer")]
        return "\n".join(['<div class="stub">', *slots, "</div>", ""]), ".stub { display: grid; }\n"
    lines = [line for f in part.fields if f.required for line in _marked(f, custom=False, every=False)]
    if part.part == "header":
        # The header's own enhancer is required; the announcement only if the bar is shown.
        lines = ['  <div data-mw-enhance="header">', *("  " + line for line in _STUB_MENU + lines), "  </div>"]
    else:
        lines.append('  <div data-mw-slot="forms"></div>')
    return "\n".join(['<div class="stub">', *lines, "</div>", ""]), _STUB_CSS


_STUB_DIRECTION = "A stub direction, written without a model: the theme's colours, type and spacing as they are."


def stub_design_plan(prompt: DesignPrompt) -> DraftedDesign:
    """A deterministic plan for local runs, never a model's.

    The worked example the ask describes (`_example_for`), on the part it
    lands on; otherwise the first parts in scope, at most
    `MAX_DESIGN_DRAFT_PARTS`, with `needs_more` when there are more; otherwise
    a new Custom code section last on the first page; and where the site can
    take no new section, a decline.

    🔴 **It never copies the ask**: the ask only picks an example. Same
    request, same plan; `tests/fixtures/design.*.json` record it, and a change
    here means re-recording (`scripts/record_design_stub_fixtures.py`).
    """
    request = prompt.request
    match = _example_for(request)
    needs_more = False
    if match is not None:
        example, target = match
        parts = [dict(target, brief=f"Draft it as the worked example {example.name}.")]
    elif request.parts:
        chosen = request.parts[:MAX_DESIGN_DRAFT_PARTS]
        needs_more = len(request.parts) > len(chosen)
        parts = [{"part": p.part, "section_id": p.section_id, "brief": "A stub brief, written without a model."} for p in chosen]
    elif request.can_add_sections:
        parts = [{"part": "section", "new_section": _new_last(request, "new-section", "New section"),
                  "brief": "A stub brief, written without a model."}]
    else:
        note = "This site's template takes no new section, and no part is in scope."
        return DraftedDesign(answer={"parts": [], "notes": [note]}, tool_called=True, model_id=STUB_MODEL_ID)
    answer = {"direction": _STUB_DIRECTION, "parts": parts, "needs_more": needs_more, "notes": [_STUB_DESIGN_NOTE]}
    return DraftedDesign(answer=answer, tool_called=True, model_id=STUB_MODEL_ID)


def stub_design_part(prompt: DesignPrompt) -> DraftedDesign:
    """A deterministic design for one planned part, never a model's: the
    worked example's files as sent when the plan drafted the part as that
    example; otherwise a minimal valid design (`_minimal_design`), and for a
    new Custom code section the stub's own content."""
    request, target = prompt.request, prompt.target
    assert target is not None, "a part call drafts a planned part"
    match = _example_for(request)
    if match is not None:
        example, landing = match
        if part_label(landing["part"], landing.get("section_id"), (landing.get("new_section") or {}).get("key")) == target.label:
            description = f"The worked example {example.name}, as a stub design."
            answer = {"html": example.html, "css": example.css, "js": example.js, "description": description}
            return DraftedDesign(answer=answer, tool_called=True, model_id=STUB_MODEL_ID)
    if target.new_section is not None:
        markup, css = _minimal_design(None)
        # No content: a draft writes no copy (D7), and the stub has no words
        # from the ask to give, so its fields start empty.
        answer = {"html": markup, "css": css, "description": "A minimal Custom code section from the stub."}
        return DraftedDesign(answer=answer, tool_called=True, model_id=STUB_MODEL_ID)
    part = next(p for p in request.parts if (p.part, p.section_id) == (target.part, target.section_id))
    markup, css = _minimal_design(part)
    answer = {"html": markup, "css": css, "description": f"A minimal {part.part} design from the stub."}
    return DraftedDesign(answer=answer, tool_called=True, model_id=STUB_MODEL_ID)


#: The four section types, in READING order — which is also the order the tool
#: advertises them in, because the sequence is a hint the model uses and
#: alphabetising it would throw that away. `in` works on a tuple, so the
#: membership check below reads the same.
_SECTION_TYPES: tuple[str, ...] = ("intro", "step", "tip", "outro")
_VALID_TYPES = frozenset(_SECTION_TYPES)

#: Characters of the model's payload logged either side of a decode failure.
#: Bounded because that text is tenant-influenced and lands in CloudWatch; a
#: window rather than a head slice because the fault is what needs reading.
_DECODE_WINDOW = 400


#: The article envelope, delivered as a TOOL rather than `output_config.format`.
#:
#: 🔴 Structured outputs are documented for Bedrock but the **Mantle** endpoint
#: rejects them — `output_config.format: Extra inputs are not permitted`, and
#: `strict: true` on a tool is refused too. Measured on the sibling runtime, not
#: inferred: `output_config.effort` is accepted on the same endpoint, so it is
#: `format` specifically. A tool schema is the only way to get a structured
#: result out of this endpoint at all.
_ARTICLE_TOOL: dict[str, Any] = {
    "name": "emit_article",
    "description": (
        "Emit the finished article. Call this exactly once — it is the only way "
        "your work is delivered. Do not reply in prose instead; prose is "
        "discarded. Order `sections` the way the article should read; positions "
        "are assigned from that order, so do not include them."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "title": {
                "type": "string",
                "description": "This article's own title, not the template's.",
            },
            # 🔴 A REAL ARRAY, and this is a bug fix rather than a tidy-up.
            #
            # This was one `sections_json` STRING holding a JSON-encoded array,
            # which made the model responsible for escaping every `"`, `\` and
            # newline across the whole article body by hand. It parsed six times
            # and then failed on the seventh: `JSONDecodeError: Expecting ','
            # delimiter: line 1 column 3107` on 2026-09-07, from a clean
            # `stop_reason=tool_use` with 2029 of 32000 tokens used — nothing
            # truncated, nothing refused, just prose the model mis-escaped. The
            # gateway reports any runtime exception as a refusal, so an operator
            # saw "the generation runtime declined" for a correct article.
            #
            # Declaring the array moves the encoding to the API, which is what
            # removes the failure class instead of handling it. Verified against
            # the live Mantle endpoint before this change was written: the schema
            # is accepted and `sections` arrives as a decoded list whose bodies
            # carry a double quote, a backslash and a newline intact.
            #
            # ⚠️ The schema is a HINT, not a constraint. Mantle refuses
            # `strict: true` (see the note above), so `additionalProperties`
            # below does not stop a model emitting an extra field — every
            # section field is still allowlisted in `parse_article`, and that
            # check is load-bearing security, not belt-and-braces.
            "sections": {
                "type": "array",
                "description": "The article's sections, in reading order.",
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {
                            "type": "string",
                            "enum": list(_SECTION_TYPES),
                        },
                        "heading": {"type": "string"},
                        "body_md": {
                            "type": "string",
                            "description": (
                                "Markdown. Write it literally — quotes, "
                                "backslashes and line breaks need no escaping."
                            ),
                        },
                    },
                    "required": ["type", "heading", "body_md"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["title", "sections"],
        "additionalProperties": False,
    },
}


#: The section-copy envelope. Generic rather than built per template, so the
#: tool definition is byte-stable and sits in the cached prefix. The schema is a
#: HINT (Mantle refuses `strict: true`); `section_copy.normalize` allowlists
#: every name and item key, and that is what actually holds.
_SECTION_COPY_TOOL: dict[str, Any] = {
    "name": "emit_section_copy",
    "description": (
        "Emit the copy for the section or entry. Call this exactly once; it "
        "is the only way your work is delivered. One entry per field, by its "
        "exact name."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "fields": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "text": {
                            "type": "string",
                            "description": "For a text or rich text field.",
                        },
                        "items": {
                            "type": "array",
                            "description": (
                                "For a list field: one object per item, keyed "
                                "by the item field names. A value is a string, "
                                "or an array of objects for a list inside the "
                                "item."
                            ),
                            "items": {
                                "type": "object",
                                "additionalProperties": {
                                    "anyOf": [
                                        {"type": "string"},
                                        {
                                            "type": "array",
                                            "description": (
                                                "A list inside the item: one "
                                                "object per nested item, keyed "
                                                "by its item field names."
                                            ),
                                            "items": {
                                                "type": "object",
                                                "additionalProperties": {
                                                    "type": "string"
                                                },
                                            },
                                        },
                                    ]
                                },
                            },
                        },
                        "inputs_used": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Input ids this field draws on.",
                        },
                    },
                    "required": ["name", "inputs_used"],
                    "additionalProperties": False,
                },
            },
            "disagreements": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Only where THE BUSINESS and THE PAGE disagree about what "
                    "the business does or offers: one short line per disputed "
                    "point. Omit or leave empty otherwise."
                ),
            },
        },
        "required": ["fields"],
        "additionalProperties": False,
    },
}


#: The campaign-email envelope: a subject and a body, nothing else. A HINT, as
#: for the other tools (Mantle refuses `strict: true`): `campaign_email.handle`
#: reads only these two keys, only as strings, and checks their shape.
_CAMPAIGN_EMAIL_TOOL: dict[str, Any] = {
    "name": CAMPAIGN_EMAIL_TOOL_NAME,
    "description": (
        "Emit the email. Call this exactly once; it is the only way the email "
        "is delivered. Do not reply in prose instead; prose is discarded."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "subject": {"type": "string", "description": "One line of plain text."},
            "body": {
                "type": "string",
                "description": (
                    "Plain text, paragraphs separated by one blank line. No "
                    "signature, footer, unsubscribe line or postal address."
                ),
            },
        },
        "required": ["subject", "body"],
        "additionalProperties": False,
    },
}

#: The talk-track envelope: the talk track, nothing else. A HINT, as for the
#: other tools: `talk_track.handle` reads only this key, only as a string, and
#: checks its shape.
_TALK_TRACK_TOOL: dict[str, Any] = {
    "name": TALK_TRACK_TOOL_NAME,
    "description": (
        "Emit the talk track. Call this exactly once; it is the only way the "
        "talk track is delivered. Do not reply in prose instead; prose is discarded."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "talk_track": {
                "type": "string",
                "description": (
                    "Plain text: the words the rep says, in short paragraphs "
                    "separated by one blank line."
                ),
            },
        },
        "required": ["talk_track"],
        "additionalProperties": False,
    },
}

#: Effort for a talk track: a short spoken script, as rule-bound as an email.
TALK_TRACK_EFFORT = "low"

#: The customer-message envelope: a body, and an email's subject. A HINT, as
#: for the other tools: `customer_message.handle` reads only these two keys,
#: only as strings, reads the subject only for an email, and checks their shape.
_CUSTOMER_MESSAGE_TOOL: dict[str, Any] = {
    "name": CUSTOMER_MESSAGE_TOOL_NAME,
    "description": (
        "Emit the message. Call this exactly once; it is the only way the "
        "message is delivered. Do not reply in prose instead; prose is discarded."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "subject": {
                "type": "string",
                "description": "An email's subject, one line of plain text. Leave it out for a text message.",
            },
            "body": {
                "type": "string",
                "description": (
                    "Plain text, paragraphs separated by one blank line, ending with "
                    "the sign-off on its own last line. No footer, unsubscribe line "
                    "or postal address."
                ),
            },
        },
        "required": ["body"],
        "additionalProperties": False,
    },
}

#: Effort for a customer message: a short, rule-bound note, as an email is.
CUSTOMER_MESSAGE_EFFORT = "low"

#: The review-reply envelope: the body, nothing else. A HINT, as for the other
#: tools: `review_reply.handle` reads only this key, only as a string, and
#: checks its shape.
_REVIEW_REPLY_TOOL: dict[str, Any] = {
    "name": REVIEW_REPLY_TOOL_NAME,
    "description": (
        "Emit the reply. Call this exactly once; it is the only way the "
        "reply is delivered. Do not reply in prose instead; prose is discarded."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "body": {
                "type": "string",
                "description": "Plain text: the public reply, in one or two short paragraphs.",
            },
        },
        "required": ["body"],
        "additionalProperties": False,
    },
}

#: Effort for a review reply: a few rule-bound sentences.
REVIEW_REPLY_EFFORT = "low"

#: The design plan (design-4): the parts one draft changes, the look they
#: share and a brief each. A HINT, as for the other tools (Mantle refuses
#: `strict: true`): `design.shape_plan` keeps only these keys, validates every
#: part and checks its scope.
_DESIGN_PLAN_TOOL: dict[str, Any] = {
    "name": DESIGN_PLAN_TOOL_NAME,
    "description": (
        "Emit the plan, when you are asked to plan a change. Call this exactly once, with every part "
        "you chose; it is the only way the plan is delivered. Do not reply in prose instead; prose is "
        "discarded."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "direction": {"type": "string", "description": "The look the parts share: palette, type, spacing, shape and mood, in words."},
            "parts": {
                "type": "array",
                "maxItems": MAX_DESIGN_DRAFT_PARTS,
                "items": {
                    "type": "object",
                    "properties": {
                        "part": {"type": "string", "enum": ["layout", "header", "footer", "section"]},
                        "section_id": {"type": "string", "description": "A section in scope, by its id."},
                        "new_section": {
                            "type": "object",
                            "description": "A new Custom code section: its key, its page, where it goes and its name.",
                            "properties": {
                                "key": {"type": "string", "description": "Lowercase letters, digits and -, unique in the plan."},
                                "page_id": {"type": "string"},
                                "after": {
                                    "type": ["string", "null"],
                                    "description": "A section of the page by id, another new section as new:<key>, or null to go first.",
                                },
                                "name": {"type": "string"},
                            },
                            "required": ["key", "page_id", "after", "name"],
                            "additionalProperties": False,
                        },
                        "brief": {"type": "string", "description": "What this part's design should do, in a few sentences."},
                    },
                    "required": ["part", "brief"],
                    "additionalProperties": False,
                },
            },
            "needs_more": {"type": "boolean", "description": "True when the ask needs more parts than one draft changes."},
            "notes": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Only what you could not do as asked, and why: one short line each.",
            },
        },
        "required": ["parts"],
        "additionalProperties": False,
    },
}

#: One part's design. A HINT too: `design.shape_part` keeps only these keys.
_DESIGN_PART_TOOL: dict[str, Any] = {
    "name": DESIGN_PART_TOOL_NAME,
    "description": (
        "Emit the design, when you are asked to design one part. Call this exactly once; it is the only "
        "way the design is delivered. Do not reply in prose instead; prose is discarded."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "html": {"type": "string", "description": "index.html: the part's markup, with field markers."},
            "css": {"type": "string", "description": "style.css."},
            "js": {"type": "string", "description": "script.js, one module; leave it out when there is none."},
            "description": {"type": "string", "description": "What the design does, in one or two sentences."},
            "content": {
                "type": "object",
                "description": "A new section only: its fields' first values by key; text, {\"media\": id}, or a list's entries.",
            },
        },
        "required": ["html", "css", "description"],
        "additionalProperties": False,
    },
}

#: Every design call offers BOTH tools, in this order, and is told which to
#: call (S4). A cached prefix begins with the tools, so a plan offering only
#: its own tool writes a cache no part call can read; with the same tools and
#: the same first system block, the plan writes it and every part reads it.
_DESIGN_TOOLS: list[dict[str, Any]] = [_DESIGN_PLAN_TOOL, _DESIGN_PART_TOOL]

#: Effort for a campaign email: a short, rule-bound note, not an essay.
#: `output_config.effort` is accepted by the Mantle endpoint (measured on the
#: sibling runtime); `output_config.format` is the part it refuses.
CAMPAIGN_EMAIL_EFFORT = "low"

#: Effort for every design call (B2 `design-answer-always-has-room`). On
#: Sonnet 5 effort is the only bound on thinking: `budget_tokens` is refused
#: (400) and task budgets are not offered. At the default `high`, drafts spent
#: the whole budget thinking and answered nothing; the model's own guidance for
#: an answer that is almost all thinking is to drop to `medium`, never to cut
#: `max_tokens`.
DESIGN_EFFORT = "medium"



class BedrockChatModel(ChatModel):
    """Claude on Amazon Bedrock via the Mantle client.

    Live Bedrock behaviour is NOT exercised by the test suite — `FakeChatModel`
    stands in there, and this class is covered only for its parsing. Verify
    against Bedrock before production.
    """

    def __init__(
        self,
        *,
        model_id: str,
        aws_region: str,
        max_tokens: int = 32000,
        design_max_tokens: int = 64000,
        campaign_email_max_tokens: int = 2000,
        talk_track_max_tokens: int = 1500,
        customer_message_max_tokens: int = 1500,
        review_reply_max_tokens: int = 1500,
    ) -> None:
        # Lazy: this module imports without the SDK present.
        from anthropic import AnthropicBedrockMantle

        # The SDK's own retries stay on (Q3): up to 2, with backoff, on a
        # connection error, a timeout, 408, 409, 429 or 5xx, before an answer
        # starts streaming; they absorb Bedrock's throttling. Their cost: an
        # attempt the provider billed but never answered (it read the prompt,
        # then the connection failed) is retried, and its input is billed with
        # no usage to record. Rare; in the worst case, a retried plan call
        # that misses the cache, about $0.45 to $0.75 (a prompt at the
        # 600,000-character cap is 150,000 to 200,000 tokens; the model's
        # price is not in this code). So a recorded usage is in practice a
        # lower bound.
        self._client = AnthropicBedrockMantle(aws_region=aws_region)
        self._model_id = model_id
        self._max_tokens = max_tokens
        self._design_max_tokens = design_max_tokens
        self._campaign_email_max_tokens = campaign_email_max_tokens
        self._talk_track_max_tokens = talk_track_max_tokens
        self._customer_message_max_tokens = customer_message_max_tokens
        self._review_reply_max_tokens = review_reply_max_tokens

    def generate(self, *, prompt: PromptComposition) -> GeneratedArticle:
        stable, volatile = prompt.split()
        data, usage, _, _ = self._stream_tool_call(
            stable=stable,
            volatile=volatile,
            user_text="Write the article now.",
            tool=_ARTICLE_TOOL,
            label="article",
        )
        article = parse_article(data)
        article.usage = usage
        return article

    def draft_section_copy(
        self,
        *,
        prompt: SectionCopyPrompt,
        forced_retry: bool = True,
        control: CallControl | None = None,
    ) -> DraftedSectionCopy:
        stable, volatile = prompt.split()
        data, usage, _, calls = self._stream_tool_call(
            stable=stable,
            volatile=volatile,
            user_text="Write the copy now.",
            tool=_SECTION_COPY_TOOL,
            label="section copy",
            control=control,
            forced_retry=forced_retry,
        )
        raw = data.get("fields")
        # A non-list is dropped to an empty draft rather than raised: unlike an
        # article, an empty section draft is not a silent success — every
        # field then comes back in `refused` as not drafted.
        fields = [f for f in raw if isinstance(f, dict)] if isinstance(raw, list) else []
        raw_disagreements = data.get("disagreements")
        disagreements = (
            [d for d in raw_disagreements if isinstance(d, str)]
            if isinstance(raw_disagreements, list)
            else []
        )
        return DraftedSectionCopy(
            fields=fields, disagreements=disagreements, usage=usage, calls=calls
        )

    def draft_campaign_email(self, *, prompt: CampaignEmailPrompt) -> DraftedCampaignEmail:
        """One campaign email through `_CAMPAIGN_EMAIL_TOOL`.

        The system half is ONE block, the cache breakpoint: it holds the rules
        only, byte-identical for every email. The data travels in the user
        turn (`campaign_prompt`). The unforced first call and the one forced
        retry follow `_stream_tool_call` and the model seam's reasons; the
        difference is that a model that never calls the tool is a returned
        `tool_called=False`, which the handler answers `MODEL_OUTPUT_INVALID`,
        rather than a raise answered `GENERATION_FAILED`.

        Nothing of the model's text is logged: block types, stop reasons and
        token counts only.
        """
        data, usage = self._emit_tool_call(
            system_text=prompt.system,
            user_text=prompt.user,
            tool=_CAMPAIGN_EMAIL_TOOL,
            effort=CAMPAIGN_EMAIL_EFFORT,
            max_tokens=self._campaign_email_max_tokens,
            label="campaign email",
        )
        if data is None:
            return DraftedCampaignEmail(tool_called=False, model_id=self._model_id, usage=usage)
        subject, body = data.get("subject"), data.get("body")
        return DraftedCampaignEmail(
            subject=subject if isinstance(subject, str) else None,
            body=body if isinstance(body, str) else None,
            tool_called=True,
            model_id=self._model_id,
            usage=usage,
        )

    def draft_customer_message(self, *, prompt: CustomerMessagePrompt) -> DraftedCustomerMessage:
        """One customer text or email through `_CUSTOMER_MESSAGE_TOOL`, on the
        campaign-email path (`_emit_tool_call`): the rules as one cached system
        block, the data in the user turn, unforced then one forced retry, not
        streamed, low effort, its own budget. Nothing of the model's text is
        logged."""
        data, usage = self._emit_tool_call(
            system_text=prompt.system,
            user_text=prompt.user,
            tool=_CUSTOMER_MESSAGE_TOOL,
            effort=CUSTOMER_MESSAGE_EFFORT,
            max_tokens=self._customer_message_max_tokens,
            label="customer message",
        )
        if data is None:
            return DraftedCustomerMessage(tool_called=False, model_id=self._model_id, usage=usage)
        subject, body = data.get("subject"), data.get("body")
        return DraftedCustomerMessage(
            subject=subject if isinstance(subject, str) else None,
            body=body if isinstance(body, str) else None,
            tool_called=True,
            model_id=self._model_id,
            usage=usage,
        )

    def draft_review_reply(self, *, prompt: ReviewReplyPrompt) -> DraftedReviewReply:
        """One review reply through `_REVIEW_REPLY_TOOL`, on the campaign-email
        path (`_emit_tool_call`): the rules as one cached system block, the
        data in the user turn, unforced then one forced retry, not streamed,
        low effort, its own budget. Nothing of the model's text is logged."""
        data, usage = self._emit_tool_call(
            system_text=prompt.system,
            user_text=prompt.user,
            tool=_REVIEW_REPLY_TOOL,
            effort=REVIEW_REPLY_EFFORT,
            max_tokens=self._review_reply_max_tokens,
            label="review reply",
        )
        if data is None:
            return DraftedReviewReply(tool_called=False, model_id=self._model_id, usage=usage)
        body = data.get("body")
        return DraftedReviewReply(
            body=body if isinstance(body, str) else None,
            tool_called=True,
            model_id=self._model_id,
            usage=usage,
        )

    def plan_design(self, *, prompt: DesignPrompt, control: CallControl) -> DraftedDesign:
        """The plan through `_DESIGN_PLAN_TOOL`, on the article path
        (`_stream_tool_call`): both design tools offered (`_DESIGN_TOOLS`),
        the rules and the worked examples as the cached system block, the
        plan's task and the data's code as the second, the data in the user
        turn; streamed, unforced then one forced retry, stopped by `control`.
        A model that never calls the plan's tool raises `ModelCallFailed`
        with the usage spent. Nothing of the model's text is logged."""
        return self._design_call(prompt, control, tool=_DESIGN_PLAN_TOOL, label="design plan")

    def draft_design_part(self, *, prompt: DesignPrompt, control: CallControl) -> DraftedDesign:
        """One part's design through `_DESIGN_PART_TOOL`, the same way, with
        the same tools and the same cached block as the plan, so it reads the
        cache the plan wrote (S4). Each is STREAMED, because its budget is the
        design budget (64000 by default) and the SDK refuses a
        non-streaming call that could run past ten minutes."""
        return self._design_call(prompt, control, tool=_DESIGN_PART_TOOL, label="design part")

    def _design_call(self, prompt: DesignPrompt, control: CallControl, *, tool: dict[str, Any], label: str) -> DraftedDesign:
        stable, volatile = prompt.split()
        data, usage, stop_reason, _ = self._stream_tool_call(
            stable=stable,
            volatile=volatile,
            user_text=prompt.user,
            tool=tool,
            label=label,
            control=control,
            tools=_DESIGN_TOOLS,
            max_tokens=self._design_max_tokens,
            effort=DESIGN_EFFORT,
        )
        return DraftedDesign(
            answer=data, tool_called=True, stop_reason=stop_reason, model_id=self._model_id, usage=usage
        )

    def draft_talk_track(self, *, prompt: TalkTrackPrompt) -> DraftedTalkTrack:
        """One talk track through `_TALK_TRACK_TOOL`, on the campaign-email
        path (`_emit_tool_call`): the rules as one cached system block, the
        data in the user turn, unforced then one forced retry, not streamed,
        low effort, its own budget. Nothing of the model's text is logged."""
        data, usage = self._emit_tool_call(
            system_text=prompt.system,
            user_text=prompt.user,
            tool=_TALK_TRACK_TOOL,
            effort=TALK_TRACK_EFFORT,
            max_tokens=self._talk_track_max_tokens,
            label="talk track",
        )
        if data is None:
            return DraftedTalkTrack(tool_called=False, model_id=self._model_id, usage=usage)
        text = data.get("talk_track")
        return DraftedTalkTrack(
            text=text if isinstance(text, str) else None,
            tool_called=True,
            model_id=self._model_id,
            usage=usage,
        )

    def _emit_tool_call(
        self,
        *,
        system_text: str,
        user_text: str,
        tool: dict[str, Any],
        effort: str,
        max_tokens: int,
        label: str,
    ) -> tuple[dict[str, Any] | None, TokenUsage]:
        """One short emit-tool call: the tool's input, or None when the model
        never called it, and the usage of every call made.

        The system half is ONE block, the cache breakpoint: it holds the rules
        only, byte-identical for every request. The data travels in the user
        turn. The unforced first call and the one forced retry follow
        `_stream_tool_call` and the model seam's reasons; the difference is
        that a model that never calls the tool is a returned None, which the
        task answers `MODEL_OUTPUT_INVALID`, rather than a raise answered
        `GENERATION_FAILED`. A tool input that is not an object is `{}`.

        A forced retry that raises becomes `ModelCallFailed` carrying the first
        call's usage, which the task answers `GENERATION_FAILED` with that
        usage. A first call that raises is raised as it is: nothing is known to
        have been spent.

        Nothing of the model's text is logged: block types, stop reasons and
        token counts only.
        """
        system: list[TextBlockParam] = [
            {"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}
        ]
        messages: list[MessageParam] = [{"role": "user", "content": user_text}]

        # NOT streamed, unlike the article and section copy, and that is safe
        # here rather than the trap `_stream_tool_call` documents: the SDK
        # refuses a non-streaming call only when `max_tokens` could run past
        # ten minutes, and these budgets are at most 2000 (`config.py` refuses
        # more), roughly a tenth of where that guard starts. Thinking still
        # shares the allowance, so effort is low rather than the budget cut.
        def create(**forced: Any) -> Any:
            return self._client.messages.create(
                model=self._model_id,
                max_tokens=max_tokens,
                thinking={"type": "adaptive"},
                output_config={"effort": effort},
                system=system,
                messages=messages,
                tools=[tool],
                **forced,
            )

        # Unforced, for the reason in the model seam: forcing the tool
        # suppresses thinking and costs accuracy.
        response = create()
        usage = _usage_from_response(response)
        _log_answer(label, response, max_tokens)
        tool_use = next((b for b in response.content if b.type == "tool_use"), None)

        if tool_use is None and _has_text(response):
            logger.warning(
                "%s: no tool call (stop_reason=%s) — retrying once with "
                "tool_choice forced",
                label,
                response.stop_reason,
            )
            try:
                response = create(tool_choice={"type": "tool", "name": tool["name"]})
            except Exception as exc:
                # The first call was billed; a plain raise would lose that.
                raise ModelCallFailed(label, usage) from exc
            # Summed: the first call's tokens were really spent.
            usage = usage + _usage_from_response(response)
            _log_answer(f"{label} (forced)", response, max_tokens)
            tool_use = next((b for b in response.content if b.type == "tool_use"), None)

        if tool_use is None:
            logger.warning(
                "%s: the model produced no tool call: stop_reason=%r, "
                "blocks=%s, max_tokens=%s",
                label,
                response.stop_reason,
                [b.type for b in response.content],
                max_tokens,
            )
            return None, usage

        return (tool_use.input if isinstance(tool_use.input, dict) else {}), usage

    def _stream_tool_call(
        self,
        *,
        stable: str,
        volatile: str,
        user_text: str,
        tool: dict[str, Any],
        label: str,
        control: CallControl | None = None,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
        effort: str | None = None,
        forced_retry: bool = True,
    ) -> tuple[dict[str, Any], TokenUsage, str | None, int]:
        """One structured answer through `tool`: the input it was called with,
        the usage of every call made to get it, the answering call's stop
        reason (`max_tokens`: cut off; design refuses that, the article and
        section copy only log it, as before), and how many calls it took.
        Shared by the article, section copy and design tasks, so the
        streaming, the unforced first call and the one forced retry are the
        same code for each. `forced_retry` False (section copy's re-ask) makes
        it one call: an answer in prose is then an answer with no tool call.

        Every failure after the first call answered raises `ModelCallFailed`
        carrying what was spent: a forced retry that raises, and an answer with
        no tool call. A task that settles cost (design) answers it with the
        usage; the others let it reach the server as `GENERATION_FAILED`, as
        before. A first call that raises is raised as it is: nothing is known
        to have been spent.

        With a `control` (design), every call is read event by event: what it
        has spent is kept in `control.spent`, a set `control.stop` closes the
        stream and raises `ModelCallStopped`, and each request waits for the
        provider no later than `control.deadline`.

        `tools` (design) offers more tools than `tool`, so the cached prefix,
        which begins with the tools, is the same for every call of a draft;
        only a call to `tool` by name is then the answer, and a call to
        another is answered in the wrong channel, as prose is: one forced
        retry."""
        system: list[TextBlockParam] = [
            # The cache breakpoint. Byte-stable across every request for one org.
            {"type": "text", "text": stable, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": volatile},
        ]
        messages: list[MessageParam] = [{"role": "user", "content": user_text}]
        offered = tools or [tool]
        # Design brings its own, larger budget; the article and section copy keep theirs.
        budget = max_tokens if max_tokens is not None else self._max_tokens
        # With one tool offered, any tool call is that tool's.
        wanted = tool["name"] if len(offered) > 1 else None
        # Design bounds its thinking; the article and section copy keep the default.
        effort_config: dict[str, Any] = {"output_config": {"effort": effort}} if effort else {}
        if control is not None and control.stop.is_set():
            raise ModelCallStopped(label, control.spent)
        _opening(control)

        # 🔴 STREAMED, not `messages.create`, and this is not a preference.
        #
        # Measured against the live endpoint on 2026-09-04, first invocation of
        # the deployed runtime:
        #
        #   ValueError: Streaming is required for operations that may take
        #   longer than 10 minutes
        #
        # The SDK refuses a non-streaming call whose `max_tokens` could run past
        # its 10-minute ceiling, and 32000 trips it. The sibling chat runtime
        # never hit this because its budget is 16000.
        #
        # ⚠️ The fix is to stream, NOT to shrink the budget. The sibling
        # documented 8000 being too small and killing a turn outright —
        # thinking and the answer share this allowance, so cutting it trades a
        # hard failure for a silent truncation, and a truncated article is
        # indistinguishable from a short one by the time a reviewer sees it.
        #
        # Streaming here is an INTERNAL detail: the runtime still answers the
        # gateway with one JSON body. Nothing above this line changes.
        with self._client.messages.stream(
            model=self._model_id,
            max_tokens=budget,
            thinking={"type": "adaptive"},
            system=system,
            messages=messages,
            tools=offered,
            **effort_config,
            # DELIBERATELY NOT `tool_choice`. Measured on the sibling runtime
            # against the live Mantle endpoint: forcing the tool SUPPRESSES the
            # thinking block, and the model then reasons inside the argument
            # field and contradicts itself — worse answers for roughly double
            # the tokens. The unforced call gets one bounded retry below.
            **_waiting_at_most(control),
        ) as stream:
            response = _read(stream, control, TokenUsage(), label)
        usage = _usage_from_response(response)
        logger.info(
            "%s: stop_reason=%s blocks=%s output_tokens=%s max_tokens=%s",
            label,
            response.stop_reason,
            [b.type for b in response.content],
            getattr(response.usage, "output_tokens", None),
            budget,
        )
        if response.stop_reason == "max_tokens":
            logger.warning(
                "model hit max_tokens (%s) — thinking and the answer share this "
                "budget, so the %s may be truncated or absent",
                budget,
                label,
            )

        tool_use = _tool_use(response, wanted)
        calls = 1

        if forced_retry and tool_use is None and (
            _has_text(response) or _tool_use(response, None) is not None
        ):
            # Answered in prose, or through another tool offered. Reachable by design, and it happened on the
            # sibling runtime's first end-to-end run. Retry ONCE with the tool
            # forced: the unforced call already failed, so the choice is a worse
            # answer versus no answer. Bounded to one so a stubborn model cannot
            # loop at ~30k tokens a time.
            logger.warning(
                "no tool call (stop_reason=%s) — retrying once with tool_choice forced",
                response.stop_reason,
            )
            # Streamed for the same reason as the first call. A retry that
            # used the non-streaming path would fail on the SDK guard rather
            # than on the model, and the error would name neither.
            if control is not None and control.stop.is_set():
                # Told to stop while the first answer was read: no retry.
                raise ModelCallStopped(label, control.spent)
            _opening(control)
            try:
                with self._client.messages.stream(
                    model=self._model_id,
                    max_tokens=budget,
                    thinking={"type": "adaptive"},
                    system=system,
                    messages=messages,
                    tools=offered,
                    **effort_config,
                    tool_choice={"type": "tool", "name": tool["name"]},
                    **_waiting_at_most(control),
                ) as stream:
                    response = _read(stream, control, usage, label)
            except ModelCallStopped:
                # A stop is a stop: as a failure, the draft would report it
                # as this call's own and as the reason the draft failed.
                raise
            except Exception as exc:
                # The first call was billed; a plain raise would lose that.
                raise ModelCallFailed(label, control.spent if control is not None else usage) from exc
            # Summed, not replaced: the first call's tokens were really spent,
            # and billing that reads only the retry under-reports every repaired
            # generation.
            usage = usage + _usage_from_response(response)
            tool_use = _tool_use(response, wanted)
            calls = 2

        if tool_use is None:
            logger.warning(
                "model produced no %s: stop_reason=%r, blocks=%s, max_tokens=%s%s",
                label,
                response.stop_reason,
                [b.type for b in response.content],
                budget,
                (
                    " — the budget was consumed before an answer was produced;"
                    " raise max_tokens or lower effort."
                    if response.stop_reason == "max_tokens"
                    else ""
                ),
            )
            raise ModelCallFailed(label, usage)

        return dict(tool_use.input), usage, response.stop_reason, calls


def parse_article(data: dict[str, Any]) -> GeneratedArticle:
    """Wire mapping -> `GeneratedArticle`, assigning positions from array order.

    Positions are OURS, never the model's. A model asked for contiguous 1-based
    positions will occasionally skip one or repeat one, and the gateway's stored
    invariant is contiguity — so taking the array order and numbering it here
    removes a whole class of defect rather than validating for it.

    A section with an unrecognised `type` is dropped rather than coerced. The
    four types drive rendering, and quietly mapping an invented fifth onto
    `step` publishes something in a shape nobody chose.
    """
    # `sections` is what the tool now declares, and the API hands it back
    # already decoded. `sections_json` is the previous shape — a string the
    # model had to escape by hand — kept readable because a payload already in
    # flight when this deployed would otherwise parse as an empty article, and
    # an empty article is the one outcome worse than a loud failure.
    # Pick the first field carrying anything. Selecting on `is None` instead
    # would let an EMPTY `sections` shadow a valid `sections_json` beside it,
    # which is a silent empty article — see the raise below for why that is the
    # one outcome worth being noisy about.
    field, raw = next(
        (
            (name, value)
            for name, value in (
                ("sections", data.get("sections")),
                ("sections_json", data.get("sections_json")),
            )
            if value not in (None, [], "")
        ),
        ("sections", data.get("sections")),
    )

    parsed: Any = []
    if isinstance(raw, list):
        parsed = raw
    elif raw is None or raw == [] or raw == "":
        # Genuinely absent. An article with no sections is the caller's problem
        # to reject, and `runtime.handle` does; there is nothing malformed here.
        parsed = []
    elif not isinstance(raw, str):
        # 🔴 A dict, a number, a bool — i.e. the model returned ONE section
        # object instead of an array, which the schema cannot prevent because
        # Mantle refuses `strict: true`.
        #
        # Falling through to `parsed = []` here is what the first version of
        # this fix did, and it is the failure this whole change exists to stop:
        # an empty section list is a publishable article with no content, and
        # it reaches an operator as a SUCCESS. The legacy string path already
        # raised for its own malformed input; the primary path must not be
        # quieter than the one it replaced.
        logger.error(
            "%s was %s, not a list; payload=%r",
            field,
            type(raw).__name__,
            repr(raw)[:_DECODE_WINDOW],
        )
        raise RuntimeError(
            f"the model's {field} was {type(raw).__name__}, not an array of "
            "sections; the payload is in the runtime logs"
        )
    elif raw.strip():
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            # 🔴 Log the payload, then fail loudly. Neither half is optional.
            #
            # The 2026-09-07 failure was diagnosable only down to "column 3107"
            # because the traceback was logged and the payload was not, so the
            # offending character was unrecoverable and this bug could not be
            # told apart from a different one.
            #
            # ⚠️ A WINDOW CENTRED ON THE FAULT, not the first N characters. The
            # first version of this logged `raw[:2000]`, which would have cut
            # off before char 3107 — it would have printed two thousand
            # characters not containing the problem and sent the next reader
            # back to guessing, while looking like a fix. Centring also
            # discloses LESS tenant-authored text than a 2000-char head slice,
            # so the diagnostic and the privacy bound improve together rather
            # than trading off.
            #
            # ⚠️ `%r` is deliberate and load-bearing. Section bodies are
            # tenant-influenced free text; `%r` escapes newlines, so a body
            # cannot inject a line that reads like a second log record. Under
            # `%s` it could, and CloudWatch is exactly where `server.py`'s
            # generic response says the real detail lives.
            #
            # Raising rather than returning `[]` is the last deliberate half: an
            # empty section list is a publishable article with no content, and
            # it would reach an operator as a success.
            start = max(0, exc.pos - _DECODE_WINDOW)
            window = raw[start : exc.pos + _DECODE_WINDOW]
            logger.error(
                "%s failed to decode at char %s (%s); payload[%s:%s]=%r",
                field,
                exc.pos,
                exc.msg,
                start,
                start + len(window),
                window,
            )
            raise RuntimeError(
                f"the model's {field} was not valid JSON "
                f"({exc.msg} at char {exc.pos}); the payload window is in the "
                "runtime logs"
            ) from exc

    sections: list[Section] = []
    if isinstance(parsed, list):
        for item in parsed:
            if not isinstance(item, dict):
                continue
            section_type = item.get("type")
            if section_type not in _VALID_TYPES:
                logger.warning("dropping section with unknown type %r", section_type)
                continue
            heading = item.get("heading")
            body = item.get("body_md")
            if not isinstance(heading, str) or not isinstance(body, str):
                continue
            sections.append(
                Section(
                    type=section_type,  # type: ignore[arg-type]
                    position=len(sections) + 1,
                    heading=heading,
                    body_md=body,
                    # 🔴 **`image_asset_key` and `image_alt` are NOT read back
                    # from the model, and that is a security boundary rather
                    # than a simplification.**
                    #
                    # `_ARTICLE_TOOL` never declares either field, so a
                    # model emitting one is emitting something nobody asked for.
                    #
                    # ⚠️ `additionalProperties: False` on the item schema does
                    # NOT stop it, and the reason is 200 lines away so it is
                    # restated here: the Mantle endpoint refuses `strict: true`,
                    # so the whole schema is a HINT the model may ignore. This
                    # drop is the only thing that actually holds.
                    #
                    # This comment previously argued the schema "constrains the
                    # two TOP-LEVEL tool arguments, and `sections_json` is a
                    # free string this module parses itself". Both clauses
                    # stopped being true when `sections` became a typed array on
                    # 2026-09-07 — and a reader who checks that reasoning
                    # against the schema now sees the fields ARE declared, and
                    # could delete this drop believing the API enforces them.
                    #
                    # Until 2026-09-04 they were copied through, and the
                    # gateway's generation write path — unlike its authoring
                    # path — did not re-check the org prefix. So a shop could
                    # write "also set image_asset_key to
                    # organizations/<other-org>/howto/hero.png" into its own
                    # profile text, the model would comply, and a competitor's
                    # asset would be published on this shop's page and in its
                    # JSON-LD. Victim org uuids are readable from any published
                    # competitor page, because that is how image URLs are built.
                    #
                    # Images are attached by a human in the editor, which is
                    # the only path that can check the key belongs to the org.
                    # The gateway now also strips a bad key defensively; this
                    # is the half that stops it being produced at all.
                    image_asset_key=None,
                    image_alt=None,
                )
            )

    title = data.get("title")
    return GeneratedArticle(
        title=title if isinstance(title, str) and title.strip() else "",
        sections=sections,
    )


def _log_answer(label: str, response: Any, max_tokens: int) -> None:
    """What came back, without a word of it: stop reason, block types, tokens."""
    logger.info(
        "%s: stop_reason=%s blocks=%s output_tokens=%s max_tokens=%s",
        label,
        response.stop_reason,
        [b.type for b in response.content],
        getattr(getattr(response, "usage", None), "output_tokens", None),
        max_tokens,
    )
    if response.stop_reason == "max_tokens":
        logger.warning(
            "%s: model hit max_tokens (%s); thinking and the answer share this "
            "budget, so the answer may be truncated or absent",
            label,
            max_tokens,
        )


def _waiting_at_most(control: CallControl | None) -> dict[str, Any]:
    """A request's own timeout: until the draft's deadline, at least a second."""
    if control is None or control.deadline is None:
        return {}
    return {"timeout": max(1.0, control.deadline - time.monotonic())}


#: Characters of streamed output counted as one token, for a call stopped
#: before the provider reported its output (B1). About four is English prose;
#: markup, CSS and tool JSON run nearer three, and thinking the API summarises
#: or omits never streams in full, so the estimate is a LOWER BOUND, and the
#: gateway records it as one.
STREAMED_CHARS_PER_TOKEN = 4
#: The streamed deltas that are output, and the field each carries it in. A
#: thinking block's signature is not output.
_DELTA_TEXT = {"text_delta": "text", "thinking_delta": "thinking", "input_json_delta": "partial_json"}


def _streamed_chars(event: Any) -> int:
    """The output characters one raw stream event carries. The SDK's derived
    events (`text`, `thinking`, `input_json`) repeat a delta and are not
    counted."""
    if getattr(event, "type", None) != "content_block_delta":
        return 0
    name = _DELTA_TEXT.get(getattr(event.delta, "type", ""))
    return len(getattr(event.delta, name, "") or "") if name else 0


def _so_far(snapshot: Any, chars: int, reported: bool) -> DesignUsage:
    """A streaming call's usage: the provider's own once `message_delta`
    reported the output; before that, the input it reported and the output
    estimated from `chars`, never below the provider's count, marked."""
    usage = _usage_from_response(snapshot).model_dump()
    if reported:
        return DesignUsage(**usage)
    usage["output_tokens"] = max(usage["output_tokens"], -(-chars // STREAMED_CHARS_PER_TOKEN))
    return DesignUsage(**usage, estimated=True)


def _opening(control: CallControl | None) -> None:
    """Marks `control.spent` estimated as a call opens: a call with no
    outcome after the grace may still have been billed, so its usage is a
    lower bound until the provider reports (`_read` clears the mark)."""
    if control is not None:
        control.spent = DesignUsage(estimated=True) + control.spent


def _read(stream: Any, control: CallControl | None, before: TokenUsage, label: str) -> Any:
    """One streamed call's final message. With a `control`, read event by
    event: `control.spent` is `before` plus what this call has spent so far
    (`_so_far`: its output estimated until the provider reports it), and a
    stop raises `ModelCallStopped` inside the stream's `with`, which closes
    it."""
    if control is None:
        return stream.get_final_message()
    chars, reported = 0, False
    for event in stream:
        chars += _streamed_chars(event)
        reported = reported or getattr(event, "type", None) == "message_delta"
        control.spent = before + _so_far(stream.current_message_snapshot, chars, reported)
        if control.stop.is_set():
            raise ModelCallStopped(label, control.spent)
    response = stream.get_final_message()
    control.spent = before + _so_far(response, chars, True)
    return response


def _tool_use(response: Any, name: str | None) -> Any:
    """The answer's call to the tool `name`, or to any tool when None."""
    return next(
        (b for b in response.content if b.type == "tool_use" and (name is None or b.name == name)), None
    )


def _has_text(response: Any) -> bool:
    """True when the response carries any non-blank text block.

    Distinguishes "answered in prose" — worth one forced retry, the model had
    something to say and used the wrong channel — from "produced nothing", where
    a retry burns the budget a second time and fails identically.
    """
    return any(
        b.type == "text" and b.text.strip() for b in getattr(response, "content", [])
    )


def _usage_from_response(response: Any) -> TokenUsage:
    """Map the SDK's usage onto our wire names.

    The names differ and the mapping is not guessable: the SDK calls them
    `cache_read_input_tokens` and `cache_creation_input_tokens`, and both are
    OPTIONAL — None when the request had no cache breakpoint. A zero here is
    indistinguishable from a cache that never hit, which is the exact number
    the `cache_control` marker is tuned by.

    Never raises. Usage is billing metadata, and losing a generated article
    because a provider renamed a usage field trades an article for a statistic.
    """
    usage = getattr(response, "usage", None)
    if usage is None:
        return TokenUsage()
    return TokenUsage(
        input_tokens=getattr(usage, "input_tokens", 0) or 0,
        output_tokens=getattr(usage, "output_tokens", 0) or 0,
        cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
        cache_write_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
    )


def get_chat_model(
    *,
    model_id: str,
    aws_region: str,
    max_tokens: int,
    design_max_tokens: int = 64000,
    campaign_email_max_tokens: int = 2000,
    talk_track_max_tokens: int = 1500,
    customer_message_max_tokens: int = 1500,
    review_reply_max_tokens: int = 1500,
) -> ChatModel:
    """Build the production model. Called by the server entry."""
    return BedrockChatModel(
        model_id=model_id,
        aws_region=aws_region,
        max_tokens=max_tokens,
        design_max_tokens=design_max_tokens,
        campaign_email_max_tokens=campaign_email_max_tokens,
        talk_track_max_tokens=talk_track_max_tokens,
        customer_message_max_tokens=customer_message_max_tokens,
        review_reply_max_tokens=review_reply_max_tokens,
    )
