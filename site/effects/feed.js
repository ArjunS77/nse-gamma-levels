// What the ticker, the log and the pulse say, worked out from the published levels. Pure functions, checked by
// tests/feed.test.mjs. Nothing here is made up or predicted: every line is a published value or a change between two.

import * as L from "../logic.js";

const NAMES = { NIFTY: "NIFTY 50", BANKNIFTY: "BANK NIFTY" };
const WALLS = { call_wall: "call wall", put_wall: "put wall" };

/** The day's changes for every index, oldest first: [{ minutes, text }]. Nearest expiry only. */
export function dayLog(history) {
  const lines = [];
  for (const [symbol, views] of Object.entries(history.indices)) {
    let before = null;
    for (const row of L.dayRows(views.nearest ?? [])) {
      const say = (text) => lines.push({ minutes: row.minutes, text: `${NAMES[symbol] ?? symbol} ${text}` });
      if (!before) {
        say(`first update, spot ${L.price(row.spot)}`);
      } else {
        const change = row.spot - before.spot;
        say(`spot ${L.price(row.spot)} (${change < 0 ? "−" : "+"}${L.price(Math.abs(change))})`);
        for (const [field, name] of Object.entries(WALLS)) {
          if (row[field] !== before[field]) say(`${name} moved from ${L.level(before[field])} to ${L.level(row[field])}`);
        }
        const side = (one) => (one.flip == null ? 0 : Math.sign(one.spot - one.flip));
        if (side(row) && side(before) && side(row) !== side(before)) {
          say(`spot is now ${side(row) > 0 ? "above" : "below"} zero gamma`);
        }
        if (Math.sign(row.net_gex) !== Math.sign(before.net_gex)) say(`net GEX changed sign, now ${L.signed(row.net_gex)} Cr`);
      }
      before = row;
    }
  }
  return lines.sort((a, b) => a.minutes - b.minutes); // the sort keeps the order of lines from the same time
}

/** One beat per update: how far spot moved since the update before, from 0 to 1 of the day's biggest such move. */
export function beats(history, symbol) {
  const rows = L.dayRows(history.indices[symbol]?.nearest ?? []);
  const moves = rows.map((row, index) => (index ? Math.abs(row.spot - rows[index - 1].spot) : 0));
  const largest = Math.max(...moves, 0);
  return rows.map((row, index) => ({ minutes: row.minutes, points: moves[index], size: largest ? moves[index] / largest : 0 }));
}

/** The ticker's entries: [{ name, value, tone }]. The first says how old the values are. */
export function ticker(latest) {
  const entries = [];
  for (const [symbol, { nearest: data }] of Object.entries(latest.indices)) {
    const chain = L.istParts(Date.parse(data.chain_time));
    entries.push(
      { name: NAMES[symbol] ?? symbol, value: `at ${L.clockLabel(chain.minutes)} IST, ${L.dayLabel(chain.date)}`, tone: "index" },
      { name: "Spot", value: L.price(data.spot) },
      { name: "Net GEX", value: `${L.signed(data.net_gex)} Cr`, tone: data.meter.zone },
      { name: "Of total GEX", value: L.share(data.ratio), tone: data.meter.zone },
      { name: "Call wall", value: L.level(data.call_wall) },
      { name: "Put wall", value: L.level(data.put_wall) },
      { name: "Zero gamma", value: data.flip == null ? "–" : `${L.level(data.flip_low)}–${L.level(data.flip_high)}` },
      { name: "Max gamma strike", value: L.level(data.max_gamma) },
      { name: "Max pain", value: L.level(data.max_pain) },
      { name: "Put-call ratio", value: L.ratio(data.pcr_oi) },
      { name: L.moveBand(data).title, value: L.moveBand(data).band },
    );
  }
  return entries;
}
