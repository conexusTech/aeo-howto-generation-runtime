---
type: Service Module
title: Design
description: The seventh task on POST /invocations. The designs one plain-words ask for a Meriwether site needs (layout, header, footer, a section, a new Custom code section), at most six parts per draft, planned in one call (asked once more when it chooses no part and gives no reason) and drafted in parallel, against the design rules and worked examples the gateway sends, with the ask and every site value as nonce-tagged data, checked here for shape and scope only, every design rule left to the gateway's check.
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
[review reply](/lib/review-reply.md)'s (compose, an emit-tool call, shape
checks, audit), run as one plan call (two when the first chooses no part and
gives no reason) and then up to six part calls at once,
each streamed like an [article](/lib/generation-pipeline.md)'s.

## The wire contract

This runtime owns it; the gateway mirrors `tests/fixtures/design.*.json` (see
`tests/fixtures/README.md`). Contract **design-5** (design-4 plus `site_links`). Every object refuses an
unknown key and every bound is a refusal, never a cut.

Request:

| Field | Meaning |
|---|---|
| `task` | `"design"` |
| `request_id`, `organization_id` | Ids (letters, digits and `-`, up to 64) |
| `scope` | `part` (exactly one part, no page), `page` (exactly one page; every section part on it), `site` |
| `ask` | The super user's words, 1–4,000 characters |
| `rules` | The design rules file, up to 64 KB of UTF-8 |
| `examples` | At most twelve worked examples: `name`, `part`, `template` (a section's type), `about` (up to 32 KB), `html`, `css`, `js` |
| `can_add_sections` | Required. False when the site's template set has no Custom code |
| `parts` | At most **400** parts in scope, each a **summary**: `part` (`layout`, `header`, `footer`, `section`), a section's `section_id`, `template` and `variant` (up to 100 characters), `name`, `fields` (at most 60 a level, 500 in all, a list inside a list at most), `enhancers` (a section's are its variant's), `records`; then **either** `current`, its own design, **or** `start`, the key of the starting design it begins from, or neither (it starts from nothing). All `current` designs together at most **8 MiB** of UTF-8 |
| `starting` | At most **120** starting designs, **once per (template, variant)**: `key` (`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`), `html`, `css`, `js`; all together at most **4 MiB**. Every `start` a part names must be here; a key twice is refused |
| `pages` | At most 100 pages, each with at most 60 sections in order, for placing a new section |
| `theme` | At most 300 `--mw-` custom properties and their values |
| `media` | At most forty picked media files: `id`, `kind`, `alt`, `name` |
| `previous` | At most 200 check reasons for the last draft: `part`, `file`, `line`, `rule`, `message`. A part is `layout`, `header`, `footer`, a section id, or `new:<key>` for a new section of the waiting draft |
| `timeout_seconds` | Optional, 60–900: the gateway's own timeout for this draft. Absent, `HOWTO_GENERATION_DESIGN_TIMEOUT_SECONDS` (900) stands in |
| `site_links` | Optional, at most 100: the site's live pages, `{title, path}`, a title up to 300 characters and a path up to 500 that is a path on the site (`^/(?:[^\s/\\]\S*)?$`, the path half of the gateway's link pattern: never another host or a phone link). Sent into the plan call and every part call, as data, and only when present: the plan plans an ask naming which page a new section's link opens, and neither call's guard forbids a listed page. The only values a new section's link may take (design-5) |
| `waiting` | At most 40 parts: the draft being redrafted or revised, in the answer's part shape; each one in scope, a waiting new section on a page in scope, its key once. Their files together at most **8 MiB** of UTF-8 |

Design files are capped in UTF-8 bytes at the gateway's limits: `html` and
`css` 64 KB, `js` 128 KB. A part in scope is known by `(part, section_id)`,
so a section whose id is `header` is never the header. Nothing in scope (no
part and no page) is refused.

Response: `{task, parts, notes, audit, usage}`. At most **6** parts, each
`{part, section_id, new_section, html, css, js, description}`: a part in scope
by its `section_id`, or a new Custom code section by `new_section`
`{key, page_id, after, name, content}`:

- `key` names it in the draft (`^[a-z][a-z0-9-]{0,39}$`); the check's reasons
  and the audit call it `new:<key>`.
- `after` is where it goes: a section of its own page by id, another new
  section of the same page in the draft (the answer's or the waiting draft's)
  as `new:<key>`, or null to go first. New sections asked for together stay
  together by anchoring to each other.
