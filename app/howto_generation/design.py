"""`task: "design"`: the designs one ask needs, end to end (Phase MS-4
`design-drafting`).

```
compose  ->  MODEL  ->  shape and scope  ->  audit
nonce        emit       every part in scope,
data block   tool       each file within its cap
```

1. **Compose** (`design_prompt`): the task, the rules and the worked examples
   as the cached half; the ask and the site as one nonce-tagged data block.
2. **Draft.** The only model call, through the emit tool, streamed.
3. **Shape and scope, and only those**: not cut off at the token budget; the
   tool called; at least one part, or none with a note saying why (a decline),
   each with only the keys a part has (others dropped), its files within the
   gateway's byte caps, a description; each part one the request put in scope
   (`layout`, `header` or `footer` as sent, a section by its id), or a new
   section on a page the request sent, at a place that page has; no part
   twice. Anything else is `MODEL_OUTPUT_INVALID`, carrying the usage spent.
4. **Audit:** the model, the prompt version, the build and the organization.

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
from typing import Any

from pydantic import ValidationError

from app.config import Settings
from app.howto_generation import design_prompt
from app.howto_generation.contracts import (
    MAX_DESIGN_NOTE_CHARS,
    _part_key,
    MAX_DESIGN_NOTES,
    DesignAudit,
    DesignPartDraft,
    DesignRequest,
    DesignResponse,
    ErrorResponse,
    TokenUsage,
)
from app.howto_generation.model import ChatModel, DraftedDesign, ModelCallFailed

logger = logging.getLogger(__name__)

MODEL_OUTPUT_INVALID = "MODEL_OUTPUT_INVALID"
GENERATION_FAILED = "GENERATION_FAILED"

#: The keys a drafted part may carry; any other key the model adds is dropped.
_PART_KEYS = frozenset(DesignPartDraft.model_fields)
_NEW_SECTION_KEYS = frozenset({"page_id", "position", "name"})


class OutOfShape(Exception):
    """The answer failed a shape or scope check: `check` names which."""

    def __init__(self, check: str, message: str) -> None:
        super().__init__(message)
        self.check = check
        self.message = message


def _allowlisted(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise OutOfShape("part_not_object", "a drafted part is not an object")
    part = {k: v for k, v in raw.items() if k in _PART_KEYS}
    if isinstance(part.get("new_section"), dict):
        part["new_section"] = {k: v for k, v in part["new_section"].items() if k in _NEW_SECTION_KEYS}
    # An empty script is no script.
    if isinstance(part.get("js"), str) and not part["js"].strip():
        part["js"] = None
    return part


def shape(
    request: DesignRequest, drafted: DraftedDesign, *, audit: DesignAudit, usage: TokenUsage
) -> DesignResponse:
    """The answer, or `OutOfShape`. Notes are the model's asides, not designs:
    non-strings are dropped and the rest cut to their caps rather than
    refusing a whole draft over one."""
    if drafted.stop_reason == "max_tokens":
        # A cut-off answer can still parse: a whole-site draft missing its
        # last parts reads as a smaller draft. Never take one.
        raise OutOfShape("truncated", "the model's answer was cut off at its token budget")
    if not drafted.tool_called:
        raise OutOfShape("no_tool_call", "the model did not call the emit tool")
    raw_notes = drafted.notes if isinstance(drafted.notes, list) else []
    notes = [n.strip()[:MAX_DESIGN_NOTE_CHARS] for n in raw_notes if isinstance(n, str) and n.strip()]
    # No part is a decline only when a note says why.
    if not isinstance(drafted.parts, list) or (not drafted.parts and not notes):
        raise OutOfShape("no_parts", "the model drafted no part and gave no reason")
    try:
        answer = DesignResponse.model_validate(
            {
                "parts": [_allowlisted(p) for p in drafted.parts],
                "notes": notes[:MAX_DESIGN_NOTES],
                "audit": audit.model_dump(),
                "usage": usage.model_dump(),
            }
        )
    except ValidationError as exc:
        # Locations only: pydantic's messages quote the model's text.
        where = sorted({".".join(str(x) for x in e["loc"]) for e in exc.errors()})[:5]
        raise OutOfShape("invalid_part", f"the drafted designs failed validation at {', '.join(where)}") from None

    in_scope = {_part_key(p.part, p.section_id) for p in request.parts}
    places = {page.id: len(page.sections) for page in request.pages}
    seen: set[tuple[str, str | None]] = set()
    for part in answer.parts:
        if part.new_section is not None:
            room = places.get(part.new_section.page_id)
            if room is None:
                raise OutOfShape("unknown_page", "a new section is placed on a page not in scope")
            if part.new_section.position > room:
                raise OutOfShape("unknown_place", "a new section is placed past the end of its page")
            continue
        key = _part_key(part.part, part.section_id)
        if key not in in_scope:
            raise OutOfShape("unknown_part", f"the model drafted a {part.part} part that is not in scope")
        if key in seen:
            raise OutOfShape("part_repeated", f"the model drafted a {part.part} part twice")
        seen.add(key)
    return answer


def _failed_after_billing(request: DesignRequest, failure: ModelCallFailed) -> ErrorResponse:
    """`GENERATION_FAILED` carrying what the billed calls spent. Ids, token
    counts and the cause's type only."""
    usage = failure.usage
    logger.warning(
        "design: generation failed after a billed call (%s) request_id=%s "
        "organization_id=%s input_tokens=%s output_tokens=%s",
        type(failure.__cause__).__name__ if failure.__cause__ else "no tool call",
        request.request_id,
        request.organization_id,
        usage.input_tokens,
        usage.output_tokens,
    )
    return ErrorResponse(
        error_code=GENERATION_FAILED,
        message=(
            "generation failed after a billed model call. The runtime logs carry "
            "the detail; this response deliberately does not."
        ),
        usage=usage,
    )


