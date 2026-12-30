// Starts the effects and feeds them. app.js loads and draws the levels and announces it with "levels:" events. Nothing
// here changes a number, and if any part fails the page still shows every level.

import { boot } from "./effects/boot.js";
import { count, finishAll } from "./effects/counters.js";
import * as hud from "./effects/hud.js";
import { level, moving, nextLevel, onFrame, onLevel } from "./effects/motion.js";
import { startPointer } from "./effects/pointer.js";
import { createRadar } from "./effects/radar.js";
import { isOn, setSound, sound } from "./effects/sound.js";

const root = document.documentElement;
const byId = (id) => document.getElementById(id);
const shown = new Map(); // symbol -> the data its card shows
let world = null;
let loaded = null;
let failed = false;

/** Runs one part. A part that breaks is reported and left out. */
function attempt(part) {
  try {
    return part();
  } catch (error) {
    console.error(error);
    return null;
  }
}

/* ---- Header buttons ---- */

function setUpButtons() {
  const [fx, speaker] = [byId("fx"), byId("sound")];
  const label = () => {
    fx.textContent = `FX ${level()}`;
    fx.setAttribute("aria-label", `Effects: ${level()}. Press to change.`);
    speaker.textContent = isOn() ? "Sound on" : "Sound off";
    speaker.setAttribute("aria-pressed", String(isOn()));
  };
  fx.addEventListener("click", () => {
    nextLevel();
    label();
  });
  speaker.addEventListener("click", () => {
    setSound(!isOn());
    label();
  });
  document.addEventListener("click", ({ target }) => target.closest("button, summary, a") && sound("click"));
  label();
  fx.hidden = speaker.hidden = false;
}

/* ---- Panels ---- */

const opened = Promise.withResolvers();
const watcher = new IntersectionObserver((entries) => {
  let delay = 0;
  for (const { target, isIntersecting } of entries) {
    if (!isIntersecting) continue;
    watcher.unobserve(target);
    target.style.setProperty("--delay", `${delay}s`);
    target.classList.add("seen");
    delay += 0.07;
  }
}, { rootMargin: "0px 0px -30px" });

/** Hides panels until they are first seen, then lets them build. `from` is the side they fly in from. */
function introduce(nodes, from = "0px") {
  nodes.forEach((node, index) => {
    node.style.setProperty("--from", from);
    node.style.setProperty("--sweep", `${-((index * 2.3) % 9)}s`);
    opened.promise.then(() => watcher.observe(node));
  });
}

/* ---- The 3D world ---- */

/** The page then keeps its plain black background and closes the gap for the core. */
function withoutWorld() {
  root.classList.remove("fx-world");
  root.classList.add("no-world");
}

async function startWorld() {
  const canvas = byId("world");
  if (!canvas.getContext("webgl2")) throw new Error("This browser cannot draw the 3D scene.");
  const { createWorld } = await import("./effects/world.js");
  const made = createWorld(canvas, level());
  // The core stays in the gap the layout leaves for it. While starting up it sits behind the reactor.
  const place = () => {
    const gap = document.querySelector(".core-window").getBoundingClientRect();
    made.setAnchor(root.dataset.boot || !gap.height ? 0.42 : (gap.top + gap.height / 2) / innerHeight);
  };
  const still = () => moving() || made.still();
  const fit = () => {
    made.resize(innerWidth, innerHeight);
    place();
    still();
  };
  const refresh = () => {
    if (shown.size) made.update([shown.get("NIFTY"), shown.get("BANKNIFTY")]);
    still();
  };
  fit();
  addEventListener("resize", fit);
  addEventListener("scroll", () => {
    made.scroll(scrollY / innerHeight);
    place();
    still();
  }, { passive: true });
  addEventListener("pointermove", ({ clientX, clientY }) => {
    made.point((clientX / innerWidth) * 2 - 1, (clientY / innerHeight) * 2 - 1);
  }, { passive: true });
  onFrame((time, delta) => made.frame(time, delta));
  onLevel((now) => {
    made.setLevel(now);
    fit();
  });
  canvas.addEventListener("webglcontextlost", withoutWorld);
  root.classList.add("fx-world");
  world = { ...made, place, refresh };
  if (root.dataset.boot) made.power(0);
  refresh();
}

