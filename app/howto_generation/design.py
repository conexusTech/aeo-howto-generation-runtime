"""`task: "design"`: the designs one ask needs, end to end (Phase MS-4
`design-drafting`, design-4: drafting at the size of a real site).

```
compose plan -> PLAN -> shape and scope -> compose parts -> PART x N -> shape -> audit
every part      one     at most 6 parts,    each with its    in         each    every
as a summary    call    anchors, D8         own design       parallel   part    call
```

1. **Plan** (`design_prompt.compose_plan`): one call sees every part in scope
   as a summary and chooses at most `MAX_DESIGN_DRAFT_PARTS` parts, existing
   or new, a shared direction in words and a brief for each; it says when the
   ask needs more (`needs_more`; a plan of more is cut to its first six and
   says so in `needs_more` alone, with no note of its own), or declines with
   a note.
2. **Shape and scope of the plan**: each chosen part is in scope, or a new
   Custom code section on a page in scope placed after an anchor on that page
   or in the draft (D6), and only where the site can take one (D8); none twice.
3. **Parts** (`design_prompt.compose_part`): one call per chosen part, all at
   once, each given the ask, the direction and its brief (as data), the rules,
   the part's fields and the design it starts from.
4. **Shape and scope of each part**, as before: not cut off, the tool called,
   only a part's keys, its files within the gateway's caps, a description; a
   new section's content naming only media the person picked (D7).
5. **Whole or nothing.** The first call that fails stops the others and fails
   the draft, its check named; every answer carries the usage every call
   spent, summed, and a draft's audit lists every call.

🔴 **Every design rule is the gateway's check**, run on whatever this returns.
This runtime never judges markup, CSS or script.

🔴 **This handler logs no ask, name or model text, and puts none in an error
it answers**: ids, counts, part kinds, check names and token counts only.
⚠️ The server's `INVALID_REQUEST` answer is another matter (as for every
task): it echoes pydantic's validation detail, which can quote the caller's
own input. The gateway must not show that message to a person or log it.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.config import Settings
from app.howto_generation import design_prompt
from app.howto_generation.contracts import (
    MAX_DESIGN_DRAFT_PARTS,
    MAX_DESIGN_NOTE_CHARS,
    MAX_DESIGN_NOTES,
    DesignAudit,
    DesignCall,
    DesignMediaRef,
    DesignPartDraft,
    DesignRequest,
    DesignResponse,
    DesignUsage,
    ErrorResponse,
    NewDesignSection,
    part_key,
)
from app.howto_generation.design_prompt import (
    MAX_DESIGN_BRIEF_CHARS,
    MAX_DESIGN_DIRECTION_CHARS,
    MAX_DESIGN_PROMPT_CHARS,
    DesignPrompt,
    PlannedPart,
)
from app.howto_generation.model import CallControl, ChatModel, DraftedDesign, ModelCallFailed, ModelCallStopped

logger = logging.getLogger(__name__)

INVALID_REQUEST = "INVALID_REQUEST"
MODEL_OUTPUT_INVALID = "MODEL_OUTPUT_INVALID"
GENERATION_FAILED = "GENERATION_FAILED"
#: D8: the site's template set has no Custom code, and the ask needs a new section.
NEW_SECTIONS_UNAVAILABLE = "NEW_SECTIONS_UNAVAILABLE"
TIMED_OUT = "TIMED_OUT"

#: How long calls told to stop get to report what they spent before the
#: answer goes without waiting for them.
STOP_GRACE_SECONDS = 10.0
#: A plan with no part and no reason is asked again only while at least this
#: many times what the first plan took is left of the draft's deadline (the
#: gateway's timeout less the margin): once for a re-ask no slower than the
#: first, once more for the parts after it. At the default 900 s less 30 s, a
#: first plan of up to 290 s is asked again.
PLAN_RE_ASK_ROOM = 2.0

#: The keys a planned part and a drafted part may carry; any other key the
#: model adds is dropped.
_PLAN_KEYS = frozenset({"part", "section_id", "new_section", "brief"})
_NEW_KEYS = frozenset({"key", "page_id", "after", "name"})
_PART_KEYS = frozenset({"html", "css", "js", "description", "content"})

#: How many sections an ask counts, "a" included.
_COUNT = r"(?:a|an|another|one|two|three|four|five|six|some|more|several|\d+)"
#: What may follow "section" in an ask for one: the end, a stop, or a word
#: saying where it goes or what it holds; never another noun, so "a section
#: divider" is no ask for a section, and never "of", so "a section of white
#: space" is none either.
_AFTER = (
    r"(?=\s*(?:$|[.,;:!?)]|(?:for|about|with|on|under|above|below|after|before|between|to|that|which|where"
    r"|showing|listing|telling|featuring|describing|explaining|introducing|highlighting|presenting|covering"
    r"|like|called|named|at|in|near|and)\b))"
)
#: An ask that plainly asks for new sections (D8, S3): a verb and a count
#: ("add two sections", "add a new section", "make a section for ..."), or
#: "a new section" however it is asked. "Include" is no such verb: what a
#: part includes is a part of it. Nothing may stand between the count
#: and "section" but new, extra, additional or more, so "add a hero section
#: background" and "the additional services section" are restyles. Bounded
#: input (the ask is at most 4,000 characters) and no nested quantifier. It
#: only saves a plan call: an ask it misses ("add a timeline section") still
#: meets the plan's own refusal.
_ASKS_FOR_NEW_SECTIONS = re.compile(
    rf"\b(?:add|insert|create|build)\s+{_COUNT}\s+(?:(?:new|extra|additional|more)\s+)?sections?\b{_AFTER}"
    rf"|\bmake\s+{_COUNT}\s+(?:(?:new|extra|additional)\s+)?sections?\s+for\b"
    rf"|\b{_COUNT}\s+(?:new|extra|additional)\s+sections?\b{_AFTER}",
    re.IGNORECASE,
)


def asks_for_new_sections(ask: str) -> bool:
    return _ASKS_FOR_NEW_SECTIONS.search(ask) is not None


class OutOfShape(Exception):
    """An answer failed a shape or scope check: `check` names which, and
    `where` the failing locations, when it has them (only our own field names
    and positions)."""

    def __init__(self, check: str, message: str, where: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.check = check
        self.message = message
        self.where = where


class NewSectionsUnavailable(Exception):
    """The plan chose a new section on a site that can take none (D8)."""


@dataclass(frozen=True)
class Plan:
    direction: str
    parts: list[PlannedPart]
    needs_more: bool
    notes: list[str]
    model_id: str | None


def _notes(raw: Any) -> list[str]:
    """The model's notes: non-strings dropped, each cut to its cap."""
    notes = raw if isinstance(raw, list) else []
    return [n.strip()[:MAX_DESIGN_NOTE_CHARS] for n in notes if isinstance(n, str) and n.strip()]


