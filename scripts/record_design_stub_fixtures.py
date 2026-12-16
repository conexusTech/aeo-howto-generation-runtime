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
design.deadline.json              the unmatched request with the gateway's
                                  timeout: a scripted plan, the hero
                                  answering, the footer still running at the
                                  deadline (shortened for the recording):
                                  TIMED_OUT with all three calls' usage,
                                  marked estimated
design.page-scope.json            one page in scope with the layout, the
                                  header and the footer: a minimal design each
design.more-than-six.json         eight parts in scope: the first six
                                  drafted, `needs_more` true and no note
                                  of its own saying so
design.anchors.json               a scripted plan adding two new sections
                                  under the hero, the second anchored to the
                                  first
design.initial-content.json       a scripted plan and part adding a new
                                  section with its starting content: text, a
                                  picked image, a list's entries, a link to a
                                  page from site_links, and a line not in the
                                  ask, dropped with its note
design.new-sections-unavailable.json
                                  an ask for a new section on a site without
                                  Custom code: refused before any call
```

Every request is contract design-5: the scope, whether the site can take new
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
import contextlib
import json
import time
import sys
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"

NAMES = (
    "example-header",
    "new-section",
    "unmatched",
    "model-output-invalid",
    "decline",
    "deadline",
    "page-scope",
    "more-than-six",
    "anchors",
    "initial-content",
    "new-sections-unavailable",
)
REQUEST_OF = {name: name for name in NAMES} | {"model-output-invalid": "unmatched"}

#: The configured model id the recordings are made under.
MODEL_ID = "anthropic.claude-sonnet-5"


def build_request(name: str) -> dict[str, Any]:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tests.test_design_contract import hero_part, pages, payload, site_parts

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
    if name == "page-scope":
        return payload(ask="Make the home page calmer.", scope="page", pages=[pages()[0]])
    if name == "more-than-six":
        extra = [f"7d1c2b3a-0000-4000-8000-00000000000{i}" for i in (3, 4, 5)]
        site = pages()
        site[1]["sections"] = [{"id": i, "template": "hero_split", "name": "Split hero"} for i in extra]
        parts = site_parts() + [hero_part(section_id=i) for i in extra]
        return payload(ask="Make every part calmer.", parts=parts, pages=site)
    if name == "anchors":
        return payload(ask="Under the hero, add our story and then our team.", parts=[hero_part()])
    if name == "initial-content":
        ask = (
            'Add a section about our front desk after the FAQ, with its photo, headed "Welcome in", '
            "and these points: free parking, step-free entrance, open Saturdays."
        )
        site_links = [{"title": "Contact us", "path": "/contact"}, {"title": "Services", "path": "/services"}]
        return payload(ask=ask, parts=[], site_links=site_links)
    if name == "new-sections-unavailable":
        ask = "Add a new section under the hero with a timeline of our history."
        return payload(ask=ask, parts=[hero_part()], can_add_sections=False)
    footer = site_parts()[2]
    if name == "deadline":
        return payload(ask="Make it calmer.", parts=[hero_part(), footer], timeout_seconds=480)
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
        answer = {"direction": "Calm and quiet.", "parts": [header], "notes": []}
        plan = DraftedDesign(answer=answer, tool_called=True, model_id=MODEL_ID, usage=_plan_usage())
    if name == "decline":
        # HAND-WRITTEN: a decline, as the plan prompt asks for one.
        note = "Forms are Form sections, placed from the site builder; a design cannot hold one."
        usage = TokenUsage(input_tokens=40800, output_tokens=420, cache_read_tokens=0, cache_write_tokens=38900)
        plan = DraftedDesign(answer={"parts": [], "notes": [note]}, tool_called=True, model_id=MODEL_ID, usage=usage)
    if name in _SCRIPTED:
        plan = DraftedDesign(answer=_SCRIPTED[name], tool_called=True, model_id=MODEL_ID, usage=_plan_usage())
    parts = {"new:front-desk": _front_desk(request)} if name == "initial-content" else None
    model = FakeChatModel(design_plan=plan, design_parts=parts)
    clock: contextlib.AbstractContextManager[Any] = contextlib.nullcontext()
    if name == "deadline":
        model = _past_the_deadline()
        # The clock is shortened so the recording takes a second, not 450.
        clock = mock.patch.object(design, "_deadline", lambda request, settings: time.monotonic() + 0.3)
    with clock:
        result = design.handle(
            DesignRequest.model_validate(request),
            model=model,
            settings=Settings(HOWTO_GENERATION_MODEL_ID=MODEL_ID, HOWTO_GENERATION_BUILD_VERSION=""),
        )
    answer: dict[str, Any] = result.model_dump(mode="json")
    return answer


def _plan_usage() -> Any:
    from app.howto_generation.contracts import TokenUsage

    return TokenUsage(input_tokens=41200, output_tokens=900, cache_read_tokens=0, cache_write_tokens=38900)


#: HAND-WRITTEN plans, as the plan prompt asks for them.
_SCRIPTED: dict[str, dict[str, Any]] = {
    "anchors": {
        "direction": "Quiet sections in the theme's colours, each a short block under the hero.",
        "parts": [
            {
                "part": "section",
                "new_section": {
                    "key": "story",
                    "page_id": "5a5a5a5a-0000-4000-8000-000000000001",
                    "after": "7d1c2b3a-0000-4000-8000-000000000001",
                    "name": "Our story",
                },
                "brief": "The clinic's story, a heading and a paragraph.",
            },
            {
                "part": "section",
                "new_section": {
                    "key": "team",
                    "page_id": "5a5a5a5a-0000-4000-8000-000000000001",
                    "after": "new:story",
                    "name": "Our team",
                },
                "brief": "The team, a heading and a paragraph.",
            },
        ],
    },
    "initial-content": {
        "direction": "A calm block in the theme's colours, the photo beside the points.",
        "parts": [
            {
                "part": "section",
                "new_section": {
                    "key": "front-desk",
                    "page_id": "5a5a5a5a-0000-4000-8000-000000000001",
                    "after": "7d1c2b3a-0000-4000-8000-000000000002",
                    "name": "Front desk",
                },
                "brief": "The front desk: a heading, its photo, three short points.",
            }
        ],
    },
}


def _front_desk(request: dict[str, Any]) -> Any:
    """HAND-WRITTEN: the front desk section, its content in the ask's own
    words and the image the person picked, and one line of the model's own
    that the runtime drops (D7: a draft writes no copy), with its note."""
    from app.howto_generation.contracts import TokenUsage
    from app.howto_generation.model import DraftedDesign

    html = (
        '<section class="desk"><h2 data-mw-field="heading" data-mw-kind="text" data-mw-required></h2>'
        '<div data-mw-field="intro" data-mw-kind="longtext" data-mw-label="Intro"'
        ' data-mw-placeholder="A line about the front desk."></div>'
        '<img data-mw-field="photo" data-mw-kind="image" data-mw-label="Photo">'
        '<ul data-mw-group="points" data-mw-label="Points">'
        '<li data-mw-field="point" data-mw-kind="text"></li></ul>'
        '<a data-mw-field="visit" data-mw-kind="link" data-mw-label="Visit link">'
        '<span data-mw-field="visitLabel" data-mw-kind="text" data-mw-label="Visit label"'
        ' data-mw-placeholder="Where the link goes."></span></a></section>'
    )
    content = {
        "heading": "Welcome in",
        "intro": "Our friendly team is here to help you every day.",
        "photo": {"media": request["media"][0]["id"]},
        "points": [{"point": "free parking"}, {"point": "step-free entrance"}, {"point": "open Saturdays"}],
        # A page from the request's site_links, kept as written (design-5).
        "visit": "/contact",
    }
    answer = {
        "html": html,
        "css": ".desk { display: grid; gap: 1rem; color: var(--mw-text); }",
        "js": None,
        "description": "The front desk: its photo beside a heading and three points.",
        "content": content,
    }
    usage = TokenUsage(input_tokens=9000, output_tokens=2100, cache_read_tokens=38900, cache_write_tokens=0)
    return DraftedDesign(answer=answer, tool_called=True, model_id=MODEL_ID, usage=usage)


def _past_the_deadline() -> Any:
    """HAND-WRITTEN: a plan choosing the hero and the footer; the hero
    answers, and the footer is still running at the deadline, having read its
    prompt and begun to answer, until it is told to stop: its output is the
    estimate a stopped call reports (B1)."""
    from app.howto_generation.contracts import DesignUsage, TokenUsage
    from app.howto_generation.design_prompt import DesignPrompt
    from app.howto_generation.model import CallControl, DraftedDesign, FakeChatModel, ModelCallStopped
    from tests.test_design_contract import HERO_ID

    hero_usage = TokenUsage(input_tokens=9000, output_tokens=7000, cache_read_tokens=38900, cache_write_tokens=0)
    footer_usage = DesignUsage(input_tokens=8000, output_tokens=2400, cache_read_tokens=38900, estimated=True)
    plan = {
        "direction": "Calm and quiet.",
        "parts": [
            {"part": "section", "section_id": HERO_ID, "brief": "A calmer hero."},
            {"part": "footer", "brief": "A calmer footer."},
        ],
    }

    class PastTheDeadline(FakeChatModel):
        def draft_design_part(self, *, prompt: DesignPrompt, control: CallControl) -> DraftedDesign:
            assert prompt.target is not None
            if prompt.target.label != "footer":
                drafted = super().draft_design_part(prompt=prompt, control=control)
                control.spent = hero_usage
                return drafted
            control.spent = footer_usage
            control.stop.wait(5)
            raise ModelCallStopped("design part", control.spent)

    return PastTheDeadline(design_plan=DraftedDesign(answer=plan, tool_called=True, model_id=MODEL_ID, usage=_plan_usage()))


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
