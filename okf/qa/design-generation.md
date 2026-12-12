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

- Every optional text field carries `data-mw-placeholder` and every required one starts empty (decided at review: a required Custom code field starts empty rather than as a placeholder); no field holds text the person did not give.

### Check: worked-examples-hold

**Requirement:** The rules hold on every worked example
**Surface:** the five worked examples, drafted from their descriptions through the gateway
**Automated:** `tests/test_design_examples.py::TestEachWorkedExampleFromItsOwnAsk`, `tests/test_design_fixtures.py`, `scripts/record_design_stub_fixtures.py --check` (the recordings), and the gateway's `aeo-backend/src/backend/sites/designs/rules/examples.spec.ts`; + Manual (real model: six drafts with the stub off, 2026-12-12)

**Do**

Draft each worked example from its description alone.

**Expect**

- Every result passes the check, and every field of the part it changes is still connected.
