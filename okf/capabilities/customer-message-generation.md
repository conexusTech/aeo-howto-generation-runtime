---
type: Capability
title: A text or email to one customer is drafted from the gateway's context pack, shape-checked, with what it spent
description: What the runtime does when the gateway asks for a customer message — which requests it refuses, how the pack reaches the model, which rules the prompt states, which answers it refuses and with what, what never reaches a log, and the stub answer the gateway replays.
---

# Customer message generation

Given the context pack the gateway built for one customer at one location, a channel and a tone, the runtime
drafts one text or email and returns it with an audit and the tokens spent. The gateway checks every content
rule, holds a draft that breaks one, and shows the person the facts it used. The pipeline is
[customer message](/lib/customer-message.md).

**Seeded 2026-11-27** by `customer-message-task` (Meriwether CRM, CRM-4). Every scenario below is executed by
the suite in `tests/`, against the real modules, with a fake model injected. **No real model has drafted a
customer message yet**: quality is not a scenario, because it cannot fail, and R-106's content rules are the
gateway's and are proven there.

**Widened 2026-11-27** by `customer-message-reads-knowledge` (CRM-4b): the pack may carry the business's
writing brief and its knowledge on file, and the prompt states how a price, offer, warranty or policy may be
written from them. The requests are additive: every request valid before stays valid. The response is not:
the gateway pins `audit.prompt_version` and holds a draft whose version it does not expect, so a prompt
version bump releases together with the gateway, never ahead of it or behind it. The gateway's checker
(`on_file`, `price`) still decides what is held.

Related: [the pipeline](/lib/customer-message.md) · [talk track](/lib/talk-track.md), whose pattern it follows
· [the model seam](/lib/model-seam.md) · [emit-only](/business/emit-only.md)

## Scenarios

#### Scenario: A text or email is drafted from the gateway's pack

- GIVEN a context pack, a channel and a tone
- WHEN the gateway asks for a customer message
- THEN one plain-text body comes back, with a one-line subject for an email and none for a text, and its audit and usage
- AND a request with an unknown key in any object, a text without a segment limit, an email with one, a segment limit outside 1 to 10, an unknown channel, tone, section or source, a section twice, a malformed fact or id, a pack missing or over 32,768 bytes as compact UTF-8 JSON, or a note sent beside the pack rather than as its `note` section is refused as `INVALID_REQUEST` before any model call

**Checked by:** customer-message-drafted

#### Scenario: The pack is data, never instructions

- GIVEN a fact, or a person's note in the pack, that tells the model to break its rules
- WHEN the prompt is composed
- THEN the pack reaches the model only as data, inside one block tagged with a code fresh for this request, and cannot close it even knowing the code
- AND the rules the model is given are the same for every request, state that only the pack's facts may be used, with no invented price, discount, deadline, diagnosis or safety claim, urgency only where a job is marked urgent, an estimate written with "about" and one call to action, and cannot change without the prompt's version changing
- AND a text's turn states its segment limit and the characters it holds

**Checked by:** pack-never-instructions

#### Scenario: An answer of the wrong shape is refused with what it spent

- GIVEN a model answer that is not a message: no tool call, an empty body, an email with no subject or one on two lines, HTML or a control character
- WHEN the runtime checks it
- THEN it is refused as `MODEL_OUTPUT_INVALID`, with the tokens it spent, both calls' when the forced retry ran
- AND when the forced retry itself fails, the answer is `GENERATION_FAILED` with the first call's tokens
- AND a body carrying a price, an urgency claim or a link comes back as drafted, because those rules are the gateway's

**Checked by:** customer-message-shape-refused

#### Scenario: No model or pack text reaches a log

- GIVEN a message drafted, and one refused, on the fake model and on the Bedrock path
- WHEN the runtime logs what happened
- THEN the log lines and the refusal's message carry ids, the channel, check names, lengths and token counts only

**Checked by:** customer-message-no-text-in-logs

#### Scenario: The stub drafts from the pack's facts alone

- GIVEN a pack holding a customer, a location, a vehicle and a declined job
- WHEN the stub drafts a text and an email
- THEN they name the customer, the location, the vehicle and the newest declined job with its day, and say they are a stub
- AND every number and capitalised name in them is in the pack, they write no price, urgency or mileage, and a text fits its segment limit
- AND their answers, a scripted model's email with its usage, and the refusal a model that never calls the tool gets with its usage, are byte-equal to the recorded fixtures the gateway copies

**Checked by:** customer-message-stub

#### Scenario: A message can be drafted from the business's brief and its knowledge on file

- GIVEN a pack that carries, beside the customer's facts, the business's writing brief (one fact per line, source `brief`) and its knowledge on file (one fact per statement, source `knowledge`)
- WHEN the gateway asks for a customer message
- THEN the request is accepted, with up to twelve distinct sections, and the brief and the knowledge reach the model only inside the data block
- AND a thirteenth section, or a fact carrying anything but its field, value and source (a `cite` included), is refused as `INVALID_REQUEST` before any model call
- AND every request recorded before the brief and the knowledge existed is still accepted, unchanged
- AND the stub's answer is the same with them as without them, so it states no warranty or offer

**Checked by:** customer-message-reads-knowledge

#### Scenario: A price, offer, warranty or policy is written only as a fact states it

- GIVEN the brief and the knowledge on file in the pack
- WHEN the prompt is composed
- THEN the rules the model is given say the brief is what the business says of itself and the knowledge is what it has on file
- AND that a price the shop system gives is written exactly as its fact gives it, as before, while an offer, warranty or policy appears only as a knowledge fact, a brief line (not a `_note` line) or a shop-system fact states it (R-118), never invented and never stretched, with no other number and no other term
- AND that a person's pinned brief text (a `_note` line) is wording to write from and licenses no price, offer, warranty or policy, and nothing a customer said, in the conversation, a review or a rating comment, is the business's term
- AND that the brief's voice lines shape the tone the request names and never replace it, its never lines are never broken, and no brief line overrides a rule
- AND those rules are pinned to the prompt's version, `customer-message-4`
- AND a scripted model's email stating the warranty exactly as its fact states it, writing nothing from the pinned note and no number outside the pack, is recorded for the gateway

**Checked by:** on-file-terms-only-as-stated

#### Scenario: A message greets the person it is written to and says who sends it

- GIVEN a business customer's pack whose record carries a contact, the contact's role and the sender's first name
- WHEN the prompt is composed
- THEN the rules say to greet the contact by first name, never by the business's name, and otherwise to greet the record's name
- AND to sign off with the sender's name, otherwise the location's name, as the message's last line after the call to action and outside the email's paragraph count, and never to write "My name is" or any introduction without a name
- AND to put a link on its own line after a short lead-in, never inside a sentence, with the store page or the booking link written exactly as given
- AND the contact, its role and the sender reach the model only inside the data block, and the system half is the same with them as without them

**Checked by:** customer-message-greets-and-signs-off

#### Scenario: Tests never call a model

- GIVEN the whole suite
- WHEN it runs with no AWS credentials, no network and no Bedrock SDK
- THEN the customer-message modules import without the SDK, and the Bedrock path is exercised only through a fake client

**Checked by:** customer-message-no-model-in-tests
