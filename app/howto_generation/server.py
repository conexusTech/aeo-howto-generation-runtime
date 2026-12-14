"""AgentCore Runtime HTTP entry.

`POST /invocations` and `GET /ping` — the two surfaces AgentCore requires. This
runtime is **not** AGUI: generation is one request in, one article out, so the
plain HTTP protocol is right and an event stream would be ceremony around a
single result. The sibling `aeo-skill-builder-runtime` streams because it is a
conversation; this one does not because it is not.

The model is injected as a FastAPI dependency so tests override it with a fake
and never construct a Bedrock client.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import get_args

from fastapi import Depends, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.config import get_settings
from app.howto_generation import model as model_module
from app.howto_generation import (
    campaign_email,
    customer_message,
    design,
    review_reply,
    runtime,
    section_copy,
    talk_track,
)
from app.howto_generation.contracts import (
    CampaignEmailRequest,
    CustomerMessageRequest,
    DesignRequest,
    ErrorResponse,
    GenerationRequest,
    ReviewReplyRequest,
    SectionCopyRequest,
    TalkTrackRequest,
    Task,
)
from app.howto_generation.model import ChatModel

SESSION_HEADER = "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id"

#: Cap on validation detail echoed back for a malformed body.
_MAX_ERROR_DETAIL = 600

#: The jobs `POST /invocations` does, by the `task` field: read from
#: `contracts.Task`, so the whitelist and the contract cannot disagree.
_TASKS: tuple[str, ...] = get_args(Task)

_model_singleton: ChatModel | None = None


def get_chat_model() -> ChatModel:
    """Build the production Bedrock model once. Overridden in tests via
    `app.dependency_overrides`, so Bedrock is never constructed there."""
    global _model_singleton
    if _model_singleton is None:
        settings = get_settings()
        if settings.HOWTO_GENERATION_USE_STUB_MODEL:
            # Loud, and on every construction rather than once at import. Canned
            # prose is plausible enough to be mistaken for real output, so the
            # failure this guards against is somebody reviewing a stub article
            # and approving it.
            logger.warning(
                "HOWTO_GENERATION_USE_STUB_MODEL is ON — articles, section "
                "copy, campaign emails, talk tracks, customer messages, review "
                "replies and designs are CANNED, "
                "no model is being called. This must never be set outside a "
                "local run."
            )
            return model_module.FakeChatModel()
        _model_singleton = model_module.get_chat_model(
            model_id=settings.HOWTO_GENERATION_MODEL_ID,
            aws_region=settings.HOWTO_GENERATION_AWS_REGION,
            max_tokens=settings.HOWTO_GENERATION_MAX_TOKENS,
            design_max_tokens=settings.HOWTO_GENERATION_DESIGN_MAX_TOKENS,
            campaign_email_max_tokens=settings.HOWTO_GENERATION_CAMPAIGN_EMAIL_MAX_TOKENS,
            talk_track_max_tokens=settings.HOWTO_GENERATION_TALK_TRACK_MAX_TOKENS,
            customer_message_max_tokens=settings.HOWTO_GENERATION_CUSTOMER_MESSAGE_MAX_TOKENS,
            review_reply_max_tokens=settings.HOWTO_GENERATION_REVIEW_REPLY_MAX_TOKENS,
        )
    return _model_singleton


#: 🔴 Without this, none of our `logger.info` calls reach CloudWatch.
#:
#: uvicorn configures its own loggers, so its INFO lines appear and the log
#: looks healthy while our root logger sits at the default WARNING and drops
#: every `logger.info` we emit. `logger.warning` and `logger.exception` are
#: unaffected, which is exactly why it goes unnoticed — tracebacks arrive, so
#: the logging "obviously works". Measured on the sibling runtime, where it
#: silently voided a diagnostic line that was believed to be running.
#:
#: `force=True` because uvicorn may already have installed handlers by import
#: time and `basicConfig` is a no-op when handlers exist — without it this fix
#: would itself be a no-op some of the time, depending on import order.
logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
    force=True,
)

logger = logging.getLogger(__name__)


class _Activity:
    """How many invocations are running, for `GET /ping`."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = 0
        self._changed_at = int(time.time())

    @contextmanager
    def running(self) -> Iterator[None]:
        with self._lock:
            self._running += 1
            if self._running == 1:
                self._changed_at = int(time.time())
        try:
            yield
        finally:
            with self._lock:
                self._running -= 1
                if self._running == 0:
                    self._changed_at = int(time.time())

    def ping(self) -> dict[str, str | int]:
        with self._lock:
            status = "HealthyBusy" if self._running else "Healthy"
            return {"status": status, "time_of_last_update": self._changed_at}


_activity = _Activity()

app = FastAPI(
    title="How-to Article Generation",
    description="HOW-4 article generation — Bedrock AgentCore Runtime.",
    version="0.1.0",
)


@app.get("/ping")
def ping() -> dict[str, str | int]:
    """AgentCore health probe.

    Deliberately does NOT touch `get_chat_model()`. Constructing the Bedrock
    client here would turn a misconfigured model id, a missing region or an IAM
    denial into a failing health check — so the runtime would be reported
    unhealthy and recycled instead of accepting a request and returning one
    clear typed error. Liveness and model reachability are separate questions;
    this answers only the first.

    🔴 **It says `HealthyBusy` while an invocation is running.** AgentCore ends a
    session it believes idle once `idleRuntimeSessionTimeout` passes (300 s for
    this runtime), even mid-request: every design draft longer than that died at
    about 5 minutes as "Runtime initialization time exceeded". The timestamp
    moves only when the status changes, as the contract asks, so a finished
    container still goes idle and is released.
    """
    return _activity.ping()