def _answered(drafted: DraftedDesign, what: str) -> dict[str, Any]:
    """The tool's input, or `OutOfShape`: never a cut-off answer (it can
    still parse, as a smaller one), never one with no tool call."""
    if drafted.stop_reason == "max_tokens":
        raise OutOfShape("truncated", f"{what}: the model's answer was cut off at its token budget")
    if not drafted.tool_called or not isinstance(drafted.answer, dict):
        raise OutOfShape("no_tool_call", f"{what}: the model did not call the emit tool")
    return drafted.answer


#: The only words a validation location may name (S2): our own field names.
_FIELD_NAMES = frozenset().union(
    PlannedPart.model_fields, DesignPartDraft.model_fields, NewDesignSection.model_fields, DesignMediaRef.model_fields
)


def _invalid(what: str, exc: ValidationError) -> OutOfShape:
    # Locations only: pydantic's messages quote the model's text. And a
    # location's segments only as positions or our own field names: a content
    # key, or a key inside a value, is the model's text too, so it is `*`.
    where = sorted(
        {".".join(str(x) if isinstance(x, int) or x in _FIELD_NAMES else "*" for x in e["loc"]) for e in exc.errors()}
    )[:5]
    return OutOfShape("invalid_part", f"{what} failed validation at {', '.join(where)}", tuple(where))


