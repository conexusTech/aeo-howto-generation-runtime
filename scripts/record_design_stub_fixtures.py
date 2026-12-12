"""Record the `design` answers the gateway's design-draft client replays.

This runtime fixes the `design` contract, as it does `review_reply`'s. Each
`tests/fixtures/design.<name>.json` is `{"request", "response"}`. The
requests are built by `tests/test_design_contract.py` from the copies of the
gateway's rules and worked examples in `tests/fixtures/design/`; this script
runs the real handler on them and writes the answers, into `tests/fixtures/`
only:

```
design.example-header.json        the whole site in scope, asked as the
                                  header example asks: the stub plans the
                                  header and drafts it as that example
design.new-section.json           nothing in scope, "a timeline of our
                                  history with photos": the stub's new
                                  Custom code section, the timeline example,
                                  after the last section of the first page
design.unmatched.json             the hero and the footer in scope, an ask
                                  no example matches: a minimal design each
design.model-output-invalid.json  a scripted plan choosing the header, which
                                  is not in scope on the unmatched request:
                                  the refusal, with the plan's usage
design.decline.json               a scripted plan declining an ask for a
                                  form, which the rules make impossible: no
                                  part, one note, its usage
```

Every request is contract design-4: the scope, whether the site can take new
sections, every part as a summary (its own design only when it has one, else
the key of its starting design, sent once in `starting`).

🔴 **Every scripted answer below is HAND-WRITTEN, never a model's output: no
recording here is a real model call.**

`tests/test_design_fixtures.py` runs `--check`, so a change to the stub, the
handler or the response shape fails the suite until the files are
re-recorded.

Usage, from the repo root:

    .venv/bin/python scripts/record_design_stub_fixtures.py          # record
    .venv/bin/python scripts/record_design_stub_fixtures.py --check  # compare only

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

NAMES = ("example-header", "new-section", "unmatched", "model-output-invalid", "decline")
REQUEST_OF = {name: name for name in NAMES} | {"model-output-invalid": "unmatched"}

#: The configured model id the recordings are made under.
MODEL_ID = "anthropic.claude-sonnet-5"


def build_request(name: str) -> dict[str, Any]:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tests.test_design_contract import hero_part, payload, site_parts

    if name == "example-header":
        return payload(
            ask=(
                "Redo our header: logo on the left, the menu in the middle with its drop-downs, our "
                "small links along the top, and the phone number and our booking button on the right."
            )
        )
    if name == "new-section":
        return payload(ask="Add a timeline of our history with photos.", parts=[])
    if name == "decline":
        return payload(ask="Add a form under the hero that emails us what people type.", parts=[hero_part()])
    footer = site_parts()[2]
    return payload(ask="Make it calmer.", parts=[hero_part(), footer])


def respond(request: dict[str, Any], name: str) -> dict[str, Any]:
    """The runtime's answer to `request` for recording `name`, as the server
    sends it. Settings are pinned, so a recording never depends on the
    environment it was made in."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from app.config import Settings
    from app.howto_generation import design
    from app.howto_generation.contracts import DesignRequest, TokenUsage
    from app.howto_generation.model import DraftedDesign, FakeChatModel

    plan = None
    if name == "model-output-invalid":
        # HAND-WRITTEN: a plan choosing a header the request did not put in scope.
        header = {"part": "header", "brief": "A calmer header."}
        usage = TokenUsage(input_tokens=41200, output_tokens=900, cache_read_tokens=0, cache_write_tokens=38900)
        answer = {"direction": "Calm and quiet.", "parts": [header], "notes": []}
        plan = DraftedDesign(answer=answer, tool_called=True, model_id=MODEL_ID, usage=usage)
    if name == "decline":
        # HAND-WRITTEN: a decline, as the plan prompt asks for one.
        note = "Forms are Form sections, placed from the site builder; a design cannot hold one."
        usage = TokenUsage(input_tokens=40800, output_tokens=420, cache_read_tokens=0, cache_write_tokens=38900)
        plan = DraftedDesign(answer={"parts": [], "notes": [note]}, tool_called=True, model_id=MODEL_ID, usage=usage)
    result = design.handle(
        DesignRequest.model_validate(request),
        model=FakeChatModel(design_plan=plan),
        settings=Settings(HOWTO_GENERATION_MODEL_ID=MODEL_ID, HOWTO_GENERATION_BUILD_VERSION=""),
    )
    answer: dict[str, Any] = result.model_dump(mode="json")
    return answer


def fixture_path(name: str) -> Path:
    return FIXTURES / f"design.{name}.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the recordings with the handler and write nothing; exit 1 on a difference",
    )
    args = parser.parse_args(argv)

    differs = False
    for name in NAMES:
        path = fixture_path(name)
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        request = build_request(REQUEST_OF[name])
        text = json.dumps({"request": request, "response": respond(request, name)}, indent=2, ensure_ascii=False) + "\n"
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
