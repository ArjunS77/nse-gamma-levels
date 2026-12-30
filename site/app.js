// Loads the levels and draws them. The effects (effects.js) only listen to the events sent from here, so the page
// works without them.
import * as L from "./logic.js";
import * as holo from "./effects/hologram.js";

const NAMES = { NIFTY: "NIFTY 50", BANKNIFTY: "BANK NIFTY" };
const RELOAD_MS = 2 * 60000;
const css = getComputedStyle(document.documentElement);
const colour = (name) => css.getPropertyValue(`--${name}`).trim();
const INK = colour("text");
const MUTED = colour("muted");
const LINE = colour("line");
const POSITIVE = colour("positive");
const NEGATIVE = colour("negative");
const CALL = colour("call");
const PUT = colour("put");
const FLIP = colour("flip");
const MOVE = colour("move");
const FLIP_BAND = colour("flip-band");
const RING_REACH = 0.05; // a ring is empty when spot is this far from its level

Chart.defaults.color = MUTED;
Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
Chart.defaults.font.size = 11;
Chart.defaults.animation = false;
Chart.defaults.maintainAspectRatio = false;
Object.assign(Chart.defaults.plugins.tooltip, { enabled: false, external: holo.tooltip, displayColors: false });
Chart.defaults.plugins.legend.display = false;

let latest = null;
let history = null;
const cards = new Map();
const tell = (name, detail) => document.dispatchEvent(new CustomEvent(`levels:${name}`, { detail }));

/* ---- Loading ---- */

async function getJson(path) {
  // The changing query stops GitHub Pages' 10-minute cache from serving an old file.
  const response = await fetch(`data/${path}?t=${Math.floor(Date.now() / 60000)}`, { cache: "no-store" });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

async function load() {
  try {
    const fresh = await getJson("latest.json");
    if (latest && fresh.generated_at === latest.generated_at) {
      tell("checked", { time: Date.now() });
      return refreshAges();
    }
    history = await getJson(`history/${fresh.history_date}.json`);
    latest = fresh;
    render();
    tell("loaded", { latest, history });
  } catch (error) {
    console.error(error);
    tell("failed", { time: Date.now() });
    if (!latest) {
      const status = document.getElementById("market");
      status.textContent = "The newest levels could not be loaded. Reload to try again. Check the update time below.";
      status.classList.add("failed");
    }
  }
  refreshAges();
}

/* ---- Cards ---- */

function render() {
  // The page arrives with a plain table of the levels, which the full cards replace.
  if (!cards.size) document.getElementById("cards").replaceChildren();
  for (const symbol of Object.keys(latest.indices)) {
    if (!cards.has(symbol)) cards.set(symbol, createCard(symbol));
    drawCard(cards.get(symbol));
  }
  drawParticipants(latest.participants);
}

function createCard(symbol) {
  const root = document.getElementById("card-template").content.cloneNode(true).querySelector("article");
  const card = { symbol, root, view: "nearest", charts: {}, find: (selector) => root.querySelector(selector) };
  card.find(".name").textContent = card.find(".name").dataset.text = NAMES[symbol] ?? symbol;
  card.find(".toggle").setAttribute("aria-label", `${NAMES[symbol] ?? symbol} expiries`);
  for (const button of root.querySelectorAll(".toggle button")) {
    button.addEventListener("click", () => {
      card.view = button.dataset.view;
      drawCard(card);
      refreshAges();
    });
  }
  document.getElementById("cards").append(root);
  return card;
}

function drawCard(card) {
  const views = latest.indices[card.symbol];
  if (!views[card.view]) card.view = "nearest";
  const data = views[card.view];
  for (const button of card.root.querySelectorAll(".toggle button")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === card.view));
    button.disabled = !views[button.dataset.view];
  }
  card.find(".expiry").textContent =
    card.view === "all"
      ? `All ${data.expiry_count} expiries combined, from ${L.dayLabel(data.expiry, true)}`
      : `Expiry ${L.dayLabel(data.expiry, true)}, ${data.monthly ? "monthly" : "weekly"}`;
  card.find(".spot").textContent = L.price(data.spot);

  const { zone, name, text } = data.meter;
  card.root.className = `index-card ${zone}`;
  card.find(".regime").className = `regime ${zone}`;
  card.find(".regime-icon").textContent = { positive: "+", negative: "−", neutral: "0" }[zone];
  card.find(".regime-name").textContent = name;
  card.find(".regime-text").textContent = text;
  card.find(".net-gex").textContent = `${L.signed(data.net_gex)} Cr`;
  card.find(".net-share").textContent = `${L.share(data.ratio)} of total GEX`;

  const move = L.moveBand(data);
  card.find(".move-title").textContent = move.title;
  card.find(".move-band").textContent = move.band;
  card.find(".move-note").textContent = move.low == null
    ? "Aims to contain the end of the session about two days in three."
    : `±${L.level(move.points)} points from spot. Aims to contain the end of the session about two days in three.`;

  drawLevels(card, data);
  drawWalls(card, data.walls);
  drawMeter(card, data);
  drawSplit(card, views);
  drawBars(card, data);
  drawDay(card);
  tell("drawn", { symbol: card.symbol, root: card.root, data });
}