- `content` is its initial field values by field key (D7): text (up to 4,000
  characters), `{"media": id}` for a file in `media`, or a list's entries
  (at most 50, each its fields' text or media). At most 60 keys, 64 KiB as
  compact JSON. Only a new section carries content. **A draft writes no
  copy**: a text value is kept only when the ask holds it word for word,
  as **whole words** (`ree ship` is no part of `free shipping`; a stop beside
  a word is no part of it), whitespace aside (case counts), or when the
  waiting draft of the same
  section already does (it came from an earlier ask). A value starting
  with `/` is a page address and is kept only when it is exactly the `path`
  of a page in `site_links` (design-5), never because the ask or the
  waiting draft holds it (D-39: the gateway accepts a page link only to a
  live page); any other path, a cased or trailing-slash variant, is
  dropped, while an outside address the ask or the waiting draft holds is
  kept by the whole-word rule. Any other text is
  dropped, so its field starts empty and shows its placeholder; an entry
  left with nothing goes, and so does a list left with no entry. Media
  stays. Each new section that lost a value gets a runtime note, `The new
  section "<name>" starts with <n> empty fields: a draft keeps only words
  from the ask.`, ahead of the plan's notes.
  ⚠️ A known limit: words cut out of a negation are still the ask's words
  (`we ship free` out of `don't say we ship free`), so they are kept. The
  person reviews the draft before accepting it, which is where that is
  caught.

The gateway lays an answer over the waiting draft **by key**: a part in scope
by `(part, section_id)`, a new section by its `key`. A waiting part the answer
does not hold stays as it is.

**`needs_more`** is true when the ask needs more parts than one draft
changes: the plan said so, or chose more than 6 and was cut to its first 6
(the rest are never checked; they wait for the next ask). A kept new section
the plan placed after one that was cut goes after that one's own anchor
(followed through any other that was cut) when it holds on its page, else at
its page's end, after its last section; it is never refused for that.
`needs_more` is never true on a decline.

`notes` is at most twenty lines of model text, each at most 1,000 characters,
cut rather than refused. A draft cut to its six parts has **no note of its
own** for it: `needs_more` alone says so (the portal reads it from there, so a
note would be read twice), and `notes` holds only what the plan wrote. The
plan prompt asks that every note, a decline's reason above all, be written to
the site's owner in plain words: what cannot be done and, when there is a way,
what to use instead (the site's head code, an Embed section, a Form section),
with no library, file, rule or markup named.
`parts` is empty only for a **decline** (new pages, forms, outside services,
a new section where none can go), with why in `notes`. `audit` is
`{model_id, prompt_version, build_version, organization_id, calls}`,
`prompt_version` `design-5`; `calls` lists every model call in order,
`{call: "plan" | "part", part: null | <label>, usage}`. `usage` is every call's
usage summed. Every design `usage`, the total's and each call's, success or
failure, carries **`estimated`**: false when every call's output is the
provider's own count, true when a call was stopped before the provider
reported its output and that output was estimated from what it had streamed,
or when a call still had no outcome after the grace (it may have been billed
for input nobody saw reported; see the model calls, below). The gateway records an estimated figure as a
**lower bound**.

## The flow: plan, then parts in parallel

One request, two stages (D2):

1. **The plan**, one call (`emit_design_plan`), two at most as below. It sees every part as a
   summary (`has_design` true or false, never a design), the pages, theme,
   media, previous reasons and the waiting draft without its files. It
   chooses **at most 6** parts, existing or new, writes a shared `direction`
   and a `brief` per part, sets `needs_more` when the ask needs more, and may
   add notes. A plan of more than 6 is cut to its first 6 with `needs_more`
   set, not refused. No part and a note is a decline, answered with no part
   call. A plan with no part and no reason (`no_parts`, an empty list or not
   a list) is asked once more in the same draft (`design-plan-reasks-once`),
   its user turn saying the last answer chose no part and gave no reason,
   under the same deadline and stop, and only while at least twice what the
   first plan took is left of the deadline (`PLAN_RE_ASK_ROOM`), and never
   over the prompt cap: then the first plan's `no_parts` is the answer. Both plan
   calls are counted, each its own `plan` entry in the audit; a second
   `no_parts` fails, and no other failure is asked again. A draft is then at
   most two plans (each with its forced retry) and the parts.
2. **One call per chosen part** (`emit_design`), all at once on a thread
   pool. Each gets the direction, its brief, the part, the design it starts
   from (`from`: `waiting`, `own`, `starting` or `none`), the theme, media,
   and only the previous reasons naming it. A new section is
   `{"part": "section", "template": "custom_code", "new_section": …}`.

**The draft is whole or nothing.** The first part to fail, in time rather than
in the plan's order, stops the others (each call is told to stop and closes
its stream), and the answer is that part's failure with every call's usage so
far. A call told to stop is a stop, never a failure of its own, in its first
answer and in its forced retry alike, and a call told to stop before its
retry sends no retry.

**The prompt is capped per call.** A plan prompt over 600,000 characters
answers `INVALID_REQUEST` before any call; a part prompt over it answers
`INVALID_REQUEST` after the plan, carrying the plan's usage.

## The deadline (D4)

The runtime stops `HOWTO_GENERATION_DESIGN_DEADLINE_MARGIN_SECONDS` (30, from
10 to 50) inside the gateway's timeout, counted from when the request is
handled. Every call carries the deadline: the model is waited for no longer
than the time left, and at the deadline each call is told to stop, closes its
stream and reports what it spent, within 10 seconds; a call that does not is
not waited for. The answer is `TIMED_OUT` with every call's usage so far,
a stopped call's output estimated and the usage marked `estimated`, so the
gateway records the spend as a lower bound rather than as nothing. With the defaults a draft stops at
870 seconds and answers by 880, inside the gateway's 900, which is as long as
a synchronous AgentCore call may run.

## New sections where none can go (D8)

When `can_add_sections` is false, an ask that **plainly** asks for new sections
answers `NEW_SECTIONS_UNAVAILABLE` with no model call and no `usage`. Plainly
means a verb and a count (`add two sections`, `add a new section`, `insert a
section with …`, `make a section for …`) or `a new section` however it is
asked (`an extra section`, `two new sections`), with nothing between the count
and `section` but `new`, `extra`, `additional` or `more`, and no noun or `of`
after it. So `add a hero section background`, `the additional services
section`, `add more section spacing`, `add a section divider`, `add a section
of white space` and `give the hero an extra section of padding` are restyles
and go to the plan, and so is anything a part should `include`; so does `add a timeline section`, which the plan then refuses. An ask the pattern misses reaches the plan, which is told the site
takes no new section; a plan that still chooses one answers
`NEW_SECTIONS_UNAVAILABLE` with the plan's usage. The gateway shows
"This site's template doesn't support new sections yet."

## The prompts

`design_prompt.py`. The cached half is the rules and the worked examples
**exactly as the request carries them**, and nothing else: Meriwether's own
files, so instructions, and byte-stable for every request under the same
rules. Each call's task (`PLAN_SYSTEM` or `PART_SYSTEM`, pinned by sha256
under `PROMPT_VERSION`) opens the second system block. A cached prefix is the
tools and then the system blocks up to the breakpoint, so every design call
offers **both** design tools, in one order, and names the one to call: the
plan and every part send a byte-identical prefix, the plan writes the cache
and the parts, which start once the plan has answered, read it. An answer
through the other tool is the wrong channel, retried once forced, as prose
is.

