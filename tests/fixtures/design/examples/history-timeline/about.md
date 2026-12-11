# History timeline

**Asked:** "Add a section telling our story year by year, as a timeline down the page, with a line
that fills in as people read."

**Part:** a placed Custom code section. It declares its own fields with its markers.

## What the design does

A heading, then the milestones down a line on the left. Each milestone has its year, its title, its
story and, if the owners add one, a photo, which sits beside the words from 900px and under them on
a phone. A faint line runs the whole length; a solid line over it fills from the top as the visitor
scrolls, its end always level with the middle of the screen, where they are reading. Each milestone
has a mark on the line beside its year.

## Rule by rule

- **Fields.** Declared by the markers, listed below: the heading (with a placeholder, so a new
  section starts with words marked "Needs copy"), and the list `milestones`, whose entry is the one
  `<li>` inside it. In each entry `year` and `title` are required before publishing; `body` is long
  text on a `<div>` (the rich text may hold paragraphs and lists, which a `<p>` cannot); `image` is
  optional, and an entry without one gives its words the whole width.
- **Links.** None written. Links inside a story come from its rich text.
- **Motion.** Scroll-driven only, in CSS, and only inside
  `@media (prefers-reduced-motion: no-preference)` and `@supports (animation-timeline: view())`: the
  fill's own `view()` timeline, ranged from the list's top reaching the middle of the screen to its
  bottom reaching it. With reduced motion, or in a browser without scroll timelines, the line is
  drawn whole and nothing moves. It moves only while the page scrolls, so it needs no pause. There
  is no script.
- **Contrast.** The heading, titles and marks use `--mw-ink-heading`, the years `--mw-ink-accent`,
  so they follow the section's band, and each pair is one the theme check holds at 4.5:1. The track
  is that ink at 20%, a decoration that carries no meaning.
- **Semantics.** An ordered list, since the order is the story, with `role="list"`: the design
  removes its numbers, and some screen readers stop announcing a list whose markers are removed. The
  year is a paragraph before its `<h3>` title. The line and the marks are decoration with no text.

## Fields

```json
[
  { "key": "heading", "kind": "text", "label": "Heading", "placeholder": "Our story" },
  {
    "key": "milestones",
    "kind": "group",
    "label": "Milestones",
    "fields": [
      { "key": "year", "kind": "text", "label": "Year", "required": true },
      { "key": "title", "kind": "text", "label": "Title", "required": true },
      { "key": "body", "kind": "longtext", "label": "Story" },
      { "key": "image", "kind": "image", "label": "Photo" }
    ]
  }
]
```

## Theme properties used

`--mw-font-heading`, `--mw-gutter`, `--mw-leading-heading`, `--mw-radius-medium`,
`--mw-radius-small`, `--mw-size-h2`, `--mw-size-h3`, `--mw-size-small`, `--mw-space-2`,
`--mw-space-4`, `--mw-space-6`, `--mw-space-8`, `--mw-space-14`, `--mw-weight-heading`,
`--mw-weight-strong`; and the band inks `--mw-ink-accent`, `--mw-ink-heading`. The timeline's own
measures, not theme values: its 48rem width (a line of reading, so the years stay near their
words), the marks' 0.4em drop (level with the first line of the year, whatever its size) and the
photo's 15rem column from 900px.
