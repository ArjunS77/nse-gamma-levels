// The mouse: an orb with a trail, buttons that lean towards it, shockwaves on click, and panels that tilt.

import { clamp, level, mix, onFrame, onLevel } from "./motion.js";

const root = document.documentElement;
const BUTTONS = ".hud-button, .toggle button:enabled, summary, footer a";
const PULL = 62; // pixels from a button's centre at which it starts to lean
const fine = matchMedia("(hover: hover) and (pointer: fine)");

export function startPointer({ sound }) {
  if (!fine.matches) {
    addEventListener("pointerdown", (event) => level() !== "still" && shockwave(event.clientX, event.clientY));
    return { panels() {} };
  }
  const make = (name) => {
    const node = document.createElement("div");
    node.className = name;
    node.setAttribute("aria-hidden", "true");
    return node;
  };
  const [orb, ring] = [make("orb"), make("orb-ring")];
  const trail = Array.from({ length: 11 }, (_, index) => {
    const node = make("orb-trail");
    node.style.opacity = String(0.6 * (1 - index / 11));
    return { node, x: 0, y: 0, size: 1 - index * 0.06 };
  });
  const mouse = { x: innerWidth / 2, y: innerHeight / 2, inside: false };
  const halo = { x: mouse.x, y: mouse.y, size: 1 };
  let over = null;
  let panels = [];
  let hovered = null;
  let shown = false;

  function setShown(now) {
    if (shown === now) return;
    shown = now;
    root.classList.toggle("has-orb", now);
    if (now) document.body.append(...trail.map(({ node }) => node), ring, orb);
    else for (const node of [orb, ring, ...trail.map((dot) => dot.node)]) node.remove();
  }

  addEventListener("pointermove", (event) => {
    if (event.pointerType !== "mouse") return setShown(false);
    if (!mouse.inside) {
      Object.assign(halo, { x: event.clientX, y: event.clientY });
      for (const dot of trail) Object.assign(dot, { x: event.clientX, y: event.clientY });
    }
    Object.assign(mouse, { x: event.clientX, y: event.clientY, inside: true });
    setShown(level() === "full");
    // The orb itself never lags. Only its ring and trail follow behind.
    orb.style.transform = `translate(${mouse.x}px, ${mouse.y}px)`;
    const target = event.target instanceof Element ? event.target : null;
    const button = target?.closest(BUTTONS) ?? null;
    if (button && button !== over) sound("hover");
    over = button;
    ring.classList.toggle("over", Boolean(button));
    hovered = target?.closest(".panel") ?? null;
  }, { passive: true });
  document.addEventListener("pointerleave", () => {
    mouse.inside = false;
    hovered = over = null;
    setShown(false);
  });
  addEventListener("pointerdown", (event) => {
    if (level() === "still") return;
    shockwave(event.clientX, event.clientY);
    halo.size = 0.5;
  });

  /* ---- Magnetic buttons ---- */

  const leaning = new Map();
  function lean(ease) {
    for (const button of document.querySelectorAll(".hud-button, .toggle button:enabled")) {
      const box = button.getBoundingClientRect();
      if (box.bottom < 0 || box.top > innerHeight) continue;
      const now = leaning.get(button) ?? { x: 0, y: 0 };
      // Measured from where the button would be without the pull.
      const [dx, dy] = [mouse.x - (box.left + box.width / 2 - now.x), mouse.y - (box.top + box.height / 2 - now.y)];
      const near = mouse.inside && Math.abs(dx) < box.width / 2 + 24 && Math.abs(dy) < PULL;
      const goal = near ? { x: dx * 0.16, y: dy * 0.22 } : { x: 0, y: 0 };
      const next = { x: mix(now.x, goal.x, ease), y: mix(now.y, goal.y, ease) };
      if (!near && Math.abs(next.x) + Math.abs(next.y) < 0.05) {
        if (leaning.delete(button)) button.style.translate = "";
        continue;
      }
      leaning.set(button, next);
      button.style.translate = `${next.x.toFixed(2)}px ${next.y.toFixed(2)}px`;
    }
  }

  /* ---- Tilting panels ---- */

  function tilt(ease) {
    const [lookX, lookY] = [mouse.x / innerWidth - 0.5, mouse.y / innerHeight - 0.5];
    for (const panel of panels) {
      if (!panel.visible) continue;
      let [turnY, turnX] = [panel.side + lookX * 2.4, -lookY * 1.6];
      if (panel.node === hovered) {
        const box = panel.node.getBoundingClientRect();
        turnY = clamp((mouse.x - box.left) / box.width - 0.5, -0.5, 0.5) * 5;
        turnX = -clamp((mouse.y - box.top) / box.height - 0.5, -0.5, 0.5) * Math.min(5, 1600 / box.height);
      }
      const [x, y] = [mix(panel.x, turnX, ease), mix(panel.y, turnY, ease)];
      if (Math.abs(x - panel.x) + Math.abs(y - panel.y) < 0.002) continue;
      Object.assign(panel, { x, y });
      panel.node.style.transform = `perspective(1400px) rotateX(${x.toFixed(3)}deg) rotateY(${y.toFixed(3)}deg)`;
    }
  }

  onFrame((_, delta) => {
    if (level() !== "full") return;
    const ease = 1 - Math.exp(-delta * 14);
    lean(ease);
    tilt(1 - Math.exp(-delta * 7));
    if (!shown) return;
    halo.x = mix(halo.x, mouse.x, ease);
    halo.y = mix(halo.y, mouse.y, ease);
    halo.size = mix(halo.size, over ? 1.5 : 1, ease);
    ring.style.transform = `translate(${halo.x}px, ${halo.y}px) scale(${halo.size})`;
    let ahead = mouse;
    for (const dot of trail) {
      dot.x = mix(dot.x, ahead.x, 1 - Math.exp(-delta * 34));
      dot.y = mix(dot.y, ahead.y, 1 - Math.exp(-delta * 34));
      dot.node.style.transform = `translate(${dot.x}px, ${dot.y}px) scale(${dot.size})`;
      ahead = dot;
    }
  });

  onLevel((now) => {
    setShown(now === "full" && mouse.inside);
    if (now === "full") return;
    for (const panel of panels) {
      panel.node.style.transform = "";
      Object.assign(panel, { x: 0, y: 0 });
    }
    for (const button of leaning.keys()) button.style.translate = "";
    leaning.clear();
  });

  const observer = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      const panel = panels.find(({ node }) => node === target);
      if (panel) panel.visible = isIntersecting;
    }
  });
  return {
    /** Adds panels to tilt. `side` is the angle they rest at, in degrees. */
    panels(nodes, side = 0) {
      for (const node of nodes) {
        panels.push({ node, side, x: 0, y: 0, visible: false });
        observer.observe(node);
      }
    },
  };
}

export function shockwave(x, y) {
  const wave = document.createElement("div");
  wave.className = "shockwave";
  wave.setAttribute("aria-hidden", "true");
  Object.assign(wave.style, { left: `${x}px`, top: `${y}px` });
  document.body.append(wave);
  setTimeout(() => wave.remove(), 750);
}
