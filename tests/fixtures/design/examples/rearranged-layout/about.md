# Rearranged layout

**Asked:** "On a computer, put our menu down the left side of the screen with the page beside it and
the footer across the bottom. Show our name and phone number under the menu. On phones keep it to
one column."

**Part:** the site layout.

## What the design does

On phones and narrow screens everything is one column in reading order: the header, a slim band
with the site's name and phone, the sections, the footer. From 1100px the header sits in an 18rem
rail down the left that stays in view while the page scrolls, with the name and phone at the rail's
foot; the sections run one under another beside it, as Meriwether draws them; the footer runs full
width under both, and the rail's content stops above it.

## Rule by rule

- **Slots.** The three slots, each once and each empty: the header in the rail, the sections, the
  footer. The layout holds no content, no list and no menu (the menu lives in the header). Nothing
  spaces them: no gap, margin or padding between or around the slots, since every section brings
  its own.
- **`<main>` is Meriwether's.** Meriwether fills the sections slot with the page's skip target,
  `<main id="main">`, holding the sections. So the sections are not the slot's own children and
  cannot be laid out by it (no grid of sections from the layout); the layout places the slot as a
  whole. Never write `<main>` yourself: the page would have two.
- **The rail is a `<div>`, not an `<aside>`.** A `<header>` inside an `<aside>` stops being the
  page's banner landmark, and the aside would announce the site's menu as complementary content.
- **What stays in view is a box in the rail, not the rail.** `position: sticky` on the rail's own
  grid cell would let it slide on over the footer at the end of the page. On `.frame__pinned`,
  inside the cell, it stops where the sections end.
- **Site details.** `data-mw-site="name"` and `"phone"`, as text. A detail the site has not set
  takes no room, nor does the band when it has neither.
- **Links.** None written; the layout has none.
- **Motion.** None.
- **The header in the rail.** The layout cannot change how the header lays itself out; it only gives
  it 18rem. Pair it with a header design that lays itself out by its own width, as
  `redesigned-header` does (its rail form shows every link in one column).
- **Contrast.** The page is `--mw-text` on `--mw-background`; the band is `--mw-text` and the name
  `--mw-brand` on `--mw-surface`. Each pair is one the theme check holds at 4.5:1.

## Theme properties used

`--mw-background`, `--mw-border`, `--mw-border-width`, `--mw-brand`, `--mw-gutter`,
`--mw-size-small`, `--mw-space-2`, `--mw-space-4`, `--mw-space-6`, `--mw-space-10`, `--mw-surface`,
`--mw-text`, `--mw-weight-strong`. The rail's width and the 1100px break are the layout's own
measures, not theme values.
