// The start-up sequence. index.html has the black screen, and style rules remove it after a few seconds even if this
// script never runs. Any key, click or tap skips it. The page underneath loads its data meanwhile.

const root = document.documentElement;
const LONG = { type: 26, line: 210, charge: 1900, hold: 260 };
const SHORT = { type: 0, line: 60, charge: 520, hold: 60 };
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

/**
 * Plays the sequence. `lines` returns the status lines, read when they are shown so that they are true.
 * `onCharge(amount)` follows the reactor from 0 to 1, and `onOpen()` runs once as the dashboard appears.
 */
export async function boot({ lines, onCharge, onOpen, sound }) {
  const screen = document.getElementById("boot");
  if (!screen || !root.dataset.boot) return onOpen();
  const pace = root.dataset.boot === "long" ? LONG : SHORT;
  const log = screen.querySelector(".boot-log");
  const percent = screen.querySelector(".boot-percent");
  const arc = screen.querySelector(".boot-arc");
  let skipped = false;
  let finish;
  const skip = new Promise((done) => { finish = done; });
  const stop = (event) => {
    if (event.type === "keydown" && ["Shift", "Control", "Alt", "Meta"].includes(event.key)) return;
    skipped = true;
    finish();
  };
  addEventListener("pointerdown", stop);
  addEventListener("keydown", stop);

  const write = async (text, className = "") => {
    const line = document.createElement("p");
    if (className) line.className = className;
    log.append(line);
    if (!pace.type) {
      line.textContent = text;
      return;
    }
    for (let end = 1; end <= text.length && !skipped; end++) {
      line.textContent = text.slice(0, end);
      await wait(pace.type);
    }
  };

  const charge = () => new Promise((done) => {
    const began = performance.now();
    const step = (now) => {
      const amount = Math.min(1, Math.max(0, now - began) / pace.charge);
      const eased = amount ** 1.6;
      arc.style.strokeDashoffset = String(100 - eased * 100);
      percent.textContent = `${Math.round(eased * 100)}%`;
      screen.style.setProperty("--charge", eased.toFixed(3));
      onCharge(eased);
      if (amount < 1 && !skipped) requestAnimationFrame(step);
      else done();
    };
    requestAnimationFrame(step);
  });

  const play = async () => {
    await write("INITIALISING GAMMA CORE...", "boot-title");
    screen.classList.add("charging");
    sound("charge");
    const charged = charge();
    for (const line of [0, 1, 2, 3, 4]) {
      if (skipped) return;
      const text = lines()[line];
      if (text) {
        const row = document.createElement("p");
        row.textContent = text;
        log.append(row);
      }
      await wait(pace.line);
    }
    await charged;
    screen.classList.add("glitch");
    await wait(pace.hold);
  };

  // The page must open even if the browser holds the animation back, as it does in a background tab.
  await Promise.race([play(), skip, wait(7000)]);
  skipped = true;
  removeEventListener("pointerdown", stop);
  removeEventListener("keydown", stop);
  try {
    localStorage.setItem("booted", "1");
  } catch { /* the long version then plays again next time */ }
  onCharge(1);
  delete root.dataset.boot;
  screen.classList.add("open");
  onOpen();
  sound("open");
  setTimeout(() => screen.remove(), 1100);
}
