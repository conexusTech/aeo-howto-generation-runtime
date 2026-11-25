"""`task: "campaign_email"`: one campaign email, end to end.

```
compose  ->  MODEL  ->  shape checks  ->  audit
nonce        emit       one line,
data block   tool       plain, no HTML
```

1. **Compose** (`campaign_prompt`): the rules as the cached system half, the
   whole context as one JSON data block in the user turn, tagged with a fresh
   nonce.
2. **Draft.** The only model call, through the emit tool.
3. **Shape checks, and only those.** A subject and a body, both present and
   non-empty after their surrounding whitespace and every invisible format
   character are removed; line endings made `\\n`; the subject one line;
   no HTML tag and no control character in either. Anything else, the tool
   never called included, is `MODEL_OUTPUT_INVALID`, which carries the usage
   the attempt spent.
4. **Audit:** the model, the prompt version, the build and the organization.

🔴 **Every content rule is the gateway's**: links, prices, numbers, dates,
names, the finding quoted, the footer and signature, sameness with an earlier
email. Its checker runs them on whatever this returns, again after every edit
and at release. Duplicating any of them here would be a second answer to the
same question, and the two would drift.

🔴 **No model text reaches a log line or an error message.** Ids, check names
and lengths only. The model's text is shaped by tenant-authored and
third-party text (a finding's summary, a prospect's name), so a log line
carrying it is a channel from the data to CloudWatch, and the gateway relays
error bodies onward. The same holds for the context: it is never logged.

Emit-only, as ever: the gateway stores the draft, prices the usage and decides
whether a person sees it before it is sent.
"""

from __future__ import annotations

import logging

from app.config import Settings
from app.howto_generation import campaign_prompt, plain_text
from app.howto_generation.contracts import (
    CampaignEmailAudit,
    CampaignEmailRequest,
    CampaignEmailResponse,
    ErrorResponse,
    TokenUsage,
)
from app.howto_generation.model import ChatModel, DraftedCampaignEmail, ModelCallFailed

logger = logging.getLogger(__name__)

MODEL_OUTPUT_INVALID = "MODEL_OUTPUT_INVALID"
GENERATION_FAILED = "GENERATION_FAILED"


def _failed_after_billing(request: CampaignEmailRequest, failure: ModelCallFailed) -> ErrorResponse:
    """`GENERATION_FAILED` carrying what the billed calls spent (security S1).

    Ids, token counts and the cause's type only: the provider's error text
    can echo the request, so neither the log line nor the answer carries it.
    """
    usage = failure.usage
    logger.warning(
        "campaign_email: generation failed after a billed call (%s) request_id=%s "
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


def _shaped_subject(raw: str | None) -> str:
    if raw is None:
        raise _ShapeFailure("missing_subject", "the model's answer has no subject")
    subject = plain_text.answer_text(raw).strip()
    if not subject:
        raise _ShapeFailure("empty_subject", "the model's subject is empty")
    if "\n" in subject:
        raise _ShapeFailure("multi_line_subject", "the model's subject spans more than one line")
    if plain_text.has_control(subject):
        raise _ShapeFailure("subject_control", "the model's subject contains a control character")
    if plain_text.HTML_TAG.search(subject):
        raise _ShapeFailure("subject_html", "the model's subject contains an HTML tag")
    return subject


def _shaped_body(raw: str | None) -> str:
    if raw is None:
        raise _ShapeFailure("missing_body", "the model's answer has no body")
    body = plain_text.paragraphs(raw)
    if not body:
        raise _ShapeFailure("empty_body", "the model's body is empty")
    if plain_text.has_control(body):
        raise _ShapeFailure("body_control", "the model's body contains a control character")
    if plain_text.HTML_TAG.search(body):
        raise _ShapeFailure("body_html", "the model's body contains an HTML tag")
    return body


def shape(drafted: DraftedCampaignEmail) -> tuple[str, str]:
    """The subject and body as returned, or `_ShapeFailure`."""
    if not drafted.tool_called:
        raise _ShapeFailure("no_tool_call", "the model did not call the emit tool")
    return _shaped_subject(drafted.subject), _shaped_body(drafted.body)


def _length(text: str | None) -> int | None:
    return len(text) if isinstance(text, str) else None


def handle(
    request: CampaignEmailRequest, *, model: ChatModel, settings: Settings
) -> CampaignEmailResponse | ErrorResponse:
    """Draft one campaign email, shape-checked, with its audit."""
    prompt = campaign_prompt.compose(request)
    try:
        drafted = model.draft_campaign_email(prompt=prompt)
    except ModelCallFailed as failure:
        return _failed_after_billing(request, failure)
    usage = drafted.usage or TokenUsage()

    try:
        subject, body = shape(drafted)
    except _ShapeFailure as failure:
        # Ids, the check's name and lengths. Never the text.
        logger.warning(
            "campaign_email: model output invalid (%s) request_id=%s "
            "organization_id=%s subject_chars=%s body_chars=%s "
            "input_tokens=%s output_tokens=%s",
            failure.check,
            request.request_id,
            request.organization_id,
            _length(drafted.subject),
            _length(drafted.body),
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
        "campaign_email: drafted request_id=%s organization_id=%s workflow=%s "
        "step=%s subject_chars=%s body_chars=%s input_tokens=%s output_tokens=%s",
        request.request_id,
        request.organization_id,
        request.workflow,
        request.step,
        len(subject),
        len(body),
        usage.input_tokens,
        usage.output_tokens,
    )
    return CampaignEmailResponse(
        subject=subject,
        body=body,
        audit=CampaignEmailAudit(
            model_id=drafted.model_id or settings.HOWTO_GENERATION_MODEL_ID,
            prompt_version=campaign_prompt.PROMPT_VERSION,
            build_version=settings.HOWTO_GENERATION_BUILD_VERSION or None,
            organization_id=request.organization_id,
        ),
        usage=usage,
    )
