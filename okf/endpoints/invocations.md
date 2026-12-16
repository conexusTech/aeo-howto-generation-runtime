---
type: API Route
title: POST /invocations
description: The single generation surface. A template plus one shop's runtime context in; a draft article, a similarity measurement and an audit record out.
resource: POST /invocations
tags: [agentcore, http, generation]
timestamp: 2026-09-03
---

# POST /invocations

Seven tasks. `task` absent or `"article"`: one article, generated or regenerated,
described below. `task: "section_copy"`: copy for one section of an
organization's site; its request, response and rules are in
[section copy](/lib/section-copy.md). `task: "campaign_email"`: one campaign
email for Meriwether CRM; see [campaign email](/lib/campaign-email.md).
`task: "talk_track"`: a rep's talk track for one customer, for Meriwether CRM;
see [talk track](/lib/talk-track.md). `task: "customer_message"`: one text or
email to a customer, from the gateway's context pack, for Meriwether CRM; see
[customer message](/lib/customer-message.md). `task: "review_reply"`: one public
reply to a Google review, for Meriwether CRM; see [review reply](/lib/review-reply.md).
`task: "design"`: the designs one ask for a Meriwether site needs; see
[design](/lib/design.md).

One article, generated or regenerated. Called by the gateway,
[aeo-backend](aeo-backend:/service.md), which assembles the request from the
template library and the org runtime-context endpoint.

`X-Amzn-Bedrock-AgentCore-Runtime-Session-Id` is read and logged. It is not used
for anything else: generation is stateless, and two requests carrying the same
session id share nothing.

## Request

| Field | Meaning |
|---|---|
| `operation` | `generate` (default) or `regenerate` |
| `template` | The library template, sent whole — this runtime has no database to look one up in |
| `context` | The gateway's runtime-context payload, verbatim |
| `current_article` | Regeneration only: the article as it stands, human edits included |
| `generated_baseline` | Regeneration only: what generation last produced. **Required** — see [regeneration](/lib/regeneration.md) |
| `edit_policy` | `preserve` or `discard` |
| `corpus` | Published siblings from the same template, cross-tenant, body text only |
| `chrome_blocks` | Boilerplate the caller declares as furniture, removed before shingling |