def handle(request: DesignRequest, *, model: ChatModel, settings: Settings) -> DesignResponse | ErrorResponse:
    """Draft the designs one ask needs, shape- and scope-checked, with the audit."""
    prompt = design_prompt.compose(request)
    if prompt.size() > design_prompt.MAX_DESIGN_PROMPT_CHARS:
        # Every piece is capped, but together they can outgrow the model's
        # context: refused before any spend, as the gateway's own bad body is.
        logger.warning(
            "design: request over the prompt cap request_id=%s organization_id=%s prompt_chars=%s",
            request.request_id,
            request.organization_id,
            prompt.size(),
        )
        return ErrorResponse(
            error_code="INVALID_REQUEST",
            message=(
                f"the request makes a prompt of {prompt.size()} characters, over the "
                f"{design_prompt.MAX_DESIGN_PROMPT_CHARS} the model's context holds; send fewer "
                "or smaller worked examples or parts"
            ),
        )
    try:
        drafted = model.draft_design(prompt=prompt)
    except ModelCallFailed as failure:
        return _failed_after_billing(request, failure)
    usage = drafted.usage or TokenUsage()
    audit = DesignAudit(
        model_id=drafted.model_id or settings.HOWTO_GENERATION_MODEL_ID,
        prompt_version=design_prompt.PROMPT_VERSION,
        build_version=settings.HOWTO_GENERATION_BUILD_VERSION or None,
        organization_id=request.organization_id,
    )

    try:
        answer = shape(request, drafted, audit=audit, usage=usage)
    except OutOfShape as failure:
        logger.warning(
            "design: model output invalid (%s) request_id=%s organization_id=%s "
            "parts_in_scope=%s drafted=%s input_tokens=%s output_tokens=%s",
            failure.check,
            request.request_id,
            request.organization_id,
            len(request.parts),
            len(drafted.parts) if isinstance(drafted.parts, list) else None,
            usage.input_tokens,
            usage.output_tokens,
        )
        return ErrorResponse(
            error_code=MODEL_OUTPUT_INVALID,
            message=f"the model's answer failed a shape check ({failure.check}): {failure.message}",
            usage=usage,
        )

    logger.info(
        "design: drafted request_id=%s organization_id=%s parts=%s new_sections=%s "
        "notes=%s input_tokens=%s output_tokens=%s",
        request.request_id,
        request.organization_id,
        [p.part for p in answer.parts],
        sum(1 for p in answer.parts if p.new_section is not None),
        len(answer.notes),
        usage.input_tokens,
        usage.output_tokens,
    )
    return answer
