# Restyled split hero

**Asked:** "Make our hero bolder: the words on one side with a really big headline, the photo on the
other, and give the photo a two-colour look in our brand colour."

**Part:** a placed `hero_split` section (Split hero), a predefined type. Its variants are *Image
right* and *Image left*; the design keeps both.

## What the design does

On a phone the words come first and the photo follows, so the headline is the first thing read and
the first thing drawn. From 900px the words take seven twelfths and the photo five, taller than it
is wide: the photo on the right, or on the left when the owners pick *Image left*. The headline is
half again the theme's h1, in the theme's heading font and weight, balanced across its lines. Under
the subhead, up to three short points with a tick, then the two buttons, the first filled and the
second outlined. The photo is shown in two colours: greys mapped from the theme's brand colour in
the shadows to a pale tint of it in the highlights, done in CSS by multiplying the grey photo onto
the tint and lightening it with the brand colour, so a theme change recolours it.

## Rule by rule

- **Fields.** `hero_split`'s two required fields are marked: `headline` and `image`. So is every
  optional one: `eyebrow`, `subhead`, the list `bullets` (its entry the one `<li>`, which is its
  `text`), and the two buttons, each its link (`primaryHref`, `secondaryHref`) holding its words
  (`primaryLabel`, `secondaryLabel`). No field is added: a predefined section marks only the fields
  its type has.
- **Empty fields take no room:** `:empty` text, a list with no items, a figure with no image, and a
  button without both its link and its words (`:not([href])`, `:has(> span:empty)`), so the design
  never shows a blank box or a button with no name.
- **The variant.** Meriwether draws the section with its variant as `data-variant` around the part,
  so `[data-variant='image-left'] &` reaches it from inside the design's own CSS; the design changes
  only the order of its own columns.
- **Links.** The buttons' addresses come from their link fields; the design writes no `href`. The
  image's `src`, `srcset`, size and alt come from `image`; the design writes only `sizes` and
  `fetchpriority`, which tell the browser how wide the photo is drawn and that it is the first
  thing to load.
- **Motion.** None. There is nothing to pause and nothing for reduced motion to still.
- **Contrast.** Text uses the page's inks (`--mw-ink-…`), which follow the section's band (light,
  dark or brand), and each pair is one the theme check holds at 4.5:1. The filled button falls back
  to the theme's action colours outside a band, the outlined one to the link colour. The focus ring
  uses `--mw-ring` (the band's ring) at the theme's width and offset.
- **Semantics.** One `<h1>`: a hero opens its page (Meriwether draws it as `<h2>` anywhere else).
  The eyebrow and subhead are paragraphs, the points a list, the photo in a `<figure>`.

## Theme properties used

`--mw-action`, `--mw-action-hover`, `--mw-action-text`, `--mw-border-width`, `--mw-brand`,
`--mw-container-width`, `--mw-focus`, `--mw-focus-offset`, `--mw-focus-width`, `--mw-font-heading`,
`--mw-gutter`, `--mw-gutter-wide`, `--mw-leading-body`, `--mw-leading-button`,
`--mw-leading-heading`, `--mw-link`, `--mw-radius-large`, `--mw-radius-small`, `--mw-size-h1`,
`--mw-size-label`, `--mw-size-lead`, `--mw-space-1`, `--mw-space-3`, `--mw-space-4`, `--mw-space-6`,
`--mw-space-8`, `--mw-space-10`, `--mw-space-12`, `--mw-space-15`, `--mw-surface`,
`--mw-weight-heading`, `--mw-weight-strong`; and the band inks `--mw-ink-accent`,
`--mw-ink-button`, `--mw-ink-button-hover`, `--mw-ink-button-text`, `--mw-ink-heading`,
`--mw-ink-link`, `--mw-ink-muted`, `--mw-ring`. The split's 7 to 5 and the subhead's 40ch
measure are the design's own, not theme values.
