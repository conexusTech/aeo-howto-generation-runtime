"""Record the `customer_message` answers the gateway's customer-message client replays.

This runtime fixes the `customer_message` contract, as it does `talk_track`'s.
Each `tests/fixtures/customer-message.<name>.json` is `{"request", "response"}`.
The requests in `sms`, `email` and `knowledge` are written by hand (they ARE
the contract's requests: one per channel, and an email carrying the business's
writing brief and its knowledge on file); this script runs the real handler on
them and writes the answers, into `tests/fixtures/` only:

```
customer-message.sms.json                   the stub's answer to the text request
customer-message.email.json                 the stub's answer to the email request
customer-message.success.json               a scripted model's email, with usage
customer-message.model-output-invalid.json  a model that never called the tool,
                                            on the text request: the refusal,
                                            with the usage it spent
customer-message.knowledge.json             a scripted model's email for the
                                            knowledge request, stating the
                                            warranty as its fact states it
```

`tests/test_customer_message_fixtures.py` runs `--check`, so a change to the
stub, the handler or the response shape fails the suite until the files are
re-recorded.

Usage, from the repo root:

    .venv/bin/python scripts/record_customer_message_stub_fixtures.py          # record
    .venv/bin/python scripts/record_customer_message_stub_fixtures.py --check  # compare only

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

#: The recordings, `customer-message.<name>.json`, and the hand-written
#: request each answers.
NAMES = ("sms", "email", "success", "model-output-invalid", "knowledge")
REQUEST_OF = {
    "sms": "sms",
    "email": "email",
    "success": "email",
    "model-output-invalid": "sms",
    "knowledge": "knowledge",
}

#: The configured model id the recordings are made under. The scripted model
#: names it as its own, as Bedrock does.
MODEL_ID = "anthropic.claude-sonnet-5"

#: An email as a real model might write one for the email request: the pack's
#: facts only, one call to action, its link on its own line after a lead-in,
#: signed with the location's name (the request has no sender). Hand-written,
#: never a model's output.
SCRIPTED_SUBJECT = "Your 2019 Honda Civic"
SCRIPTED_BODY = (
    "Dear Dana Ruiz,\n\n"
    "When your 2019 Honda Civic was with us on October 3, 2026, we recommended "
    "front brake pads, and that work is still open. We are open on Saturday "
    "mornings if that suits you better.\n\n"
    "Book online:\nhttps://book.example.com/store-101\n\n"
    "Store 101"
)
#: What the scripted answer reports it spent: one call, part of it cached.
SCRIPTED_USAGE = {"input_tokens": 2210, "output_tokens": 164, "cache_read_tokens": 1630, "cache_write_tokens": 0}
#: What the refused answer reports it spent: the unforced call and the forced
#: retry, summed.
REFUSED_USAGE = {"input_tokens": 4420, "output_tokens": 318, "cache_read_tokens": 1630, "cache_write_tokens": 1630}

#: The knowledge request's `policy` fact, exactly as it states the warranty.
SCRIPTED_WARRANTY = (
    "Brake pads and rotors carry a 24-month or 24,000-mile parts and labor warranty, "
    "whichever comes first."
)
#: An email as a real model might write one for the knowledge request: the
#: declined job and the warranty exactly as its fact states it; not the
#: offer, which is about an oil change, and nothing from the pinned
#: `offers_note`, which licenses nothing. Hand-written, never a model's output.
KNOWLEDGE_SUBJECT = "Front brake pads for your 2019 Honda Civic"
KNOWLEDGE_BODY = (
    "Hi Dana,\n\n"
    "When your 2019 Honda Civic was with us on October 3, 2026, we recommended "
    f"front brake pads, and that work is still open. {SCRIPTED_WARRANTY}\n\n"
    "Book online:\nhttps://book.example.com/store-101\n\n"
    "Store 101"
)
KNOWLEDGE_USAGE = {"input_tokens": 2655, "output_tokens": 172, "cache_read_tokens": 1985, "cache_write_tokens": 0}


def fixture_path(name: str) -> Path:
    return FIXTURES / f"customer-message.{name}.json"


def respond(request: dict[str, Any], name: str) -> dict[str, Any]:
    """The runtime's answer to `request` for recording `name`, as the server
    sends it. Settings are pinned, so a recording never depends on the
    environment it was made in."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from app.config import Settings
    from app.howto_generation import customer_message
    from app.howto_generation.contracts import CustomerMessageRequest, TokenUsage
    from app.howto_generation.model import DraftedCustomerMessage, FakeChatModel

    drafted = {
        "success": DraftedCustomerMessage(
            subject=SCRIPTED_SUBJECT,
            body=SCRIPTED_BODY,
            tool_called=True,
            model_id=MODEL_ID,
            usage=TokenUsage(**SCRIPTED_USAGE),
        ),
        "model-output-invalid": DraftedCustomerMessage(
            tool_called=False, model_id=MODEL_ID, usage=TokenUsage(**REFUSED_USAGE)
        ),
        "knowledge": DraftedCustomerMessage(
            subject=KNOWLEDGE_SUBJECT,
            body=KNOWLEDGE_BODY,
            tool_called=True,
            model_id=MODEL_ID,
            usage=TokenUsage(**KNOWLEDGE_USAGE),
        ),
    }.get(name)
    result = customer_message.handle(
        CustomerMessageRequest.model_validate(request),
        model=FakeChatModel(customer_message=drafted),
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
