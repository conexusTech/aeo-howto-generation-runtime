"""`task: "review_reply"`: one public reply to one Google review, end to end
(the runtime half of AI review replies, R-102).

```
compose  ->  MODEL  ->  shape checks  ->  audit
nonce        emit       plain text,
data block   tool       at most 4,000 characters
```

1. **Compose** (`review_reply_prompt`): R-102's rules as the cached system
   half, the stars and the tone in the user turn, every string of the request
   as one JSON data block tagged with a fresh nonce.
2. **Draft.** The only model call, through the emit tool.
3. **Shape checks, and only those**: the tool called; a body that passes
   `plain_text.shaped_body` (non-empty once whitespace and invisible format
   characters are removed, `\\n` line endings, no HTML tag, no control
   character) and is at most `MAX_REVIEW_REPLY_CHARS` characters and
   `MAX_REVIEW_REPLY_BYTES` bytes of UTF-8 long. Anything else is
   `MODEL_OUTPUT_INVALID`, which carries the usage the attempt spent.
4. **Audit:** the model, the prompt version, the build and the organization.

🔴 **Every content rule is the gateway's** (`REVIEW_REPLY_RULES`): prices,
vehicle details, numbers, dates, names, links, claims. Its checker runs them
on whatever this returns; the prompt states them; this runtime is never the
only guard.

🔴 **This handler logs no review text, name or model text, and puts none in
an error it answers**: ids, the star rating, check names, lengths and token
counts only. ⚠️ The server's `INVALID_REQUEST` answer is another matter (as
for every task): its message echoes pydantic's validation detail, which can
quote the caller's own input, a review included. The gateway must not show
that message to a person or log it.
"""

from __future__ import annotations

import logging

from app.config import Settings
from app.howto_generation import review_reply_prompt
from app.howto_generation.contracts import (
    MAX_REVIEW_REPLY_BYTES,
    MAX_REVIEW_REPLY_CHARS,
    ErrorResponse,
    ReviewReplyAudit,
    ReviewReplyRequest,
    ReviewReplyResponse,
    TokenUsage,
)
from app.howto_generation.model import ChatModel, DraftedReviewReply, ModelCallFailed
from app.howto_generation.plain_text import ShapeFailure, shaped_body

logger = logging.getLogger(__name__)

MODEL_OUTPUT_INVALID = "MODEL_OUTPUT_INVALID"
GENERATION_FAILED = "GENERATION_FAILED"


def _failed_after_billing(request: ReviewReplyRequest, failure: ModelCallFailed) -> ErrorResponse:
    """`GENERATION_FAILED` carrying what the billed calls spent. Ids, token
    counts and the cause's type only: the provider's error text can echo the
    request, so neither the log line nor the answer carries it."""
    usage = failure.usage
    logger.warning(
        "review_reply: generation failed after a billed call (%s) request_id=%s "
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


def shape(drafted: DraftedReviewReply) -> str:
    """The body as returned, or `ShapeFailure`."""
    if not drafted.tool_called:
        raise ShapeFailure("no_tool_call", "the model did not call the emit tool")
    body = shaped_body(drafted.body)
    if len(body) > MAX_REVIEW_REPLY_CHARS:
        raise ShapeFailure(
            "body_too_long", f"the model's reply is over {MAX_REVIEW_REPLY_CHARS} characters"
        )
    if len(body.encode("utf-8")) > MAX_REVIEW_REPLY_BYTES:
        raise ShapeFailure(
            "body_too_many_bytes", f"the model's reply is over {MAX_REVIEW_REPLY_BYTES} bytes"
        )
    return body


def handle(
    request: ReviewReplyRequest, *, model: ChatModel, settings: Settings
) -> ReviewReplyResponse | ErrorResponse:
    """Draft one review reply, shape-checked, with its audit."""
    prompt = review_reply_prompt.compose(request)
    try:
        drafted = model.draft_review_reply(prompt=prompt)
    except ModelCallFailed as failure:
        return _failed_after_billing(request, failure)
    usage = drafted.usage or TokenUsage()
    body_chars = len(drafted.body) if isinstance(drafted.body, str) else None

    try:
        body = shape(drafted)
    except ShapeFailure as failure:
        logger.warning(
            "review_reply: model output invalid (%s) request_id=%s organization_id=%s "
            "stars=%s body_chars=%s input_tokens=%s output_tokens=%s",
            failure.check,
            request.request_id,
            request.organization_id,
            request.stars,
            body_chars,
            usage.input_tokens,
            usage.output_tokens,
        )
        return ErrorResponse(
            error_code=MODEL_OUTPUT_INVALID,
            message=f"the model's answer failed a shape check: {failure.message}",
            usage=usage,
        )

    logger.info(
        "review_reply: drafted request_id=%s organization_id=%s stars=%s "
        "body_chars=%s input_tokens=%s output_tokens=%s",
        request.request_id,
        request.organization_id,
        request.stars,
        len(body),
        usage.input_tokens,
        usage.output_tokens,
    )
    return ReviewReplyResponse(
        body=body,
        audit=ReviewReplyAudit(
            model_id=drafted.model_id or settings.HOWTO_GENERATION_MODEL_ID,
            prompt_version=review_reply_prompt.PROMPT_VERSION,
            build_version=settings.HOWTO_GENERATION_BUILD_VERSION or None,
            organization_id=request.organization_id,
        ),
        usage=usage,
    )