Unknown fields are **ignored, not rejected**. The gateway's context DTO gains
fields regularly, and a runtime that rejects an unknown key turns every additive
gateway change into an outage in a repo nobody touched. The exceptions are
`campaign_email`, which refuses an unknown top-level key because its contract
was fixed for both halves at once, and `talk_track`, which refuses one in any
object of the request (the customer's value included), `seller.voice_tone`
alone being free-form, and `customer_message`, `review_reply` and `design`, which refuse one in any object.

## Response

Always **HTTP 200**, carrying either a generation result or a typed error.

🔴 **This is deliberate and looks wrong at first glance.** AgentCore reports a
non-2xx as an invocation failure and frequently discards the body on the way
back, so a 400 with a precise explanation reaches the gateway as "it broke". The
gateway branches on `error_code` instead, and the distinction between a refusal
it should surface to an operator and a fault it should retry survives the trip.

| `error_code` | Means |
|---|---|
| `INVALID_REQUEST` | The body did not parse, named an unknown `task`, or failed validation; or (`design`) its composed prompt is over 600,000 characters. Detail is echoed — it describes the caller's own payload |
| `EMPTY_ARTICLE` | The model produced no usable sections. Retrying is the gateway's decision |
| `BASELINE_REQUIRED` | A regeneration, or a section draft with `current_fields`, arrived without `generated_baseline` |
| `INVALID_EDIT_POLICY` | `edit_policy` was neither `preserve` nor `discard` |
| `MODEL_OUTPUT_INVALID` | `campaign_email`, `talk_track`, `customer_message`, `review_reply` and `design` only: the model's answer failed a shape check (an empty part, a subject on more than one line, an HTML tag, a control character, a review reply over 4,000 characters or 4,096 UTF-8 bytes), or the model never called the emit tool. The message names the check and never quotes the model. The answer also carries `usage`, the tokens the attempt spent (both calls when the forced retry ran). A `design`'s also carries `cause`, the check's name alone (`invalid_part`, `truncated`, `no_tool_call`, or a scope check such as `unknown_part`), for the gateway to branch on |
| `NEW_SECTIONS_UNAVAILABLE` | `design` only: the ask needs a new section and `can_add_sections` is false. With no `usage` when the ask said so plainly and no model was called; with the plan's `usage` when the plan chose one |
| `TIMED_OUT` | `design` only: the draft reached its deadline, a margin inside the gateway's timeout; every call was stopped. Always carries `usage`, every call's so far; a call stopped mid-answer has its output estimated from what it streamed, and `usage.estimated` is then true (a lower bound) |
| `GENERATION_FAILED` | Anything unexpected. **The message is deliberately uninformative** — the gateway relays this body onward and a failure can carry fragments of tenant-authored context. The traceback stays in the runtime logs |

An error is `{error_code, message}`. `MODEL_OUTPUT_INVALID` adds a third key,
`usage` (the same `TokenUsage` shape as a success's), and so does
`GENERATION_FAILED` from `campaign_email`, `talk_track`, `customer_message`, `review_reply` or `design` when a
billed call ended with no answer (the forced retry raised, or, for `design`, any of its calls failed: the usage is every call's so far); `NEW_SECTIONS_UNAVAILABLE` carries the plan's `usage` when the plan was called; a `design`'s `MODEL_OUTPUT_INVALID` adds `cause` too; every other error answer is those two keys
and nothing else.

A success carries `title`, `sections`, `slots`, `similarity`, `regeneration`
(regeneration only), `audit` and `usage`.

## Section copy, in brief

Request: `task`, `subject` (`section` / `entry`; `section` when absent),
`template` (`key`, `name`, `fields[]` of `name`, `max_length`,
`kind` text / rich_text / list, `item_fields[]`, `required`, `source` generated /
brand, `generated` when absent, and for a list `min_items` (≥ 0) and `max_items`
(≥ 1), each absent when the template sets none; an item field has the same parts, and may itself
be a `list` with its own `item_fields`, one level only, and that list alone may carry `same_count_as`, the name
of another top-level list whose item count it must equal in every item (a
comparison row's cells, one per column); `variant`, the section's variant
name, absent for an entry and from an older gateway; `links[]` of
`field`, `href`, `target` or null, `item` 0-based or absent; empty when absent),
`page` (`title`, `page_type`, `address`, `other_sections_text[]`),
`questions[]` (`id`, `text`, `verdict` lost / missing / earned / unmeasured,
`competitors[]`, `top_cited_host`), `places` (`stores[]` of `name`, `city`,
`region`, `main` — every live store, the main one first, at most 50 — and
`store`, the one this section or entry is about, or null, and `each_store_page`,
true for a section drawn on every store's own page; empty when absent),
`context`, `prices` (`allowed`, `list[]` of
`item`, `price`; off when absent), `brand` (the organization's brand record:
fact name to a string, number or list of them, keys in a stable sorted order;
empty when absent or null), `current_fields`, `generated_baseline`,
`edit_policy`, `rejected[]` (`reason`, `at`; newest first, at most three shown;
empty when absent), `avoid_terms[]` (another business's details from the site's
template, never to be written: at most 80, each 1 to 255 characters, refused
over either; empty when absent), `corpus[]` (`draft_id`, `organization_id`, `text`). For an
entry, `template` is the collection's entry schema and `page` the entry's own.

A list field's value in `fields` is a list of items, each a name to a string or,
for a list inside the item, a list of name-to-string items.

Response: `task`, `fields`, `field_notes` (`inputs_used` per field), `refused`
(field to reason), `preserved_fields`, `discarded_fields`, `edit_policy`,
`similarity` (`score`, `nearest_draft_id`, `nearest_organization_id`,
`compared_count`, `duration_ms`), `audit` (`template_key`, `template_name`,
`question_ids`, `context_version`, `organization_id`, `model_id`,
`build_version`, `inputs_used`, `voice_tells`) and `usage`. `voice_tells` is the
draft's list of notes: voice tells, then `claim:<family> (<field>)` and
`disagreement:<line>` (see [section copy](/lib/section-copy.md)). Notes never
remove a field.

## Campaign email, in brief

Request: `task`, `request_id`, `organization_id`, `lane` (`R` / `T`),
`workflow` (`new_prospect` / `existing_customer`), `step` (`first`,
`not_opened`, `opened_no_click`, `follow_up`, `clicked`, `last`; or
`customer_email` for `existing_customer`), `limits` (`subject_max_chars`,
`body_min_words`, `body_max_words`) and `context` (`seller`, `finding` or null,
`record`, `local_proof`, `sequence`, `cta`, `instructions`, `note`). An unknown
top-level key is refused.

Response: `task`, `subject` (one line), `body` (plain text, paragraphs separated
by a blank line, no signature, footer, unsubscribe wording or postal address),
`audit` (`model_id`, `prompt_version`, `build_version`, `organization_id`) and
`usage`. The runtime checks shape only; every content rule is the gateway's.
See [campaign email](/lib/campaign-email.md).

## Talk track, in brief

Request: `task`, `request_id`, `organization_id`, `limits` (`min_words`,
`max_words`, 1–1000) and `context` (`seller`, `rep`, `customer` with its
`relationship` and `last_sale_at`, `finding`, `instructions`). Never the
customer's value. An unknown key in any object is refused; only
`seller.voice_tone` is free-form.

Response: `task`, `talk_track` (plain text, paragraphs separated by a blank
line), `audit` (`model_id`, `prompt_version` `talk-track-1`, `build_version`,
`organization_id`) and `usage`. The runtime checks shape only; every content
rule is the gateway's. This runtime owns the contract, and the gateway mirrors
`tests/fixtures/talk-track.*.json`. See [talk track](/lib/talk-track.md).

## Customer message, in brief

Request: `task`, `request_id`, `organization_id`, `channel` (`sms` / `email`),
`tone` (`formal` / `neutral` / `casual`), `segment_limit` (1–10, required for
`sms`, absent or null for `email`) and `pack` (required, the gateway's
`packFacts`: up to twelve distinct sections of 1–60 `{field, value, source}`
facts, at most 32,768 bytes as compact UTF-8 JSON; a person's note is its
`note` section, the business's writing brief its `brief` section and its
knowledge on file its `knowledge` section). An unknown key in any object is
refused, a top-level `note` and a fact's `cite` included.

Response: `task`, `subject` (one line for an email, null for a text), `body`
(plain text, paragraphs separated by a blank line), `audit` (`model_id`,
`prompt_version` `customer-message-4`, `build_version`, `organization_id`) and
`usage`. The runtime checks shape only; every content rule is the gateway's.
This runtime owns the contract, and the gateway mirrors
`tests/fixtures/customer-message.*.json`. See [customer message](/lib/customer-message.md).

## Review reply, in brief

Request: `task`, `request_id`, `organization_id`, `stars` (1–5), `review_text`
(0–4,096 characters; empty is a star-only rating), `reviewer_first_name`
(or null), `business_name`, `location_name`, `services` (the matched order's
authorised jobs, at most five; empty when unmatched), `tone` (`formal` /
`neutral` / `casual`) and `voice` (at most twelve `{field, value, source}`,
source `brief` or `onboarding_profile`). Every key is required; an unknown key
in any object is refused.

Response: `task`, `body` (plain text, at most 4,000 characters and 4,096 UTF-8 bytes), `audit`
(`model_id`, `prompt_version` `review-reply-1`, `build_version`,
`organization_id`) and `usage`. The runtime checks shape only; every content
rule is the gateway's. This runtime owns the contract, and the gateway mirrors
`tests/fixtures/review-reply.*.json`. See [review reply](/lib/review-reply.md).
