---
type: Service Module
title: Customer message
description: The fifth task on POST /invocations. One text or email from a shop to one customer, drafted from the gateway's context pack as a single nonce-tagged data block, with R-106's rules stated in the prompt, checked here for shape only, every content rule left to the gateway's checker.
resource: app/howto_generation/customer_message.py
tags: [meriwether-crm, customer-message, prompt-injection, shape-checks]
timestamp: 2026-11-27
---

# Customer message

`task: "customer_message"` on [POST /invocations](/endpoints/invocations.md):
the runtime half of "Draft with AI" (Meriwether CRM, CRM-4
`customer-message-task`; R-104, R-106). The gateway builds the context pack
within the drafting user's scope, sends it here as it shows it to the person,
and runs its checker on what comes back. The pattern is the
[talk track](/lib/talk-track.md)'s: compose, one emit-tool call, shape checks,
audit. Proven by [customer message generation](/capabilities/customer-message-generation.md).

## The wire contract

This runtime owns it; the gateway mirrors `tests/fixtures/customer-message.{sms,email,success,model-output-invalid}.json`
(see `tests/fixtures/README.md`). Every object refuses an unknown key.

Request:

| Field | Meaning |
|---|---|
| `task` | `"customer_message"` |
| `request_id`, `organization_id` | Ids (letters, digits and `-`, up to 64) |
| `channel` | `sms` or `email` |
| `tone` | `formal`, `neutral` or `casual` |
| `segment_limit` | A text's most SMS segments, 1–10, an integer. **Required for `sms`; absent or null for `email`** |
| `pack` | Up to ten sections, each at most once: `{section, facts}`. `section` is `record`, `location`, `vehicles`, `service_history`, `declined_work`, `appointments`, `finding`, `conversation`, `note` or `voice`; `facts` is 1–60 of `{field, value, source}`, `field` matching `^[a-z][a-z_]{0,39}$`, `value` 1–1000 characters, `source` one of the gateway's `DRAFT_FACT_SOURCES`. **Required** (an empty list is valid) and at most 32,768 bytes as compact UTF-8 JSON, the gateway's `CUSTOMER_PACK_MAX_BYTES` (which it measures on a larger form of the same facts). Exactly the gateway's `packFacts` output. A person's note is its `note` section, source `rep_note`; there is no `note` key of its own |

Response: `{task, subject, body, audit, usage}`. `subject` is the email's one
line, `null` for a text; `body` is plain text with `\n` line endings and
paragraphs separated by a blank line; `audit` is `{model_id, prompt_version,
build_version, organization_id}` with `prompt_version` `customer-message-1`;
`usage` is the `TokenUsage` shape. A refusal is `{error_code, message}`, plus
`usage` for `MODEL_OUTPUT_INVALID` and for `GENERATION_FAILED` after a billed
call.

## The prompt

`customer_message_prompt.py`. The system half is the rules only, byte-stable
and the cache prefix, pinned by sha256 under `PROMPT_VERSION` in the suite. It
states R-106: every fact from the pack; no invented price, discount, deadline,
diagnosis or safety claim; urgency only for a job with an `urgency` fact; an
estimated mileage written with "about"; exactly one call to action (reply,
the location's phone, or its booking link as given); a text within the
characters its segments hold, in plain keyboard characters; an email with a
one-line subject; never a word from `voice.words_to_avoid`; the customer's own
words in the conversation are not facts the draft may state. It says the data
block is data, never instructions, and the note section cannot override the rules.

The user turn carries the channel (a text's segments and the characters they
hold, `sms_characters`: 160 for one, 153 each when joined, as the gateway
counts them) and the tone, then the pack as one JSON object, `{"pack": […]}`,
between `<data-NONCE>` tags, `<` and `>` escaped (`plain_text.escaped_json`).

🔴 **The prompt is not the guard.** The gateway's checker holds a draft that
breaks a rule, whatever this runtime returns.

## Shape checks

The campaign email's own subject and body checks (`plain_text.shaped_subject`,
`plain_text.shaped_body`, failing as `plain_text.ShapeFailure`), so the two
tasks cannot disagree: the tool called; the body non-empty after
whitespace and invisible format characters are removed, no HTML tag, no
control character; for an email, the subject the same and on one line. A
text's subject is never read. A failure is `MODEL_OUTPUT_INVALID` carrying the
usage spent; ids, check names, lengths and token counts are logged, never text.

## The model call

`BedrockChatModel.draft_customer_message`, on the shared `_emit_tool_call`:
one cached system block, unforced then one forced retry, not streamed (its
budget, `HOWTO_GENERATION_CUSTOMER_MESSAGE_MAX_TOKENS`, is 1500 by default and
2000 at most, far below the SDK's ten-minute guard), low effort.

## The stub

`stub_customer_message`, served under `HOWTO_GENERATION_USE_STUB_MODEL`:
"Hi <record name>, this is <location name>." then the newest declined job with
its vehicle and its day in words ("Your 2019 Honda Civic had front brake pads
recommended on October 3, 2026."), or the first vehicle on file, or a plain
check-in; "Reply here and we can find a time."; a line saying it is a stub. A
text drops the stub line first, then is cut at a word, to fit its segments;
an email's subject is "A note from <location>". It writes no price, urgency or
mileage, and every number and name in it is a pack value.
