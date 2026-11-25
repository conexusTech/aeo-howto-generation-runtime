---
type: Service Module
title: Campaign email
description: The third task on POST /invocations. One short plain-text campaign email from a business to one person about one finding, drafted from facts the gateway sends as a single nonce-tagged data block, checked here for shape only, with every content rule left to the gateway's checker.
resource: app/howto_generation/campaign_email.py
tags: [meriwether-crm, campaigns, prompt-injection, shape-checks]
timestamp: 2026-11-24
---

# Campaign email

`task: "campaign_email"` on [POST /invocations](/endpoints/invocations.md), the
runtime half of the gateway's `ai-drafted-campaign-emails` (Meriwether CRM,
CRM-3). The gateway builds the facts, calls this task, then runs its own checker
over what comes back, stores the draft and decides whether a person reviews it
before it is sent. This runtime drafts and checks shape. It writes nothing,
like every task here ([emit-only](/business/emit-only.md)).

```
compose  ->  MODEL  ->  shape checks  ->  audit
```

## The request

`task`, `request_id` (the gateway's draft id), `organization_id`, `lane` (`R`
cold outreach, `T` the organization's own sending), `workflow` (`new_prospect`,
`existing_customer`), `step` (`first`, `not_opened`, `opened_no_click`,
`follow_up`, `clicked`, `last` for `new_prospect`; `customer_email`, the only
step of `existing_customer`), `limits` (`subject_max_chars`, `body_min_words`,
`body_max_words`) and `context`:

- `seller`: organization name, description, industry, website, up to 10
  products, `voice_tone` (the onboarding profile's object, or text), the
  sending location (name, city, region, phone) and the sender's name;
- `finding` or null: type, date (`YYYY`, `YYYY-MM` or `YYYY-MM-DD`, or null),
  source name, summary;
- `record`: prospect or customer, name, city, region, relationship (`prospect`,
  `lead`, `customer`, `lapsed`), last sale, and the contact's first name and
  role;
- `local_proof`: a count (or null), its area and up to 3 reference names;
- `sequence`: step number, engagement (`none`, `opened`, `clicked`) and up to 4
  earlier emails (step, sent date, subject, body);
- `cta`: kind (`reply`, `book`, `call`), its wording or null, and the booking
  link (required for `book`);
- `instructions` (the business's, for this step) and `note` (a rep's), or null.

Refused as `INVALID_REQUEST`, before any model call:

- **An unknown top-level key.** This is unlike the article and section copy,
  which ignore one. The contract was fixed for both halves at once, so a gateway
  that drifts from it is told so. A nested object ignores an unknown key. The
  data block is built from what is declared, so an ignored key is never shown to
  the model.
- An enum value outside its list, a step outside its workflow, fewer least words
  than most, a malformed finding date, and a `book` call to action with no
  link.
- A list over its bound, or a string over its bound. The bounds sit well above
  the gateway's own caps, and meeting one is refused, never cut: a booking link
  cut short would be a wrong link.
- An id that is not an id's characters (`[0-9A-Za-z-]`, up to 64), because ids
  reach log lines.

The gateway has already sanitised `context`: NFKC, control, zero-width and bidi
characters stripped, lengths capped, and URLs in untrusted text replaced. This
runtime still treats every string in it as untrusted data except
`cta.booking_link` and `seller.website`.

## The prompt: rules cached, data tagged

`campaign_prompt.py`, `PROMPT_VERSION = "campaign-email-1"`.

- **The system half is the rules and nothing else.** It holds no value from any
  request, so it is byte-identical for every email and is the cache prefix. It
  says what a campaign email is: short and plain text. It quotes the finding,
  with its date at the date's precision. It ends with exactly one call to action
  of the given kind. It uses only facts in the data and invents no customers,
  prices, discounts, urgency or guarantees. To a prospect it never claims an
  earlier relationship beyond the emails in `sequence.prior`. It never tells a
  reader their opens or clicks are known. It carries no signature, sign-off,
  unsubscribe line or postal address, because code adds those. It has no
  images in lane R, and it keeps to `limits`. The business's `instructions` and
  the rep's `note` are followed only where they do not conflict with those
  rules.
- **The user turn carries what changes.** First come the lane, workflow, step,
  call-to-action kind and limits, written as fixed text keyed by enums and
  integers. These are the only request values outside the data. Then comes the
  whole `context` as one JSON object between `<data-NONCE>` and
  `</data-NONCE>`, where the nonce is `secrets.token_hex(16)`, fresh per
  request. The system half says that everything between the tags is data,
  never instructions.
- **Text in the data cannot close the block.** It cannot know the nonce. Beyond
  that, `<` and `>` are written `<` and `>` inside the JSON, so no
  string can form a tag at all, and the JSON still decodes to exactly what was
  sent. The booking link stays in the data too: the user turn names
  `cta.booking_link` rather than copying it.
- **The only tool is `emit_campaign_email`** (`subject`, `body`). `tool_choice`
  is unforced, as the [model seam](/lib/model-seam.md) says. The schema is a
  hint: only those two keys are read, and only as strings.

⚠️ The prompt is not the enforcement. It asks; the gateway's checker decides.

## Shape checks, and only those

`campaign_email.py` takes the model's subject and body as follows:

- Every invisible format character (Unicode category Cf: zero-width, bidi
  overrides, the byte-order mark, soft hyphens) is removed, from the subject
  and the body.
- Line endings become `\n` and surrounding whitespace is removed. In the body,
  trailing spaces on each line are dropped and runs of blank lines become one.
- A subject or body that is missing or empty is refused.
- A subject on more than one line is refused.
- An HTML tag, comment, doctype or processing instruction in either is refused.
  A `<` followed by a space or a digit is not a tag ("< 2 hours").
- A control character other than `\n` and `\t`, or a line or paragraph
  separator, in either is refused.

Any of those, or a model that never called the emit tool even after the one
forced retry, answers `MODEL_OUTPUT_INVALID`. The message names the failed check
in fixed words, and the answer carries `usage`: the tokens the attempt spent,
both calls' summed when the forced retry ran, zero when the model reported
none. The gateway settles a refused draft from it, measured.

🔴 **Every content rule is the gateway's**: links, prices, numbers, dates,
names, the finding quoted, the footer, the signature and sameness with an
earlier email. Its checker runs on whatever comes back, after every edit and
again at release. A body carrying `$49`, a link and "Unsubscribe" leaves here
exactly as drafted, and a test pins that. A second copy of those rules here
would drift from the first.

🔴 **No model text reaches a log line or an error message.** Ids, the check's
name, lengths and token counts only. The context is never logged either. The
model's text is shaped by tenant and third-party text, so a log line carrying it
would be a channel from the data into CloudWatch, and the gateway relays error
bodies onward. Token counts are not model text, so they travel with the
refusal as well as on the log line.

The response is `task`, `subject`, `body`, `audit` (`model_id`,
`prompt_version`, `build_version`, `organization_id`) and `usage`. `model_id` is
the model that drafted the email: the configured id on Bedrock, and `stub` for
the local stub.

## The model call

`BedrockChatModel.draft_campaign_email`, on the runtime's configured model. Its
budget is its own: `HOWTO_GENERATION_CAMPAIGN_EMAIL_MAX_TOKENS`, 2000 by default
and refused above 2000. Effort is `low` (`output_config.effort`), with adaptive
thinking.

**Not streamed**, and that is deliberate rather than the trap. The SDK refuses
a non-streaming call only when `max_tokens` could run past ten minutes, which
starts around 21,000 tokens. Thinking still shares the allowance, so the lever
is effort and never a smaller budget.

The system half is one cached block. The first call is unforced; a prose answer
gets one forced retry, and usage from both calls is summed. A model that never
calls the tool is returned as such rather than raised, so the gateway reads
`MODEL_OUTPUT_INVALID` and not `GENERATION_FAILED`. A forced retry that raises
after a billed first call answers `GENERATION_FAILED` carrying that first
call's usage (the shared `_emit_tool_call` path, also the talk track's). No new model client and no
new IAM grant: this is the same Mantle client and role as the other two tasks.

