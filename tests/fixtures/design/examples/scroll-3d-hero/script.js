import '@google/model-viewer';

/**
 * Once loaded, the product model turns as the page scrolls the section up or
 * down the screen, half a turn each way, and slowly on its own, like a
 * turntable: that plays for more than five seconds, so it has a pause button,
 * shown when the turntable starts. With reduced motion it stays still, facing
 * front, and nothing starts.
 */
export default function (root, { reducedMotion }) {
  const stage = root.querySelector('.turn__stage');
  const model = root.querySelector('model-viewer');
  if (!stage || !model || !model.getAttribute('src')) return;

  // The still image shows until the model is ready to take its place.
  const ready = () => {
    stage.setAttribute('data-ready', '');
    // The HTML already faces it front: reduced motion keeps that and starts nothing.
    if (!reducedMotion) startTurning(root, stage, model);
  };
  // A model already in the cache may have loaded before this ran.
  if (model.loaded) ready();
  else model.addEventListener('load', ready, { once: true });
}

function startTurning(root, stage, model) {
  let queued = false;
  const turn = () => {
    queued = false;
    const box = stage.getBoundingClientRect();
    const reach = (window.innerHeight + box.height) / 2;
    const offset =
      (box.top + box.height / 2 - window.innerHeight / 2) / reach;
    if (Math.abs(offset) > 1) return;
    model.setAttribute('orientation', `0deg 0deg ${Math.round(offset * -180)}deg`);
  };
  window.addEventListener(
    'scroll',
    () => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(turn);
    },
    { passive: true },
  );
  turn();

  const pause = root.querySelector('.turn__pause');
  if (!pause) return;
  model.setAttribute('auto-rotate', '');
  pause.hidden = false;
  pause.addEventListener('click', () => {
    const turning = model.hasAttribute('auto-rotate');
    model.toggleAttribute('auto-rotate', !turning);
    pause.textContent = turning ? 'Turn again' : 'Pause turning';
  });
}
