// Run with: node --test tests/feed.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { beats, dayLog, ticker } from "../site/effects/feed.js";

const row = (time, extra) => ({
  chain_time: `2026-12-30T${time}:00+05:30`, expiry: "2027-01-05", spot: 25000, net_gex: 100, call_wall: 25500, put_wall: 24900,
  flip: 24950, ...extra,
});
const history = (rows) => ({ date: "2026-12-30", indices: { NIFTY: { nearest: rows } } });
const texts = (rows) => dayLog(history(rows)).map(({ text }) => text);

test("the log says what changed between two updates, and nothing else", () => {
  assert.deepEqual(texts([row("09:15"), row("09:45", { spot: 25010.5 })]), [
    "NIFTY 50 first update, spot 25,000.00", "NIFTY 50 spot 25,010.50 (+10.50)",
  ]);
  assert.deepEqual(texts([row("09:15"), row("09:45", { spot: 24940, call_wall: 25600, put_wall: null, net_gex: -2500 })]).slice(1), [
    "NIFTY 50 spot 24,940.00 (−60.00)", "NIFTY 50 call wall moved from 25,500 to 25,600", "NIFTY 50 put wall moved from 24,900 to –",
    "NIFTY 50 spot is now below zero gamma", "NIFTY 50 net GEX changed sign, now −2,500 Cr",
  ]);
  assert.ok(!texts([row("09:15"), row("09:45", { spot: 24940, flip: null })]).some((text) => text.includes("zero gamma")));
});

test("lines from both indices are in order of time", () => {
  const day = history([row("09:15"), row("10:15")]);
  day.indices.BANKNIFTY = { nearest: [row("09:45", { spot: 62000 })] };
  assert.deepEqual(dayLog(day).map(({ minutes }) => minutes), [555, 585, 615]);
});

test("a beat is as tall as spot's move since the update before", () => {
  const day = history([row("09:15"), row("09:45", { spot: 25040 }), row("10:15", { spot: 25020 })]);
  assert.deepEqual(beats(day, "NIFTY").map(({ points, size }) => [points, size]), [[0, 0], [40, 1], [20, 0.5]]);
  assert.deepEqual(beats(history([row("09:15")]), "NIFTY").map(({ size }) => size), [0]);
  assert.deepEqual(beats(history([]), "BANKNIFTY"), []);
});

test("the ticker starts with the time of the values and copes with missing levels", () => {
  const data = {
    chain_time: "2026-12-30T14:15:00+05:30", spot: 25105.55, net_gex: -9876.5, ratio: -0.21, call_wall: 25500, put_wall: null, flip: null,
    max_gamma: 25200, max_pain: 25200, pcr_oi: null, expected_move: null, meter: { zone: "negative" },
  };
  const entries = ticker({ indices: { NIFTY: { nearest: data } } });
  assert.deepEqual(entries[0], { name: "NIFTY 50", value: "at 14:15 IST, 30 Dec", tone: "index" });
  const values = Object.fromEntries(entries.map(({ name, value }) => [name, value]));
  assert.equal(values["Net GEX"], "−9,877 Cr");
  assert.deepEqual([values["Put wall"], values["Zero gamma"], values["Put-call ratio"], values["Expected move"]], ["–", "–", "–", "Not available"]);
});
