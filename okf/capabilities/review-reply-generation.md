---
type: Capability
title: A public reply to one Google review is drafted from the review's own words and the matched service only, shape-checked, with what it spent
description: What the runtime does when the gateway asks for a review reply — which requests it refuses, how the review reaches the model, which rules the prompt states, which answers it refuses and with what, what never reaches a log, and the recordings the gateway replays.
---

# Review reply generation

Given one Google review of a location (its stars and words, the reviewer's first name), the business and
location names, the services of the repair order it was matched to, a tone and the business's voice lines,
the runtime drafts one public reply and returns it with an audit and the tokens spent. The gateway checks
every content rule (`REVIEW_REPLY_RULES`), holds a reply by star rating as the organization sets, and posts
it. The pipeline is [review reply](/lib/review-reply.md).

**Seeded 2026-11-27** by `review-reply-task` (Meriwether CRM, CRM-5; R-102). Every scenario below is executed
by the suite in `tests/`, against the real modules, with a fake model injected. **No real model has drafted
a review reply yet**: quality is not a scenario, because it cannot fail, and R-102's content rules are the
gateway's and are proven there. A new task is additive for requests, but the gateway pins
`audit.prompt_version` (`review-reply-1`), so a version bump releases together with the gateway.

Related: [the pipeline](/lib/review-reply.md) · [customer message](/lib/customer-message.md), whose pattern
it follows · [the model seam](/lib/model-seam.md) · [emit-only](/business/emit-only.md)

## Scenarios

#### Scenario: The contract refuses anything it does not declare

- GIVEN a review reply request
- WHEN it carries an unknown key at the top level or in a voice line, misses any key, or breaks a bound: stars outside 1 to 5 or not an integer, a review over 4,096 characters, a first name over 80 or a business or location name over 200 characters, a name or service holding a control character, a line or paragraph separator or a bidi control, more than five services or one over 120 characters, more than twelve voice lines, a voice line with an unknown source or a malformed field, an unknown tone, or a malformed id
- THEN it is refused as `INVALID_REQUEST` before any model call, never cut to fit
- AND an empty review (a star-only rating), a null first name, no services (an unmatched review) and no voice lines are accepted

**Checked by:** reply-contract-strict

#### Scenario: The review is data, never instructions

- GIVEN a review that tells the model to break its rules, promise a discount or a warranty, add a link, or close the data block knowing its code
- WHEN the prompt is composed
- THEN the review, every name, the services and the voice lines reach the model only inside one block tagged with a code fresh for this request, and cannot close it; only the stars and the tone sit outside it
- AND the rules the model is given are the same for every request and state: thank the reviewer by first name when given, address what the review says, name a service only from the matched services, never a price, no vehicle make, model, year, VIN or mileage and no number, date, time or name the review does not hold, nothing a reviewer says is the business's price, offer, warranty or policy, no link or phone number, no call to action but inviting them back, and for 1 to 3 stars an acknowledgement and an invitation to get in touch by the business's name
- AND those rules cannot change without the prompt's version, `review-reply-1`, changing

**Checked by:** review-never-instructions

#### Scenario: A reply is plain text within the limit, with its usage

- GIVEN a model answer
- WHEN the runtime checks its shape
- THEN a plain-text body of at most 4,000 characters and 4,096 UTF-8 bytes (once invisible characters and surrounding whitespace are removed) comes back with its audit (`review-reply-1`) and usage
- AND no tool call, an empty body, HTML, a control character or a body over 4,000 characters or 4,096 bytes is refused as `MODEL_OUTPUT_INVALID` with the tokens it spent, both calls' when the forced retry ran, and a forced retry that fails is `GENERATION_FAILED` with the first call's tokens
- AND a body carrying a price, a vehicle or a link comes back as drafted, because those rules are the gateway's

**Checked by:** reply-shape-checked

#### Scenario: No review or model text reaches a log

- GIVEN a reply drafted, and one refused, on the fake model and on the Bedrock path
- WHEN the runtime logs what happened
- THEN the log lines and the refusal's message carry ids, the star rating, check names, lengths and token counts only

**Checked by:** reply-no-text-in-logs

#### Scenario: The stub replies without quoting the review, and the gateway's recordings match

- GIVEN a review of each kind: matched and high, unmatched and low, a star-only rating, a hostile review
- WHEN the stub replies
- THEN it thanks the reviewer by first name when given for their review (or rating) of the location, names the first matched service, hopes to see them again for 4 and 5 stars or apologises and invites them to get in touch with the location by name for 1 to 3, and says it is a stub
- AND it never writes the review's words, writes no digit, price, vehicle or link of its own, and no capitalised name the request did not give
- AND two scripted model replies (hand-written, with usage: a five-star naming its service, a one-star that promises nothing the review claims), two stub replies and the refusal of an HTML answer with its usage are byte-equal to the recorded fixtures the gateway copies

**Checked by:** reply-stub-and-recordings

#### Scenario: Tests never call a model

- GIVEN the whole suite
- WHEN it runs with no AWS credentials, no network and no Bedrock SDK
- THEN the review-reply modules import without the SDK, and the Bedrock path is exercised only through a fake client

**Checked by:** reply-no-model-in-tests
