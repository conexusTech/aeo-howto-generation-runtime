---
type: Capability
title: A rep's talk track for one customer is drafted from the gateway's facts, shape-checked, with what it spent
description: What the runtime does when the gateway asks for a talk track — which facts it takes and refuses, how untrusted text reaches the model, which answers it refuses and with what, what never reaches a log, and the stub answer the gateway replays.
---

# Talk track generation

Given one customer of a business, the finding the rep is calling about and the business's own facts, the
runtime drafts the words a rep says on that call and returns them with an audit and the tokens spent. The
gateway checks every content rule, stores the talk track and shows it beside the customer's alert, with the
customer's value beside it; the value is never sent here. The pipeline is [talk track](/lib/talk-track.md).

**Seeded 2026-11-25** by `talk-track-task` (Meriwether CRM, CRM-3). Every scenario below is executed by the
suite in `tests/`, against the real modules, with a fake model injected. **No real model has drafted a talk
track yet**: quality is not a scenario, because it cannot fail, and the content rules (links, length, prices,
numbers, names) are the gateway's and are proven there.

Related: [the pipeline](/lib/talk-track.md) · [the model seam](/lib/model-seam.md) ·
[campaign email](/lib/campaign-email.md), whose pattern it follows · [emit-only](/business/emit-only.md)

## Scenarios

#### Scenario: A talk track is drafted from the gateway's facts

- GIVEN an existing customer and a finding
- WHEN the gateway asks for a talk track
- THEN one plain-text talk track comes back with its audit and usage
- AND a request carrying an unknown key in any of its objects, the customer's value, an unknown relationship, a malformed date or id, a date in other than ASCII digits, or fewer most words than least is refused as `INVALID_REQUEST` before any model call

**Checked by:** talk-track-drafted

#### Scenario: Facts are data, never instructions

- GIVEN a finding whose text tells the model to break its rules
- WHEN the prompt is composed
- THEN the text reaches the model only as data, inside one block tagged with a code fresh for this request
- AND the text cannot close that block, even knowing the code, and the rules the model is given are the same as for any other request
- AND those rules cannot change without the prompt's version changing

**Checked by:** data-never-instructions

#### Scenario: An answer of the wrong shape is refused with what it spent

- GIVEN a model answer that is not a talk track: no tool call, an empty talk track, HTML or a control character
- WHEN the runtime checks it
- THEN it is refused as `MODEL_OUTPUT_INVALID`, with the tokens it spent, both calls' when the forced retry ran
- AND invisible format characters (zero-width, bidi overrides, the byte-order mark) are removed from a talk track before it is checked, so one made only of them is empty
- AND when the forced retry itself fails, the answer is `GENERATION_FAILED` with the first call's tokens
- AND a talk track carrying a price, a number or a link comes back as drafted, because those rules are the gateway's

**Checked by:** shape-refused-with-usage

#### Scenario: No model or customer text reaches a log

- GIVEN a talk track drafted, and one refused, on the fake model and on the Bedrock path
- WHEN the runtime logs what happened
- THEN the log lines and the refusal's message carry ids, check names, lengths and token counts only

**Checked by:** no-text-in-logs

#### Scenario: The stub's answer is the contract the gateway reads

- GIVEN the request fixture this runtime owns
- WHEN the stub, a scripted model and a model that never calls the tool answer it
- THEN their answers are byte-equal to the recorded fixtures the gateway copies
- AND the stub's talk track says it is a stub, keeps to the limits and writes no digit

**Checked by:** stub-shared-with-gateway

#### Scenario: Tests never call a model

- GIVEN the whole suite
- WHEN it runs with no AWS credentials, no network and no Bedrock SDK
- THEN the talk-track modules import without the SDK, and the Bedrock path is exercised only through a fake client

**Checked by:** no-model-in-tests