function fillTiles(list, tiles) {
  list.replaceChildren(
    ...tiles.map(([name, value, note, key]) => {
      const tile = element("div");
      const label = element("dt", name);
      if (key?.ring) {
        tile.className = `reactor ${key.ring}${value.length > 9 ? " wide" : ""}`;
        label.append(reactorRing(key.closeness));
      } else if (key) {
        const mark = element("i", "", key === "diamond" ? "diamond" : "");
        if (key !== "diamond") mark.style.background = key;
        label.prepend(mark);
      }
      tile.append(label, element("dd", value, "value"), element("dd", note, "note"));
      return tile;
    }),
  );
}

/** The moving parts of a ring: dots, teeth, and an arc that is `closeness` (0 to 1) full. */
function reactorRing(closeness) {
  const rig = element("span", "", "rig");
  rig.setAttribute("aria-hidden", "true");
  const layer = (name, parts) => `<svg class="${name}" viewBox="-50 -50 100 100">${parts}</svg>`;
  const circle = (name, radius, extra = "") => `<circle class="${name}" r="${radius}" pathLength="100" ${extra}/>`;
  const full = `transform="rotate(-90)" stroke-dasharray="100" stroke-dashoffset="${(100 - closeness * 100).toFixed(1)}"`;
  const sparks = (count, radius, size) => Array.from({ length: count }, (_, i) => {
    const [turn, far] = [i * 2.4, radius + (i % 3) * 1.7];
    return `<circle cx="${(far * Math.cos(turn)).toFixed(1)}" cy="${(far * Math.sin(turn)).toFixed(1)}" r="${size - (i % 3) * 0.35}"/>`;
  }).join("");
  rig.innerHTML = [
    '<i class="halo"></i>',
    layer("", circle("track", 44) + (closeness > 0 ? circle("soft", 44, full) + circle("arc", 44, full) : "")),
    layer("teeth-layer", circle("teeth", 38.5)),
    layer("bracket-layer", circle("bracket", 48)),
    layer("sparks sparks-a", sparks(6, 46, 1.5)),
    layer("sparks sparks-b", sparks(5, 40, 1.2)),
  ].join("");
  return rig;
}

function drawLevels(card, data) {
  const ring = (name, at) => ({ ring: name, closeness: at == null ? 0 : Math.max(0, 1 - Math.abs(at / data.spot - 1) / RING_REACH) });
  fillTiles(card.find(".levels"), [
    ["Call wall", L.level(data.call_wall), L.distance(data.call_wall, data.spot, "None above spot"), ring("call", data.call_wall)],
    ["Zero gamma", data.flip == null ? "–" : `${L.level(data.flip_low)}–${L.level(data.flip_high)}`,
      data.flip == null ? "None within 10% of spot" : `Crosses at ${L.level(data.flip)}`, ring("flip", data.flip)],
    ["Put wall", L.level(data.put_wall), L.distance(data.put_wall, data.spot, "None below spot"), ring("put", data.put_wall)],
    ["Max gamma strike", L.level(data.max_gamma), L.distance(data.max_gamma, data.spot, "Not available"), "diamond"],
    ["Max pain", L.level(data.max_pain), L.distance(data.max_pain, data.spot)],
    ["Put-call ratio", L.ratio(data.pcr_oi), "By open interest"],
  ]);
}

