/**
 * Steps through the feed's records as the page scrolls. While the heading's
 * column sticks below the site's header, the part is marked `is-pinned`; the
 * record at the middle of the screen is marked `is-current`; and the bar fills
 * with how far through the records the visitor is. The records are the
 * template's: this reads and marks them, and never rewrites them. With reduced
 * motion, or fewer than two records, it starts nothing and the feed stays a
 * plain list.
 */
export default function (root, { reducedMotion }) {
  const head = root.querySelector('.feed__head');
  const list = root.querySelector('.mw-feed__list');
  const cards = [...root.querySelectorAll('.mw-feed__list > .mw-card')];
  if (reducedMotion || !head || !list || cards.length < 2) return;

  let queued = false;
  const step = () => {
    queued = false;
    // The sticky header's height, which it sets while it sticks; 0 when it does not.
    const offset =
      parseFloat(getComputedStyle(root).getPropertyValue('--mw-header-height')) || 0;
    // Pinned: the part has run up under the header and the heading still sits at its sticky top.
    const top = root.getBoundingClientRect().top;
    const headTop = head.getBoundingClientRect().top;
    root.classList.toggle('is-pinned', top < offset && Math.abs(headTop - offset) < 1);

    // How far the middle of the screen is through the records, clamped to 0..1: above the
    // first record it stays at the first, past the last at the last. Never wrap it with %,
    // which would jump from the last back to the first.
    const line = offset + (window.innerHeight - offset) / 2;
    const box = list.getBoundingClientRect();
    const progress = Math.min(1, Math.max(0, (line - box.top) / Math.max(1, box.height)));
    root.style.setProperty('--feed-progress', progress.toFixed(3));

    let current = 0;
    cards.forEach((card, i) => {
      if (card.getBoundingClientRect().top <= line) current = i;
    });
    cards.forEach((card, i) => card.classList.toggle('is-current', i === current));
  };
  const queue = () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(step);
  };
  window.addEventListener('scroll', queue, { passive: true });
  window.addEventListener('resize', queue, { passive: true });
  step();
}
