---
type: Service Module
title: Design
description: The seventh task on POST /invocations. The designs one plain-words ask for a Meriwether site needs (layout, header, footer, a section, a new Custom code section), drafted against the design rules and worked examples the gateway sends, with the ask and every site value as one nonce-tagged data block, checked here for shape and scope only, every design rule left to the gateway's check.
resource: app/howto_generation/design.py
tags: [meriwether-sites, design, prompt-injection, shape-checks, streaming]
timestamp: 2026-12-12
---

# Design

`task: "design"` on [POST /invocations](/endpoints/invocations.md): the runtime
half of design drafting (Phase MS-4, `design-drafting`). The gateway
(`design-drafted-on-request`) sends the request, runs its design check on every
part that comes back, redrafts the failing parts once with the check's reasons,
and keeps the draft for review. The pattern is the
[review reply](/lib/review-reply.md)'s (compose, one emit-tool call, shape
checks, audit), except that the call is streamed like an
[article](/lib/generation-pipeline.md)'s.

## The wire contract

This runtime owns it; the gateway mirrors `tests/fixtures/design.*.json` (see
`tests/fixtures/README.md`). Every object refuses an unknown key and every bound
is a refusal, never a cut.

Request:

| Field | Meaning |
|---|---|
| `task` | `"design"` |
| `request_id`, `organization_id` | Ids (letters, digits and `-`, up to 64) |
| `ask` | The super user's words, 1–4,000 characters |
| `rules` | The design rules file, up to 64 KB of UTF-8 |
| `examples` | At most twelve worked examples: `name`, `part`, `template` (a section's type), `about` (up to 32 KB), `html`, `css`, `js` |
| `parts` | At most forty parts in scope: `part` (`layout`, `header`, `footer`, `section`), a section's `section_id` and `template`, `name`, `fields` (at most 60 a level, 500 in all, a list inside a list at most), `enhancers` (a section's are its variant's), `records`, and `current`, **required**: its design now, or the template's generated one |
| `pages` | At most 100 pages, each with its sections in order, for placing a new section |
| `theme` | At most 300 `--mw-` custom properties and their values |
| `media` | At most forty picked media files: `id`, `kind`, `alt`, `name` |
| `previous` | At most 200 check reasons for the last draft: `part`, `file`, `line`, `rule`, `message`. A part is `layout`, `header`, `footer` or a section id; a new section of the waiting draft is `new:<its index in waiting>` |
| `waiting` | The draft being redrafted or revised, in the answer's part shape; every part in scope |

Design files are capped in UTF-8 bytes at the gateway's limits: `html` and
`css` 64 KB, `js` 128 KB. A part in scope is known by `(part, section_id)`,
so a section whose id is `header` is never the header. Nothing in scope (no
part and no page) is refused.

**The whole prompt is capped too.** Every piece above is bounded, but together
they can outgrow the model's context, so a request whose composed prompt is
over 600,000 characters answers `INVALID_REQUEST` before the model is called.

Response: `{task, parts, notes, audit, usage}`. Each part is
`{part, section_id, new_section, html, css, js, description}`: a part in scope by
its `section_id`, or a new Custom code section by `new_section`
`{page_id, position, name}` (position 0 is first). `notes` is at most twenty
lines of model text, each at most 1,000 characters, cut rather than refused.
`parts` is empty only for a **decline**, an ask the rules make impossible (new
pages, forms, outside services), with why in `notes`. `audit` is
`{model_id, prompt_version, build_version, organization_id}`, `prompt_version`
`design-3`.

**New sections go page by page** (design-3), and the contract states both
halves: an answer holding any new section for a page holds every new section
that page should end with (the waiting ones kept, changed or not, and any
added; a waiting one left out is dropped), and a page the answer holds none
for keeps its waiting new sections. The gateway lays a revision's answer over
the waiting draft that way, page by page.

## The prompt

`design_prompt.py`. The cached half is the task's instructions, then the rules
and the worked examples **exactly as the request carries them**: Meriwether's
own files, so instructions, and byte-stable for every request under the same
rules. The instructions, pinned by sha256 under `PROMPT_VERSION`, say: draft
only the parts in scope; a new section is Custom code, placed on a sent page; a
predefined section marks only its type's fields, every required one, and keeps
its records slot and marks every enhancer its variant mounts (one left out is
refused), and never marks a setting as a field (it may read one with
`data-mw-setting` where the rules allow); a field keeps its kind; colours and type from
the theme; picked media only by its id; decline what the rules make impossible;
when revising, change only what the ask says, fix every reason, and give a
page's new sections whole or not at all. The gateway
runs the check; the model cannot run tools or a preview.

**It writes no copy.** Content stays in fields. In a Custom code design, a text
field outside a list that is not `data-mw-required` carries
`data-mw-placeholder`, a hint the site builder shows while the field is empty
(the ask's words for it, or what belongs there; never content); a required one
takes none and starts empty for its owner to write.

The volatile half names the data's nonce. The user turn carries the ask, the
parts, pages, theme, media, previous reasons and waiting draft as one JSON
object between `<data-NONCE>` tags, `<` and `>` escaped
(`plain_text.escaped_json`). 🔴 **The ask is a super user's words and reaches
the model only as data**, like every name, title and alt text the site holds.

## Shape and scope checks

Not cut off at the token budget (`max_tokens` is `MODEL_OUTPUT_INVALID
(truncated)`: a cut-off whole-site draft can parse as a smaller one); the tool
called; parts, or a decline; each part allowlisted to its keys, within the
byte caps, with a description; each one in scope or a new section on a sent
page at a place it has; none twice. A failure is `MODEL_OUTPUT_INVALID (<check>)`
carrying the usage spent. Ids, counts, part kinds, check names and token counts
are logged, never text. 🔴 **Every design rule is the gateway's check.**

## The model call

`BedrockChatModel.draft_design`, on the shared `_stream_tool_call`: streamed,
because a whole-site draft runs to the full `HOWTO_GENERATION_MAX_TOKENS`
(32,000) and the SDK refuses a non-streaming call that could run past ten
minutes; the cached half as the first system block; unforced, then one forced
retry. A billed call that ends with no answer raises `ModelCallFailed` carrying
the usage, answered `GENERATION_FAILED` with it.

## The stub

`stub_design`, served under `HOWTO_GENERATION_USE_STUB_MODEL`: the worked
example whose title and ask share at least two words with the ask, re-keyed to
the part in scope it designs (a Custom code example as a new section last on
the first page when none is in scope), files as sent. Otherwise a minimal
design per part: the layout's slots, the header's menu, the footer's forms slot
and required fields, every field of a section with its records slot and
enhancers (a date field as a `<time>`, an icon as a `<span>`), or a new Custom
code section; the header's menu sits inside its required `header` enhancer.
A page it adds a new section to gets the waiting draft's new sections there
back first, as they are, so it keeps the page-by-page rule.
Every stub draft passed the gateway's check when run by hand (2026-12-12, with
the rules at sha256 `7910b323…` and per-variant enhancers: all 79 drafts, built
from the parts the gateway's own `wirePart` sends for every template of set
2.3.0 in every variant, the header, the footer and the layout, plus a new Custom
code section, one declaring a date, and a revision adding to a page that held a
waiting new section; each checked for its own variant). **It never copies the ask into a design.**

⚠️ **`INVALID_REQUEST` can echo input.** As for every task, the server's
validation message quotes pydantic's detail, about fifty characters of the
caller's own values. The gateway must not log that message or render it as
HTML.
