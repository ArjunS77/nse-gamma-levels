// The 3D world behind the page. Two things in it show real data:
//
//   the core      its left half is NIFTY and its right half BANK NIFTY. Each half takes the colour of that index's
//                 gamma zone, and it spins faster when net GEX is a bigger share of the total.
//   the skyline   one tower per strike around the core, NIFTY on the left and BANK NIFTY on the right, as tall as the
//                 strike's net GEX. A white tower marks spot.
//
// The grid, the particles and the stars are scenery.

import * as THREE from "../vendor/three.min.js";
import { clamp, mix } from "./motion.js";

// Colours are written to the screen exactly as given, with or without bloom.
THREE.ColorManagement.enabled = false;

const CYAN = new THREE.Color("#19e6ff");
const MAGENTA = new THREE.Color("#ff2bd6");
const ZONES = { positive: new THREE.Color("#8dff2a"), negative: new THREE.Color("#ff2f55"), neutral: CYAN };
const WHITE = new THREE.Color("#eafcff");
const CORE_Y = 2.75;
const MAX_TOWERS = 160;

const additive = { transparent: true, depthWrite: false, blending: THREE.AdditiveBlending };

const NOISE = /* glsl */ `
  float hash(vec3 p) { p = fract(p * .3183099 + .1); p *= 17.; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
  float noise(vec3 x) {
    vec3 i = floor(x), f = fract(x); f = f * f * (3. - 2. * f);
    return mix(mix(mix(hash(i), hash(i + vec3(1, 0, 0)), f.x), mix(hash(i + vec3(0, 1, 0)), hash(i + vec3(1, 1, 0)), f.x), f.y),
               mix(mix(hash(i + vec3(0, 0, 1)), hash(i + vec3(1, 0, 1)), f.x), mix(hash(i + vec3(0, 1, 1)), hash(i + vec3(1, 1, 1)), f.x), f.y), f.z);
  }`;
// Left is NIFTY's colour and right is BANK NIFTY's, wherever the core has turned to.
const SPLIT = /* glsl */ `
  uniform vec3 uLeft, uRight;
  vec3 split(float x) { return mix(uLeft, uRight, smoothstep(-.7, .7, x)); }`;

