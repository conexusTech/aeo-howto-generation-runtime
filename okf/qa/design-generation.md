---
type: QA Checklist
title: QA — Design generation
description: One check per requirement in the design-generation capability, with what proves it.
---

# QA — Design generation

Covers [design-generation](/capabilities/design-generation.md) (`design-drafting`). Written at plan time, 2026-12-11. Each check is run through the gateway, whose check judges the result; the stub runs locally, the real model only with a drafting budget.

---

### Check: draft-marks-every-field

**Requirement:** A draft marks every field and passes the check
**Surface:** runtime task `design` through the gateway's `POST …/site/design-drafts`
**Automated:** `tests/test_design_examples.py::TestQaOnTheStub::test_draft_marks_every_field_for_a_predefined_hero`; + Manual (real model: proofs 1 and 2, 2026-12-12, each drafting a hero that the gateway's check passed)

**Do**

Ask for "a hero with the photo full-bleed and the headline over it" for a predefined hero.

**Expect**

- One part, marking eyebrow, headline, body, image and the call to action's link.
- Only approved libraries and the site's media; the gateway's check passes it.

### Check: reduced-motion-still

**Requirement:** A draft respects reduced motion
**Surface:** browser with reduced motion emulated; a drafted design with motion, accepted and previewed
**Automated:** Manual (WebKit with `reducedMotion: 'reduce'` on local Bramblewood, 2026-12-12: 0 running animations, 1 without it)

**Do**

Preview the worked example "the product turns in 3D as you scroll" with reduced motion on.

**Expect**

- The model shows its still pose; `document.getAnimations().length` is 0 after load; scrolling moves nothing.

### Check: draft-writes-no-copy

**Requirement:** A draft writes no copy
**Surface:** runtime task `design`; a new Custom code section asked for with no text from the person
**Automated:** `tests/test_design_examples.py::TestQaOnTheStub::test_draft_writes_no_copy`

**Do**

Ask for "a timeline of our history with photos".

**Expect**

- Every optional text field carries `data-mw-placeholder` and every required one starts empty; no field holds text the person did not give.

### Check: worked-examples-hold

**Requirement:** The rules hold on every worked example
**Surface:** the five worked examples, drafted from their descriptions through the gateway
**Automated:** `tests/test_design_examples.py::TestEachWorkedExampleFromItsOwnAsk`, `tests/test_design_fixtures.py`, `scripts/record_design_stub_fixtures.py --check` (the recordings), and the gateway's `aeo-backend/src/backend/sites/designs/rules/examples.spec.ts`; + Manual (real model: six drafts with the stub off, 2026-12-12)

**Do**

Draft each worked example from its description alone.

**Expect**

- Every result passes the check, and every field of the part it changes is still connected.

### Check: shape-failure-says-what-failed

**Requirement:** A design that fails its shape check says so
**Surface:** runtime task `design`; a refusal `MODEL_OUTPUT_INVALID` and the runtime's log line for it
**Automated:** `tests/test_design.py::TestNothingTenantIsLogged::test_a_shape_failure_logs_the_failing_field_never_the_models_value`, `tests/test_design.py::TestNothingTenantIsLogged::test_a_content_key_is_logged_as_a_star`, `tests/test_design.py::TestNothingTenantIsLogged::test_a_failure_with_no_location_logs_none`, every refusal through `tests/test_design.py::_refusal` (the cause), and `tests/test_design_fixtures.py::test_the_refusal_carries_its_usage` (the recorded body)

**Do**

Draft with a plan whose part names a part kind the contract does not have, written as a recognisable string; then with a cut-off plan; then with a plan that never calls the emit tool.

**Expect**

- Each answer is `MODEL_OUTPUT_INVALID` with `cause` `invalid_part`, `truncated` and `no_tool_call` in turn.
- The log line for the first ends `invalid_part at=part)`, and the recognisable string appears nowhere in the log; a content key the model wrote is logged as `*`.

### Check: design-answer-has-room

**Requirement:** A large design ask always leaves the model room to answer
**Surface:** runtime task `design`; the request each plan and part call sends to the model
**Automated:** `tests/test_design_examples.py::TestTheBedrockPath::test_every_design_call_bounds_its_thinking_by_effort_and_keeps_its_whole_budget`

**Do**

Draft a plan whose first answer is prose, so it is retried with the tool forced, then draft one part; read the three requests sent.

**Expect**

- Every request carries `output_config.effort` `medium` and adaptive thinking.
- Every request's `max_tokens` is the full design allowance (64000), not cut to make room.
- A request at the default effort, one without the bound on the retry, or a smaller allowance fails the check.

### Check: design-plan-reasks-once

**Requirement:** A plan that comes back with no part and no reason is asked again once, inside the same draft, before the person sees "couldn't be made"
**Surface:** runtime task `design`; the plan calls a draft makes, the re-asked plan's prompt, and the answer's usage and audit
**Automated:** `tests/test_design.py::TestAPlanWithNoPartAndNoReasonIsAskedAgainOnce::test_a_plan_with_no_part_and_no_reason_is_asked_again_and_the_draft_is_made`, `tests/test_design.py::TestAPlanWithNoPartAndNoReasonIsAskedAgainOnce::test_the_re_ask_says_the_last_answer_chose_no_part_and_gave_no_reason`, `tests/test_design.py::TestAPlanWithNoPartAndNoReasonIsAskedAgainOnce::test_a_second_plan_with_no_part_and_no_reason_fails_as_before`, `tests/test_design.py::TestAPlanWithNoPartAndNoReasonIsAskedAgainOnce::test_no_part_with_a_reason_is_a_decline_and_is_not_asked_again`, `tests/test_design.py::TestAPlanWithNoPartAndNoReasonIsAskedAgainOnce::test_no_other_failure_is_asked_again`, `tests/test_design.py::TestAPlanWithNoPartAndNoReasonIsAskedAgainOnce::test_with_too_little_of_the_deadline_left_it_is_not_asked_again`, `tests/test_design.py::TestAPlanWithNoPartAndNoReasonIsAskedAgainOnce::test_the_re_ask_is_given_the_drafts_deadline_and_stop`, `tests/test_design.py::TestAPlanWithNoPartAndNoReasonIsAskedAgainOnce::test_a_re_ask_past_the_deadline_is_stopped_and_both_plans_are_billed`, `tests/test_design.py::TestAPlanWithNoPartAndNoReasonIsAskedAgainOnce::test_a_re_ask_over_the_prompt_cap_is_not_sent_and_the_first_plan_answers`

**Do**

Draft with a plan that comes back with an empty list of parts and no notes, then with parts; then with a plan whose parts are not a list, then with parts; then with two empty plans; then with an empty plan carrying a note; then with an empty plan after which less than twice what it took is left of the deadline; then with an empty plan whose re-ask outlasts the deadline; then with an empty plan whose re-ask prompt would be over the prompt cap.

**Expect**

- The first two drafts are made, each after exactly two plan calls, and the usage and the audit count both plan calls and the part's.
- The second plan call's prompt says, outside the data, "Your last answer chose no part and gave no reason. This time, choose at least one part, or say why in notes."; the first's does not.
- Two empty plans fail `MODEL_OUTPUT_INVALID` with cause `no_parts` and the usage of both calls; no part is called.
- The empty plan with a note is a decline after one plan call; a truncated plan, one with no tool call, no direction or a part out of shape fails after one plan call.
- The empty plan with too little of the deadline left fails `no_parts` after one plan call; with exactly enough left it is asked again.
- The re-ask that outlasts the deadline is stopped: `TIMED_OUT` with the usage of both plan calls, and no part is called.
- The re-ask over the prompt cap is never sent: the first plan's `no_parts` is the answer, after one plan call.
- A re-ask on a decline, a second re-ask, a re-ask that ignores the deadline, one whose usage is dropped, one that outlasts the deadline without answering `TIMED_OUT`, or one sent over the prompt cap fails the check.

---

### Check: design-content-may-hold-links

**Requirement:** A drafted section's button can open a page of the site, so it is never a dead label
**Surface:** runtime task `design`; a new Custom code section with a link field
**Automated:** `tests/test_design.py::TestSiteLinksInTheContract`, `tests/test_design.py::TestSiteLinksInThePrompt`, `tests/test_design.py::TestALinkToAPageOfTheSite`, `tests/test_design_fixtures.py::test_a_new_section_carries_its_initial_content`

**Do**

Draft a new section, asked "Add a section inviting people to get in touch.", with `site_links` Contact us `/contact` and Services `/services/drains`, its content holding `cta` `/contact`, `ctaLabel` "Book now" and `title` "get in touch"; then a list entry linking `/services/drains` and one linking `/nowhere`; then `cta` as `/nowhere`, `/contact/`, `/Contact`, `/contact?x=1`, ` /contact`, `https://evil.example/contact` and `tel:+15550100`; then `cta` `/contact` with no `site_links`; then `cta` `/about` and `book` `https://calendly.com/ridgeline/about` with `/about` listed nowhere, once with a waiting draft of the section holding both and once with an ask typing both; then `book` alone from a waiting draft with no `site_links`. Read the plan's and the part's data, with a title holding `</data>`, and the part rules. Send 100 links at every cap, then 101, a 301-character title, a 501-character path, an https address, `//evil.example`, a backslash path, a path with a space, `contact`, an empty path, a phone link, an unknown key and a link with no title.

**Expect**

- `/contact` and the entry's `/services/drains` are kept; "Book now" and every other link value are dropped, with the note counting each emptied field; with no `site_links`, `/contact` is dropped as before.
- `/about` is dropped whether the waiting draft or the ask holds it; the Calendly address is kept from either, with or without `site_links`.
- The plan's and the part's data carry `site_links` exactly as sent; without them neither has such a key; a hostile title stays inside the data block, which holds no `<`.
- The part rules say a link field may take a page's path from `site_links`, exactly, and nothing else, and still leave out dates and icons; neither guard forbids a page from `site_links` and both still refuse any other address; the plan says an ask naming which of those pages a new section's link opens is planned, and a link to one of those pages is never a reason to decline, and the plan's impossible list names only addresses that are not in `site_links`; `PROMPT_VERSION` is `design-5` and both system texts match the digests pinned under it.
- 100 links at the caps parse; every other send is `INVALID_REQUEST`.
- A page address kept because the ask or the waiting draft holds it, an outside link from either dropped, a link kept that is not listed, a listed one dropped, no `site_links` in the plan's data when sent, a guard forbidding a page from `site_links`, or a changed rules text under an unchanged version, fails the check.

