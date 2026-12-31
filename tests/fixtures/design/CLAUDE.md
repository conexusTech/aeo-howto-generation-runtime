# Designing a part of a Meriwether site

You are changing how one part of a customer's site looks: the site layout, the header, the footer,
or one section on a page. The content of that part (its words, images, videos and links) is kept in
Meriwether and edited by the site's owners in the site builder. **Your design never holds that
content. It says where each piece goes, with field markers, so the owners keep editing it.**

Every design you write is checked before it is saved. The check refuses anything these rules forbid
and says which line is wrong. Run it before you finish (see the end of this file).

## What a design is

A design is three files for one part:

| File | Holds | Limit |
|---|---|---|
| `index.html` | the part's markup, with field markers | 64 KB |
| `style.css` | its styles | 64 KB |
| `script.js` | optional; one module | 128 KB |

- The HTML is a fragment, not a page: no `<html>`, `<head>` or `<body>`.
- The CSS is written as if the part were the whole page. Meriwether nests it under the part's
  wrapper, `<div data-mw-part="…">` (the site layout's under `body`), inside `@layer designs`, so it
  never reaches another part, and `html`, `body` and `:root` in it match nothing. Do not write the
  wrapper yourself; to style the element the CSS is nested under, write `&` (`&.is-pinned { }`, see
  the script below).
  A rule that would reach past the part is refused: a selector starting with `~` or `+`, `& ~` or
  `& +`, `&` inside a function (`:not(&)`), and `@scope`.
- Use the site theme's custom properties for colour, type, spacing and radius (`var(--mw-brand)`,
  `var(--mw-ink-heading)`, `var(--mw-font-heading)`, `var(--mw-space-6)`, `var(--mw-radius-medium)`, …),
  so the design follows the site's theme and a theme change still reaches it. A kit's theme files list
  every one. Read only `--mw-` properties the site sets: the theme's (spacing runs `--mw-space-1` to
  `--mw-space-15`, and there is no `--mw-space-16`), `--mw-header-height`, `--mw-<setting>` for a number
  setting you write with `data-mw-setting`, or one you set yourself. Any other `--mw-` name is refused,
  even with a fallback; name your own properties without the `mw-` prefix.
- Text on a brand or dark plate (`background: var(--mw-brand)`, a dark photo's scrim) resets the
  inks on that plate, as the template's own sections do: `--mw-ink-heading`, `--mw-ink-muted`,
  `--mw-ink-link` and `--mw-ink-link-hover` (`.hero__plate { --mw-ink-heading: var(--mw-brand-text); … }`).
  The site styles every heading and link in those inks, and in many themes the heading ink is the
  brand colour, so a heading on a brand plate would vanish.
- Give every element you style a class of its own and style it by that class (`.hdr__button`),
  never by its tag under another selector (`.hdr a`): `.hdr a` outranks `.hdr__button` and silently
  wins, so `.hdr a { color: inherit }` leaves the button's words in the bar's ink. Only the rich text
  a `longtext` field fills is styled by its tags (`.card__body p`), and a records slot's elements
  that have no class of their own, through the record's own classes only (`.mw-card > p`,
  `.mw-card__title a`, `.mw-card time`), never by a bare tag.
- The design you start from may be the template's own. Its classes start with `mw-`, and their rules
  (grids, numbers and icons drawn with `::before`, other layouts at other widths) live in the site's
  own sheet, not in the starting `style.css`, and keep applying under yours: restyle `mw-step` and its
  number is drawn twice. So each element of your HTML either keeps its template class and is left as
  it looks, or takes a class of your own **in its place**: never both, and never style an element by a
  `mw-` class your own HTML carries. Naming one only to say where yours sits is fine
  (`.mw-steps .own`). These may stay beside a class of your own: `mw-container` and `mw-button`, which
  every part shares, and those the template's behaviour works through, which its section needs:
  `mw-slider__slides` and `mw-slider__slide` (without them a slider shows every slide at once),
  `mw-banner`, `mw-banner__inner`, `mw-tabs__title`, `mw-marquee__list`, `mw-logobar__list`,
  `mw-ba__panes`, `mw-ba__pane`, `mw-ba__label` and `mw-media`. Never name a class of your own `mw-…`. What Meriwether
  draws for you (a records slot's `.mw-card`, the phone menu's `.mw-drawer` and what is in it) is not
  in your HTML, so you style it by its `mw-` class (`.mw-drawer .mw-menu__top`). Meriwether refuses an
  AI draft that breaks this; `node tools/check` does not look for it, so check it yourself.
