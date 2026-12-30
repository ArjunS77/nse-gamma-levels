// The walls as a radar picture: spot in the centre, call walls above, put walls below. How far a dot is from the centre
// is its real distance from spot, and its size is its share of the biggest wall's net GEX.

import * as L from "../logic.js";
import { moving, onSlowFrame, onVisible } from "./motion.js";

const TURN = 5.5; // seconds for one sweep
const [CYAN, CALL, PUT, INK, MUTED] = ["#19e6ff", "#8dff2a", "#ff2bd6", "#eafcff", "#93b7c6"];
const TAU = Math.PI * 2;

export function createRadar(canvas) {
  const ctx = canvas.getContext("2d");
  let blips = [];
  let reach = 0.05;
  let step = 0.01; // the gap between the rings
  let visible = false;
  let base = null; // the rings and labels, drawn once per size

  function update(data) {
    canvas.hidden = !data.walls;
    if (!data.walls) return;
    const all = [...data.walls.call, ...data.walls.put];
    const largest = Math.max(...all.map(([, size]) => Math.abs(size)), 1);
    const gap = ([strike]) => Math.abs(strike / data.spot - 1);
    const furthest = Math.max(...all.map(gap), 0.005);
    step = [0.0025, 0.005, 0.01, 0.02, 0.05].find((one) => furthest / one <= 4) ?? 0.1;
    reach = Math.ceil(furthest / step) * step;
    const side = (walls, colour, from) => [...walls]
      .map((wall, rank) => ({ wall, rank }))
      .sort((a, b) => a.wall[0] - b.wall[0]) // neighbours in price sit next to each other
      .map(({ wall, rank }, index, { length }) => ({
        rank, colour, strike: wall[0], far: gap(wall) / reach, size: Math.sqrt(Math.abs(wall[1]) / largest),
        turn: from + ((index + 0.6) / (length + 0.2)) * Math.PI,
      }));
    blips = [...side(data.walls.call, CALL, Math.PI), ...side(data.walls.put, PUT, 0)];
    canvas.setAttribute("aria-label", `Radar of the walls out to ${Number((reach * 100).toFixed(2))}% from spot. The table below has every value.`);
    base = null;
    draw(1.5);
  }

  function drawBase(size, scale, radius) {
    base = document.createElement("canvas");
    base.width = base.height = size * scale;
    const back = base.getContext("2d");
    back.scale(scale, scale);
    back.translate(size / 2, size / 2);
    const fill = back.createRadialGradient(0, 0, 0, 0, 0, radius);
    fill.addColorStop(0, "#19e6ff24");
    fill.addColorStop(1, "#19e6ff08");
    back.fillStyle = fill;
    back.beginPath();
    back.arc(0, 0, radius, 0, TAU);
    back.fill();
    back.strokeStyle = CYAN;
    back.fillStyle = MUTED;
    back.font = '10px "JetBrains Mono", monospace';
    const rings = Math.round(reach / step);
    for (let ring = 1; ring <= rings; ring++) {
      const part = ring / rings;
      back.globalAlpha = part === 1 ? 0.75 : 0.28;
      back.lineWidth = part === 1 ? 1.5 : 1;
      back.beginPath();
      back.arc(0, 0, radius * part, 0, TAU);
      back.stroke();
      back.globalAlpha = 1;
      back.fillText(`${Number((ring * step * 100).toFixed(2))}%`, radius * part * 0.985 + 3, -3);
    }
    back.globalAlpha = 0.28;
    back.beginPath();
    back.moveTo(-radius, 0);
    back.lineTo(radius, 0);
    back.moveTo(0, -radius);
    back.lineTo(0, radius);
    back.stroke();
    back.globalAlpha = 0.6;
    for (let i = 0; i < 72; i++) {
      const [turn, length] = [(i / 72) * TAU, i % 6 ? 3 : 7];
      back.beginPath();
      back.moveTo(Math.cos(turn) * radius, Math.sin(turn) * radius);
      back.lineTo(Math.cos(turn) * (radius + length), Math.sin(turn) * (radius + length));
      back.stroke();
    }
  }

  function draw(time) {
    const size = canvas.clientWidth;
    if (!size || !blips.length) return;
    const scale = Math.min(devicePixelRatio, 2);
    if (canvas.width !== Math.round(size * scale)) {
      canvas.width = canvas.height = Math.round(size * scale);
      base = null;
    }
    const radius = size / 2 - 28;
    if (!base) drawBase(size, scale, radius);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(base, 0, 0);
    ctx.setTransform(scale, 0, 0, scale, (size / 2) * scale, (size / 2) * scale);

    const sweep = ((time / TURN) % 1) * TAU;
    if (moving()) {
      const trail = ctx.createConicGradient(sweep, 0, 0);
      trail.addColorStop(0, "#19e6ff00");
      trail.addColorStop(0.78, "#19e6ff00");
      trail.addColorStop(1, "#19e6ff70");
      ctx.fillStyle = trail;
      ctx.beginPath();
      ctx.arc(0, 0, radius, 0, TAU);
      ctx.fill();
      ctx.strokeStyle = INK;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(Math.cos(sweep) * radius, Math.sin(sweep) * radius);
      ctx.stroke();
    }

    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    for (const { rank, colour, strike, far, size: big, turn } of blips) {
      // Bright as the sweep passes, then fading until it comes round again.
      const since = moving() ? ((sweep - turn + TAU * 2) % TAU) / TAU : 0;
      const light = Math.max(0.34, Math.exp(-since * 3.2));
      const [x, y] = [Math.cos(turn) * far * radius, Math.sin(turn) * far * radius];
      const dot = 2.5 + big * 5;
      ctx.fillStyle = colour;
      ctx.globalAlpha = light * 0.28;
      ctx.beginPath();
      ctx.arc(x, y, dot * 2.3, 0, TAU);
      ctx.fill();
      ctx.globalAlpha = light;
      ctx.beginPath();
      ctx.arc(x, y, dot, 0, TAU);
      ctx.fill();
      if (rank === 0) {
        ctx.globalAlpha = 1;
        ctx.strokeStyle = colour;
        ctx.lineWidth = 1.2;
        ctx.strokeRect(x - dot - 5, y - dot - 5, dot * 2 + 10, dot * 2 + 10);
      }
      if (rank === 0 || light > 0.5) {
        ctx.globalAlpha = rank === 0 ? 1 : (light - 0.5) * 2;
        ctx.font = `${rank === 0 ? "700 11px" : "10px"} "JetBrains Mono", monospace`;
        ctx.lineWidth = 3;
        ctx.strokeStyle = "#020308";
        const at = y + (y <= 0 ? -dot - 13 : dot + 14);
        ctx.strokeText(L.level(strike), x, at);
        ctx.fillStyle = INK;
        ctx.fillText(L.level(strike), x, at);
      }
    }
    ctx.globalAlpha = 1;
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.arc(0, 0, 3, 0, TAU);
    ctx.fill();
  }

  onVisible(canvas, (_, now) => { visible = now; });
  onSlowFrame((time) => visible && draw(time));
  return { update, redraw: () => { base = null; draw(1.5); } };
}