function drawMeter(card, data) {
  const { percentile, days, sessions, zone, name } = data.meter;
  const width = data.neutral_width;
  const gauge = card.find(".gauge");
  gauge.setAttribute("aria-label", `${name}: ${L.share(data.ratio)} on a dial from −30% to +30%`);
  const [left, right] = [L.dialAt(-width), L.dialAt(width)];
  for (const [part, from, to] of [["negative", 0, left], ["neutral", left, right], ["positive", right, 100]]) {
    const arc = gauge.querySelector(`path.${part}`);
    arc.setAttribute("stroke-dasharray", `${Math.max(to - from - 0.6, 0)} 200`);
    arc.setAttribute("stroke-dashoffset", String(-from - 0.3));
  }
  // The dial's middle, 50, is straight up. Each step is 1.8 of its 180 degrees.
  card.find(".needle").setAttribute("transform", `rotate(${(L.dialAt(data.ratio) - 50) * 1.8})`);
  const title = card.find(".meter-name");
  title.textContent = `${name}, ${L.share(data.ratio)}`;
  title.prepend(element("i", "", `box ${zone}`));
  const ranked = percentile != null;
  card.find(".meter-note").textContent = ranked
    ? `Similar days are the past ones with ${L.sessionSpan(sessions)} to expiry.`
    : "There are no past days to compare it with yet.";
  fillTiles(card.find(".meter-facts"), [
    ["Net GEX", `${L.signed(data.net_gex)} Cr`, "Per 1% move"],
    ["Percentile", ranked ? String(percentile) : "–", ranked ? `Of ${days} similar days` : "0 lowest, 100 highest"],
    ["Neutral zone", `±${(width * 100).toFixed(1)}%`, "Usual half-hour change"],
    ["Latest data", L.dayLabel(L.istParts(Date.parse(data.chain_time)).date, true), ""],
  ]);
}

function drawWalls(card, walls) {
  card.find(".walls").hidden = !walls;
  if (!walls) return;
  const count = Math.max(walls.call.length, walls.put.length);
  card.find(".walls tbody").replaceChildren(
    ...Array.from({ length: count }, (_, rank) => {
      const row = element("tr");
      const head = element("th", rank ? `Wall ${rank}` : "Main");
      head.scope = "row";
      const cells = [walls.call[rank], walls.put[rank]].flatMap((wall) => (wall ? [L.level(wall[0]), L.signed(wall[1])] : ["–", "–"]));
      row.append(head, ...cells.map((text) => element("td", text)));
      return row;
    }),
  );
}

function drawSplit(card, views) {
  const split = views.all?.split;
  card.find(".split").hidden = !split;
  if (!split) return;
  const { expiry, monthly } = views.nearest;
  const names = { nearest: `Nearest (${L.dayLabel(expiry)})`, all: `All ${views.all.expiry_count}`, later: "All but nearest" };
  card.find(".split tbody").replaceChildren(
    ...Object.entries(names).map(([key, name]) => {
      const row = element("tr");
      const head = element("th", name);
      head.scope = "row";
      const { net_gex, ratio, share } = split[key];
      row.append(head, ...[`${L.signed(net_gex)} Cr`, L.share(ratio), `${(share * 100).toFixed(0)}%`].map((text) => element("td", text)));
      return row;
    }),
  );
  card.find(".split-note").textContent = monthly
    ? `The nearest expiry, ${L.dayLabel(expiry)}, is the monthly one.`
    : `The nearest expiry, ${L.dayLabel(expiry)}, is a weekly one.`;
}