- Name your `@keyframes` with your own prefix, never `mw-`. Don't register `--mw-` properties or
  write `@font-face`: those belong to the theme.
- The site's logo (`data-mw-site="logo"`) has a `height` in CSS (`height: 2.5rem; width: auto`), not
  only a `max-height`: an SVG logo may have no size of its own, and is then drawn 0 wide.
- An inline `<svg>` (a logo or an icon drawn in the design) has its own `width` and `height`
  attributes, or a size in CSS: without one it takes whatever its box gives it, stretched across a
  bar or shrunk to nothing.
- A page has one `<h1>`. Use `<h1>` only in a section that opens a page (a hero); anywhere else it is
  drawn as `<h2>`. An `<h1>` inside a repeated group (a slider's slides) is drawn as `<h1>` only in
  the first entry, and as `<h2>` in the rest. Use headings in order below it.
- A design holds at **1440, 1024 and 390 px** wide, and on wider screens too (1920): nothing
  overflows, overlaps or is cut off at any of them.
- A button or a link never wraps mid-label: keep its words on one line (`white-space: nowrap`, and
  room for it), and let the row of buttons wrap instead.
- The site's header may stick to the top of the screen. An element in a section that is
  `position: sticky` sticks below it: `top: var(--mw-header-height, 0px)`, never `top: 0`. The header
  sets that height while it sticks. An element sized to fill the screen while something sticks
  (a sticky stage, or what scrolls beside it) takes the same height off:
  `height: calc(100dvh - var(--mw-header-height, 0px))`.

## Field markers

A marker is an HTML attribute on the element the content goes in. Meriwether fills it when the page
is drawn, on the server, so visitors and search engines see real content before any script runs.

| Marker | Put it on | Filled with |
|---|---|---|
| `data-mw-field="headline" data-mw-kind="text"` | any element that holds text | the field's text, escaped |
| `data-mw-kind="longtext"` | a block container: `div`, `section`, `article`, `aside`, `li`, `dd`, `blockquote`, `td`, `figure` | the field's rich text (paragraphs, lists, headings). Never a `<p>`, `<dt>`, `<th>`, heading or inline element |
| `data-mw-kind="image"` | `<img>` | `src`, `srcset` and `alt`. Give the image its own `width` and `height` (or an `aspect-ratio` in CSS) so the page does not shift as it loads |
| `data-mw-kind="video"` | `<video>` | `src`, and `poster` from its still |
| `data-mw-kind="model"` | `<model-viewer>` | `src` from a `.glb` file, and `alt` |
| `data-mw-kind="link"` | `<a>` | `href` from the link field (a page of the site, or its address); the label as text unless the `<a>` holds marked children. A link field with no value draws its children without the `<a>`, and nothing when it has none |
| `data-mw-kind="date"` | `<time>`, or any element that holds text | the date, written as the template writes dates; on a `<time>`, also `datetime="YYYY-MM-DD"` |
| `data-mw-kind="icon"` | `<span>` | the named icon's SVG, drawn as the template draws icons. Only for a predefined section's icon field |
| `data-mw-group="cards"` | a container whose **only** element child is one entry | the entry, repeated once per item; markers inside name the item's own fields. A list may hold one list, no deeper |
| `data-mw-if="image"` | any element | the element and all it holds, drawn only when that field of the same scope (the part, or the list entry it sits in) has a value: text, a file, a link, a list with entries. It does not mark the field, and may sit beside a field marker |
| `data-mw-count="cards"` | any element | `data-count` with the number of entries in that list of the same scope, or, inside a list entry, of the list the entry belongs to (`<span data-mw-place></span> of <span data-mw-count="slides"></span>` in a slide), and the number as its text when the element is empty. It does not mark the list |
| `data-mw-place` | any element inside a list entry, never the list's own element | `data-place` with the entry's place in its list, 1 for the first, and the number as its text when the element is empty. It marks nothing |
| `data-mw-setting="overlay"` | any element, in a section, the header or the footer; never the site layout or Custom code | `data-<setting in kebab-case>` with the value of that setting of the same scope (the part, or the list entry it sits in): a choice, a switch or a number, never text, media or a link. A number also sets `--mw-<setting in kebab-case>: <n>` in its style. A number's value is its own count, within the range the section's settings give it (a hero banner's `overlay` is 1, 2 or 3), never a percentage: scale it yourself (`opacity: calc(var(--mw-overlay) * 0.25)`). It never writes `data-count` or `data-place` on an element that also counts a list or places an entry: put them on two elements. It marks nothing, and settings may be left unmarked |
| `data-mw-alt="name"` beside `data-mw-kind="image"` or `"model"` | the `<img>` or `<model-viewer>` | its text from that text field of the same scope, not the file's own (a logo's name). It marks the field, so a required one is shown. `data-mw-alt=""` leaves it no text, for an image that only decorates |
| `data-mw-tel` beside `data-mw-kind="text"` | `<a>` | the field's text, linked to call it (`tel:`, its digits and `+`). Write no `href` |
| `data-mw-menu="main"` | a container in the header (required there) or the footer | as a group over the menu's items. Each item **must** mark `label` and `link`; it may hold `data-mw-group="children"` (`label`, `link`) and a mega group's `data-mw-group="columns"` (`heading`, and `data-mw-group="links"` of `label`/`link`) with `promoImage`, `promoLabel`, `promoLink` |
| `data-mw-site="name"` (`logo`, `phone`, `email`, `address`, `hours`) | the element the detail is drawn in (an `<img alt="">` for the logo, an element that holds text for the rest), in the layout, header or footer. It is the site's, not a field: it takes no `data-mw-kind`, `data-mw-field` or `data-mw-alt` | the site's details |
| `data-mw-site="home"` | `<a>` | a link to the site's home page; its children are the label (the logo, say) |
| `data-mw-site="phone"` on an `<a>` | `<a>` | the main store's phone as text, linked to call it |
| `data-mw-site="breadcrumbs"` | an empty `<nav>`, in a section (Custom code's included); never the site layout, which has no page trail | the page's trail, as the template draws it |
| `data-mw-slot="header"`, `"sections"`, `"footer"` | an empty element, in the site layout only | the header, the page's sections in the order the site builder keeps, the footer |
| `data-mw-slot="forms"` | an empty element, in the footer only (required) | the footer's newsletter form; nothing when it has none |
| `data-mw-slot="records"` | an empty element, in a section drawn from Meriwether records (store finder and store pages, reviews, guides and collection lists, team grid, testimonials, child pages, forms, search) — required there | the records as the template draws them. Place and style them; never rewrite them |
| `data-mw-enhance="<kind>"` | the element the template's behaviour wraps | the template's own behaviour, mounted around it: `carousel`, `tabs`, `lightbox`, `compare`, `marquee`, `slider`, `video-facade`, `background-video`, `embed-frame` on the section types whose template has it; `header` and `announcement` on the header (leave the `announcement` element empty; the bar fills it). A restyled carousel still slides, and a designed header keeps the template's phone menu (see the header, below). **Mark every enhancer the section's variant mounts** (the template set lists them by variant: a testimonials Carousel mounts `slider`, its Grid none), and `header` on the header (`announcement` only if you show the bar): one left out is refused, because its behaviour would be lost. An element with no behaviour carries no `data-mw-enhance`, not even an empty one. Custom code sections take none |

**Every kind of part has its own fields:**

- **A predefined section** (hero, FAQ, gallery, …) marks the fields its section type already has,
  with the kind that type gives them (an offer's end date is a `date`, a feature's icon an `icon`).
  Every **required** field must be marked; optional ones may be left out. You cannot add fields to a
  predefined section. A button's words come with its link, or neither: mark `primaryHref` wherever
  you mark `primaryLabel` (`ctaHref` with `ctaLabel`, a row's `linkHref` with its `linkLabel`),
  because words marked without their link can never be given one.
- **A Custom code section** declares its fields with its markers: each `data-mw-field` with its kind
  becomes a field the owners edit; a group becomes a list. `data-mw-required` makes a field required
  before publishing, `data-mw-placeholder="…"` is a hint the site builder shows in an optional field while it is
  empty (never content: every new field starts empty, and a required field takes no placeholder), and
  `data-mw-label="Card title"` is its name in the site builder. It may declare a `date`. A link field
  holds only its address, so put a text field inside the `<a>` for its words:
  `<a data-mw-field="bookingLink" data-mw-kind="link"><span data-mw-field="bookingLabel" data-mw-kind="text"></span></a>`.
  A Custom code link field may also hold a phone link, `tel:` and the number's digits
  (`tel:+1 919 555 0100`), so its button calls the business; a predefined section's link takes only
  a page of the site or its address. An icon
  field belongs to predefined sections: draw an icon as an image field (a file from the site's
  library) or as inline SVG in the design, never an icon field.
- **The header** marks the menu (required) and its own fields: `phone` (on an `<a data-mw-tel>` to
  call it), `buttonLabel` (a link) and the list `utilityLinks`.
- **The header's phone menu is the template's.** Put `data-mw-enhance="header"` on your `<header>`:
  Meriwether appends the template's drawer to it, as its last child, with its **Menu** toggle, the
  menu, the small links and its focus trap. Never draw a phone menu of your own: no drawer, no
  toggle, no `<details>` menu and no second copy of the menu. Place and style `.mw-drawer` and its
  toggle `.mw-drawer__toggle` instead: on your bar's row on a phone, say, and hidden where your bar
  shows the menu. The template shows it below 1100px of screen and keeps the small links out of it
  from 768px, so show it yourself wherever your bar has no menu, and show your small links from
  768px. It holds no phone and no button: keep those in your bar.
- **The footer** marks its own fields: `text`, `brandLine`, `copyright`, `newsletterHeading`,
  `newsletterLine`, and the lists `links` (required), `legalLinks`, `columns` and `social`
  (`network`, `link`); the forms slot (required); the menu if it wants it.
- **The site layout** places the header, sections and footer slots (all three, once each) and may
  show site details. It holds no content, no menu and no breadcrumbs. It only arranges the slots:
  no gap, margin or padding between or around them, and no max-width or padding that boxes the
  sections. Every section brings its own spacing, so a layout that adds more doubles it.
  Beside a rail, use a grid with named areas, as `examples/rearranged-layout` does, with the footer
  under the sections or across the bottom: three slots in one row push the footer off the screen.
  What stays in view as the page scrolls is a box **inside** the rail's cell, never the cell itself:
  a `position: sticky` grid cell slides on over the footer.
  What stands on one row adds up to at most the screen's width.

**A field keeps its kind.** Once a field is an image it stays an image in every later design; a
design that marks it as text is refused. Give a new kind a new field name.

**Draw nothing empty.** An optional field may have no value. Put `data-mw-if` on the wrapper that
exists only for it (an image's frame, a call to action's bar), so a section without it draws no empty
box. A link with no value already unwraps.

**What a records slot draws.** The template's own markup, with its own classes: place the slot and
style those classes; never rewrite them or draw records of your own. A collection feed's slot draws,
in order: `nav.mw-chips` (only when the feed is browsed by category); then `ul.mw-feed__list`, one
`li.mw-card` per entry holding `div.mw-media` (its image, when it has one; none in the List
variant), `h3.mw-card__title > a`, a summary `p` when it has one and `p.mw-muted > time` when the
entries are dated; or, when there is nothing to list, a single `p.mw-muted`; then `nav.mw-pager`
when there is more than one page. In the Carousel variant, unless the design marks
`data-mw-enhance="carousel"` itself, the template's carousel wraps that list as
`div.mw-feedcarousel > div.mw-feed__track > ul.mw-feed__list`, its buttons in
`div.mw-carousel__controls` once the script runs; a design that marks it gets the carousel around
the element it marks instead, so the feed slides in exactly one. The template's rules for them sit
in `@layer sections`, below `designs`, so a design's rule wins at any weight:
`.feed__records .mw-card { padding: … }`.

**Leaving a field out loses nothing.** A field with content that a new design no longer marks keeps
its content, and the site builder lists it as not shown by this design. `unshown` is reserved and is
never a field name.

**Worked examples** are in `examples/` beside this file: a layout, a header, a restyled split hero, a collection feed whose script pins its heading and steps through its records, and two Custom code sections, each passing the check, each with an `about.md` saying what was asked and why each choice keeps to these rules.

## Routing stays Meriwether's

Page addresses, the menu, links between pages and redirects are kept in Meriwether, which checks them
when the site publishes. So:

- **Every link comes from a link field or the menu.** Never write an `href` (except `href="#id"` to a
  place on the same page), and never build an address in a script.
- **Never write `src`, `srcset`, `poster`, `action` or `formaction`.** Images, videos and models come
  from their markers.
- **No forms of your own.** Forms are Form sections; place them, don't write them.
- **No `<iframe>`.** Embedded content is the Embed section, or a section's `embed-frame`.

## What a design may not hold

The check refuses, naming the line:

- `<script>`, `<style>`, `<link>`, `<meta>`, `<base>`, `<form>`, `<input>`, `<select>`, `<textarea>`,
  `<button type="submit">`, `<iframe>`, `<object>`, `<embed>`, `<template>`, `<noscript>`, and any
  `on…` attribute.
- `data-drawer`, `data-drawer-panel` or `data-menu="drawer"`, in any part: the template draws the
  phone menu.
- In CSS, a `style` attribute or an SVG attribute: `url()` pointing anywhere but the site's own media
  (`/_media/<id>`, and only a file in this site's media library; in a site kit, also `/_media/new:<file name>` for a file the kit adds), `@import`, `@scope`, `</`, `@font-face`, `@property` for a `--mw-` name, `@keyframes` named `mw-…`,
  a selector that reaches past the part (starting with `~` or `+`, `& ~`, `& +`, or `&` inside a
  function), an escaped function name, and `var()`, `env()` or `attr()` inside
  `image-set()`, `image()` or `src()`. Fonts come from the theme.
- In the script: `import` of anything but the approved libraries; `fetch`, `XMLHttpRequest`,
  `WebSocket`, `EventSource`, `navigator.sendBeacon`, `document.cookie`, `eval`, `new Function`,
  `Worker`, `importScripts`, `window.open`, the Navigation API (`navigation`), writing to `location` or calling its `assign` or
  `replace` (also through a name you set to it, as `const loc = window.location`, or a climb to the
  page, as `document.body.parentNode.parentNode.location`), `setTimeout` or
  `setInterval` given a string, and any string that is an address; setting `href`, `src`, `srcset`,
  `action`, `formAction`, `poster`, `ping`, `hostname` or `protocol` on anything, directly or with `Object.assign`; setting an address
  attribute or an `on…` attribute with `setAttribute` or gsap's `attr`, or an attribute whose name is
  worked out as it runs; making an element the HTML may not hold (`script`, `iframe`, `form`, `input`
  and the rest of the list above) with `createElement`, or one whose name is worked out as it runs,
  or using `createElement` other than by calling it (`.bind`, `.call`, `.apply`, a copy); writing HTML
  as text (`innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `createContextualFragment`,
  `DOMParser`'s `parseFromString`, `setHTML`, `setHTMLUnsafe`, `parseHTML`, `parseHTMLUnsafe`): build
  elements with `createElement` and set their words with `textContent`, and to empty an element use
  `replaceChildren()` or `textContent = ''`; `ownerDocument` and `getRootNode` (write
  `document`); `opener`; and reading a property of `window`, `document` or `navigator` (or a name you set to one)
  by a name worked out as it runs, as `window[name]` does. A name your script declares itself is its
  own to index, even one named like the window's (`self`, `top`, `frames`).
- More than its size limit.

These rules keep honest code connected; they are not what makes a site safe. A design's JS is trusted
code that only Meriwether's super users can put on a site: the check catches mistakes and the obvious
ways out, not a determined author.

## The script

```js
export default function (root, { reducedMotion }) {
  // root is this part's wrapper. Query inside it only.
}
```

- `root` is the element the part's CSS is nested under: a section's, the header's or the footer's
  `<div data-mw-part>`. So a class the script sets on it is styled with `&`:
  `root.classList.toggle('is-pinned', pinned)` and `&.is-pinned .feed__head { … }`. **The site layout
  is the exception:** its CSS is nested under `body`, but its `root` is the layout's own wrapper
  inside `body`, so `&` there is `body`, not `root`. In the layout, set the class on an element of
  your own markup and style it by its class.
- It runs after the content is drawn, inside its own `try`: if it throws, only this part's behaviour
  stops, and the content stays.
- Everything must work, and be readable, with the script never running.
- A string starting with two slashes or backslashes reads as an address and is refused, so write a regular
  expression like `/\\d/` as a literal rather than `new RegExp('\\\\d')`.
- **Approved libraries**, served by the site itself (never from a CDN):
  `three`, `three/addons/…`, `@google/model-viewer`, `gsap`, `gsap/…`. Import them by those names.

## Motion

- **Reduced motion gets a still form.** When `reducedMotion` is true, show the final state and start
  nothing. Write CSS motion inside `@media (prefers-reduced-motion: no-preference)`, never cancel it
  afterwards.
- **Motion that plays by itself has a visible pause button,** whatever the setting: an endless
  animation (`infinite`, gsap `repeat: -1`, `iterations: Infinity`, an SVG animation repeated
  `indefinite`), `autoplay` with no `controls`, `auto-rotate`, `<marquee>`, `setInterval` or a
  timeout that sets itself again, `setAnimationLoop`, or a frame that asks for the next one with no
  end. Put a `<button>` in the HTML whose `aria-label` (or, without one, its words) starts with Pause,
  and make it stop the motion: a design without one is refused. Motion a visitor starts (on hover or
  focus, or in a click listener) and a loop that stops at a count in its own function (`if (p < 1)`
  around the next frame, or `if (p >= 1) return;` before it) need none. An animation paused in CSS
  needs one once anything but a visitor's action sets it running, and an endless animation the script
  writes onto a style (`style.animation`, `setProperty`, `cssText`, `setAttribute('style', …)`) is
  motion like any other.
- **Nothing flashes more than three times a second.**
- Scroll-driven motion stops when scrolling stops, and needs no pause.
- **Scroll progress is clamped, never wrapped.** Turn the scroll into a progress from 0 to 1 with
  `Math.min(1, Math.max(0, p))` and place things from it. Never wrap it with `%`, which jumps from
  the last position back to the first.

## What is not possible

- Changing content: words, images and links are edited in the site builder, not in a design.
- New pages, new addresses or redirects: those are made in Meriwether.
- Reading or sending data: no requests from a script, no outside services, no outside fonts, scripts
  or stylesheets.
- Adding fields to a predefined section: use a Custom code section.
- Code for the page's head (analytics, tags): that is the site's head code, set by a super user.

## Before you finish

Run the check and fix every problem it lists, until it passes. In a site kit: `node tools/check`.
Then look at the part with its real content at 1920, 1440, 1024 and 390 px: in a kit,
`node tools/preview` and open `http://localhost:4321`.