export function createWorld(canvas, startLevel) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
  renderer.setClearColor("#020308");
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(46, 1, 0.1, 220);

  // Values that several shaders read.
  const shared = {
    uTime: { value: 0 }, uLeft: { value: CYAN.clone() }, uRight: { value: CYAN.clone() },
    uPower: { value: 0 }, uWave: { value: 99 }, uPixel: { value: 1 }, uMouse: { value: new THREE.Vector3(0, -50, 0) },
  };
  const material = (options) => new THREE.ShaderMaterial({
    ...additive, ...options, uniforms: { ...shared, ...options.uniforms },
  });

  /* ---- Floor, horizon and stars ---- */

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(260, 200), material({
    uniforms: { uCyan: { value: CYAN }, uMagenta: { value: MAGENTA } },
    vertexShader: /* glsl */ `
      varying vec3 vAt;
      void main() { vec4 at = modelMatrix * vec4(position, 1.); vAt = at.xyz; gl_Position = projectionMatrix * viewMatrix * at; }`,
    fragmentShader: /* glsl */ `
      varying vec3 vAt; uniform float uTime, uPower, uWave; uniform vec3 uCyan, uMagenta; ${SPLIT}
      float line(float at) {
        float gap = abs(fract(at - .5) - .5), width = fwidth(at);
        float sharp = 1. - min(gap / (width * 1.3), 1.);
        return (sharp + .22 * exp(-gap * 16.)) * (1. - smoothstep(.25, .9, width));
      }
      void main() {
        vec2 cell = vec2(vAt.x, vAt.z - uTime * 1.5) / 1.5;
        float away = length(vAt.xz - vec2(0., 12.)), ring = length(vAt.xz);
        vec3 colour = uCyan * line(cell.y) * .55 + uMagenta * line(cell.x) * .75;
        colour *= exp(-away * .034) * (.25 + .75 * uPower);
        colour += split(vAt.x) * exp(-ring * ring * .2) * .28 * uPower;
        colour += split(vAt.x) * exp(-pow((ring - uWave) * 1.1, 2.)) * 1.3 * exp(-uWave * .05);
        gl_FragColor = vec4(colour, 1.);
      }`,
  }));
  floor.rotation.x = -Math.PI / 2;
  floor.position.z = -60;
  scene.add(floor);

  const horizon = new THREE.Mesh(new THREE.PlaneGeometry(420, 70), material({
    uniforms: { uCyan: { value: CYAN }, uMagenta: { value: MAGENTA } },
    vertexShader: "varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }",
    fragmentShader: /* glsl */ `
      varying vec2 vUv; uniform vec3 uCyan, uMagenta; uniform float uPower;
      void main() {
        float up = abs(vUv.y - .5) * 2.;
        float across = 1. - pow(abs(vUv.x - .5) * 2., 2.);
        vec3 colour = uMagenta * exp(-up * 9.) * .34 + vec3(.22, .1, .6) * exp(-up * 3.2) * .3 + uCyan * exp(-up * 70.) * .5;
        gl_FragColor = vec4(colour * across * (.2 + .8 * uPower), 1.);
      }`,
  }));
  horizon.position.set(0, 0, -150);
  scene.add(horizon);

  const random = (low, high) => low + Math.random() * (high - low);
  const points = (count, place, options) => {
    const [at, seed] = [new Float32Array(count * 3), new Float32Array(count)];
    for (let i = 0; i < count; i++) {
      at.set(place(i), i * 3);
      seed[i] = Math.random();
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(at, 3));
    geometry.setAttribute("seed", new THREE.BufferAttribute(seed, 1));
    const cloud = new THREE.Points(geometry, material(options));
    cloud.frustumCulled = false; // the shader moves the points, so the box Three.js works out is wrong
    return cloud;
  };
  const DOT = "float dot2 = length(gl_PointCoord - .5) * 2.; float soft = pow(max(0., 1. - dot2), 1.7);";

  scene.add(points(700, () => [random(-150, 150), random(1, 80), random(-150, -70)], {
    vertexShader: /* glsl */ `
      attribute float seed; varying float vGlow; uniform float uTime, uPixel;
      void main() {
        vGlow = .35 + .65 * abs(sin(uTime * (.2 + seed) + seed * 40.));
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
        gl_PointSize = (1.4 + seed * 2.) * uPixel;
      }`,
    fragmentShader: `varying float vGlow; void main() { ${DOT} gl_FragColor = vec4(vec3(.7, .9, 1.) * soft * vGlow, 1.); }`,
  }));

  /* ---- Particles that move away from the mouse ---- */

  const motes = points(1500, () => [random(-13, 13), random(0, 11), random(-14, 8)], {
    uniforms: { uCyan: { value: CYAN }, uMagenta: { value: MAGENTA } },
    vertexShader: /* glsl */ `
      attribute float seed; varying float vGlow, vSeed; uniform float uTime, uPixel, uPower, uWave; uniform vec3 uMouse;
      void main() {
        vec3 at = position;
        at.y = mod(at.y + uTime * (.08 + seed * .22), 11.);
        at.x += sin(uTime * .3 + seed * 60.) * .4;
        vec3 off = at - uMouse;
        float near = exp(-dot(off.xy, off.xy) * .32);
        at.xy += normalize(off.xy + .001) * near * 1.5;
        vec3 out3 = normalize(at - vec3(0., ${CORE_Y}, 0.));
        at += out3 * exp(-pow((length(at) - uWave) * .5, 2.)) * 1.6;
        vGlow = (.25 + .75 * uPower) * (.35 + near * 1.6); vSeed = seed;
        vec4 view = viewMatrix * vec4(at, 1.);
        gl_Position = projectionMatrix * view;
        gl_PointSize = min((.9 + seed * 1.5 + near * 1.5) * uPixel * 24. / -view.z, 12. * uPixel);
      }`,
    fragmentShader: /* glsl */ `
      varying float vGlow, vSeed; uniform vec3 uCyan, uMagenta;
      void main() { ${DOT} gl_FragColor = vec4(mix(uCyan, uMagenta, step(.68, vSeed)) * soft * vGlow, 1.); }`,
  });
  scene.add(motes);

  /* ---- The core ---- */

  const core = new THREE.Group();
  core.position.y = CORE_Y;
  scene.add(core);

  const plasma = new THREE.Mesh(new THREE.SphereGeometry(1.2, 48, 32), material({
    vertexShader: /* glsl */ `
      varying vec3 vAt, vNormal2, vEye;
      void main() {
        vec4 at = modelMatrix * vec4(position, 1.);
        vAt = position; vNormal2 = normalize(mat3(modelMatrix) * normal); vEye = normalize(cameraPosition - at.xyz);
        gl_Position = projectionMatrix * viewMatrix * at;
      }`,
    fragmentShader: /* glsl */ `
      varying vec3 vAt, vNormal2, vEye; uniform float uTime, uPower; ${NOISE} ${SPLIT}
      void main() {
        vec3 drift = vec3(0., uTime * .55, uTime * .2);
        float swirl = noise(vAt * 2.4 + drift) * .6 + noise(vAt * 5.5 - drift * 1.6) * .4;
        float veins = pow(1. - abs(swirl * 2. - 1.), 7.);
        float facing = max(dot(vNormal2, vEye), 0.);
        float rim = pow(1. - facing, 2.4), heart = pow(facing, 16.);
        vec3 colour = split(vAt.x) * (rim * .55 + veins * (.14 + .26 * facing) + .02) + vec3(.8, 1., .95) * heart * (.05 + .22 * swirl);
        gl_FragColor = vec4(colour * uPower, 1.);
      }`,
  }));
  core.add(plasma);

  const shellMaterial = (strength) => material({
    uniforms: { uStrength: { value: strength } },
    vertexShader: "varying vec3 vAt; void main() { vec4 at = modelMatrix * vec4(position, 1.); vAt = at.xyz; gl_Position = projectionMatrix * viewMatrix * at; }",
    fragmentShader: `varying vec3 vAt; uniform float uPower, uStrength; ${SPLIT} void main() { gl_FragColor = vec4(split(vAt.x) * uStrength * uPower * (.55 + .45 * smoothstep(-1.5, 1.8, vAt.z)), 1.); }`,
  });
  const shell = new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.IcosahedronGeometry(1.62, 2)), shellMaterial(0.2));
  const cage = new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.IcosahedronGeometry(1.95, 1)), shellMaterial(0.13));
  core.add(shell, cage);

  const glow = new THREE.Mesh(new THREE.PlaneGeometry(9, 9), material({
    vertexShader: "varying vec2 vUv; void main() { vUv = uv * 2. - 1.; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }",
    fragmentShader: `varying vec2 vUv; uniform float uPower, uTime; ${SPLIT}
      void main() { float far = length(vUv); float edge = max(0., 1. - far); gl_FragColor = vec4(split(vUv.x * 2.) * edge * edge * edge * (.11 + .02 * sin(uTime * 1.8)) * uPower, 1.); }`,
  }));
  core.add(glow);

  const gyros = [
    [2.35, 0.022, 1.72, CYAN, [1.2, 0.2, 0], 0.7],
    [2.72, 0.016, 1.35, MAGENTA, [0.5, 0.9, 0], -0.5],
    [3.08, 0.012, 1.86, CYAN, [1.45, -0.35, 0], 0.32],
  ].map(([radius, tube, arc, colour, tilt, spin]) => {
    const holder = new THREE.Group();
    holder.rotation.set(...tilt);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(radius, tube, 6, 160, Math.PI * arc), material({
      uniforms: { uColour: { value: colour } },
      vertexShader: "varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }",
      fragmentShader: "varying vec2 vUv; uniform vec3 uColour; uniform float uPower; void main() { gl_FragColor = vec4(uColour * (.25 + 1.1 * pow(vUv.x, 3.)) * uPower, 1.); }",
    }));
    holder.add(ring);
    core.add(holder);
    return { holder, ring, spin };
  });

  const swarm = points(900, () => {
    // A thick, tilted disc of sparks.
    const [turn, far] = [random(0, Math.PI * 2), 2 + Math.random() ** 1.6 * 2.6];
    return [Math.cos(turn) * far, random(-0.32, 0.32) * far * 0.5, Math.sin(turn) * far];
  }, {
    vertexShader: /* glsl */ `
      attribute float seed; varying float vX, vGlow; uniform float uTime, uPixel, uPower;
      void main() {
        float far = length(position.xz), turn = uTime * 1.5 / far;
        vec3 at = vec3(position.x * cos(turn) - position.z * sin(turn), position.y, position.x * sin(turn) + position.z * cos(turn));
        vec4 world = modelMatrix * vec4(at * (.35 + .65 * uPower), 1.);
        vX = world.x; vGlow = (.35 + .65 * abs(sin(uTime * (1. + seed * 2.) + seed * 30.))) * uPower;
        vec4 view = viewMatrix * world;
        gl_Position = projectionMatrix * view;
        gl_PointSize = min((.7 + seed * 1.5) * uPixel * 24. / -view.z, 9. * uPixel);
      }`,
    fragmentShader: `varying float vX, vGlow; ${SPLIT} void main() { ${DOT} gl_FragColor = vec4(split(vX) * soft * vGlow, 1.); }`,
  });
  swarm.rotation.set(0.32, 0, -0.16);
  core.add(swarm);

  const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 1.5, CORE_Y, 40, 1, true), material({
    side: THREE.DoubleSide,
    vertexShader: "varying vec2 vUv; varying float vX; void main() { vUv = uv; vX = position.x; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }",
    fragmentShader: `varying vec2 vUv; varying float vX; uniform float uTime, uPower; ${SPLIT}
      void main() { float rise = .6 + .4 * sin(vUv.y * 34. - uTime * 5.); gl_FragColor = vec4(split(vX) * pow(vUv.y, 1.5) * .2 * rise * uPower, 1.); }`,
  }));
  beam.position.y = CORE_Y / 2;
  scene.add(beam);

  /* ---- The skyline: one tower per strike ---- */

  const box = new THREE.BoxGeometry(0.15, 1, 0.15);
  box.translate(0, 0.5, 0);
  const tint = new THREE.InstancedBufferAttribute(new Float32Array(MAX_TOWERS * 3), 3);
  box.setAttribute("tint", tint);
  const grow = { value: 0 };
  const towers = new THREE.InstancedMesh(box, material({
    uniforms: { uGrow: grow },
    vertexShader: /* glsl */ `
      attribute vec3 tint; varying vec3 vTint; varying float vUp; uniform float uGrow;
      void main() {
        vTint = tint; vUp = position.y;
        vec4 at = instanceMatrix * vec4(position, 1.); at.y *= uGrow;
        gl_Position = projectionMatrix * modelViewMatrix * at;
      }`,
    fragmentShader: "varying vec3 vTint; varying float vUp; void main() { gl_FragColor = vec4(vTint * (.12 + .6 * vUp * vUp + .5 * smoothstep(.95, 1., vUp)), 1.); }",
  }), MAX_TOWERS);
  towers.count = 0;
  towers.frustumCulled = false;
  scene.add(towers);

  function buildSkyline(sides) {
    const place = new THREE.Matrix4();
    let index = 0;
    const tower = (turn, far, height, colour, width = 1) => {
      if (index >= MAX_TOWERS) return;
      place.makeRotationY(-turn).scale(new THREE.Vector3(width, height, width)).setPosition(Math.cos(turn) * far, 0, Math.sin(turn) * far);
      towers.setMatrixAt(index, place);
      tint.setXYZ(index++, colour.r, colour.g, colour.b);
    };
    for (const [side, data] of sides.entries()) {
      if (!data) continue;
      const nets = data.strikes.map(([, call, put]) => call + put);
      const tallest = Math.max(...nets.map(Math.abs), 1);
      const [low, high] = [data.strikes[0][0], data.strikes.at(-1)[0]];
      // From the front (low strikes) round to the back (high strikes), leaving a gap at both ends.
      const turnAt = (strike) => {
        const turn = mix(0.3 * Math.PI, -0.46 * Math.PI, (strike - low) / (high - low || 1));
        return side ? turn : Math.PI - turn;
      };
      data.strikes.forEach(([strike], i) => {
        tower(turnAt(strike), 5.1, 0.05 + (Math.abs(nets[i]) / tallest) * 2.1, nets[i] >= 0 ? ZONES.positive : ZONES.negative);
      });
      tower(turnAt(data.spot), 5.55, 1.1, WHITE, 0.35);
    }
    towers.count = index;
    towers.instanceMatrix.needsUpdate = true;
    tint.needsUpdate = true;
  }

  /* ---- Quality ---- */

  let composer = null;
  let bloom = null;
  let detail = 0;
  let size = [1, 1];

  /** 3 is the best looking and 0 the lightest. The scene steps down by itself when frames take too long. */
  function setDetail(next) {
    detail = next;
    const limit = [0.75, 1, 1.25, 1.5][detail];
    renderer.setPixelRatio(Math.min(devicePixelRatio, limit));
    motes.geometry.setDrawRange(0, [350, 600, 1100, 1500][detail]);
    swarm.geometry.setDrawRange(0, [350, 600, 900, 900][detail]);
    composer?.dispose();
    composer = null;
    if (detail >= 2) {
      // Ordinary 8-bit colour stops many overlapping lights from adding up to a white blob.
      const target = new THREE.WebGLRenderTarget(1, 1, { samples: detail === 3 ? 4 : 2 });
      composer = new THREE.EffectComposer(renderer, target);
      composer.addPass(new THREE.RenderPass(scene, camera));
      bloom = new THREE.UnrealBloomPass(new THREE.Vector2(1, 1), 0.26, 0.45, 0.3);
      composer.addPass(bloom);
    }
    resize(...size);
  }

  let anchor = 0.42;
  let anchorGoal = anchor;
  function resize(width, height) {
    size = [width, height];
    renderer.setSize(width, height, false);
    if (composer) {
      composer.setPixelRatio(renderer.getPixelRatio());
      composer.setSize(width, height);
      // Bloom is blurry anyway, so half the size looks the same and costs a quarter.
      bloom.setSize(width * renderer.getPixelRatio() * 0.5, height * renderer.getPixelRatio() * 0.5);
    }
    shared.uPixel.value = renderer.getPixelRatio();
    camera.aspect = width / height;
    // On tall, narrow screens step back until the core's rings fit.
    camera.userData.distance = Math.max(13.6, 7.4 / (Math.tan((camera.fov * Math.PI) / 360) * camera.aspect));
    aim();
  }

  // Shifts the picture so that the core is at `anchor`, as a fraction of the screen's height.
  const aim = () => camera.setViewOffset(...size, 0, (0.5 - anchor) * size[1], ...size);

  /** Moves the core to this fraction of the screen's height. */
  const setAnchor = (fraction) => { anchorGoal = clamp(fraction, -0.6, 0.88); };

  let slow = 0;
  let counted = 0;
  function watchSpeed(delta) {
    counted += 1;
    if (delta > pace + 0.009) slow += 1; // clearly slower than it should be
    if (counted < 100) return;
    if (slow > 45 && detail > 0) setDetail(detail - 1);
    counted = slow = 0;
  }

  /* ---- Data and movement ---- */

  const goal = { left: CYAN, right: CYAN, spin: 0.25, power: 1 };
  const mouse = { x: 0, y: 0, easedX: 0, easedY: 0 };
  let [turned, scrolled, waited, waveAt] = [0, 0, 0, null];

  function update(sides) {
    const zone = (data) => (data ? ZONES[data.meter.zone] : CYAN);
    goal.left = zone(sides[0]);
    goal.right = zone(sides[1] ?? sides[0]);
    const ratios = sides.filter(Boolean).map((data) => Math.abs(data.ratio));
    goal.spin = 0.18 + clamp(ratios.reduce((sum, ratio) => sum + ratio, 0) / (ratios.length || 1) / 0.3) * 0.9;
    buildSkyline(sides);
  }

  function draw(time, delta) {
    shared.uTime.value = time;
    const ease = 1 - Math.exp(-delta * 3);
    if (Math.abs(anchorGoal - anchor) > 0.0005) {
      anchor = mix(anchor, anchorGoal, 1 - Math.exp(-delta * 9));
      aim();
    }
    shared.uLeft.value.lerp(goal.left, ease);
    shared.uRight.value.lerp(goal.right, ease);
    shared.uPower.value = mix(shared.uPower.value, goal.power, 1 - Math.exp(-delta * 4));
    grow.value = mix(grow.value, goal.power >= 1 && towers.count ? 1 : 0, ease);
    if (waveAt != null) {
      waveAt += delta * 17;
      shared.uWave.value = waveAt > 90 ? 99 : waveAt;
      if (waveAt > 90) waveAt = null;
    }

    turned += delta * goal.spin;
    shell.rotation.set(turned * 0.5, turned, 0);
    cage.rotation.set(-turned * 0.35, -turned * 0.6, turned * 0.2);
    for (const { ring, spin } of gyros) ring.rotation.z = turned * spin * 4;
    core.position.y = CORE_Y + Math.sin(time * 0.9) * 0.07;
    core.scale.setScalar(0.25 + 0.75 * Math.min(shared.uPower.value, 1.25));

    mouse.easedX = mix(mouse.easedX, mouse.x, 1 - Math.exp(-delta * 2.5));
    mouse.easedY = mix(mouse.easedY, mouse.y, 1 - Math.exp(-delta * 2.5));
    camera.position.set(mouse.easedX * 1.5, 3.5 - mouse.easedY * 0.7 + scrolled * 1.2, camera.userData.distance - scrolled * 1.5);
    camera.lookAt(0, CORE_Y, 0);
    glow.quaternion.copy(camera.quaternion);
    // The particles make room around the point under the mouse, on the plane through the core.
    const reach = Math.tan((camera.fov * Math.PI) / 360) * camera.position.z;
    shared.uMouse.value.set(mouse.x * reach * camera.aspect, CORE_Y - (mouse.y + (0.5 - anchor) * -2) * reach, 0);

    if (composer) composer.render(delta);
    else renderer.render(scene, camera);
  }

  let pace = 0;
  function setLevel(level) {
    pace = level === "lite" ? 0.028 : 0.0125; // at most 30 or 60 pictures a second, which saves the battery
    setDetail({ full: 3, lite: 1, still: 2 }[level]);
  }
  setLevel(startLevel);

  return {
    resize, setAnchor, setLevel, update,
    frame(time, delta) {
      waited += delta;
      if (waited < pace) return;
      watchSpeed(waited);
      draw(time, waited);
      waited = 0;
    },
    /** One finished picture for people who chose no motion. */
    still() {
      shared.uPower.value = grow.value = 1;
      anchor = anchorGoal;
      aim();
      shared.uLeft.value.copy(goal.left);
      shared.uRight.value.copy(goal.right);
      Object.assign(mouse, { x: 0, y: 0, easedX: 0, easedY: 0 });
      turned = 0.6;
      draw(3, 0);
    },
    point(x, y) { Object.assign(mouse, { x, y }); },
    scroll(fraction) { scrolled = clamp(fraction); },
    /** 0 is dark and 1 is running. Used while the page starts up. */
    power(amount) { goal.power = amount; },
    wave() { waveAt = 0; shared.uPower.value = Math.max(shared.uPower.value, 1.5); },
    get detail() { return detail; },
  };
}
