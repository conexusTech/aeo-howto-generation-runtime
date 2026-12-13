"""Settings for the how-to article generation runtime.

Deliberately tiny, for the same reason as `aeo-skill-builder-runtime`'s: this
runtime reads a model id, a region and a build stamp, and nothing else.

⚠️ **There is no `DATABASE_URL` here, and there must never be one.** This runtime
is **emit-only**: it returns a draft article and a similarity measurement, and the
gateway performs every write. It holds no database handle and no network write
authority, which is also the prompt-injection backstop — the org context it reads
is tenant-authored free text, and the strongest containment available is that the
process reading it cannot write anywhere. If a future change here wants a
connection string, that is the signal to stop and re-read
`okf/business/emit-only.md`, not to add a field.
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # --- Model -------------------------------------------------------------
    #: Claude Sonnet 5 on Bedrock, matching the sibling runtime's choice.
    #:
    #: 🔴 The bare `anthropic.` prefix is CORRECT — do not "normalise" it to
    #: `us.anthropic.…`. Prefix forms are per-endpoint: we call Claude through
    #: the Bedrock **Mantle** client, which wants the bare form and 404s on the
    #: other, while `bedrock-runtime` wants exactly the opposite. This cost the
    #: sibling runtime a debugging session; it is written down so it costs this
    #: one nothing.
    HOWTO_GENERATION_MODEL_ID: str = "anthropic.claude-sonnet-5"
    HOWTO_GENERATION_AWS_REGION: str = "us-east-1"

    #: Generation is one long-form article, not a chat turn. The ceiling is
    #: higher than the sibling's 16000 because adaptive thinking and a
    #: multi-section article share this budget, and a truncated article is
    #: indistinguishable from a short one once it reaches a reviewer.
    HOWTO_GENERATION_MAX_TOKENS: int = 32000

    #: `task: "design"`'s own budget, for each of its calls (the plan and
    #: every part). Measured locally on 2026-12-12: two drafts out of 24 spent
    #: all 32000 on thinking alone and answered nothing. The model never sees
    #: this ceiling, so raising it changes nothing about an answer that fits;
    #: it only lets one that needs more room finish. Sonnet 5 allows 128000;
    #: at about 87 tokens a second, 64000 still ends inside the draft's
    #: deadline (`HOWTO_GENERATION_DESIGN_TIMEOUT_SECONDS`), which stays the
    #: real limit. Streamed, as the article is. 64000 is also the ceiling: the
    #: gateway reserves spend for this much output a call
    #: (`DESIGN_CALL_MAX_OUTPUT_TOKENS`), so a setting may lower it, never raise
    #: it past what was reserved. The workspace check keeps the two equal.
    HOWTO_GENERATION_DESIGN_MAX_TOKENS: int = Field(default=64000, ge=32000, le=64000)

    #: `task: "campaign_email"`'s own budget: one short email (150 words at
    #: most) plus low-effort thinking, which share this allowance.
    #:
    #: Small enough that the call is NOT streamed. The SDK refuses a
    #: non-streaming call only when `max_tokens` could run past ten minutes
    #: (above roughly 21,000 tokens); 2000 is far inside that, so the ceiling
    #: below is about cost and a runaway answer, not about dodging that guard.
    #: ⚠️ If an email ever needs more than this, raise the ceiling and stream;
    #: never trim the thinking to fit, because a truncated answer then reads as
    #: a model that did not call the tool.
    HOWTO_GENERATION_CAMPAIGN_EMAIL_MAX_TOKENS: int = Field(default=2000, ge=256, le=2000)

    #: `task: "talk_track"`'s own budget (decision TT-4): one spoken talk track
    #: (200 words at most) plus low-effort thinking. Its own setting rather than
    #: the campaign email's, so either can be tuned without moving the other.
    #: Not streamed, for the reason above; the same ceiling of 2000 holds.
    HOWTO_GENERATION_TALK_TRACK_MAX_TOKENS: int = Field(default=1500, ge=256, le=2000)

    #: `task: "customer_message"`'s own budget: one text or short email plus
    #: low-effort thinking. Not streamed, for the reason above; the same
    #: ceiling of 2000 holds.
    HOWTO_GENERATION_CUSTOMER_MESSAGE_MAX_TOKENS: int = Field(default=1500, ge=256, le=2000)

    #: `task: "review_reply"`'s own budget: a few sentences (a reply is at
    #: most 4,000 characters) plus low-effort thinking. Not streamed, for the
    #: reason above; the same ceiling of 2000 holds.
    HOWTO_GENERATION_REVIEW_REPLY_MAX_TOKENS: int = Field(default=1500, ge=256, le=2000)

    #: `task: "design"` (D4): the gateway's timeout for one draft, used when
    #: the request carries none, and how far inside it the runtime stops its
    #: calls and answers with what they spent. The margin outlasts the 10 s a
    #: stopped call is given to report, and stays under the shortest timeout a
    #: request may carry (60 s), so a draft always has time to start.
    HOWTO_GENERATION_DESIGN_TIMEOUT_SECONDS: int = Field(default=900, ge=60, le=900)
    HOWTO_GENERATION_DESIGN_DEADLINE_MARGIN_SECONDS: int = Field(default=30, ge=10, le=50)

    #: The build serving a request, echoed in the audit record.
    #:
    #: Stamped at deploy time from the image tag (the git SHA), so it identifies
    #: code rather than an AgentCore version number. Empty means unstamped, and
    #: the field is omitted from the response — deliberately distinguishable
    #: from a stamp reading "unknown".
    HOWTO_GENERATION_BUILD_VERSION: str = ""

    #: Serve canned articles instead of calling Bedrock. **Local only.**
    #:
    #: This exists because the entire pipeline around the model — slot
    #: resolution, the refusals, the merge, the measurement, the audit record —
    #: is exactly the part worth exercising end to end, and none of it needs a
    #: real model. Without this flag, running the feature locally would require
    #: AWS credentials, which means it would simply not be run locally.
    #:
    #: 🔴 Defaults to False, and a test asserts that default. When it is on, the
    #: server logs a warning on every startup naming the flag — canned prose is
    #: plausible enough to be mistaken for real output, and an article that
    #: reads a little oddly is a far quieter failure than one that never
    #: arrives.
    HOWTO_GENERATION_USE_STUB_MODEL: bool = False

    # --- Similarity (HOW-4.4) ----------------------------------------------
    #: MinHash permutation count. 256 gives a standard error of about
    #: 1/sqrt(256) ≈ 6% on the Jaccard estimate.
    #:
    #: ⚠️ Worth knowing when reading a stored score: the column is
    #: `numeric(7,4)`, so a score prints to four decimal places while the
    #: estimator behind it is good to roughly the second. The precision is
    #: storage precision, not measurement precision. It is kept because V2
    #: threshold calibration wants the raw number, not a rounded one — but a
    #: threshold set on the fourth decimal place would be measuring noise.
    HOWTO_GENERATION_MINHASH_PERMUTATIONS: int = 256

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
