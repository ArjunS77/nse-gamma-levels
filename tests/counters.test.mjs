// Run with: node --test tests/counters.test.mjs
// The count-up must never leave a wrong number on the page, even when the computer is too busy to draw frames.
import assert from "node:assert/strict";
import test from "node:test";

let clock = 0;
let frames = [];
let timers = [];
const listeners = {};
Object.assign(globalThis, {
  document: { documentElement: { dataset: { fx: "full" } }, hidden: false, addEventListener: (name, run) => { listeners[name] = run; } },
  addEventListener() {},
  requestAnimationFrame: (run) => frames.push(run),
  setTimeout: (run, ms) => timers.push({ run, at: clock + ms }),
  clearTimeout: (id) => { if (id) timers[id - 1] = null; },
});
Object.defineProperty(globalThis, "performance", { value: { now: () => clock } });
const { count, finishAll } = await import("../site/effects/counters.js");

const makeNode = (textContent) => {
  const names = new Set();
  return { textContent, names, classList: { add: (name) => names.add(name), remove: (name) => names.delete(name) } };
};
const frame = (ms) => {
  clock += ms;
  const due = frames;
  frames = [];
  for (const run of due) run(clock);
};
/** Time passes without a single frame, as on a busy computer or in a background tab. */
const stall = (ms) => {
  clock += ms;
  timers.forEach((timer, index) => {
    if (timer && timer.at <= clock) {
      timers[index] = null;
      timer.run();
    }
  });
};

test("it ends on exactly the text the page wrote", () => {
  for (const text of ["25,078.65", "+14,170 Cr", "−1,24,430 Cr", "24,905–24,970", "±123 points from the open", "0.53", "86"]) {
    const node = makeNode(text);
    count(node, `end ${text}`);
    frame(100);
    assert.notEqual(node.textContent, text);
    assert.ok(node.names.has("counting"));
    for (let i = 0; i < 30; i++) frame(100);
    assert.equal(node.textContent, text);
    assert.ok(!node.names.has("counting"));
  }
});

test("a new value wins over a count that is still running, with or without frames", () => {
  for (const wait of [() => stall(5000), () => { for (let i = 0; i < 30; i++) frame(100); }]) {
    const node = makeNode("+14,170 Cr");
    count(node, "switch");
    frame(100);
    node.textContent = "+12,537 Cr";
    count(node, "switch");
    wait();
    assert.equal(node.textContent, "+12,537 Cr");
    assert.ok(!node.names.has("counting"));
    node.textContent = "+9 Cr";
    count(node, "switch");
    wait();
    node.textContent = "Not available"; // does not count, and must stop what was running
    count(node, "switch");
    wait();
    assert.equal(node.textContent, "Not available");
  }
});

test("an older count that runs out of time does not bring its number back", () => {
  // The page changes a number while it is counting, at any moment, and frames come only now and then.
  for (let changed = 0; changed <= 1800; changed += 100) {
    for (let gap = 100; gap <= 1800; gap += 100) {
      const node = makeNode("+14,170 Cr");
      count(node, `late ${changed} ${gap}`);
      frame(50);
      stall(changed);
      node.textContent = "+12,537 Cr";
      count(node, `late ${changed} ${gap}`);
      stall(gap);
      for (let i = 0; i < 30; i++) frame(100);
      stall(3000);
      assert.equal(node.textContent, "+12,537 Cr", `changed after ${changed} ms, then ${gap} ms without a frame`);
    }
  }
});

test("words and dates are left alone, and a hidden tab gets the final number at once", () => {
  for (const text of ["30 Dec 2026", "Not available", "–"]) {
    const node = makeNode(text);
    count(node, `word ${text}`);
    frame(100);
    assert.equal(node.textContent, text);
  }
  const node = makeNode("25,500");
  count(node, "hidden");
  frame(100);
  document.hidden = true;
  listeners.visibilitychange();
  assert.equal(node.textContent, "25,500");
  document.hidden = false;
  finishAll();
});
