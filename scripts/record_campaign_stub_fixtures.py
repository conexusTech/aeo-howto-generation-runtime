"""Record the stub's `campaign_email` answers for the gateway's checker spec.

The gateway runs its campaign-email checker on stub drafts end to end, so its
spec checks drafts this runtime's stub really writes (review round 1, Q-B1).
This script produces them from the real stub code and writes, for each of
three requests, `{"request": <wire request>, "response": <success answer>}`:

```
campaign-email.stub.first.json           the gateway's own request fixture
campaign-email.stub.follow-up.json       step not_opened, with one prior email
campaign-email.stub.customer-email.json  workflow existing_customer, cta call
```

into `tests/fixtures/` here (which `tests/test_campaign_email_fixtures.py`
replays against the stub, so a stub change fails the suite until re-recorded)
and into the gateway's `__fixtures__` directory beside this repo.

The `first` request is the gateway's `__fixtures__/campaign-email.request.json`,
copied into `tests/fixtures/` first when the gateway checkout is present; the
other two are derived from it here.

Usage, from the repo root:

    .venv/bin/python scripts/record_campaign_stub_fixtures.py          # record
    .venv/bin/python scripts/record_campaign_stub_fixtures.py --check  # compare only

No model, no network: the stub is the `FakeChatModel` default.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RUNTIME_FIXTURES = ROOT / "tests" / "fixtures"
#: The copy of the gateway's request fixture this runtime's tests read.
REQUEST_COPY = RUNTIME_FIXTURES / "campaign-email.request.json"
GATEWAY_FIXTURES = (
    ROOT.parent / "aeo-backend" / "src" / "backend" / "campaigns" / "drafting" / "__fixtures__"
)
GATEWAY_REQUEST = GATEWAY_FIXTURES / "campaign-email.request.json"

#: The names the recordings are written under: `campaign-email.stub.<name>.json`.
NAMES = ("first", "follow-up", "customer-email")

#: When the follow-up's prior email was sent, as the gateway sends it.
PRIOR_SENT_AT = "2026-03-17T14:00:00.000Z"
#: The customer's last sale, as the gateway sends it (a day).
CUSTOMER_LAST_SALE_AT = "2025-08-02"


def fixture_path(directory: Path, name: str) -> Path:
    return directory / f"campaign-email.stub.{name}.json"


def respond(request: dict[str, Any]) -> dict[str, Any]:
    """The runtime's answer to `request` from the stub, as the server sends it.

    The settings are pinned, so a recording never depends on the environment
    it was made in: no build version stamped, the stub's own model id. The
    runtime is imported here rather than at the top so the script runs from
    any working directory: `ROOT` joins the path first.
    """
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from app.config import Settings
    from app.howto_generation import campaign_email
    from app.howto_generation.contracts import CampaignEmailRequest, CampaignEmailResponse
    from app.howto_generation.model import FakeChatModel

    parsed = CampaignEmailRequest.model_validate(request)
    result = campaign_email.handle(
        parsed, model=FakeChatModel(), settings=Settings(HOWTO_GENERATION_BUILD_VERSION="")
    )
    if not isinstance(result, CampaignEmailResponse):
        raise SystemExit(f"the stub refused a recording request: {result.error_code}")
    return result.model_dump(mode="json")


def requests(first: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The three recording requests, each derived from the gateway's `first`."""
    first_response = respond(first)

    follow_up = copy.deepcopy(first)
    follow_up["request_id"] = "6f1c2a4e-3b5d-4e7f-9a10-1b2c3d4e5f61"
    follow_up["step"] = "not_opened"
    follow_up["limits"]["body_max_words"] = 100
    follow_up["context"]["sequence"] = {
        "step_number": 2,
        "engagement": "none",
        "prior": [
            {
                "step": "first",
                "sent_at": PRIOR_SENT_AT,
                "subject": first_response["subject"],
                "body": first_response["body"],
            }
        ],
    }

    customer = copy.deepcopy(first)
    customer["request_id"] = "6f1c2a4e-3b5d-4e7f-9a10-1b2c3d4e5f62"
    customer["lane"] = "T"
    customer["workflow"] = "existing_customer"
    customer["step"] = "customer_email"
    record = customer["context"]["record"]
    record["kind"] = "customer"
    record["relationship"] = "customer"
    record["last_sale_at"] = CUSTOMER_LAST_SALE_AT
    customer["context"]["cta"] = {"kind": "call", "text": None, "booking_link": None}

    return {"first": first, "follow-up": follow_up, "customer-email": customer}


def recordings(first: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        name: {"request": request, "response": respond(request)}
        for name, request in requests(first).items()
    }


def render(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the recordings with the stub and write nothing; exit 1 on a difference",
    )
    args = parser.parse_args(argv)

    targets = [RUNTIME_FIXTURES]
    if GATEWAY_FIXTURES.is_dir():
        targets.append(GATEWAY_FIXTURES)
        gateway_request = GATEWAY_REQUEST.read_text(encoding="utf-8")
        if not REQUEST_COPY.is_file() or REQUEST_COPY.read_text(encoding="utf-8") != gateway_request:
            if args.check:
                print(f"differs: {REQUEST_COPY} (from {GATEWAY_REQUEST})")
                return 1
            REQUEST_COPY.write_text(gateway_request, encoding="utf-8")
            print(f"copied {GATEWAY_REQUEST} -> {REQUEST_COPY}")
    else:
        print(f"note: no gateway checkout at {GATEWAY_FIXTURES}; recording here only")

    first = json.loads(REQUEST_COPY.read_text(encoding="utf-8"))
    rendered = {name: render(value) for name, value in recordings(first).items()}

    differs = False
    for directory in targets:
        for name, text in rendered.items():
            path = fixture_path(directory, name)
            current = path.read_text(encoding="utf-8") if path.is_file() else None
            if current == text:
                continue
            differs = True
            if args.check:
                print(f"differs: {path}")
            else:
                path.write_text(text, encoding="utf-8")
                print(f"wrote {path}")
    if args.check:
        print("recordings differ from the stub" if differs else "recordings match the stub")
        return 1 if differs else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