def _planned(raw: Any) -> Any:
    """A planned part's own keys, the brief stripped and cut."""
    if not isinstance(raw, dict):
        return raw
    part = {k: v for k, v in raw.items() if k in _PLAN_KEYS}
    if isinstance(part.get("new_section"), dict):
        part["new_section"] = {k: v for k, v in part["new_section"].items() if k in _NEW_KEYS}
    if isinstance(part.get("brief"), str):
        part["brief"] = part["brief"].strip()[:MAX_DESIGN_BRIEF_CHARS]
    return part


def _placed_in_scope(request: DesignRequest, parts: list[PlannedPart]) -> None:
    """Every chosen part is in scope, none twice; a new section is on a page
    in scope, where the site can take one, after an anchor on that page: one
    of its sections, or another new section of the draft (this plan's or the
    waiting draft's) on the same page, never in a loop."""
    in_scope = {part_key(p.part, p.section_id) for p in request.parts}
    on_page = {p.id: {s.id for s in p.sections} for p in request.pages}
    placed: dict[str, NewDesignSection] = {
        w.new_section.key: w.new_section for w in request.waiting if w.new_section is not None
    }
    seen: set[tuple[str, str | None]] = set()
    news: list[NewDesignSection] = []
    for part in parts:
        new = part.new_section
        key = part_key(part.part, part.section_id) if new is None else ("new", new.key)
        if key in seen:
            raise OutOfShape("part_repeated", f"the plan chose a {part.part} part twice")
        seen.add(key)
        if new is None:
            if key not in in_scope:
                raise OutOfShape("unknown_part", f"the plan chose a {part.part} part that is not in scope")
            continue
        if not request.can_add_sections:
            raise NewSectionsUnavailable()
        if new.page_id not in on_page:
            raise OutOfShape("unknown_page", "the plan places a new section on a page not in scope")
        placed[new.key] = new
        news.append(new)
    for new in news:
        if new.after is None:
            continue
        if new.after.startswith("new:"):
            other = placed.get(new.after[4:])
            if other is None or other.key == new.key or other.page_id != new.page_id:
                raise OutOfShape("unknown_anchor", "the plan places a new section after one not on its page")
        elif new.after not in on_page[new.page_id]:
            raise OutOfShape("unknown_anchor", "the plan places a new section after a section not on its page")
    for new in news:
        # A chain longer than every new section there is has come round again.
        after, steps = new.after, 0
        while after is not None and after.startswith("new:"):
            steps += 1
            if steps > len(placed):
                raise OutOfShape("anchor_cycle", "the plan's new sections are placed after each other in a loop")
            follows = placed.get(after[4:])
            after = follows.after if follows is not None else None


def _past_the_cut(request: DesignRequest, parts: list[PlannedPart], cut: list[Any]) -> list[PlannedPart]:
    """A new section placed after one the trim cut (Q1) goes after that
    one's own anchor, followed through any other the trim cut, when it holds
    on this section's page; else at its page's end. Never refused for it.
    `cut` is the model's raw parts past six, read for their anchors only."""
    gone = {
        p["new_section"].get("key"): p["new_section"].get("after")
        for p in cut
        if isinstance(p, dict) and isinstance(p.get("new_section"), dict) and isinstance(p["new_section"].get("key"), str)
    }
    kept = {p.new_section.key: p.new_section for p in parts if p.new_section is not None}
    kept |= {w.new_section.key: w.new_section for w in request.waiting if w.new_section is not None}
    sections = {p.id: [s.id for s in p.sections] for p in request.pages}

    def cut_key(anchor: Any) -> str | None:
        key = anchor[4:] if isinstance(anchor, str) and anchor.startswith("new:") else None
        return key if key in gone and key not in kept else None

    placed: list[PlannedPart] = []
    for part in parts:
        new = part.new_section
        key = cut_key(new.after) if new is not None else None
        if new is None or key is None:
            placed.append(part)
            continue
        after = gone[key]
        for _ in range(len(gone)):
            if (key := cut_key(after)) is None:
                break
            after = gone[key]
        on_page = sections.get(new.page_id, [])
        other = kept.get(after[4:]) if isinstance(after, str) and after.startswith("new:") else None
        holds = after is None or after in on_page or (
            other is not None and other.key != new.key and other.page_id == new.page_id
        )
        if not holds:
            after = on_page[-1] if on_page else None
        placed.append(part.model_copy(update={"new_section": new.model_copy(update={"after": after})}))
    return placed


