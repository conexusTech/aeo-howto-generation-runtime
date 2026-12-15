# Pinned collection feed

**Asked:** "List our latest blog posts beside the heading, with the heading staying put while
visitors scroll through the posts, a bar showing how far through them they are, and the post
they have reached picked out."

**Part:** a placed `collection_feed` section (Collection feed), a predefined type that draws
Meriwether records. Its variants are *Cards*, *List* and *Carousel*; the design is for *Cards*.

## What the design does

On a phone the heading comes first and the posts follow, one under another. From 1024px the
heading takes a third of the width and the posts two thirds; the heading's column sticks below
the site's header while the posts scroll beside it. Once it sticks, a thin bar under the heading
fills as the visitor reads down the posts, and the post at the middle of the screen is picked out
with a border in the accent ink. Each post is a card: its photo at 16 by 9 (none in *List*), its
title as a link to the post, its summary and its date, as the template draws them.

## Rule by rule

- **Fields.** `collection_feed` has no required field. `heading` is marked, and drawn only when it
  has a value (`data-mw-if`). Everything else the owners set (which collection, how many, the
  order, the empty line) chooses what the records slot draws, so it is not marked.
- **The records.** The required `data-mw-slot="records"` is one empty `<div>`, which Meriwether
  fills with the template's feed: `ul.mw-feed__list` of `li.mw-card`, each holding its photo's
  `div.mw-media`, `h3.mw-card__title > a`, its summary `p` when it has one and
  `p.mw-muted > time` when posts are dated; or one `p.mw-muted` when there is nothing to list; with
  `nav.mw-chips` before and `nav.mw-pager` after when the feed is browsed by category. The design
  places the slot and styles those classes
  (one column, wider gaps, a 16 by 9 photo, rounder cards). The summary and the date have no class
  of their own, so they are styled through the record's class (`.mw-card > p` keeps the summary to
  a readable measure, `.mw-card time` lines up its figures), never by a bare tag. It never writes a
  card, a title or a link of its own, and the template's card rules, in a lower layer, give way to
  it.
- **The script's root.** The script is given the part's wrapper, the same element the CSS is
  nested under, so the class it sets there is styled as `&.is-pinned`. The class it sets on a
  record, `is-current`, is styled on that record's own class, `.mw-card.is-current`.
- **Sticking below the header.** The heading's column sticks at `var(--mw-header-height, 0px)`,
  never `top: 0`, so it is never hidden under a sticky header. The script reads the same height to
  know when the column has stuck.
- **Scroll progress.** The bar and the current post come from how far the middle of the screen is
  through the posts, clamped to 0..1, so they stop at the first and the last post and never wrap
  round. The bar is scaled by a property of the design's own, `--feed-progress`, named without the
  `mw-` prefix.
- **Without the script.** The posts are a plain list, all at full strength, and the bar is hidden:
  everything is readable with the script never running. The script also starts nothing with fewer
  than two posts.
- **Reduced motion.** When `reducedMotion` is true the script starts nothing: no bar, no post picked
  out. The border's change of colour is animated only inside
  `@media (prefers-reduced-motion: no-preference)`. Scroll-driven, it stops when scrolling stops.
- **Contrast.** The heading uses `--mw-ink-heading`, which follows the section's band; the cards keep
  the template's own surface and inks. Picking a post out changes only its border, never its words'
  colour or strength, so every post stays at the contrast the theme check holds.
- **Semantics.** The heading is an `<h2>`, and each post's title the template's `<h3>` under it. The
  bar is decoration, hidden from assistive technology.

## Theme properties used

`--mw-accent`, `--mw-border`, `--mw-container-width`, `--mw-font-heading`, `--mw-gutter`,
`--mw-header-height`, `--mw-leading-heading`, `--mw-radius-large`, `--mw-radius-medium`,
`--mw-radius-small`, `--mw-size-h2`, `--mw-space-1`, `--mw-space-4`, `--mw-space-6`, `--mw-space-8`,
`--mw-space-12`, `--mw-weight-heading`; and the band inks `--mw-ink-accent`, `--mw-ink-heading`.
`--mw-header-height` is the sticky header's, set while it sticks. The one-to-two split is the
design's own, not a theme value.