function refreshAges() {
  if (!latest) return;
  const now = Date.now();
  const status = L.marketStatus(now, latest.market);
  const line = document.getElementById("market");
  line.classList.toggle("open", status.isOpen);
  line.textContent = status.isOpen
    ? `Market open. Updates every ${latest.refresh_minutes} minutes.`
    : "Market closed. Showing the last levels.";
  let warned = false;
  for (const card of cards.values()) {
    const data = latest.indices[card.symbol][card.view];
    const age = L.freshness(data.chain_time, now, latest.market, latest.stale_minutes);
    const alert = card.find(".alert");
    if (alert.textContent !== age.text) alert.textContent = age.text;
    alert.hidden = !age.warn;
    card.find(".updated").textContent = age.warn ? "" : age.text;
    warned ||= age.warn;
  }
  tell("status", { isOpen: status.isOpen, warned });
}

/* ---- Net GEX by strike ---- */

function levelMarks(data) {
  return [
    { at: data.spot, name: "Spot", colour: INK, solid: true },
    { at: data.call_wall, name: "Call wall", colour: CALL },
    { at: data.put_wall, name: "Put wall", colour: PUT },
    { at: data.flip, name: "Zero gamma", colour: FLIP },
  ].filter((mark) => mark.at != null);
}

/** Draws each level across the plot, with its name and value in the margin on the right. */
const levelLines = {
  id: "levelLines",
  afterDatasetsDraw(chart, _args, options) {
    const { ctx, chartArea: area, scales } = chart;
    const marks = options.marks ?? [];
    ctx.save();
    ctx.globalAlpha = holo.shown(chart);
    for (const { low, high, colour: fill } of options.bands ?? []) {
      const top = scales.y.getPixelForValue(high);
      ctx.fillStyle = fill;
      ctx.fillRect(area.left, top, area.right - area.left, scales.y.getPixelForValue(low) - top);
    }
    ctx.restore();
    const lineAt = marks.map((mark) => scales.y.getPixelForValue(mark.at));
    const textAt = L.spread(lineAt, 30, area.top + 14, area.bottom - 14);
    ctx.save();
    ctx.globalAlpha = holo.shown(chart);
    ctx.textBaseline = "middle";
    marks.forEach((mark, index) => {
      const y = lineAt[index];
      ctx.lineWidth = mark.solid ? 2 : 1.75;
      ctx.setLineDash(mark.solid ? [] : [6, 4]);
      ctx.strokeStyle = ctx.shadowColor = mark.colour;
      ctx.shadowBlur = 12;
      ctx.beginPath();
      ctx.moveTo(area.left, y);
      ctx.lineTo(area.right, y);
      ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.setLineDash([]);
      ctx.lineWidth = 1;
      ctx.strokeStyle = MUTED;
      ctx.beginPath();
      ctx.moveTo(area.right, y);
      ctx.lineTo(area.right + 8, textAt[index]);
      ctx.stroke();
      ctx.fillStyle = MUTED;
      ctx.font = `11px ${Chart.defaults.font.family}`;
      ctx.fillText(mark.name, area.right + 11, textAt[index] - 7);
      ctx.fillStyle = INK;
      ctx.font = `600 12px ${Chart.defaults.font.family}`;
      ctx.fillText(L.level(mark.at), area.right + 11, textAt[index] + 7);
    });
    if (options.maxGamma != null) drawDiamond(ctx, area.left, scales.y.getPixelForValue(options.maxGamma));
    ctx.restore();
  },
};

/** Marks the max gamma strike at the left edge, next to its strike label. */
function drawDiamond(ctx, x, y) {
  ctx.beginPath();
  ctx.moveTo(x, y - 6);
  ctx.lineTo(x + 6, y);
  ctx.lineTo(x, y + 6);
  ctx.lineTo(x - 6, y);
  ctx.closePath();
  ctx.fillStyle = INK;
  ctx.strokeStyle = colour("card");
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.fill();
}