def shape_plan(request: DesignRequest, drafted: DraftedDesign) -> Plan:
    """The plan, or `OutOfShape` (or `NewSectionsUnavailable`). No part with
    a note is a decline."""
    answer = _answered(drafted, "the plan")
    notes = _notes(answer.get("notes"))
    raw = answer.get("parts")
    if not isinstance(raw, list) or (not raw and not notes):
        raise OutOfShape("no_parts", "the plan chose no part and gave no reason")
    # More than one draft changes (Q1): the first six are drafted and the
    # rest wait for the next ask, never checked here.
    over = len(raw) > MAX_DESIGN_DRAFT_PARTS
    raw, cut = raw[:MAX_DESIGN_DRAFT_PARTS], raw[MAX_DESIGN_DRAFT_PARTS:]
    direction = answer.get("direction")
    if raw and (not isinstance(direction, str) or not direction.strip()):
        raise OutOfShape("no_direction", "the plan gave no direction")
    try:
        parts = [PlannedPart.model_validate(_planned(p)) for p in raw]
    except ValidationError as exc:
        raise _invalid("the plan's parts", exc) from None
    parts = _past_the_cut(request, parts, cut)
    _placed_in_scope(request, parts)
    return Plan(
        direction=direction.strip()[:MAX_DESIGN_DIRECTION_CHARS] if isinstance(direction, str) else "",
        parts=parts,
        needs_more=over or answer.get("needs_more") is True,
        notes=notes,
        model_id=drafted.model_id,
    )


def shape_part(request: DesignRequest, target: PlannedPart, drafted: DraftedDesign) -> DesignPartDraft:
    """One part's design as the plan placed it, or `OutOfShape`. Content is
    kept for a new section only; another key the model adds is dropped."""
    what = f"the {target.part} part"
    answer = _answered(drafted, what)
    kept = {k: v for k, v in answer.items() if k in _PART_KEYS}
    content = kept.pop("content", None)
    # An empty script is no script.
    if isinstance(kept.get("js"), str) and not kept["js"].strip():
        kept["js"] = None
    new = None
    if target.new_section is not None:
        if content is None:
            # A waiting new section the answer gave no content keeps its own.
            content = design_prompt.starting_point(request, target, None)[2]
        new = target.new_section.model_dump(exclude={"content"}) | {"content": content}
    try:
        draft = DesignPartDraft.model_validate(
            {"part": target.part, "section_id": target.section_id, "new_section": new, **kept}
        )
    except ValidationError as exc:
        raise _invalid(f"{what}'s design", exc) from None
    if draft.new_section is not None and not draft.new_section.media_ids() <= {m.id for m in request.media}:
        raise OutOfShape("unknown_media", "a new section's content names a media file the person did not pick")
    return draft


def _words(text: str) -> str:
    """`text` as its words and stops, one space apart and wrapped in spaces,
    so a match is always of whole words: "ree ship" is no part of "free
    shipping", and "shipping" is part of "shipping,"."""
    return " " + " ".join(re.findall(r"\w+|[^\w\s]", text)) + " "