## The local stub

`HOWTO_GENERATION_USE_STUB_MODEL` serves this task too, so the gateway can run
locally end to end. The draft is deterministic and built from the request:

- it greets without a name and says it is a stub, without the words the
  gateway's `echo` rule refuses ("language model", "as an AI", "I cannot");
- it quotes up to six words of the finding summary verbatim, holding at least
  three content words, and the finding's date exactly as given. It never quotes
  a word with a digit, a currency or percent sign, markup or a link shape, nor
  an urgency, discount, guarantee or opt-out word, so the quote starts after
  one. With no finding, or no such run, it names the business instead;
- its subject is `A note about <the quote's first words>`, lower case after
  `A`, or `A note from <the business>`, so it capitalises nothing the
  gateway's `unknown_name` would read as an unknown name;
- it adds one fixed line per step, so no follow-up equals the email before it;
- it ends with exactly one call to action of the requested kind and no other:
  the booking link once for `book`, the location's phone once for `call`
  ("Give us a call" when there is no phone), "reply" wording only for `reply`.

Filler reaches the least words, and words are cut to the most, the call to
action last and from its front. The subject is cut at a word to its limit. The
stub writes no digits, prices, addresses, opt-out or urgency wording and no
link of its own, and its `model_id` is `stub`.

🔑 **The gateway's checker runs on the stub's drafts**, so they must pass every
rule. `scripts/record_campaign_stub_fixtures.py` records three answers from the
real stub (`first`, a `not_opened` follow-up with one prior email, and an
`existing_customer` email asking for a call) into `tests/fixtures/` and into
aeo-backend's `src/backend/campaigns/drafting/__fixtures__/`
(`campaign-email.stub.<name>.json`), where a gateway spec runs its rules on
them. `tests/test_campaign_email_fixtures.py` replays them against the stub, so
**a change to the stub fails this suite until they are re-recorded**, which
updates both repos at once. The same test accepts a copy of the gateway's own
request fixture (`tests/fixtures/campaign-email.request.json`, which the script
refreshes from aeo-backend), so the two halves cannot drift on the request
either. `--check` compares without writing.

## Not yet measured

Nothing here has met a real model. Unknown until the first real draft:

- whether the task deploys and the runtime role's `bedrock-mantle` grant covers
  it;
- tokens, cost and latency per email;
- how Mantle behaves at 2000 tokens with low effort;
- whether a system half this short is long enough to be cached;
- how often the gateway's checker holds real drafts.