The part instructions say: a predefined section marks only its type's fields,
every required one, keeps its records slot and marks every enhancer its
variant mounts (one left out is refused), and never marks a setting as a field
(it may read one with `data-mw-setting` where the rules allow); a field keeps
its kind; colours and type from the theme; picked media only by its id; when
revising, change only what the brief says and fix every reason. The gateway
runs the check; the model cannot run tools or a preview.

**A design writes no copy.** Content stays in fields. In a Custom code design,
a text field outside a list that is not `data-mw-required` carries
`data-mw-placeholder`; a required one takes none. **A new section's starting
content** is the one place the model gives text: only words the ask itself
gives, copied exactly (the runtime drops any other), a link only to a page's
path from `site_links` (design-5; before it, links were left out), media only from `media`,
never an invented fact, name, number, price or claim.

The volatile half names the data's nonce, fresh per call. The user turn carries
everything else as one JSON object between `<data-NONCE>` tags, `<` and `>`
escaped (`plain_text.escaped_json`). 🔴 **The ask is a super user's words and
reaches every call only as data**, like every name, title and alt text the
site holds; so do the plan's direction and briefs, which are written from it.

## Shape and scope checks

The plan: not cut off at the token budget (`truncated`), the tool called,
parts or a decline (`no_parts`), a direction
(`no_direction`), each part one target with a brief (`invalid_part`), in scope
(`unknown_part`), not twice (`part_repeated`), a new section on a page in
scope (`unknown_page`), its anchor on its page or in the draft and not itself
(`unknown_anchor`), and no loop of anchors (`anchor_cycle`). A direction is cut
to 4,000 characters and a brief to 2,000.