def kept_from_the_ask(request: DesignRequest, part: DesignPartDraft) -> tuple[DesignPartDraft, int]:
    """A new section's content with only the text the person gave (D7, Q2):
    a text value is kept when the ask holds it as whole words, whitespace
    aside (`_words`), or when the
    waiting draft of the same section already does (it came from an earlier
    ask). A value starting with `/` is a page address and is kept only when
    it is exactly the path of a page in `site_links` (design-5), never
    because the ask or the waiting draft holds it (D-39: the gateway accepts
    a page link only to a live page). Anything else is dropped, so the field starts empty and shows its
    placeholder; an entry left with nothing goes, and so does a list left
    with no entry. Media stays. Returns the part and how many values went."""
    new = part.new_section
    if new is None or not new.content:
        return part, 0
    waiting = next((w.new_section for w in request.waiting if w.label == part.label), None)
    earlier = [_words(leaf) for leaf in waiting.leaves() if isinstance(leaf, str)] if waiting else []
    # "\n" never occurs in a normalised value, so none can match across two
    # sources.
    given = "\n".join([_words(request.ask), *earlier])
    # A page of the site, exactly as listed, is where a link goes, not copy.
    pages = {link.path for link in request.site_links}
    dropped = 0

    def keep(value: Any) -> bool:
        nonlocal dropped
        if isinstance(value, str) and (value not in pages if value.startswith("/") else _words(value) not in given):
            dropped += 1
            return False
        return True

    content: dict[str, Any] = {}
    for key, value in new.content.items():
        if isinstance(value, list):
            entries = [e for e in ({k: v for k, v in entry.items() if keep(v)} for entry in value) if e]
            if entries:
                content[key] = entries
        elif keep(value):
            content[key] = value
    if not dropped:
        return part, 0
    return part.model_copy(update={"new_section": new.model_copy(update={"content": content})}), dropped


def _emptied_note(part: DesignPartDraft, dropped: int) -> str:
    assert part.new_section is not None
    fields = "field" if dropped == 1 else "fields"
    name = part.new_section.name
    return f'The new section "{name}" starts with {dropped} empty {fields}: a draft keeps only words from the ask.'


def _together(
    pool: ThreadPoolExecutor, jobs: list[Callable[[], Any]], deadline: float, stop: threading.Event
) -> tuple[list[Any], list[int], bool]:
    """Run `jobs` at once on `pool`. Each job's result or the exception it
    raised, in order (None for one still running after the grace); the
    indexes of the jobs that raised, in the order they raised; and whether
    the deadline passed first. The first job to raise, or the deadline, sets
    `stop`; the others then get `STOP_GRACE_SECONDS` to stop and report what
    they spent."""
    raised: list[int] = []

    def timed(i: int, job: Callable[[], Any]) -> Any:
        try:
            return job()
        except BaseException:
            raised.append(i)
            raise

    futures = [pool.submit(timed, i, job) for i, job in enumerate(jobs)]
    _, pending = wait(futures, timeout=max(0.0, deadline - time.monotonic()), return_when=FIRST_EXCEPTION)
    timed_out = bool(pending) and not raised
    if pending:
        stop.set()
        wait(pending, timeout=STOP_GRACE_SECONDS)
    outcomes = [(f.exception() if f.exception() is not None else f.result()) if f.done() else None for f in futures]
    return outcomes, [i for i in list(raised) if isinstance(outcomes[i], BaseException)], timed_out


@dataclass
class _Draft:
    """One request's calls: each one's label (None: the plan) and control."""

    request: DesignRequest
    calls: list[tuple[str | None, CallControl]]

    def usage(self) -> DesignUsage:
        """What every call has spent so far, summed; estimated when any
        call's output was (B1)."""
        total = DesignUsage()
        for _, control in self.calls:
            total = total + control.spent
        return total

    def refused(self, code: str, message: str, *, log: str, cause: str | None = None) -> ErrorResponse:
        usage = self.usage()
        logger.warning(
            "design: %s (%s) request_id=%s organization_id=%s calls=%s input_tokens=%s output_tokens=%s estimated=%s",
            code,
            log,
            self.request.request_id,
            self.request.organization_id,
            len(self.calls),
            usage.input_tokens,
            usage.output_tokens,
            usage.estimated,
        )
        return ErrorResponse(error_code=code, message=message, usage=usage, cause=cause)

    def timed_out(self, what: str) -> ErrorResponse:
        message = "the draft ran out of time: every call was stopped inside the gateway's timeout"
        return self.refused(TIMED_OUT, message, log=f"the deadline, in {what}")

    def failed(self, failure: BaseException, what: str) -> ErrorResponse:
        """The answer to the call that failed first."""
        if isinstance(failure, OutOfShape):
            message = f"the model's answer failed a shape check ({failure.check}): {failure.message}"
            at = f" at={','.join(failure.where)}" if failure.where else ""
            return self.refused(MODEL_OUTPUT_INVALID, message, log=f"{what}: {failure.check}{at}", cause=failure.check)
        if isinstance(failure, NewSectionsUnavailable):
            message = "the plan needs a new section, and this site's template set has no Custom code"
            return self.refused(NEW_SECTIONS_UNAVAILABLE, message, log=f"{what}: a new section")
        if not isinstance(failure, ModelCallFailed):
            # The type and the traceback, as the server logs any failure; the
            # answer carries neither.
            logger.error("design: %s raised %s", what, type(failure).__name__, exc_info=failure)
        message = "generation failed after a billed model call. The runtime logs carry the detail; this response deliberately does not."
        return self.refused(GENERATION_FAILED, message, log=f"{what}: {type(failure).__name__}")


