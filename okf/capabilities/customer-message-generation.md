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

#### Scenario: Tests never call a model

- GIVEN the whole suite
- WHEN it runs with no AWS credentials, no network and no Bedrock SDK
- THEN the customer-message modules import without the SDK, and the Bedrock path is exercised only through a fake client

**Checked by:** customer-message-no-model-in-tests
