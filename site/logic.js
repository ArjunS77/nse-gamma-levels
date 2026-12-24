// Pure functions with no page access, so tests/logic.test.mjs can check them in Node.

const IST_OFFSET = 330 * 60000;
const MINUTE = 60000;

/** Date, minutes past midnight and weekday in India for a timestamp in milliseconds. */
export function istParts(ms) {
  const shifted = new Date(ms + IST_OFFSET);
  return {
    date: shifted.toISOString().slice(0, 10),
    minutes: shifted.getUTCHours() * 60 + shifted.getUTCMinutes(),
    weekday: shifted.getUTCDay(),
  };
}

export const toMinutes = (clock) => clock.split(":").reduce((hours, mins) => hours * 60 + Number(mins), 0);

export function clockLabel(minutes) {
  return `${Math.floor(minutes / 60)}:${String(Math.round(minutes % 60)).padStart(2, "0")}`;
}

const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
export function dayLabel(isoDate, withYear = false) {
  const [year, month, day] = isoDate.split("-").map(Number);
  return `${day} ${MONTHS[month - 1]}${withYear ? ` ${year}` : ""}`;
}

export function isTradingDay({ date, weekday }, market) {
  return weekday > 0 && weekday < 6 && !market.holidays.includes(date);
}

export function marketStatus(nowMs, market) {
  const now = istParts(nowMs);
  const [open, close] = [toMinutes(market.open), toMinutes(market.close)];
  const trading = isTradingDay(now, market);
  return { ...now, open, close, trading, isOpen: trading && now.minutes >= open && now.minutes < close };
}

/**
 * How much to trust a snapshot's age. `warn` means the page must show a clear warning.
 * In market hours data is stale after `limit` minutes, counted from the open at the earliest.
 */
export function freshness(chainTime, nowMs, market, limit, refresh) {
  const status = marketStatus(nowMs, market);
  const chain = istParts(Date.parse(chainTime));
  const when = `${clockLabel(chain.minutes)} IST, ${dayLabel(chain.date)}`;
  const fromToday = chain.date === status.date;
  if (status.isOpen) {
    const age = fromToday ? status.minutes - chain.minutes : status.minutes - status.open;
    if (age > limit) {
      return {
        warn: true,
        text: fromToday
          ? `Data is ${ageLabel(age)} old. The last update was at ${when}.`
          : `No update yet today. These levels are from ${when}.`,
      };
    }
    return { warn: false, text: fromToday ? `Updated ${when}` : `From ${when}. Waiting for today's first update.` };
  }
  const missedClose = chain.minutes < status.close - limit;
  const dayIsOver = !fromToday || status.minutes >= status.close;
  if (missedClose && dayIsOver) {
    return { warn: true, text: `Updates stopped before the close. The last one was at ${when}.` };
  }
  return { warn: false, text: `Updated ${when}`, refresh };
}

export function ageLabel(minutes) {
  if (minutes < 60) return `${minutes} minutes`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return `${hours} h${rest ? ` ${rest} min` : ""}`;
}

export const DIAL = 0.3; // the meter runs from -30% to +30%. Every day of the first 91 was between -16% and +28%.

/** Where a net-to-total ratio sits on the meter, from 0 at the left end to 100 at the right. */
export const dialAt = (ratio) => 50 + 50 * Math.max(-1, Math.min(1, ratio / DIAL));

/** "2 to 4 sessions", or "1 session" when both ends are the same. */
export function sessionSpan([low, high]) {
  return `${low === high ? low : `${low} to ${high}`} session${high === 1 ? "" : "s"}`;
}

/** The expected move's title and band. `low` and `high` are null once the session is over. */
export function moveBand(data) {
  const move = data.expected_move;
  if (!move) return { title: "Expected move", band: "Not available", low: null, high: null };
  const points = Math.round(move.points);
  if (move.next_session) {
    return { title: "Expected move, next session", band: `±${level(points)} points from the open`, points, low: null, high: null };
  }
  const [low, high] = [data.spot - move.points, data.spot + move.points];
  return { title: "Expected move, rest of today", band: `${level(low)} to ${level(high)}`, points, low, high };
}

/**
 * The snapshots to plot for the day. Levels from different contracts are not comparable, and
 * "nearest" moves to the next contract after an expiry's close, so only the contract with the
 * most snapshots is kept (the later one if tied).
 */
export function dayRows(rows) {
  const byExpiry = new Map();
  for (const row of rows) byExpiry.set(row.expiry, [...(byExpiry.get(row.expiry) ?? []), row]);
  let best = [];
  for (const group of byExpiry.values()) if (group.length >= best.length) best = group;
  return best.map((row) => ({ ...row, minutes: istParts(Date.parse(row.chain_time)).minutes }));
}

const whole = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const twoPlaces = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const level = (value) => (value == null ? "–" : whole.format(value));
export const price = (value) => twoPlaces.format(value);
export const ratio = (value) => (value == null ? "–" : value.toFixed(2));
const sign = (value) => (value > 0 ? "+" : value < 0 ? "−" : "");
export const signed = (value) => sign(Math.round(value)) + whole.format(Math.abs(value));
export const percent = (value) => `${sign(value)}${Math.abs(value * 100).toFixed(2)}%`;
export const share = (value) => `${sign(value)}${Math.abs(value * 100).toFixed(1)}%`;
export const lakh = (value) =>
  Math.abs(value) >= 1e5 ? `${(Math.abs(value) / 1e5).toFixed(2)} lakh` : whole.format(Math.abs(value));

export function distance(value, spot, missing) {
  if (value == null) return missing;
  const gap = value / spot - 1;
  if (Math.abs(gap) < 0.00005) return "At spot";
  return `${(Math.abs(gap) * 100).toFixed(2)}% ${gap > 0 ? "above" : "below"} spot`;
}

/** Push label positions apart so none are closer than `gap`, keeping them within [min, max]. */
export function spread(positions, gap, min, max) {
  const order = positions.map((at, index) => ({ at, index })).sort((a, b) => a.at - b.at);
  let floor = min;
  for (const item of order) {
    item.at = Math.max(item.at, floor);
    floor = item.at + gap;
  }
  let ceiling = max;
  for (const item of order.reverse()) {
    item.at = Math.min(item.at, ceiling);
    ceiling = item.at - gap;
  }
  const result = [];
  for (const item of order) result[item.index] = item.at;
  return result;
}
