"""Record the `talk_track` answers the gateway's talk-track client replays.

This runtime fixes the `talk_track` contract (decision TT-2); the gateway
copies these files into its own `__fixtures__/` and maps them in its client
spec. For the one request in `tests/fixtures/talk-track.request.json` (written
by hand: it IS the contract's request), this script runs the real handler three
ways and writes `{"request": <wire request>, "response": <the answer>}`:

```
talk-track.stub.json                  the local stub's answer (model_id "stub")
talk-track.success.json               a scripted model's answer, with usage
talk-track.model-output-invalid.json  a model that never called the tool:
                                      the refusal, with the usage it spent
```

into `tests/fixtures/` only. It writes nothing in another repo: the gateway
copies the files when its row is built. `tests/test_talk_track_fixtures.py`
runs `--check`, so a change to the stub, the handler or the response shape
fails the suite until the files are re-recorded.

Usage, from the repo root:

    .venv/bin/python scripts/record_talk_track_stub_fixtures.py          # record
    .venv/bin/python scripts/record_talk_track_stub_fixtures.py --check  # compare only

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
REQUEST = FIXTURES / "talk-track.request.json"

#: The names the recordings are written under: `talk-track.<name>.json`.
NAMES = ("stub", "success", "model-output-invalid")

#: The configured model id the recordings are made under. The scripted model
#: names it as its own, as Bedrock does.
MODEL_ID = "anthropic.claude-sonnet-5"

#: A talk track as a real model might write one for the request fixture: the
#: five parts, plain text, no number, no price, no name the request does not
#: hold. Hand-written, never a model's output.
SCRIPTED_TALK_TRACK = (
    "Hi Sarah, this is Jordan from Northfield Roofing.\n\n"
    "I saw in Richmond permits that a building permit was issued for a commercial "
    "roof replacement on the main office at Bramblewood Dental.\n\n"
    "We have done roof work for you before, and a roof replacement is exactly what "
    "our crews do, so I wanted to check in early.\n\n"
    "How far along are you in choosing who will do the replacement?\n\n"
    "If it helps, I could come by and look at the roof with you before you decide."
)
#: What the scripted answer reports it spent: one call, part of it cached.
SCRIPTED_USAGE = {
    "input_tokens": 1834,
    "output_tokens": 212,
    "cache_read_tokens": 1450,
    "cache_write_tokens": 0,
}
#: What the refused answer reports it spent: the unforced call and the forced
#: retry, summed.
REFUSED_USAGE = {
    "input_tokens": 3668,
    "output_tokens": 410,
    "cache_read_tokens": 1450,
    "cache_write_tokens": 1450,
}


def fixture_path(name: str) -> Path:
    return FIXTURES / f"talk-track.{name}.json"


def _runtime() -> Any:
    """The runtime's modules. Imported here rather than at the top so the
    script runs from any working directory: `ROOT` joins the path first."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from app.howto_generation import model, talk_track

    return model, talk_track


def respond(request: dict[str, Any], name: str) -> dict[str, Any]:
    """The runtime's answer to `request` for recording `name`, as the server
    sends it. Settings are pinned, so a recording never depends on the
    environment it was made in: no build version stamped."""
    model, talk_track = _runtime()
    from app.config import Settings
    from app.howto_generation.contracts import TalkTrackRequest, TokenUsage

    if name == "stub":
        fake = model.FakeChatModel()
    elif name == "success":
        fake = model.FakeChatModel(
            talk_track=model.DraftedTalkTrack(
                text=SCRIPTED_TALK_TRACK,
                tool_called=True,
                model_id=MODEL_ID,
                usage=TokenUsage(**SCRIPTED_USAGE),
            )
        )
    elif name == "model-output-invalid":
        fake = model.FakeChatModel(
            talk_track=model.DraftedTalkTrack(
                tool_called=False, model_id=MODEL_ID, usage=TokenUsage(**REFUSED_USAGE)
            )
        )
    else:
        raise ValueError(f"no recording named {name!r}")

    result = talk_track.handle(
        TalkTrackRequest.model_validate(request),
        model=fake,
        settings=Settings(HOWTO_GENERATION_MODEL_ID=MODEL_ID, HOWTO_GENERATION_BUILD_VERSION=""),
    )
    answer: dict[str, Any] = result.model_dump(mode="json")
    return answer


def render(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def recordings(request: dict[str, Any]) -> dict[str, str]:
    return {
        name: render({"request": request, "response": respond(request, name)})
        for name in NAMES
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the recordings with the handler and write nothing; exit 1 on a difference",
    )
    args = parser.parse_args(argv)

    request = json.loads(REQUEST.read_text(encoding="utf-8"))
    differs = False
    for name, text in recordings(request).items():
        path = fixture_path(name)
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
        print("recordings differ from the handler" if differs else "recordings match the handler")
        return 1 if differs else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