def _failure(outcomes: list[Any], raised: list[int]) -> int | None:
    """The index of the call that failed first IN TIME (S1), not first in
    the plan: the earliest that raised on its own, before any told to
    stop."""
    own = [i for i in raised if not isinstance(outcomes[i], ModelCallStopped)]
    return (own or raised or [None])[0]


def _deadline(request: DesignRequest, settings: Settings) -> float:
    """When the draft stops (D4): the gateway's timeout for it, less a margin
    that leaves time to answer before the gateway gives up."""
    timeout = request.timeout_seconds or settings.HOWTO_GENERATION_DESIGN_TIMEOUT_SECONDS
    return time.monotonic() + timeout - settings.HOWTO_GENERATION_DESIGN_DEADLINE_MARGIN_SECONDS


def handle(
    request: DesignRequest,
    *,
    model: ChatModel,
    settings: Settings,
    clock: Callable[[], float] = time.monotonic,
) -> DesignResponse | ErrorResponse:
    """Plan, then draft the chosen parts in parallel; shape- and
    scope-checked, whole or not at all, with the audit. Synchronous, as every
    task's `handle` is: the server runs it off the event loop, and the calls
    run on a thread pool of their own."""
    deadline = _deadline(request, settings)
    draft = _Draft(request=request, calls=[])
    if not request.can_add_sections and asks_for_new_sections(request.ask):
        # D8: answered before any spend, so with no usage.
        logger.warning(
            "design: %s (the ask, before any call) request_id=%s organization_id=%s",
            NEW_SECTIONS_UNAVAILABLE,
            request.request_id,
            request.organization_id,
        )
        return ErrorResponse(
            error_code=NEW_SECTIONS_UNAVAILABLE,
            message="the ask is for new sections, and this site's template set has no Custom code",
        )
    plan_prompt = design_prompt.compose_plan(request)
    if plan_prompt.size() > MAX_DESIGN_PROMPT_CHARS:
        # Every piece is capped, but together they can outgrow the model's
        # context: refused before any spend, as the gateway's own bad body is.
        return _too_big(draft, plan_prompt, "the plan")

    stop = threading.Event()
    pool = ThreadPoolExecutor(max_workers=1 + MAX_DESIGN_DRAFT_PARTS, thread_name_prefix="design")

    def plan_call(prompt: DesignPrompt) -> tuple[Any, bool]:
        control = CallControl(stop=stop, deadline=deadline)
        draft.calls.append((None, control))
        (planned,), _, timed_out = _together(
            pool, [lambda: shape_plan(request, model.plan_design(prompt=prompt, control=control))], deadline, stop
        )
        return planned, timed_out

    try:
        started = clock()
        planned, timed_out = plan_call(plan_prompt)
        if timed_out:
            return draft.timed_out("the plan")
        took = clock() - started
        # A plan with no part and no reason is asked once more
        # (`design-plan-reasks-once`), under the same deadline and stop, only
        # while enough of it is left for a re-ask and the parts after it. A
        # re-ask over the prompt cap is not sent: the first plan answers.
        again = (
            design_prompt.compose_plan(request, again=True)
            if isinstance(planned, OutOfShape)
            and planned.check == "no_parts"
            and deadline - time.monotonic() >= PLAN_RE_ASK_ROOM * took
            else None
        )
        if again is not None and again.size() <= MAX_DESIGN_PROMPT_CHARS:
            planned, timed_out = plan_call(again)
            if timed_out:
                return draft.timed_out("the plan")
        if isinstance(planned, BaseException):
            return draft.failed(planned, "the plan")
        plan: Plan = planned
        audit_model = plan.model_id or settings.HOWTO_GENERATION_MODEL_ID
        if not plan.parts:
            return _answer(draft, plan, [], audit_model, settings)

        # The plan's own cached half: the parts read the cache the plan wrote.
        stable = plan_prompt.stable
        prompts = [design_prompt.compose_part(request, t, direction=plan.direction, stable=stable) for t in plan.parts]
        too_big = next((p for p in prompts if p.size() > MAX_DESIGN_PROMPT_CHARS), None)
        if too_big is not None:
            return _too_big(draft, too_big, "a part")
        jobs: list[Callable[[], Any]] = []
        for prompt in prompts:
            assert prompt.target is not None
            control = CallControl(stop=stop, deadline=deadline)
            draft.calls.append((prompt.target.label, control))
            jobs.append(_part_job(request, model, prompt, control))
        outcomes, raised, timed_out = _together(pool, jobs, deadline, stop)
        if timed_out:
            return draft.timed_out("the parts")
        failed = _failure(outcomes, raised)
        if failed is not None:
            return draft.failed(outcomes[failed], f"the {plan.parts[failed].part} part")
        return _answer(draft, plan, outcomes, audit_model, settings)
    finally:
        # A call still running after the grace finishes on its own; the
        # answer does not wait for it.
        pool.shutdown(wait=False, cancel_futures=True)


