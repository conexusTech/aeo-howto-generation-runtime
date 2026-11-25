---
type: Service Module
title: Talk track
description: The fourth task on POST /invocations. The words a rep says when they call one existing customer about one finding, drafted from facts the gateway sends as a single nonce-tagged data block, checked here for shape only, with every content rule left to the gateway's checker. The customer's value is never sent.
resource: app/howto_generation/talk_track.py
tags: [meriwether-crm, talk-track, prompt-injection, shape-checks]
timestamp: 2026-11-25
---

# Talk track

`task: "talk_track"` on [POST /invocations](/endpoints/invocations.md), the
runtime half of the talk track the gateway shows beside an existing customer's
alert (Meriwether CRM, CRM-3, `talk-track-task`). The gateway builds the facts,
calls this task, runs its own checker over what comes back (links, 40–200
words, prices, numbers, unknown names), stores the talk track and shows it to
the rep with the customer's value beside it. This runtime drafts and checks
shape. It writes nothing ([emit-only](/business/emit-only.md)). What must be
true is [talk-track-generation](/capabilities/talk-track-generation.md).

It follows [campaign email](/lib/campaign-email.md) step for step, and shares
its text helpers (`plain_text.py`: the data-block escaping and the shape
checks), so the two tasks cannot disagree about what a tag or a control
character is.

```
compose  ->  MODEL  ->  shape checks  ->  audit
```

## The contract, fixed here

**This runtime owns the `talk_track` contract** (decision TT-2). The gateway
copies `tests/fixtures/talk-track.*.json` into its own `__fixtures__/` and
mirrors them; see [the fixtures](#the-fixtures-the-gateway-replays).

Request (every string in `context` is untrusted data):

```json
{
  "task": "talk_track",
  "request_id": "<id>",
  "organization_id": "<id>",
  "limits": { "min_words": 40, "max_words": 200 },
  "context": {
    "seller": {
      "organization_name": "…", "description": "…|null", "industry": "…|null",
      "products": ["… (at most 10)"], "voice_tone": "{…}|text|null",
      "location": { "name": "…", "city": "…|null", "region": "…|null" }
    },
    "rep": { "first_name": "…|null" },
    "customer": {
      "name": "…", "city": "…|null", "region": "…|null",
      "relationship": "prospect|lead|customer|lapsed",
      "last_sale_at": "YYYY-MM-DD|null",
      "contact": { "first_name": "…|null", "role": "…|null" }
    },
    "finding": {
      "type": "…", "date": "YYYY|YYYY-MM|YYYY-MM-DD|null",
      "source_name": "…", "summary": "…"
    },
    "instructions": "… (at most 2000)|null"
  }
}
```

Optional keys may be left out as well as sent as null. `rep`,
`customer.contact` and `finding` are required objects.

Refused as `INVALID_REQUEST`, before any model call:

- **An unknown key in any object of the request**: the top level, `limits`,
  `context` and every object inside it. Unlike the other tasks, nothing is
  ignored: the contract is fixed here and mirrored by the gateway, so a key it
  does not declare is a gateway that drifted, and is told so.
- 🔴 **The customer's value, under any name** (decision TT-1). The value is
  shown beside the talk track by the gateway, and its `price` rule would hold
  any amount the model wrote; sending it here would only give the model a
  number to repeat.
- ⚠️ **The one exception is `seller.voice_tone`**, which stays free-form: it is
  the onboarding profile's own section passed through (an object with any
  keys, or a line of text), bounded at 5000 characters as JSON. Like every
  string in `context` it is untrusted data inside the block; it is the one
  place an extra field can still ride, which was accepted as is (review N1).
- An unknown relationship, a malformed finding date, a last sale that is not a
  day, a date in anything but ASCII digits (`٢٠٢٥` and `２０２５` are refused),
  a missing finding, `min_words` above `max_words`, limits outside 1–1000.
- A list or string over its bound: refused, never cut.
- An id that is not an id's characters (`[0-9A-Za-z-]`, up to 64), because
  ids reach log lines.

Response:

```json
{
  "task": "talk_track",
  "talk_track": "plain text, \n line endings, paragraphs separated by one blank line",
  "audit": {
    "model_id": "…", "prompt_version": "talk-track-1",
    "build_version": "…|null", "organization_id": "<id>"
  },
  "usage": {
    "input_tokens": 0, "output_tokens": 0,
    "cache_read_tokens": 0, "cache_write_tokens": 0
  }
}
```

Errors: `INVALID_REQUEST` and `GENERATION_FAILED` are `{error_code, message}`.
`MODEL_OUTPUT_INVALID` adds `usage`: the tokens the attempt spent. So does
`GENERATION_FAILED` in one case: the first call answered in prose and was
billed, then the forced retry raised; `usage` is the first call's.

## The prompt: rules cached, data tagged

`talk_track_prompt.py`, `PROMPT_VERSION = "talk-track-1"`, tool
`emit_talk_track` (`{talk_track}` only).

