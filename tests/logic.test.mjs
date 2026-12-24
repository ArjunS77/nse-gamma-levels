// Run with: node --test tests/logic.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import * as L from "../site/logic.js";

const market = { open: "09:15", close: "15:30", holidays: ["2026-12-25"] };
const at = (text) => Date.parse(`${text}+05:30`);
const check = (chain, now) => L.freshness(`${chain}+05:30`, at(now), market, 45);

test("market hours follow Indian time, weekends and holidays", () => {
  assert.equal(L.marketStatus(at("2026-12-23T09:14:59"), market).isOpen, false);
  assert.equal(L.marketStatus(at("2026-12-23T09:15:00"), market).isOpen, true);
  assert.equal(L.marketStatus(at("2026-12-23T15:30:00"), market).isOpen, false);
  assert.equal(L.marketStatus(at("2026-12-25T11:00:00"), market).isOpen, false);
  assert.equal(L.marketStatus(at("2026-12-26T11:00:00"), market).isOpen, false);
});

test("data turns stale after 45 minutes in market hours", () => {
  assert.equal(check("2026-12-23T11:00:00", "2026-12-23T11:45:00").warn, false);
  const old = check("2026-12-23T11:00:00", "2026-12-23T12:10:00");
  assert.equal(old.warn, true);
  assert.match(old.text, /1 h 10 min old.*11:00 IST/);
});

test("yesterday's close is fine until 45 minutes after the open", () => {
  const early = check("2026-12-22T15:30:00", "2026-12-23T09:30:00");
  assert.equal(early.warn, false);
  assert.match(early.text, /Waiting for today's first update/);
  assert.equal(check("2026-12-22T15:30:00", "2026-12-23T10:01:00").warn, true);
});

test("after hours, a full day is fine but a day cut short is flagged", () => {
  assert.equal(check("2026-12-22T15:45:00", "2026-12-23T02:00:00").warn, false);
  assert.equal(check("2026-12-22T15:00:00", "2026-12-22T17:00:00").warn, false);
  assert.match(check("2026-12-22T12:15:00", "2026-12-22T17:00:00").text, /stopped before the close/);
});

test("the dial is centred on zero and stops at its ends", () => {
  assert.deepEqual([-0.9, -0.3, 0, 0.15, 0.3, 1].map(L.dialAt), [0, 0, 50, 75, 100, 100]);
  assert.equal(L.sessionSpan([2, 4]), "2 to 4 sessions");
  assert.equal(L.sessionSpan([1, 1]), "1 session");
});

test("the expected move is a band during the day and a distance after the close", () => {
  const during = L.moveBand({ spot: 25500, expected_move: { points: 90.4, next_session: false } });
  assert.equal(during.band, "25,410 to 25,590");
  const after = L.moveBand({ spot: 25500, expected_move: { points: 121.4, next_session: true } });
  assert.deepEqual([after.band, after.low], ["±121 points from the open", null]);
  assert.equal(L.moveBand({ spot: 25500, expected_move: null }).band, "Not available");
});

test("the day chart keeps one contract when nearest rolls over at expiry", () => {
  const row = (time, expiry) => ({ chain_time: `2026-12-29T${time}:00+05:30`, expiry });
  const rows = [row("09:15", "2026-12-29"), row("09:45", "2026-12-29"), row("15:30", "2027-01-05")];
  const kept = L.dayRows(rows);
  assert.deepEqual(kept.map((r) => r.minutes), [555, 585]);
  assert.deepEqual(L.dayRows([]), []);
});

test("numbers use Indian grouping, real minus signs and lakh", () => {
  assert.equal(L.level(125465.2), "1,25,465");
  assert.equal(L.price(25465.2), "25,465.20");
  assert.equal(L.signed(-1729.4), "−1,729");
  assert.equal(L.signed(-0.2), "0");
  assert.equal(L.lakh(-458597), "4.59 lakh");
  assert.equal(L.distance(25344.18, 25465.2), "0.48% below spot");
  assert.equal(L.distance(null, 25465.2, "None above spot"), "None above spot");
});

test("labels are pushed apart and stay inside the plot", () => {
  const placed = L.spread([100, 104, 98, 495], 30, 14, 486);
  const sorted = [...placed].sort((a, b) => a - b);
  for (let i = 1; i < sorted.length; i++) assert.ok(sorted[i] - sorted[i - 1] >= 30);
  assert.ok(sorted[0] >= 14 && sorted.at(-1) <= 486);
  assert.ok(placed[2] < placed[0] && placed[0] < placed[1]);
});