def _part_job(
    request: DesignRequest, model: ChatModel, prompt: DesignPrompt, control: CallControl
) -> Callable[[], DesignPartDraft]:
    target = prompt.target
    assert target is not None
    return lambda: shape_part(request, target, model.draft_design_part(prompt=prompt, control=control))


def _too_big(draft: _Draft, prompt: DesignPrompt, what: str) -> ErrorResponse:
    message = (
        f"the request makes a prompt of {prompt.size()} characters for {what}, over the "
        f"{MAX_DESIGN_PROMPT_CHARS} the model's context holds; send fewer or smaller worked examples or designs"
    )
    answer = draft.refused(INVALID_REQUEST, message, log=f"{what}: {prompt.size()} prompt characters")
    # Before any call, nothing was spent and the body stays the two keys it
    # always was.
    return answer if draft.calls else ErrorResponse(error_code=INVALID_REQUEST, message=message)


def _answer(
    draft: _Draft, plan: Plan, parts: list[DesignPartDraft], model_id: str, settings: Settings
) -> DesignResponse:
    request = draft.request
    kept = [kept_from_the_ask(request, p) for p in parts]
    parts = [p for p, _ in kept]
    emptied = [_emptied_note(p, dropped) for p, dropped in kept if dropped]
    usage = draft.usage()
    audit = DesignAudit(
        model_id=model_id,
        prompt_version=design_prompt.PROMPT_VERSION,
        build_version=settings.HOWTO_GENERATION_BUILD_VERSION or None,
        organization_id=request.organization_id,
        calls=[
            DesignCall(call="plan" if label is None else "part", part=label, usage=DesignUsage() + control.spent)
            for label, control in draft.calls
        ],
    )
    needs_more = plan.needs_more and bool(parts)
    notes = emptied + plan.notes
    answer = DesignResponse(
        parts=parts, needs_more=needs_more, notes=notes[:MAX_DESIGN_NOTES], audit=audit, usage=usage
    )
    logger.info(
        "design: drafted request_id=%s organization_id=%s scope=%s parts=%s new_sections=%s needs_more=%s "
        "notes=%s calls=%s input_tokens=%s output_tokens=%s",
        request.request_id,
        request.organization_id,
        request.scope,
        [p.part for p in answer.parts],
        sum(1 for p in answer.parts if p.new_section is not None),
        answer.needs_more,
        len(answer.notes),
        len(draft.calls),
        usage.input_tokens,
        usage.output_tokens,
    )
    return answer
