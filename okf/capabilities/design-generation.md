---
type: Capability
title: A site's designs are drafted from a person's description, marking every field and writing no copy
description: What the runtime does when the gateway asks it to draft designs (task "design") for a site's parts — what a draft must mark, what it may use, what it never writes, and how the worked examples hold.
---

# Design generation

Given a person's description and the parts of a site in scope, the runtime drafts designs for up to six
parts: markup and CSS that mark every field of the part, use only the approved libraries and the site's
media, and write no copy. The gateway checks every draft before it is stored and a person decides what is
published; the gateway owns that half (`aeo-backend`).

**Seeded 2026-12-12** by `design-drafting` (Phase MS-4). The stub's answers are recorded fixtures, checked
with `scripts/record_design_stub_fixtures.py --check`. Six real-model drafts through this runtime with the
stub off, plus one re-proof of the decline, cost $2.56 in all, each cost recorded.

#### Scenario: A draft marks every field and passes the check
- GIVEN a description of a new hero layout for a predefined hero section
- WHEN Meriwether drafts the design
- THEN the draft marks every required field of the hero, uses only the approved libraries and the site's media, and passes the check

**Checked by:** draft-marks-every-field

#### Scenario: A draft respects reduced motion
- GIVEN any drafted design with motion
- WHEN it runs for a visitor who asked for reduced motion
- THEN it shows a still form

**Checked by:** reduced-motion-still

#### Scenario: A draft writes no copy
- GIVEN a description of a new Custom code section with a headline and no text from the person
- WHEN Meriwether drafts it
- THEN the headline field starts empty, with no text the person did not give, and an optional field carries only a hint the site builder shows while it is empty

**Checked by:** draft-writes-no-copy

#### Scenario: The rules hold on every worked example
- GIVEN the rules and every worked example they ship with
- WHEN each example is drafted from its description
- THEN every result passes the check with every field connected

**Checked by:** worked-examples-hold

#### Scenario: A design that fails its shape check says so
- GIVEN the model's answer for a part fails its shape check, with a value the model wrote in the failing field
- WHEN the runtime refuses the draft
- THEN the refusal names its cause (the check's name, such as `invalid_part`, `truncated`, `no_tool_call` or a scope check like `unknown_part`) as a field of its own, and the runtime's log names the failing field, never the model's text

**Checked by:** shape-failure-says-what-failed

#### Scenario: A large design ask always leaves the model room to answer
- GIVEN a design ask large enough that the model could spend its whole allowance thinking
- WHEN Meriwether drafts the plan and each part, a retried call included
- THEN every call bounds the model's thinking at medium effort and keeps the full design allowance, never a smaller one, so the answer has room to be written

**Checked by:** design-answer-has-room

#### Scenario: A plan that comes back with no part and no reason is asked again once, inside the same draft, before the person sees "couldn't be made"
- GIVEN the model's plan chooses no part and gives no reason, and enough of the draft's deadline is left for another plan and its parts
- WHEN Meriwether drafts the design
- THEN the plan is asked once more in the same draft, told that its last answer chose no part and gave no reason and to choose at least one part or say why in notes, under the same deadline, and both plan calls are counted in the draft's usage
- AND a second plan with no part and no reason fails as `no_parts`, a plan with no part and a reason stays a decline and is not asked again, no other failure is asked again, and with too little of the deadline left, or a re-ask over the prompt cap, the plan is not asked again

**Checked by:** design-plan-reasks-once

#### Scenario: A drafted section's button can open a page of the site, so it is never a dead label
- GIVEN a site whose live pages the gateway lists with their titles and addresses, and an ask for a new Custom code section with a button
- WHEN Meriwether drafts it
- THEN the button's link may come back set to one of those pages' addresses, exactly as listed, and is kept
- AND a link to anything else (an address not listed, a listed one written differently, another site, a phone number) is dropped and its field starts empty, as is every text the ask did not give
- AND the list reaches the model only as data, in the part's own call, and with no list a drafted link is dropped as before

**Checked by:** design-content-may-hold-links
