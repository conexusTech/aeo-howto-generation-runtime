# Redesigned header

**Asked:** "Redo our header: logo on the left, the menu in the middle with its drop-downs, our small
links along the top, and the phone number and our booking button on the right."

**Part:** the header.

## What the design does

The announcement bar, when the site has one, sits above the header. The header lays itself out by
its own width, so it works across the top of the page and in a layout's narrow rail:

- **Narrow** (a phone, or any header under 1100px wide): the logo and a **Menu** button opening a
  drawer with the whole menu, every group's links shown under its name, the small links, the phone
  and the button. The drawer is a `<details>`, so it works with no script.
- **Wide** (a header 1100px or wider, once the script has run): the small links in a band above, then the
  logo left, the menu centred, the phone and the button right. A group shows its links in a panel
  under it: a plain group under its own name, a mega group's columns and promotion under the whole
  menu. The pointer opens a panel by hovering; a button beside the group's name opens it for
  keyboard, touch and screen readers.
- **Rail** (a narrow header on a screen 1100px or wider, as in `rearranged-layout`): one column,
  every link shown, no drawer.

## Rule by rule

- **The menu.** `data-mw-menu="main"`, its one entry the `<li>`. Each item marks `label` inside
  `link`, so the link's words are the item's label. Inside the item, `data-mw-group="children"`
  (each `label` in `link`) and the mega group's `data-mw-group="columns"` (each a `heading` over a
  `data-mw-group="links"`), with `promoLink` holding `promoImage` and `promoLabel`. The menu is
  marked twice, once for the bar and once for the drawer, and only one is shown at a time.
- **The header's own fields,** by their stored names: `buttonLabel` (a link to the button's page,
  its words its label) and the list `utilityLinks` (each `label` in `link`), each marked in the bar
  and again in the drawer. The header's own `phone` text is left out: the design shows the main
  store's phone instead, as a link to call it (below), and leaving a field out loses nothing.
- **Site details.** The logo is `data-mw-site="logo"` inside `data-mw-site="home"`, so it links to
  the home page with the logo as its label. The phone is `data-mw-site="phone"` on an `<a>`, which
  Meriwether fills with the number and a `tel:` address.
- **Whatever the site has not set takes no room:** an empty list, a group with no links (a plain
  item shows no panel and no button), a phone, button or promotion without both its address and its
  words.
- **Enhancers.** `data-mw-enhance="announcement"` on the empty element where the announcement bar
  sits, and `data-mw-enhance="header"` on the header's own element, so the template's header
  behaviour is mounted around it. The bar and the drawer's menus are marked `data-menu="bar"` and
  `data-menu="drawer"`, the names the template's own header gives them.
- **Links.** Every address comes from the menu, a link field or Meriwether's home and phone links,
  and the logo's image from the site's details; the design writes no `href` or `src`.
- **The script.** It adds the group buttons for the wide form (named "More in …" from the item's
  label, `aria-expanded` kept true to the panel), one group open at a time, a click outside and focus
  leaving the group closing it, and Escape closing it, a panel opened by hovering included (it stays
  closed until the pointer leaves the group). When all that is wired it marks the header
  `data-enhanced`, and only that turns on the wide form. With no script, or one that stops early,
  the header keeps its narrow form, whose drawer needs none, so every link is reachable either way.
- **Motion.** None. Nothing moves, so reduced motion changes nothing.
- **Contrast and focus.** `--mw-text` on `--mw-background`, the small links `--mw-link` on
  `--mw-surface`, column headings `--mw-muted`, hover `--mw-link-hover`, the button
  `--mw-action-text` on `--mw-action` and `--mw-action-hover`: each pair one the theme check holds
  at 4.5:1. Every control shows the theme's focus ring (`--mw-focus`, its width and offset).

## Theme properties used

`--mw-action`, `--mw-action-hover`, `--mw-action-text`, `--mw-background`, `--mw-border`,
`--mw-border-width`, `--mw-container-width`, `--mw-focus`, `--mw-focus-offset`, `--mw-focus-width`,
`--mw-font-body`, `--mw-gutter`, `--mw-gutter-wide`, `--mw-leading-button`, `--mw-link`,
`--mw-link-hover`, `--mw-muted`, `--mw-radius-medium`, `--mw-radius-small`, `--mw-shadow`,
`--mw-size-label`, `--mw-size-small`, `--mw-space-2`, `--mw-space-3`,
`--mw-space-4`, `--mw-space-5`, `--mw-space-6`, `--mw-space-8`, `--mw-space-9`, `--mw-space-10`,
`--mw-space-12`, `--mw-space-14`, `--mw-surface`, `--mw-text`, `--mw-weight-strong`. The header's own
measures, not theme values: the 1100px and 30rem breaks, the promotion's 16rem, and the drawer's
`75vh`, the most of the screen it takes before it scrolls inside itself.
