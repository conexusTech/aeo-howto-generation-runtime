# Redesigned header

**Asked:** "Redo our header: logo on the left, the menu in the middle with its drop-downs, our small
links along the top, and the phone number and our booking button on the right."

**Part:** the header.

## What the design does

The announcement bar, when the site has one, sits above the header. The header lays itself out by
its own width, so it works across the top of the page and in a layout's narrow rail:

- **Narrow** (a phone, or any header under 1100px wide): the logo and the template's **Menu**
  toggle on one row, the phone and the button under them. The toggle opens the template's own
  drawer, with the whole menu and, below 768px of screen, the small links; from 768px the small
  links show in a band above the logo, as the template leaves them out of its drawer there.
- **Wide** (a header 1100px or wider, once the script has run): the small links in a band above, then the
  logo left, the menu centred, the phone and the button right. A group shows its links in a panel
  under it: a plain group under its own name, a mega group's columns and promotion under the whole
  menu. The pointer opens a panel by hovering; a button beside the group's name opens it for
  keyboard, touch and screen readers.
- **Rail** (a narrow header on a screen 1100px or wider, as in `rearranged-layout`): one column,
  every link shown, no drawer.

The design draws no phone menu of its own. The header's enhancer appends the template's drawer as
the last child of the `<header>`, and the design only places it: `.mw-drawer` ends the logo's row,
is shown at every screen width while the header is narrow (the template hides it from 1100px of
screen), and is hidden in the wide form and the rail, which show the menu themselves. The drawer
keeps the template's look, toggle included.

## Rule by rule

- **The menu.** `data-mw-menu="main"`, its one entry the `<li>`. Each item marks `label` inside
  `link`, so the link's words are the item's label. Inside the item, `data-mw-group="children"`
  (each `label` in `link`) and the mega group's `data-mw-group="columns"` (each a `heading` over a
  `data-mw-group="links"`), with `promoLink` holding `promoImage` and `promoLabel`. The menu is
  marked once, in the bar; on a phone the template's drawer shows it.
- **The header's own fields,** by their stored names: `buttonLabel` (a link to the button's page,
  its words its label) and the list `utilityLinks` (each `label` in `link`), each marked once. The
  header's own `phone` text is left out: the design shows the main store's phone instead, as a link
  to call it (below), and leaving a field out loses nothing.
- **Site details.** The logo is `data-mw-site="logo"` inside `data-mw-site="home"`, so it links to
  the home page with the logo as its label. It is given a height (its width follows), since an SVG
  logo may have no size of its own; one too wide for its row is fitted inside it. In the wide form
  its column keeps at least 8rem and a long menu wraps, so the menu never squeezes it away. The
  phone is `data-mw-site="phone"` on an `<a>`, which Meriwether fills with the number and a `tel:`
  address.
- **Whatever the site has not set takes no room:** an empty list, a group with no links (a plain
  item shows no panel and no button), a phone, button or promotion without both its address and its
  words, and the phone and button's row when it shows neither.
- **Enhancers.** `data-mw-enhance="announcement"` on the empty element where the announcement bar
  sits, and `data-mw-enhance="header"` on the design's `<header>`, which becomes the template's
  header: it keeps the template's header behaviour and takes the template's drawer as its last
  child. The design writes none of the template's own hooks (`data-menu`, `data-drawer`): Meriwether
  adds what its behaviour needs.
- **Links.** Every address comes from the menu, a link field or Meriwether's home and phone links,
  and the logo's image from the site's details; the design writes no `href` or `src`.
- **The script.** It adds the group buttons for the wide form (named "More in …" from the item's
  label, `aria-expanded` kept true to the panel), one group open at a time, a click outside and focus
  leaving the group closing it, and Escape closing it, a panel opened by hovering included (it stays
  closed until the pointer leaves the group). When all that is wired it marks the header
  `data-ready`, and only that turns on the wide form. (Not `data-enhanced`: the template sets that
  on the same `<header>` once the page runs, whether this script ran or not.) With no script, or one
  that stops early, the header keeps its narrow form, whose drawer is the template's, so every link
  is reachable either way.
- **Motion.** None. Nothing moves, so reduced motion changes nothing.
- **Contrast and focus.** `--mw-text` on `--mw-background`, the small links `--mw-link` on
  `--mw-surface`, column headings `--mw-muted`, hover `--mw-link-hover`, the button
  `--mw-action-text` on `--mw-action` and `--mw-action-hover`: each pair one the theme check holds
  at 4.5:1. Every control shows the theme's focus ring (`--mw-focus`, its width and offset).
- **Classes.** Every element it styles has a class of its own and is styled by it: the links take
  the bar's ink by theirs (`.mh__link`, `.mh__top`, …), never by `.mh a`, which would outrank
  `.mh__button` and leave the button's words in the bar's ink.

## Theme properties used

`--mw-action`, `--mw-action-hover`, `--mw-action-text`, `--mw-background`, `--mw-border`,
`--mw-border-width`, `--mw-container-width`, `--mw-focus`, `--mw-focus-offset`, `--mw-focus-width`,
`--mw-font-body`, `--mw-gutter`, `--mw-gutter-wide`, `--mw-leading-button`, `--mw-link`,
`--mw-link-hover`, `--mw-muted`, `--mw-radius-medium`, `--mw-radius-small`, `--mw-shadow`,
`--mw-size-label`, `--mw-size-small`, `--mw-space-2`, `--mw-space-3`,
`--mw-space-4`, `--mw-space-5`, `--mw-space-6`, `--mw-space-8`, `--mw-space-9`, `--mw-space-10`,
`--mw-space-12`, `--mw-space-14`, `--mw-surface`, `--mw-text`, `--mw-weight-strong`. The header's
own measures, not theme values: the 1100px and 30rem breaks, the logo's least 8rem, the
promotion's 16rem, and the 768px of screen from which the template's drawer leaves out the small
links.