/* ---- Listening to the page ---- */

const pointer = attempt(() => startPointer({ sound })) ?? { panels() {} };
const pulse = attempt(() => hud.createPulse(document.querySelector(".pulse")));
const log = attempt(() => hud.createLog(document.querySelector(".terminal")));
const radars = new Map();

document.addEventListener("levels:drawn", ({ detail: { symbol, root: card, data } }) => {
  if (!radars.has(symbol)) {
    const left = radars.size === 0;
    radars.set(symbol, attempt(() => createRadar(card.querySelector(".radar"))));
    const parts = [...card.querySelectorAll(".panel, .reactors")];
    introduce(parts, left ? "-90px" : "90px");
    pointer.panels(parts.filter((part) => part.matches(".panel")), left ? 2 : -2);
  }
  attempt(() => radars.get(symbol)?.update(data));
  shown.set(symbol, data);
  attempt(() => world?.refresh());
  const numbers = [...card.querySelectorAll(".spot, .net-gex, .move-band, .tiles .value")];
  opened.promise.then(() => attempt(() => {
    numbers.forEach((node, index) => node.isConnected && count(node, `${symbol} ${index}`));
  }));
});

document.addEventListener("levels:loaded", ({ detail: { latest, history } }) => {
  const first = !loaded;
  loaded = latest;
  attempt(() => hud.drawTicker(latest));
  attempt(() => pulse?.update(latest, history));
  opened.promise.then(() => attempt(() => log?.update(history)));
  if (first) return;
  world?.wave();
  sound("data");
  log?.say("new levels arrived");
});
document.addEventListener("levels:checked", () => log?.say("checked, no newer levels yet"));
document.addEventListener("levels:failed", () => {
  failed = true;
  log?.say("could not reach the levels, will try again");
});
document.addEventListener("levels:status", ({ detail }) => attempt(() => hud.setBeacon(detail)));

onLevel(() => {
  finishAll();
  pulse?.redraw();
  for (const radar of radars.values()) radar?.redraw();
});
// The canvases' labels are drawn once, so draw them again when the page's own font arrives.
document.fonts.ready.then(() => [...radars.values()].forEach((radar) => radar?.redraw()));

/* ---- Start ---- */

const names = { NIFTY: "NIFTY 50", BANKNIFTY: "BANK NIFTY" };

/** The start-up screen's lines. Each one says what has really happened by the time it is shown. */
function bootLines() {
  const strikes = (symbol) => shown.has(symbol) && `${names[symbol]}: ${shown.get(symbol).strikes.length} strikes on the grid`;
  return [
    world ? "3D core online" : "3D core still loading",
    loaded ? "Level feed connected" : failed ? "Level feed not reachable" : "Waiting for the level feed",
    strikes("NIFTY"), strikes("BANKNIFTY"),
    "Estimates for information, not investment advice",
  ];
}

root.classList.add("fx-ready");
byId("bay").hidden = false;
attempt(setUpButtons);
attempt(hud.startClock);
introduce([...document.querySelectorAll(".bay .panel")], "0px");
introduce([byId("participants"), ...document.querySelectorAll("footer .panel")]);
pointer.panels([byId("participants"), ...document.querySelectorAll(".bay .panel")]);
startWorld().catch((error) => {
  console.warn(error);
  withoutWorld();
});

boot({
  lines: bootLines,
  sound,
  onCharge: (amount) => world?.power(amount * 0.8),
  onOpen() {
    root.classList.add("opening");
    setTimeout(() => root.classList.remove("opening"), 2500);
    opened.resolve();
    world?.power(1);
    world?.wave();
    setTimeout(() => world?.place(), 60);
  },
}).catch((error) => {
  console.error(error);
  delete root.dataset.boot;
  opened.resolve();
});
