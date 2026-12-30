// How the charts look: glow, a laser under the mouse, a glitching tooltip, and lines that draw themselves the first
// time a chart is seen. The numbers and the axes stay in app.js.

import { clamp, moving, onVisible } from "./motion.js";

const DRAW_MS = 1100;
const states = new WeakMap(); // chart -> { shown: 0 to 1, stop }

/** How much of the chart has been drawn, from 0 to 1. */
export const shown = (chart) => states.get(chart)?.shown ?? 1;

/** Keeps a new chart empty until it is on the screen, then draws it from left to right (or outwards from zero). */
export function drawOnSight(chart) {
  if (!moving()) return;
  const state = { shown: 0 };
  states.set(chart, state);
  const stop = onVisible(chart.canvas, (_, visible) => {
    if (!visible) return;
    stop();
    const began = performance.now();
    const finish = setTimeout(() => step(began + DRAW_MS), DRAW_MS * 2); // in case the tab is in the background
    const step = (now) => {
      if (state.shown === 1 || !chart.ctx) return; // finished, or replaced by a newer chart
      const amount = clamp((now - began) / DRAW_MS);
      state.shown = 1 - (1 - amount) ** 3;
      chart.draw();
      if (amount < 1) requestAnimationFrame(step);
      else clearTimeout(finish);
    };
    requestAnimationFrame(step);
  }, "-40px");
}
addEventListener("beforeprint", () => {
  for (const chart of Object.values(Chart.instances)) {
    if (states.has(chart)) states.get(chart).shown = 1;
    chart.draw();
  }
});

/** Shows only the part drawn so far, with a bright edge. It must be the first plugin in the list. */
export const reveal = {
  id: "reveal",
  beforeDatasetsDraw(chart) {
    const { ctx, chartArea: area, scales } = chart;
    const amount = shown(chart);
    ctx.save();
    if (amount >= 1) return;
    const sideways = chart.config.type === "bar";
    const from = sideways ? scales.x.getPixelForValue(0) : area.left;
    const left = sideways ? from - (from - area.left) * amount : area.left - 10;
    const right = from + (area.right - from) * amount;
    ctx.strokeStyle = "#eafcff";
    ctx.shadowColor = "#19e6ff";
    ctx.shadowBlur = 18;
    ctx.lineWidth = 1.5;
    for (const x of sideways ? [left, right] : [right]) line(ctx, x, area.top, x, area.bottom);
    ctx.shadowBlur = 0;
    ctx.beginPath();
    ctx.rect(left, 0, right - left, chart.height);
    ctx.clip();
  },
  afterDatasetsDraw: (chart) => chart.ctx.restore(),
};

/** Neon glow behind bars and lines. */
export const glow = {
  id: "glow",
  beforeDatasetDraw({ ctx }, { meta }) {
    ctx.save();
    if (meta.type === "bar") {
      for (const bar of meta.data) {
        const { x, y, base, height } = bar.getProps(["x", "y", "base", "height"], true);
        ctx.shadowColor = ctx.fillStyle = bar.options.borderColor;
        ctx.shadowBlur = 16;
        ctx.globalAlpha = 0.5;
        ctx.fillRect(Math.min(x, base), y - height / 2, Math.abs(x - base), height);
      }
      ctx.globalAlpha = 1;
      ctx.shadowBlur = 0;
    } else {
      ctx.shadowColor = meta.dataset.options.borderColor;
      ctx.shadowBlur = 14;
    }
  },
  afterDatasetDraw: ({ ctx }) => ctx.restore(),
};

/** A fill that is bright at one end and fades out at the other. `horizontal` runs it from zero to the bar's tip. */
export function energy(colour, from, to, horizontal) {
  return ({ chart, raw }) => {
    const { ctx, chartArea: area, scales } = chart;
    if (!area) return colour;
    const [start, end] = horizontal ? [scales.x.getPixelForValue(0), scales.x.getPixelForValue(raw.x)] : [area.top, area.bottom];
    if (![start, end].every(Number.isFinite) || start === end) return colour;
    const fill = horizontal ? ctx.createLinearGradient(start, 0, end, 0) : ctx.createLinearGradient(0, start, 0, end);
    fill.addColorStop(0, alpha(colour, from));
    fill.addColorStop(1, alpha(colour, to));
    return fill;
  };
}

const alpha = (hex, amount) => hex + Math.round(amount * 255).toString(16).padStart(2, "0");

/** A beam through whatever is under the mouse: across at that strike, or down at that time. */
export const laser = {
  id: "laser",
  beforeDatasetsDraw(chart) {
    const [active] = chart.tooltip?.getActiveElements() ?? [];
    if (!active) return;
    const { ctx, chartArea: area } = chart;
    const { x, y } = active.element;
    const across = chart.config.type === "bar";
    const ends = across ? [area.left, y, area.right, y] : [x, area.top, x, area.bottom];
    ctx.save();
    ctx.shadowColor = "#ff2bd6";
    ctx.shadowBlur = 16;
    for (const [width, colour] of [[7, "#ff2bd62e"], [1.5, "#ff8fec"]]) {
      ctx.lineWidth = width;
      ctx.strokeStyle = colour;
      line(ctx, ...ends);
    }
    ctx.restore();
  },
};

function line(ctx, x1, y1, x2, y2) {
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
}

/** Chart.js passes the words of its own tooltip here, and they are shown in a glitching box instead. */
export function tooltip({ chart, tooltip: tip }) {
  const frame = chart.canvas.parentNode;
  let box = frame.querySelector(".holo-tip");
  if (!box) {
    box = document.createElement("div");
    box.className = "holo-tip";
    box.setAttribute("aria-hidden", "true"); // the table and the canvas label carry the same values
    frame.append(box);
  }
  if (!tip.opacity) {
    box.classList.remove("on");
    box.dataset.title = "";
    return;
  }
  const title = tip.title.join(" ");
  if (box.dataset.title !== title) {
    box.dataset.title = title;
    const heading = document.createElement("strong");
    heading.textContent = title;
    const rows = tip.body.flatMap(({ lines }, index) => lines.map((text) => {
      const row = document.createElement("span");
      if (tip.options.displayColors) {
        const dot = document.createElement("i");
        dot.style.background = tip.labelColors[index].borderColor;
        row.append(dot);
      }
      row.append(text);
      return row;
    }));
    box.replaceChildren(heading, ...rows);
    box.classList.remove("on");
    void box.offsetWidth; // starts the animation again
  }
  box.classList.add("on");
  const [width, height] = [box.offsetWidth, box.offsetHeight];
  const right = tip.caretX + 18 + width <= chart.width;
  box.style.left = `${clamp(right ? tip.caretX + 18 : tip.caretX - 18 - width, 0, Math.max(chart.width - width, 0))}px`;
  box.style.top = `${clamp(tip.caretY - height / 2, 0, Math.max(chart.height - height, 0))}px`;
}
