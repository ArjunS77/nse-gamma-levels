// Numbers that count up to their value. The page always writes the final text first. This only replays the way there,
// and puts back exactly the same text at the end. While a number is moving it has the class "counting", which greys it
// so that nobody reads it as a level.

import { moving } from "./motion.js";

const DURATION = 900;
const NUMBER = /\d[\d,]*(?:\.\d+)?/g;
// Levels, amounts and shares count. Words, dates and anything unexpected are left alone.
const COUNTABLE = /^[±+−]?[\d,.]+(?:(?:–| to )[\d,.]+)?%?(?: Cr| points from the open)?$/;
const running = new Map(); // node -> its count
const lastText = new Map();

const parse = (text) => (text.match(NUMBER) ?? []).map((part) => ({
  value: Number(part.replaceAll(",", "")), digits: (part.split(".")[1] ?? "").length,
}));
const formats = [0, 1, 2].map((digits) => new Intl.NumberFormat("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits }));

/** Ends a node's count. The final text goes in only if nobody has written a newer one meanwhile. */
function finish(node) {
  const job = running.get(node);
  if (!job) return;
  running.delete(node);
  clearTimeout(job.timer);
  if (node.textContent === job.written) node.textContent = job.final;
  node.classList.remove("counting");
}

/** Counts `node` up to the text it already has. `key` remembers the last value, so a change starts from there. */
export function count(node, key) {
  const final = node.textContent;
  // A node has one count at most. The page has just written new text, so an older count ends without touching it.
  if (running.has(node)) {
    running.get(node).written = null;
    finish(node);
  }
  const before = lastText.get(key);
  lastText.set(key, final);
  if (!moving() || document.hidden || before === final || !COUNTABLE.test(final)) return;
  const target = parse(final);
  const start = parse(before ?? "");
  const from = target.map((_, index) => (start.length === target.length ? start[index].value : 0));
  const began = performance.now();
  // A busy computer or a background tab may get no frames, so a timer ends the count without them.
  const job = { final, written: final, timer: setTimeout(() => finish(node), DURATION * 1.3) };
  running.set(node, job);

  const step = (now) => {
    if (running.get(node) !== job) return;
    const amount = Math.min(1, Math.max(0, now - began) / DURATION);
    if (amount === 1 || node.textContent !== job.written) return finish(node);
    const eased = 1 - (1 - amount) ** 4;
    let index = 0;
    job.written = final.replace(NUMBER, () => {
      const { value, digits } = target[index];
      const shown = from[index] + (value - from[index]) * eased;
      index += 1;
      return formats[Math.min(digits, 2)].format(shown);
    });
    node.textContent = job.written;
    node.classList.add("counting");
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

export const finishAll = () => [...running.keys()].forEach(finish);
document.addEventListener("visibilitychange", () => document.hidden && finishAll());
addEventListener("beforeprint", finishAll);
