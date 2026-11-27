"""Record the `review_reply` answers the gateway's review-reply client replays.

This runtime fixes the `review_reply` contract, as it does `customer_message`'s.
Each `tests/fixtures/review-reply.<name>.json` is `{"request", "response"}`.
The requests are written by hand (they ARE the contract's requests); this
script runs the real handler on them and writes the answers, into
`tests/fixtures/` only:

```
review-reply.five-star-matched.json     a scripted model's reply, with usage,
                                        naming the matched service
review-reply.one-star-matched.json      a scripted model's reply, with usage,
                                        to a review claiming a free oil change
                                        was promised: it promises nothing
review-reply.three-star-unmatched.json  the stub's reply
review-reply.empty-text.json            the stub's reply to a star-only rating
review-reply.model-output-invalid.json  a model answering HTML on the
                                        five-star request: the refusal, with
                                        the usage it spent
```

🔴 **Every scripted reply below is HAND-WRITTEN, never a model's output: no
recording here is a real model call.**

`tests/test_review_reply_fixtures.py` runs `--check`, so a change to the
stub, the handler or the response shape fails the suite until the files are
re-recorded.

Usage, from the repo root:

    .venv/bin/python scripts/record_review_reply_stub_fixtures.py          # record
    .venv/bin/python scripts/record_review_reply_stub_fixtures.py --check  # compare only

No model, no network: every answer comes from `FakeChatModel`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"

#: The recordings, `review-reply.<name>.json`, and the hand-written request each answers.
NAMES = ("five-star-matched", "one-star-matched", "three-star-unmatched", "empty-text", "model-output-invalid")
REQUEST_OF = {name: name for name in NAMES} | {"model-output-invalid": "five-star-matched"}

#: The configured model id the recordings are made under. The scripted model
#: names it as its own, as Bedrock does.
MODEL_ID = "anthropic.claude-sonnet-5"

#: HAND-WRITTEN, never a model's output: a reply as a real model might write
#: one, from the review's own words and the matched service only.
SCRIPTED = {
    "five-star-matched": (
        "Thank you, Marcus. We are glad Dana could walk you through the front brake pads "
        "and rotors before we started, and that you were back on the road by lunch.\n\n"
        "We hope to see you again at Store 101."
    ),
    "one-star-matched": (
        "Hi Priya, thank you for telling us about your visit. Waiting that long past your "
        "appointment is not what we want for anyone at Store 101, and we are sorry it went "
        "that way.\n\n"
        "Please get in touch with Store 101 so we can hear more about it."
    ),
    "model-output-invalid": "<p>Thank you, Marcus!</p>",
}
#: What each scripted answer reports it spent: one call, part of it cached.
USAGE = {
    "five-star-matched": {"input_tokens": 1720, "output_tokens": 96, "cache_read_tokens": 1310, "cache_write_tokens": 0},
    "one-star-matched": {"input_tokens": 1760, "output_tokens": 104, "cache_read_tokens": 1310, "cache_write_tokens": 0},
    "model-output-invalid": {"input_tokens": 1720, "output_tokens": 41, "cache_read_tokens": 0, "cache_write_tokens": 1310},
}


def fixture_path(name: str) -> Path:
    return FIXTURES / f"review-reply.{name}.json"


def respond(request: dict[str, Any], name: str) -> dict[str, Any]:
    """The runtime's answer to `request` for recording `name`, as the server
    sends it. Settings are pinned, so a recording never depends on the
    environment it was made in."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from app.config import Settings
    from app.howto_generation import review_reply
    from app.howto_generation.contracts import ReviewReplyRequest, TokenUsage
    from app.howto_generation.model import DraftedReviewReply, FakeChatModel

    drafted = (
        DraftedReviewReply(
            body=SCRIPTED[name], tool_called=True, model_id=MODEL_ID, usage=TokenUsage(**USAGE[name])
        )
        if name in SCRIPTED
        else None
    )
    result = review_reply.handle(
        ReviewReplyRequest.model_validate(request),
        model=FakeChatModel(review_reply=drafted),
        settings=Settings(HOWTO_GENERATION_MODEL_ID=MODEL_ID, HOWTO_GENERATION_BUILD_VERSION=""),
    )
    answer: dict[str, Any] = result.model_dump(mode="json")
    return answer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the recordings with the handler and write nothing; exit 1 on a difference",
    )
    args = parser.parse_args(argv)

    requests = {
        name: json.loads(fixture_path(name).read_text(encoding="utf-8"))["request"]
        for name in set(REQUEST_OF.values())
    }
    differs = False
    for name in NAMES:
        path = fixture_path(name)
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        request = requests[REQUEST_OF[name]]
        text = json.dumps(
            {"request": request, "response": respond(request, name)}, indent=2, ensure_ascii=False
        ) + "\n"
        if current == text:
            continue
        differs = True
        if args.check:
            print(f"differs: {path}")
        else:
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path}")
    if args.check:
        print("recordings differ from the handler" if differs else "recordings match the handler")
        return 1 if differs else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
