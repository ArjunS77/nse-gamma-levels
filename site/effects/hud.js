// The header's clock and beacon, the ticker, the pulse and the log.

import * as L from "../logic.js";
import * as feed from "./feed.js";
import { clamp, moving, onSlowFrame, onVisible } from "./motion.js";

const byId = (id) => document.getElementById(id);

/* ---- Clock and beacon ---- */

export function startClock() {
  const clock = byId("clock");
  clock.hidden = false;
  const tick = () => {
    const shifted = new Date(Date.now() + 330 * 60000);
    clock.textContent = `${shifted.toISOString().slice(11, 19)} IST`;
  };
  tick();
  setInterval(tick, 1000);
}

/** LIVE only while the market is open and the levels are fresh. */
export function setBeacon({ isOpen, warned }) {
  const beacon = byId("beacon");
  const live = isOpen && !warned;
  beacon.hidden = false;
  beacon.classList.toggle("live", live);
  beacon.textContent = live ? "LIVE" : warned ? "OLD DATA" : "CLOSED";
}

/* ---- Ticker ---- */

export function drawTicker(latest) {
  const strip = () => {
    const row = document.createElement("div");
    for (const { name, value, tone } of feed.ticker(latest)) {
      const item = document.createElement("span");
      const number = document.createElement("b");
      number.textContent = value;
      if (tone === "index") item.className = "index";
      else if (tone) number.className = tone;
      item.append(name, number);
      row.append(item);
    }
    return row;
  };
  const track = document.createElement("div");
  track.className = "ticker-track";
  track.append(strip(), strip()); // the second copy follows the first, so the loop has no gap
  const ticker = byId("ticker");
  ticker.replaceChildren(track);
  ticker.hidden = false;
  track.style.setProperty("--run", `${Math.round(track.scrollWidth / 2 / 55)}s`);
}

/* ---- Pulse ---- */

export function createPulse(section) {
  const canvas = section.querySelector("canvas");
  const note = section.querySelector("p");
  const ctx = canvas.getContext("2d");
  let trace = [];
  let visible = false;
  let ends = [555, 930];

  /** The line's height at every point across, from -1 to 1. Each update makes one heartbeat. */
  function build(beats) {
    const count = 420;
    trace = Array.from({ length: count }, (_, i) => {
      const at = ends[0] + ((ends[1] - ends[0]) * i) / (count - 1);
      let height = 0;
      for (const { minutes, size } of beats) {
        const off = (at - minutes) / 4.2;
        if (Math.abs(off) > 3.2) continue;
        const bump = (centre, width) => Math.exp(-(((off - centre) / width) ** 2));
        height += (0.1 + 0.9 * size) * (bump(0, 0.26) - 0.32 * bump(0.62, 0.24) - 0.18 * bump(-0.6, 0.2) + 0.16 * bump(1.9, 0.5));
      }
      return height;
    });
  }

  function draw(time) {
    const [width, height] = [canvas.clientWidth, canvas.clientHeight];
    if (!width || !trace.length) return;
    const scale = Math.min(devicePixelRatio, 2);
    if (canvas.width !== Math.round(width * scale)) {
      canvas.width = Math.round(width * scale);
      canvas.height = Math.round(height * scale);
    }
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const at = (i) => [(i / (trace.length - 1)) * width, height * 0.7 - trace[i] * height * 0.6];
    const stroke = (from, to, colour, size) => {
      ctx.strokeStyle = colour;
      ctx.lineWidth = size;
      ctx.beginPath();
      for (let i = from; i <= to; i++) ctx.lineTo(...at(i));
      ctx.stroke();
    };
    ctx.lineJoin = "round";
    stroke(0, trace.length - 1, "#19e6ff59", 1.25);
    if (!moving()) return stroke(0, trace.length - 1, "#19e6ff", 1.75);
    const head = Math.floor(((time / 4.5) % 1.12) * trace.length);
    for (let part = 0; part < 6; part++) {
      const [from, to] = [head - 78 + part * 13, head - 65 + part * 13].map((i) => clamp(i, 0, trace.length - 1));
      if (from >= to) continue;
      ctx.globalAlpha = (part + 1) / 6;
      stroke(from, to, "#19e6ff40", 7);
      stroke(from, to, "#bdf7ff", 2);
    }
    ctx.globalAlpha = 1;
    if (head < trace.length) {
      const [x, y] = at(head);
      ctx.fillStyle = "#eafcff";
      ctx.shadowColor = "#19e6ff";
      ctx.shadowBlur = 14;
      ctx.beginPath();
      ctx.arc(x, y, 3, 0, 7);
      ctx.fill();
      ctx.shadowBlur = 0;
    }
  }

  onVisible(canvas, (_, now) => { visible = now; });
  onSlowFrame((time) => visible && draw(time));
  return {
    update(latest, history) {
      const symbol = Object.keys(latest.indices)[0];
      const beats = feed.beats(history, symbol);
      ends = [L.toMinutes(latest.market.open) - 12, L.toMinutes(latest.market.close) + 25];
      build(beats);
      const biggest = Math.max(...beats.map(({ points }) => points), 0);
      note.textContent = `${L.dayLabel(history.date)}, one beat per update. Taller beats are bigger ${symbol} moves, up to ${L.level(biggest)} points.`;
      canvas.setAttribute("aria-label", `A heartbeat line with ${beats.length} beats.`);
      draw(0);
    },
    redraw: () => draw(0),
  };
}

/* ---- Log ---- */

export function createLog(section) {
  const list = section.querySelector("ol");
  const queue = [];
  let typing = false;

  function add({ minutes, text }) {
    const row = document.createElement("li");
    const time = document.createElement("time");
    time.textContent = L.clockLabel(minutes).padStart(5, "0");
    const words = document.createTextNode(` ${text}`);
    row.append(time, words);
    list.append(row);
    while (list.children.length > 90) list.firstChild.remove();
    return words;
  }

  // Follow the newest line, unless the reader has scrolled up.
  const atEnd = () => list.scrollHeight - list.scrollTop - list.clientHeight < 40;

  async function type() {
    if (typing) return;
    typing = true;
    while (queue.length) {
      const line = queue.shift();
      const follow = atEnd();
      const words = add(line);
      if (moving() && !document.hidden) {
        const whole = words.data;
        // The newest line is in view before it is typed, so typing does not move the list.
        if (follow) list.scrollTop = list.scrollHeight;
        for (let end = 6; end < whole.length; end += 6) {
          words.data = whole.slice(0, end);
          await new Promise((done) => setTimeout(done, 28));
        }
        words.data = whole;
        await new Promise((done) => setTimeout(done, 40));
      }
      if (follow) list.scrollTop = list.scrollHeight;
    }
    typing = false;
  }

  const now = () => L.istParts(Date.now()).minutes;
  let known = "";
  return {
    update(history) {
      const lines = feed.dayLog(history);
      const seen = known === history.date ? list.dataset.lines : 0;
      known = history.date;
      list.dataset.lines = lines.length;
      queue.push(...lines.slice(seen));
      type();
    },
    say(text) {
      queue.push({ minutes: now(), text });
      type();
    },
  };
}