async def _invoke(request: Request, model: ChatModel) -> JSONResponse:
    """Generate or regenerate one article, or (`task: "section_copy"`) draft
    one site section's copy, or (`task: "campaign_email"`) draft one campaign
    email, or (`task: "talk_track"`) draft one rep's talk track, or
    (`task: "customer_message"`) draft one text or email to a customer, or
    (`task: "review_reply"`) draft one public reply to a Google review, or
    (`task: "design"`) draft the designs one ask for a site needs.

    🔴 **Every outcome is HTTP 200 with a typed body.** AgentCore reports a
    non-2xx as an invocation failure and the body is frequently discarded on the
    way back, so a 400 carrying a precise explanation reaches the gateway as
    "it broke". The gateway branches on `error_code` instead, and the
    distinction between a refusal it should surface to an operator and a fault
    it should retry survives the trip.
    """
    session_id = request.headers.get(SESSION_HEADER)

    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("body must be a JSON object")
        # `task` picks the request model. Absent means `article`, so every body
        # written before `section_copy` existed parses exactly as it did.
        task = payload.get("task", "article")
        if task not in _TASKS:
            raise ValueError(
                "task must be 'article', 'section_copy', 'campaign_email', "
                f"'talk_track', 'customer_message', 'review_reply' or 'design', got {task!r}"
            )
        parsed: (
            GenerationRequest
            | SectionCopyRequest
            | CampaignEmailRequest
            | TalkTrackRequest
            | CustomerMessageRequest
            | ReviewReplyRequest
            | DesignRequest
        )
        if task == "section_copy":
            parsed = SectionCopyRequest.model_validate(payload)
        elif task == "campaign_email":
            parsed = CampaignEmailRequest.model_validate(payload)
        elif task == "talk_track":
            parsed = TalkTrackRequest.model_validate(payload)
        elif task == "customer_message":
            parsed = CustomerMessageRequest.model_validate(payload)
        elif task == "review_reply":
            parsed = ReviewReplyRequest.model_validate(payload)
        elif task == "design":
            parsed = DesignRequest.model_validate(payload)
        else:
            parsed = GenerationRequest.model_validate(payload)
    except ValidationError as exc:
        # Echoing detail is safe here: it describes the CALLER's own body, not
        # our infrastructure. Truncated so a pathological error tree cannot
        # bloat a response that is billed per invocation.
        return JSONResponse(
            ErrorResponse(
                error_code="INVALID_REQUEST",
                message=f"request body failed validation: {exc}"[:_MAX_ERROR_DETAIL],
            ).model_dump()
        )
    except Exception as exc:  # noqa: BLE001 — a bad body is a typed answer, not a 500
        return JSONResponse(
            ErrorResponse(
                error_code="INVALID_REQUEST",
                message=f"invalid request body: {exc}"[:_MAX_ERROR_DETAIL],
            ).model_dump()
        )

    settings = get_settings()

    try:
        # `handle` is synchronous and, with a real model, makes a blocking HTTPS
        # call that can run to tens of seconds on a long article. Running it on
        # the event loop stalls every other request on this runtime — including
        # `GET /ping`, whose probe timeout would get the container recycled
        # mid-generation.
        if isinstance(parsed, SectionCopyRequest):
            result = await run_in_threadpool(
                section_copy.handle, parsed, model=model, settings=settings
            )
        elif isinstance(parsed, CampaignEmailRequest):
            result = await run_in_threadpool(
                campaign_email.handle, parsed, model=model, settings=settings
            )
        elif isinstance(parsed, TalkTrackRequest):
            result = await run_in_threadpool(
                talk_track.handle, parsed, model=model, settings=settings
            )
        elif isinstance(parsed, CustomerMessageRequest):
            result = await run_in_threadpool(
                customer_message.handle, parsed, model=model, settings=settings
            )
        elif isinstance(parsed, ReviewReplyRequest):
            result = await run_in_threadpool(
                review_reply.handle, parsed, model=model, settings=settings
            )
        elif isinstance(parsed, DesignRequest):
            result = await run_in_threadpool(design.handle, parsed, model=model, settings=settings)
        else:
            result = await run_in_threadpool(
                runtime.handle, parsed, model=model, settings=settings
            )
    except Exception:  # noqa: BLE001 — surfaced as a typed body, never a 500
        # Logged with the traceback, answered without one. The caller gets a
        # code it can branch on; the stack trace stays in CloudWatch, because a
        # generation failure can carry fragments of tenant-authored context and
        # the gateway relays this body onward.
        logger.exception("generation failed (session=%s)", session_id)
        return JSONResponse(
            ErrorResponse(
                error_code="GENERATION_FAILED",
                message=(
                    "generation failed unexpectedly. The runtime logs carry the "
                    "detail; this response deliberately does not."
                ),
            ).model_dump()
        )

    return JSONResponse(result.model_dump(mode="json"))


@app.post("/invocations")
async def invocations(
    request: Request,
    model: ChatModel = Depends(get_chat_model),
) -> JSONResponse:
    """The request is busy, for `GET /ping`, until the handler returns. See `_invoke`."""
    with _activity.running():
        return await _invoke(request, model)
