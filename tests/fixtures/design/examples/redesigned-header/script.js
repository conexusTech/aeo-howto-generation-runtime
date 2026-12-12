/**
 * The wide menu's groups, as a disclosure navigation: each group with links
 * gets a button beside its name that opens and closes its panel. One group is
 * open at a time; Escape, a click outside or focus leaving the group closes
 * it. The pointer opens a panel by hovering, which needs no script; Escape
 * dismisses that too, until the pointer leaves the group.
 * Once all that is wired, the header is marked `data-ready`, which is what
 * turns on its wide form: until then it keeps its narrow form, whose menu is
 * the template's drawer. (Not `data-enhanced`: the template's header sets
 * that on this same <header> once the page runs, whether this script ran or
 * not.)
 * Nothing here moves, so reduced motion changes nothing.
 */
export default function (root) {
  const header = root.querySelector('.mh');
  const items = [...root.querySelectorAll('.mh__nav .mh__item')];
  const buttonOf = (item) => item.querySelector('.mh__expand');
  const setOpen = (item, open) => {
    item.toggleAttribute('data-open', open);
    buttonOf(item)?.setAttribute('aria-expanded', String(open));
  };
  const closeAll = (except) => {
    for (const item of items) if (item !== except) setOpen(item, false);
  };

  for (const item of items) {
    item.addEventListener('pointerleave', () =>
      item.removeAttribute('data-dismissed'),
    );
    const button = buttonOf(item);
    if (!button || !item.querySelector('.mh__panel a[href]')) continue;
    const name = item.querySelector('.mh__top')?.textContent?.trim();
    if (name) button.setAttribute('aria-label', `More in ${name}`);
    button.hidden = false;
    button.addEventListener('click', () => {
      const open = !item.hasAttribute('data-open');
      closeAll(item);
      setOpen(item, open);
    });
    item.addEventListener('focusout', (event) => {
      if (!item.contains(event.relatedTarget)) setOpen(item, false);
    });
  }

  // On the document, not the header: a hovered panel is open while focus is elsewhere.
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    for (const item of items) {
      if (item.matches(':hover')) item.setAttribute('data-dismissed', '');
      if (!item.hasAttribute('data-open')) continue;
      const focused = item.contains(document.activeElement);
      setOpen(item, false);
      if (focused) buttonOf(item)?.focus();
    }
  });

  document.addEventListener('click', (event) => {
    if (!root.contains(event.target)) closeAll();
  });

  header?.setAttribute('data-ready', '');
}
