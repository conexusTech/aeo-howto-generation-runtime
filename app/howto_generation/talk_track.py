"""`task: "talk_track"`: a rep's talk track for one customer, end to end.

```
compose  ->  MODEL  ->  shape checks  ->  audit
nonce        emit       plain text,
data block   tool       no HTML
```

1. **Compose** (`talk_track_prompt`): the rules as the cached system half, the
   whole context as one JSON data block in the user turn, tagged with a fresh
   nonce.
2. **Draft.** The only model call, through the emit tool.
3. **Shape checks, and only those.** The tool called; a talk track present and
   non-empty after its surrounding whitespace and every invisible format
   character (zero-width, bidi, byte-order mark) are removed; line endings made
   `\\n`, trailing spaces dropped, blank lines between paragraphs made one; no
   HTML tag and no control character. Anything else is `MODEL_OUTPUT_INVALID`,
   which carries the usage the attempt spent.
4. **Audit:** the model, the prompt version, the build and the organization.

🔴 **Every content rule is the gateway's**: links, length, prices, numbers,
names. Its checker runs them on whatever this returns. Duplicating any of them
here would be a second answer to the same question, and the two would drift.

🔴 **No model text reaches a log line or an error message.** Ids, check names,
lengths and token counts only. The model's text is shaped by tenant-authored
and third-party text, so a log line carrying it is a channel from the data to
CloudWatch, and the gateway relays error bodies onward. The context is never
logged either.

Emit-only, as ever: the gateway stores the talk track, prices the usage and
shows it to the rep.
"""

from __future__ import annotations

import logging

from app.config import Settings
from app.howto_generation import plain_text, talk_track_prompt
from app.howto_generation.contracts import (
    ErrorResponse,
    TalkTrackAudit,
    TalkTrackRequest,
    TalkTrackResponse,
    TokenUsage,
)
from app.howto_generation.model import ChatModel, DraftedTalkTrack, ModelCallFailed

logger = logging.getLogger(__name__)

MODEL_OUTPUT_INVALID = "MODEL_OUTPUT_INVALID"
GENERATION_FAILED = "GENERATION_FAILED"


def _failed_after_billing(request: TalkTrackRequest, failure: ModelCallFailed) -> ErrorResponse:
    """`GENERATION_FAILED` carrying what the billed calls spent (security S1).

    Ids, token counts and the cause's type only: the provider's error text
    can echo the request, so neither the log line nor the answer carries it.
    """
    usage = failure.usage
    logger.warning(
        "talk_track: generation failed after a billed call (%s) request_id=%s "
        "organization_id=%s input_tokens=%s output_tokens=%s",
        type(failure.__cause__).__name__,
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


class _ShapeFailure(Exception):
    """A shape check the model's answer failed. `check` is a fixed name and
    the message fixed text: neither ever carries the model's words."""

    def __init__(self, check: str, message: str) -> None:
        super().__init__(check)
        self.check = check
        self.message = message


def shape(drafted: DraftedTalkTrack) -> str:
    """The talk track as returned, or `_ShapeFailure`."""
    if not drafted.tool_called:
        raise _ShapeFailure("no_tool_call", "the model did not call the emit tool")
    if drafted.text is None:
        raise _ShapeFailure("missing_talk_track", "the model's answer has no talk track")
    text = plain_text.paragraphs(drafted.text)
    if not text:
        raise _ShapeFailure("empty_talk_track", "the model's talk track is empty")
    if plain_text.has_control(text):
        raise _ShapeFailure("talk_track_control", "the model's talk track contains a control character")
    if plain_text.HTML_TAG.search(text):
        raise _ShapeFailure("talk_track_html", "the model's talk track contains an HTML tag")
    return text


def handle(
    request: TalkTrackRequest, *, model: ChatModel, settings: Settings
) -> TalkTrackResponse | ErrorResponse:
    """Draft one talk track, shape-checked, with its audit."""
    prompt = talk_track_prompt.compose(request)
    try:
        drafted = model.draft_talk_track(prompt=prompt)
    except ModelCallFailed as failure:
        return _failed_after_billing(request, failure)
    usage = drafted.usage or TokenUsage()
    drafted_chars = len(drafted.text) if isinstance(drafted.text, str) else None

    try:
        text = shape(drafted)
    except _ShapeFailure as failure:
        # Ids, the check's name and lengths. Never the text.
        logger.warning(
            "talk_track: model output invalid (%s) request_id=%s organization_id=%s "
            "talk_track_chars=%s input_tokens=%s output_tokens=%s",
            failure.check,
            request.request_id,
            request.organization_id,
            drafted_chars,
            usage.input_tokens,
            usage.output_tokens,
        )
        # The usage goes back with the refusal: the tokens were spent (both
        # calls', when the forced retry ran), and the gateway settles them.
        return ErrorResponse(
            error_code=MODEL_OUTPUT_INVALID,
            message=f"the model's answer failed a shape check: {failure.message}",
            usage=usage,
        )

    logger.info(
        "talk_track: drafted request_id=%s organization_id=%s talk_track_chars=%s "
        "input_tokens=%s output_tokens=%s",
        request.request_id,
        request.organization_id,
        len(text),
        usage.input_tokens,
        usage.output_tokens,
    )
    return TalkTrackResponse(
        talk_track=text,
        audit=TalkTrackAudit(
            model_id=drafted.model_id or settings.HOWTO_GENERATION_MODEL_ID,
            prompt_version=talk_track_prompt.PROMPT_VERSION,
            build_version=settings.HOWTO_GENERATION_BUILD_VERSION or None,
            organization_id=request.organization_id,
        ),
        usage=usage,
    )