Each part: not cut off, the tool called, allowlisted to its keys, within the
byte caps, with a description (`invalid_part`), and content naming only media
in `media` (`unknown_media`). A failure is `MODEL_OUTPUT_INVALID (<check>)`
naming the plan or the part, carrying the usage spent. An `invalid_part`
message names where validation failed by our own field names and positions
only: a content key, or any key inside a value, is the model's text and is
written `*` (`new_section.content.*`). Ids, counts, part
kinds, check names and token counts are logged, never text. 🔴 **Every design
rule is the gateway's check.**

## The model calls

`BedrockChatModel.plan_design` and `draft_design_part`, on the shared
`_stream_tool_call`: streamed, because each call may run to the design's own budget,
`HOWTO_GENERATION_DESIGN_MAX_TOKENS` (64,000; the article keeps 32,000), and the
SDK refuses a non-streaming call that could run past ten minutes. The budget
was doubled after two drafts in 24 spent all 32,000 on thinking and answered
nothing: the model does not see the ceiling, so an answer that fits is drafted
exactly as before, and the draft's deadline, not the budget, is what bounds a
long one; both design tools offered and the
cached half as the first system block, the same for every call of a draft;
unforced, then one forced retry. Each call carries a `CallControl`:
its `spent` usage is updated from every streamed event, and when its `stop` is
set the call closes its stream and raises `ModelCallStopped` carrying what it
spent.

⚠️ **The provider reports a call's output only at its end.** The stream's
opening event (`message_start`) carries the input and one output token, and
the SDK's snapshot keeps that one token until the closing `message_delta`,
which a stopped call never reads. So until then `spent` counts the output
from the characters streamed so far (text, thinking and partial tool JSON) at
`STREAMED_CHARS_PER_TOKEN` (4) characters a token, never below the provider's
count, and marks it `estimated`. Four is English prose; markup and JSON run
nearer three, and thinking the API summarises or omits never streams in full,
so the estimate is in practice a lower bound. `spent` is marked `estimated` from the
moment a call opens, before any event, until the provider reports: a call
still waiting for the provider after the grace may have been billed for its
input, so the draft's usage carries the mark. A billed call that ends with no answer raises `ModelCallFailed` carrying
the usage, answered `GENERATION_FAILED` with it.

⚠️ **The SDK's own retries stay on, and can bill input nobody records.** Up
to two, with backoff, on a connection error, a timeout, 408, 409, 429 or 5xx,
before an answer starts streaming: they absorb Bedrock's throttling, which a
draft of up to seven calls at once meets. An attempt the provider billed but
never answered (it read the prompt, then the connection failed) is retried,
and its input appears in no usage. Rare; in the worst case, a retried plan
call that misses the cache, about $0.45 to $0.75 (a prompt at the 600,000
character cap is 150,000 to 200,000 tokens; the model's price is not in this
code). So a recorded usage is in practice a lower bound. Turning the retries off would trade that for drafts failing on
throttling.

## The stub

`stub_design_plan` and `stub_design_part`, served under
`HOWTO_GENERATION_USE_STUB_MODEL`, deterministic. The plan: the worked example
whose title and ask share at least two words with the ask, re-keyed to the
part in scope it designs (a Custom code example as a new section keyed by the
example's name, last on the first page, when none is in scope and the site
can take one); otherwise the first 6 parts in scope (`needs_more` past 6);
otherwise a new section `new-section`; otherwise a decline. A part: the
example's files as sent, or a minimal design (the layout's slots, the header's
menu inside its `header` enhancer, the footer's forms slot and required
fields, every field of a section with its records slot and enhancers, a date
field as a `<time>`, an icon as a `<span>`); a new section starts with no
content, its fields empty.
Every stub design-3 draft passed the gateway's check when run by hand
(2026-12-12, rules at sha256 `7910b323…`, all 79 drafts of set 2.3.0); the
design-4 stub draws the same designs. **It never copies the ask into a design.**

⚠️ **`INVALID_REQUEST` can echo input.** As for every task, the server's
validation message quotes pydantic's detail, about fifty characters of the
caller's own values. The gateway must not log that message or render it as
HTML.