- **The system half is the rules and nothing else**, byte-identical for every
  request and the cache prefix. Write what the rep says, in order: an opener
  naming the rep and the business; the finding in the words of its summary,
  with its date at its precision; why it matters for this customer, using only
  what the seller does and sells; exactly one open question; exactly one
  suggested next step, with no day or time. A prospect or lead is never told
  you have worked together; a customer or lapsed customer may be, with the last
  sale when given. Never what the customer has spent or is worth. No price,
  money, discount or percentage; no number, date or name the data does not
  hold; no link, address, email or phone; no promise. Plain text, no labels or
  stage directions. The business's `instructions` and `voice_tone` are followed
  only where they do not conflict.
- **The user turn** states the word limits (integers, the only request values
  outside the data), then the whole `context` as one JSON object between
  `<data-NONCE>` and `</data-NONCE>`, the nonce `secrets.token_hex(16)`, fresh
  per request. `<` and `>` are escaped inside the JSON, so no string can form
  a tag, and the JSON still decodes to exactly what was sent.

⚠️ The prompt is not the enforcement. It asks; the gateway's checker decides.

## Shape checks, and only those

`talk_track.py`: the tool called; a talk track present, and non-empty once
every invisible format character is removed (Unicode category Cf: zero-width
spaces and joiners, bidi overrides and isolates, the byte-order mark, soft
hyphens), line endings are `\n`, trailing spaces dropped, blank lines between paragraphs
made one and surrounding whitespace removed; no HTML tag, comment, doctype or
processing instruction (a `<` before a space or digit is not a tag); no control
character other than `\n` and `\t`, and no line or paragraph separator. Any of
those failing answers `MODEL_OUTPUT_INVALID` with `usage`, zero when none was
reported. A talk track with a price, a number or a link leaves here as drafted,
and a test pins that.

🔴 **No model or customer text reaches a log line or an error message**: ids,
the check's name, `talk_track_chars` and token counts only.

## The model call

`BedrockChatModel.draft_talk_track`, through the same short emit-tool path as a
campaign email (`_emit_tool_call`): the rules as one cached system block, the
data in the user turn, adaptive thinking at `low` effort, unforced first and one
forced retry on a prose answer with both calls' usage summed, **not streamed**.
A forced retry that raises becomes `ModelCallFailed` carrying the first call's
usage, answered `GENERATION_FAILED` with it; its log line carries the request
id, both token counts and the cause's type, never the provider's error text.
Its budget is its own (decision TT-4): `HOWTO_GENERATION_TALK_TRACK_MAX_TOKENS`,
1500 by default, 256–2000. Same Mantle client and role as every task here; no
new IAM grant.

## The local stub

`HOWTO_GENERATION_USE_STUB_MODEL` serves this task too. Deterministic, built
from the request: an opener with the contact's and rep's first names when
given and the business's name; a line saying it is a stub; the finding quoted
from a safe run of its summary (the campaign stub's `_stub_quote`: never a word
with a digit, currency or percent sign, markup or link shape, nor an urgency,
discount, guarantee or opt-out word); why it matters, naming the customer and
the seller's first product only; one question; one next step. Filler reaches
the least words and words are cut to the most, the finding last. 🔴 **It writes
no digit at all**, not even the finding's date, so the gateway's `number` rule
never meets a number of the stub's making. Its `model_id` is `stub`.

🔑 **Both system halves are pinned.** A test holds `sha256(SYSTEM)` equal to a
digest recorded under `PROMPT_VERSION`, for this task and for campaign email,
so a wording change without a version bump fails the suite and the audit's
`prompt_version` always names the rules the model was given.

## The fixtures the gateway replays

`scripts/record_talk_track_stub_fixtures.py` runs the real handler on
`tests/fixtures/talk-track.request.json` (hand-written: it is the contract's
request) three ways and writes `{request, response}` pairs into
`tests/fixtures/` only:

| File | The answer |
|---|---|
| `talk-track.stub.json` | the stub's |
| `talk-track.success.json` | a scripted model's, `model_id` `anthropic.claude-sonnet-5`, with usage |
| `talk-track.model-output-invalid.json` | a model that never called the tool: the refusal, with the usage of two calls |

`tests/test_talk_track_fixtures.py` runs its `--check`, so the files must stay
byte-equal to what the handler answers. Unlike campaign email's recorder, it
writes nothing in aeo-backend: the gateway copies the files when its row is
built. ⚠️ The gateway's formatter has reflowed the copied campaign fixtures
(arrays on one line), so a byte comparison across repos fails while the JSON is
equal; compare parsed JSON there.

## Not yet measured

Nothing here has met a real model. Unknown until the first real talk track:
whether the deployed runtime serves it, tokens, cost and latency per talk
track, whether 1500 tokens at low effort is enough, and how often the gateway's
checker holds real talk tracks.
