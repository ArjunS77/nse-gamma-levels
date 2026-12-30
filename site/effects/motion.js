// How much moves, and the one animation loop that every effect shares.
//
//   full   everything
//   lite   a simpler 3D scene and no custom cursor. The default on phones.
//   still  nothing moves. The default for people who ask their device for less motion.
//
// index.html sets the first level before the page is drawn. The FX button changes it.

const root = document.documentElement;
const LEVELS = ["full", "lite", "still"];
const tasks = new Set();
const listeners = new Set();
let running = false;
let last = 0;

export const level = () => root.dataset.fx;
export const moving = () => level() !== "still";

export function nextLevel() {
  root.dataset.fx = LEVELS[(LEVELS.indexOf(level()) + 1) % LEVELS.length];
  try {
    localStorage.setItem("fx", level());
  } catch { /* private windows may refuse. The choice then lasts for this visit. */ }
  for (const listener of listeners) listener(level());
  start();
}

/** Calls `listener` after the level changes. */
export const onLevel = (listener) => listeners.add(listener);

/** Calls `task(seconds, delta)` on every frame, unless the level is still. Returns a function that stops it. */
export function onFrame(task) {
  tasks.add(task);
  start();
  return () => tasks.delete(task);
}

/** Like onFrame, for small drawings that look the same at 30 pictures a second. */
export function onSlowFrame(task) {
  let waited = 0;
  return onFrame((time, delta) => {
    waited += delta;
    if (waited < 0.028) return;
    task(time, waited);
    waited = 0;
  });
}

function start() {
  if (running || !moving() || !tasks.size) return;
  running = true;
  last = performance.now();
  requestAnimationFrame(frame);
}

function frame(now) {
  running = moving() && tasks.size > 0;
  if (!running) return;
  requestAnimationFrame(frame);
  // A tab that was in the background comes back with a huge gap, which would make everything jump.
  const delta = Math.min(Math.max(now - last, 0) / 1000, 0.05);
  last = now;
  for (const task of tasks) {
    try {
      task(now / 1000, delta);
    } catch (error) {
      console.error(error);
      tasks.delete(task); // one broken effect must not stop the others
    }
  }
}

/** Calls `seen(element, isVisible)` as an element enters or leaves the screen. */
export function onVisible(element, seen, margin = "0px") {
  const observer = new IntersectionObserver(([entry]) => seen(element, entry.isIntersecting), { rootMargin: margin });
  observer.observe(element);
  return () => observer.disconnect();
}

export const mix = (from, to, amount) => from + (to - from) * amount;
export const clamp = (value, low = 0, high = 1) => Math.min(high, Math.max(low, value));
