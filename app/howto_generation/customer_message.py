"""`task: "customer_message"`: one text or email to a customer, end to end
(the runtime half of "Draft with AI", R-104, R-106).

```
compose  ->  MODEL  ->  shape checks  ->  audit
nonce        emit       plain text,
data block   tool       an email's subject one line
```

1. **Compose** (`customer_message_prompt`): R-106's rules as the cached
   system half, the channel and tone in the user turn, the note and the pack
   as one JSON data block tagged with a fresh nonce.
2. **Draft.** The only model call, through the emit tool.
3. **Shape checks, and only those**, the campaign email's own
   (`plain_text.shaped_subject`, `plain_text.shaped_body`): the tool
   called; a body present and non-empty after its whitespace and every
   invisible format character are removed, `\\n` line endings, no HTML tag
   and no control character; for an email, a subject of the same kind on one
   line. A text's subject is never read. Anything else is
   `MODEL_OUTPUT_INVALID`, which carries the usage the attempt spent.
4. **Audit:** the model, the prompt version, the build and the organization.

🔴 **Every content rule is the gateway's**: prices, urgency, the estimate's
label, one call to action, the segment limit, names, numbers, links. Its
checker runs them on whatever this returns. The prompt states them; this
runtime is never the only guard.

🔴 **No model text and no pack text reaches a log line or an error
message.** Ids, check names, lengths and token counts only.

Emit-only, as ever: the gateway stores the draft, prices the usage and shows
it to the person before it is sent.
"""

from __future__ import annotations

import logging

from app.config import Settings
from app.howto_generation import customer_message_prompt
from app.howto_generation.contracts import (
    CustomerMessageAudit,
    CustomerMessageChannel,
    CustomerMessageRequest,
    CustomerMessageResponse,
    ErrorResponse,
    TokenUsage,
)
from app.howto_generation.model import ChatModel, DraftedCustomerMessage, ModelCallFailed
from app.howto_generation.plain_text import ShapeFailure, shaped_body, shaped_subject

logger = logging.getLogger(__name__)

MODEL_OUTPUT_INVALID = "MODEL_OUTPUT_INVALID"
GENERATION_FAILED = "GENERATION_FAILED"


def _failed_after_billing(request: CustomerMessageRequest, failure: ModelCallFailed) -> ErrorResponse:
    """`GENERATION_FAILED` carrying what the billed calls spent. Ids, token
    counts and the cause's type only: the provider's error text can echo the
    request, so neither the log line nor the answer carries it."""
    usage = failure.usage
    logger.warning(
        "customer_message: generation failed after a billed call (%s) request_id=%s "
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


def shape(drafted: DraftedCustomerMessage, channel: CustomerMessageChannel) -> tuple[str | None, str]:
    """The subject (None for a text) and the body as returned, or `ShapeFailure`."""
    if not drafted.tool_called:
        raise ShapeFailure("no_tool_call", "the model did not call the emit tool")
    subject = None if channel == "sms" else shaped_subject(drafted.subject)
    return subject, shaped_body(drafted.body)


def _length(text: str | None) -> int | None:
    return len(text) if isinstance(text, str) else None


def handle(
    request: CustomerMessageRequest, *, model: ChatModel, settings: Settings
) -> CustomerMessageResponse | ErrorResponse:
    """Draft one customer message, shape-checked, with its audit."""
    prompt = customer_message_prompt.compose(request)
    try:
        drafted = model.draft_customer_message(prompt=prompt)
    except ModelCallFailed as failure:
        return _failed_after_billing(request, failure)
    usage = drafted.usage or TokenUsage()

    try:
        subject, body = shape(drafted, request.channel)
    except ShapeFailure as failure:
        logger.warning(
            "customer_message: model output invalid (%s) request_id=%s organization_id=%s "
            "channel=%s subject_chars=%s body_chars=%s input_tokens=%s output_tokens=%s",
            failure.check,
            request.request_id,
            request.organization_id,
            request.channel,
            _length(drafted.subject),
            _length(drafted.body),
            usage.input_tokens,
            usage.output_tokens,
        )
        return ErrorResponse(
            error_code=MODEL_OUTPUT_INVALID,
            message=f"the model's answer failed a shape check: {failure.message}",
            usage=usage,
        )

    logger.info(
        "customer_message: drafted request_id=%s organization_id=%s channel=%s "
        "subject_chars=%s body_chars=%s input_tokens=%s output_tokens=%s",
        request.request_id,
        request.organization_id,
        request.channel,
        _length(subject),
        len(body),
        usage.input_tokens,
        usage.output_tokens,
    )
    return CustomerMessageResponse(
        subject=subject,
        body=body,
        audit=CustomerMessageAudit(
            model_id=drafted.model_id or settings.HOWTO_GENERATION_MODEL_ID,
            prompt_version=customer_message_prompt.PROMPT_VERSION,
            build_version=settings.HOWTO_GENERATION_BUILD_VERSION or None,
            organization_id=request.organization_id,
        ),
        usage=usage,
    )
