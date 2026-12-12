# Scroll-turned 3D product

**Asked:** "Open our product page with the product in 3D that turns as people scroll, with a
headline, a short line about it and a button to buy."

**Part:** a placed Custom code section. It declares its own fields with its markers.

## What the design does

The words on one side (the other below them on a phone), the product on a square stage. Until the
model has loaded, and always when script does not run, the still image shows in its place. Once it
has loaded, the view turns round the model as the page scrolls the section up or down the screen,
half a turn each way, and the model turns slowly on its own, like a turntable; a **Pause turning**
button on the stage, shown at the same moment, stops that. The model faces the visitor only while
nothing has turned it: before it loads, and with reduced motion.

## Rule by rule

- **Fields.** Declared by the markers, listed below, each named with `data-mw-label`: the headline
  (an `<h1>`, as the section opens its page; Meriwether draws it as `<h2>` anywhere else) and the
  button's link and words are required before publishing; the text is long text on a `<div>` and has
  a placeholder as its hint; the still image and the model are optional, and the stage takes no room with
  neither.
- **The model.** `data-mw-kind="model"` on `<model-viewer>`, which Meriwether fills with the `.glb`
  file's address and its alt text. The design writes only how it is shown: `camera-orbit`
  facing front, no interaction prompt, the turntable's speed. The still is a separate
  image beside it, not inside it, because Meriwether fills the model's element whole.
- **Links.** The button's address comes from its link field and its words from a text field inside
  it, since a Custom code link field holds only an address; the design writes no `href`, `src` or
  `poster`. A button without both its address and its words takes no room.
- **The script.** Imports `@google/model-viewer` by name (the site serves it itself) and nothing
  else; it reads the stage's position to turn the view, by `camera-orbit` and never by
  `orientation` (model-viewer 4.4 throws on each change of `orientation` after load and stops
  redrawing), and holds no address. It returns early if the model has no file, so the still stays.
- **Reduced motion.** When `reducedMotion` is true the script starts nothing: the model stays as the
  HTML set it, still and facing front, with no turntable and no pause button.
- **The pause control.** The turntable plays by itself for more than five seconds, so it has a
  visible button that stops and restarts it. The button is in the HTML, `hidden`, and shown only
  when the turntable starts, once the model has loaded, so it never appears where nothing moves. The scroll turning stops when
  scrolling stops, so it needs no pause.
- **Contrast.** The headline uses `--mw-ink-heading`, which follows the section's band; the button
  the band's button inks, falling back to the theme's action colours. The pause button is
  `--mw-text` on the stage's `--mw-surface`, with the theme's focus ring, whatever the band. Each
  pair is one the theme check holds at 4.5:1.

## Fields

```json
[
  { "key": "headline", "kind": "text", "label": "Headline", "required": true },
  {
    "key": "text",
    "kind": "longtext",
    "label": "Text",
    "placeholder": "Two sentences on what makes it worth a closer look."
  },
  { "key": "link", "kind": "link", "label": "Button link", "required": true },
  { "key": "buttonLabel", "kind": "text", "label": "Button words", "required": true },
  { "key": "still", "kind": "image", "label": "Still image" },
  { "key": "model", "kind": "model", "label": "3D model" }
]
```

## Theme properties used

`--mw-action`, `--mw-action-hover`, `--mw-action-text`, `--mw-border`, `--mw-border-width`,
`--mw-container-width`, `--mw-focus`, `--mw-focus-offset`, `--mw-focus-width`, `--mw-font-heading`,
`--mw-gutter`, `--mw-gutter-wide`, `--mw-leading-button`, `--mw-leading-heading`,
`--mw-radius-large`, `--mw-radius-small`, `--mw-size-h1`, `--mw-size-lead`, `--mw-size-small`,
`--mw-space-3`, `--mw-space-6`, `--mw-space-8`, `--mw-space-10`, `--mw-space-12`, `--mw-space-15`,
`--mw-surface`, `--mw-text`, `--mw-weight-heading`, `--mw-weight-strong`; and the band inks
`--mw-ink-button`, `--mw-ink-button-hover`, `--mw-ink-button-text`, `--mw-ink-heading`,
`--mw-ring`.