function drawBars(card, data) {
  const points = data.strikes.map(([strike, call, put]) => ({ x: call + put, y: strike, call, put }));
  const strikes = points.map((point) => point.y);
  const step = Math.min(...strikes.slice(1).map((strike, i) => strike - strikes[i]));
  const marks = levelMarks(data);
  const move = L.moveBand(data);
  card.find(".band-key").hidden = move.low == null;
  const bands = [];
  if (move.low != null) bands.push({ low: move.low, high: move.high, colour: MOVE });
  if (data.flip != null) bands.push({ low: data.flip_low, high: data.flip_high, colour: FLIP_BAND });
  const config = {
    type: "bar",
    data: {
      datasets: [{
        data: points,
        borderColor: points.map((point) => (point.x >= 0 ? POSITIVE : NEGATIVE)),
        backgroundColor: (bar) => holo.energy(bar.raw?.x >= 0 ? POSITIVE : NEGATIVE, 0.35, 1, true)(bar),
        borderRadius: 2, barPercentage: 0.8, categoryPercentage: 1, maxBarThickness: 18,
      }],
    },
    options: {
      indexAxis: "y",
      layout: { padding: { right: 78 } },
      interaction: { mode: "nearest", axis: "y", intersect: false },
      scales: {
        x: {
          grid: { color: (tick) => (tick.tick.value === 0 ? MUTED : LINE), drawTicks: false },
          border: { display: false },
          ticks: { maxTicksLimit: 5, maxRotation: 0, padding: 6, callback: (value) => L.signed(value) },
          title: { display: true, text: "Rs crore per 1% move" },
        },
        y: {
          type: "linear", min: strikes[0] - step, max: strikes.at(-1) + step,
          grid: { display: false }, border: { display: false },
          ticks: { maxTicksLimit: 12, includeBounds: false, padding: 6, callback: (value) => L.level(value) },
        },
      },
      plugins: {
        levelLines: { marks, bands, maxGamma: data.max_gamma },
        tooltip: {
          callbacks: {
            title: ([item]) => `Strike ${L.level(item.raw.y)}${item.raw.y === data.max_gamma ? ", max gamma" : ""}`,
            label: ({ raw }) => [
              `Net ${L.signed(raw.x)} Cr`, `Calls ${L.signed(raw.call)} Cr`, `Puts ${L.signed(raw.put)} Cr`,
            ],
          },
        },
      },
    },
    plugins: [holo.reveal, holo.glow, holo.laser, levelLines],
  };
  card.charts.bars?.destroy();
  const canvas = card.find(".bars canvas");
  canvas.setAttribute(
    "aria-label",
    `Net GEX by strike. ${marks.map((mark) => `${mark.name} ${L.level(mark.at)}`).join(", ")}, Max gamma strike ${L.level(data.max_gamma)}. The table below has every value.`,
  );
  card.charts.bars = new Chart(canvas, config);
  holo.drawOnSight(card.charts.bars);

  card.find(".strikes tbody").replaceChildren(
    ...[...points].reverse().map((point) => {
      const row = element("tr");
      const strike = element("th", L.level(point.y));
      strike.scope = "row";
      row.append(strike, ...[point.call, point.put, point.x].map((value) => element("td", L.signed(value))));
      return row;
    }),
  );
}

/* ---- Levels through the day ---- */

function drawDay(card) {
  const rows = L.dayRows(history.indices[card.symbol]?.[card.view] ?? []);
  const [open, close] = [L.toMinutes(latest.market.open), L.toMinutes(latest.market.close)];
  const today = L.istParts(Date.now()).date === history.date;
  card.find(".day-title").textContent = today ? "Levels through today" : `Levels through ${L.dayLabel(history.date)}`;

  const notes = [];
  if (rows.length === 1) notes.push("One snapshot so far. Lines appear as more are added.");
  const shownExpiry = latest.indices[card.symbol][card.view].expiry;
  if (rows.length && card.view === "nearest" && rows[0].expiry !== shownExpiry) {
    notes.push(`This chart is for the ${L.dayLabel(rows[0].expiry)} contract, which has expired.`);
  }
  if (!rows.length) notes.push("No snapshots for this day.");
  card.find(".day-note").textContent = notes.join(" ");

  const dot = rows.length > 1 ? 2 : 5;
  const series = (name, field, borderColor, extra = {}) => ({
    label: name, data: rows.map((row) => ({ x: row.minutes, y: row[field] })), borderColor,
    backgroundColor: borderColor, borderWidth: 2, pointBackgroundColor: borderColor, pointRadius: dot, pointHoverRadius: 6, clip: 10, ...extra,
  });
  const config = {
    type: "line",
    data: {
      datasets: [
        series("Spot", "spot", INK, { borderWidth: 2.5, tension: 0.2, fill: "start", backgroundColor: holo.energy("#19e6ff", 0.24, 0) }),
        series("Zero gamma", "flip", FLIP),
        series("Put wall", "put_wall", PUT, { stepped: true, borderDash: [6, 5] }),
        series("Call wall", "call_wall", CALL, { stepped: true }),
      ],
    },
    options: {
      interaction: { mode: "index", intersect: false },
      scales: {
        x: {
          type: "linear", min: open - 5, max: Math.max(close + 5, ...rows.map((row) => row.minutes + 5)),
          grid: { display: false }, border: { color: LINE },
          afterBuildTicks: (axis) => {
            axis.ticks = ["09:15", "11:00", "12:30", "14:00", "15:30"].map((time) => ({ value: L.toMinutes(time) }));
          },
          ticks: { autoSkip: false, maxRotation: 0, callback: (value) => L.clockLabel(value) },
        },
        y: {
          grace: "12%", grid: { color: LINE, drawTicks: false }, border: { display: false },
          ticks: { maxTicksLimit: 6, padding: 6, callback: (value) => L.level(value) },
        },
      },
      plugins: {
        tooltip: {
          displayColors: true,
          itemSort: (a, b) => b.raw.y - a.raw.y,
          callbacks: {
            title: ([item]) => `${L.clockLabel(item.raw.x)} IST`,
            label: ({ raw, dataset }) => `${L.level(raw.y)}  ${dataset.label}`,
          },
        },
      },
    },
    plugins: [holo.reveal, holo.glow, holo.laser],
  };
  card.charts.day?.destroy();
  const canvas = card.find(".day canvas");
  canvas.setAttribute("aria-label", `Spot, call wall, put wall and zero gamma at ${rows.length} times on ${L.dayLabel(history.date)}.`);
  card.charts.day = new Chart(canvas, config);
  holo.drawOnSight(card.charts.day);
}

/* ---- Participant-wise open interest ---- */

const HOLDERS = {
  FII: "Foreign institutions", Pro: "Brokers' own trading", Client: "Retail and other clients", DII: "Domestic institutions",
};

function drawParticipants(data) {
  const section = document.getElementById("participants");
  section.hidden = !data;
  if (!data) return;
  const groups = Object.entries(HOLDERS).map(([key, about]) => ({ key, about, ...data.groups[key] }));
  const largest = Math.max(...groups.flatMap((group) => [Math.abs(group.call_net), Math.abs(group.put_net)]), 1);

  const holding = (net) => {
    const side = net >= 0 ? "long" : "short";
    const cell = element("td");
    const track = element("span", "", "track");
    const bar = element("i", "", side);
    bar.style.width = `${(Math.abs(net) / largest) * 48}%`;
    track.append(bar);
    cell.append(element("span", `${L.lakh(net)} ${side}`, "holding"), track);
    return cell;
  };
  const table = element("table", "", "holders");
  const head = element("tr");
  for (const title of ["Who", "Net calls", "Net puts"]) {
    const cell = element("th", title);
    cell.scope = "col";
    head.append(cell);
  }
  const body = element("tbody");
  for (const group of groups) {
    const row = element("tr");
    const who = element("th", group.key, "who");
    who.scope = "row";
    who.append(element("small", group.about));
    row.append(who, holding(group.call_net), holding(group.put_net));
    body.append(row);
  }
  const top = element("thead");
  top.append(head);
  table.append(top, body);
  section.replaceChildren(
    element("h2", "Who holds index options"),
    element("p", `End-of-day context for ${L.dayLabel(data.date, true)}, in contracts. This is not per strike and is not used in the levels above.`, "muted"),
    element("p", "NSE reports it once a day for all index options together, not only NIFTY and BANKNIFTY.", "muted"),
    table,
  );
}

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

// The charts' labels are drawn once, so draw them again when the page's own font arrives.
document.fonts.ready.then(() => {
  for (const { charts } of cards.values()) for (const chart of Object.values(charts)) chart.update("none");
});

load();
setInterval(load, RELOAD_MS);
document.addEventListener("visibilitychange", () => document.hidden || load());
