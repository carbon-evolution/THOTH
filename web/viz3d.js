/* 3D-style visuals for the dashboard (after the "geospatial" and "config drift" reference shots):
   country shapes (globe prisms + glass country icons), the topic terrain with glass pins, the barcode
   strip with its sweeping lens, and the signal stream on a glass floor.
   Loaded before app.js; it uses app.js helpers ($, api, state, cssVar, …) only when its functions run. */
"use strict";

/* ---------- motion budget: an open dashboard must not burn CPU all day ----------
   Ambient motion (globe spin, terrain drift, sweeps, CSS pulses) runs at 30 fps while someone is using the page and
   stops after 45 s without input or while the tab is hidden; the last frame stays on screen and new data still
   redraws once. Any mouse, key, scroll or touch input wakes everything at once. */
const MOTION = { idleAfter: 45000, fps: 30, lastInput: performance.now(), kicks: [] };
function motionOn() { return !document.hidden && performance.now() - MOTION.lastInput < MOTION.idleAfter; }
function interacting() { return performance.now() - MOTION.lastInput < 1500; }
function wakeMotion() {
  const was = motionOn();
  MOTION.lastInput = performance.now();
  if (!was) { document.documentElement.classList.remove("still"); MOTION.kicks.forEach((k) => k()); }
}
["pointermove", "pointerdown", "wheel", "keydown", "scroll", "touchstart"].forEach((e) =>
  addEventListener(e, wakeMotion, { passive: true, capture: true }));
document.addEventListener("visibilitychange", () => { if (!document.hidden) wakeMotion(); });
setInterval(() => document.documentElement.classList.toggle("still", !motionOn()), 2000);
/* ambient frames at MOTION.fps; full frame rate while the user is interacting */
function frameDue(o, ts) {
  if (interacting() || ts - (o._ft || 0) >= 1000 / MOTION.fps - 4) { o._ft = ts; return true; }
  return false;
}

/* ---------- colour + glow helpers (canvas needs concrete colours) ---------- */
function resolveColor(v) { const m = /^var\((--[\w-]+)\)$/.exec(String(v).trim()); return m ? cssVar(m[1]) : v; }
function hexRgb(c) {
  c = resolveColor(c).trim();
  if (c[0] === "#") {
    const h = c.length === 4 ? [...c.slice(1)].map((x) => x + x).join("") : c.slice(1, 7);
    return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  }
  const m = c.match(/\d+(\.\d+)?/g); return m ? m.slice(0, 3).map(Number) : [128, 128, 128];
}
const rgba = (c, a) => { const [r, g, b] = hexRgb(c); return `rgba(${r},${g},${b},${a})`; };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const easeOut = (t) => 1 - Math.pow(1 - clamp(t, 0, 1), 3);
const isLight = () => document.documentElement.dataset.theme === "light";

// Glass bead with a soft halo, pre-rendered once per colour/size so a frame is just drawImage calls.
const SPRITES = new Map();
function glowSprite(color, r, dpr) {
  const key = `${color}|${r}|${dpr}`;
  if (SPRITES.has(key)) return SPRITES.get(key);
  const R = r * 4, cv = document.createElement("canvas");
  cv.width = cv.height = Math.ceil(R * 2 * dpr);
  const x = cv.getContext("2d"); x.scale(dpr, dpr);
  let g = x.createRadialGradient(R, R, 0, R, R, R);
  g.addColorStop(0, rgba(color, 0.55)); g.addColorStop(0.3, rgba(color, 0.18)); g.addColorStop(1, rgba(color, 0));
  x.fillStyle = g; x.fillRect(0, 0, R * 2, R * 2);
  g = x.createRadialGradient(R - r * 0.35, R - r * 0.4, 0, R, R, r);
  g.addColorStop(0, "#fff"); g.addColorStop(0.45, rgba(color, 1)); g.addColorStop(1, rgba(color, 0.8));
  x.fillStyle = g; x.beginPath(); x.arc(R, R, r, 0, TAU); x.fill();
  const out = { cv, R }; SPRITES.set(key, out);
  return out;
}
const drawSprite = (c, sp, x, y) => c.drawImage(sp.cv, x - sp.R, y - sp.R, sp.R * 2, sp.R * 2);

/* ---------- country shapes (Natural Earth 1:50m, simplified: web/countries.json) ---------- */
let SHAPES = null, SHAPES_READY = null;
function loadShapes() {
  return (SHAPES_READY ||= fetch("/countries.json?v=20261206b").then((r) => r.json()).then((d) => {
    const out = {};
    for (const [cc, c] of Object.entries(d.countries)) {
      const rings = c.r.map((flat) => {
        const n = flat.length / 2, lon = new Float32Array(n), lat = new Float32Array(n);
        const lam = new Float32Array(n), sphi = new Float32Array(n), cphi = new Float32Array(n);
        let a = 0, my = 0;
        for (let i = 0; i < n; i++) {
          lon[i] = flat[2 * i] / d.scale; lat[i] = flat[2 * i + 1] / d.scale; my += lat[i];
          lam[i] = rad(lon[i]); sphi[i] = Math.sin(rad(lat[i])); cphi[i] = Math.cos(rad(lat[i]));
        }
        for (let i = 0; i < n; i++) { const j = (i + 1) % n; a += lon[i] * lat[j] - lon[j] * lat[i]; }
        return { n, lon, lat, lam, sphi, cphi, area: (Math.abs(a) / 2) * Math.cos(rad(my / n)) };
      }).sort((x, y) => y.area - x.area);
      const main = rings[0];
      let sx = 0, sy = 0; for (let i = 0; i < main.n; i++) { sx += main.lon[i]; sy += main.lat[i]; }
      out[cc] = { name: c.n, rings, center: [sx / main.n, sy / main.n] };
    }
    SHAPES = out;
    return out;
  }).catch((e) => { console.error("country shapes", e); SHAPES = {}; return SHAPES; }));
}

// Small isometric glass block in the shape of the country; height = share of stories.
function glassIcon(cc, frac, color) {
  const W = 46, H = 34, h = 3 + 10 * frac, sh = SHAPES && SHAPES[cc];
  let rings;
  if (sh) {
    const [c0, c1] = sh.center, k = Math.cos(rad(c1));
    rings = sh.rings.filter((r, i) => i === 0 || (r.area >= sh.rings[0].area * 0.05 && Math.abs(r.lon[0] - c0) < 30)).slice(0, 10)
      .map((r) => Array.from({ length: r.n }, (_, i) => [(r.lon[i] - c0) * k, -(r.lat[i] - c1)]));
  } else {  // EU / International: a hexagonal glass column
    rings = [Array.from({ length: 6 }, (_, i) => [Math.cos(rad(60 * i + 30)), Math.sin(rad(60 * i + 30))])];
  }
  const all = rings.flat(), xs = all.map((p) => p[0]), ys = all.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const sc = Math.min(36 / (x1 - x0 || 1), (H - h - 7) / (((y1 - y0) || 1) * 0.62));
  const ox = W / 2 - ((x0 + x1) / 2) * sc, top = 3 + (H - h - 7 - (y1 - y0) * sc * 0.62) / 2;
  const P = (p) => [ox + p[0] * sc, top + (p[1] - y0) * sc * 0.62];
  const f = (v) => v.toFixed(1);
  let walls = "", faces = "";
  for (const ring of rings) {
    const pts = ring.map(P);
    let area = 0;
    for (let i = 0; i < pts.length; i++) { const a = pts[i], b = pts[(i + 1) % pts.length]; area += a[0] * b[1] - b[0] * a[1]; }
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length], dx = b[0] - a[0];
      if ((area > 0 ? -dx : dx) <= 0) continue;  // only edges whose outward side faces the viewer get a wall
      walls += `M${f(a[0])},${f(a[1])}L${f(b[0])},${f(b[1])}L${f(b[0])},${f(b[1] + h)}L${f(a[0])},${f(a[1] + h)}Z`;
    }
    faces += `M${pts.map((p) => `${f(p[0])},${f(p[1])}`).join("L")}Z`;
  }
  const id = `gi-${cc}`;
  return `<svg viewBox="0 0 ${W} ${H}" aria-hidden="true" style="--icc:${color}">
    <defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" style="stop-color:${color};stop-opacity:.9"/><stop offset="1" style="stop-color:${color};stop-opacity:.35"/></linearGradient></defs>
    <ellipse cx="${W / 2}" cy="${H - 3.5}" rx="17" ry="2.6" style="fill:${color}" opacity=".22"/>
    <path d="${walls}" style="fill:${color};stroke:${color}" fill-opacity=".16" stroke-opacity=".4" stroke-width=".5"/>
    <path d="${faces}" fill="url(#${id})" style="stroke:${color}" stroke-width=".7" class="face"/>
  </svg>`;
}

/* ---------- topic terrain: dotted 3D surface (topic × day), glass pins at each topic's peak ---------- */
const terrain = { el: null, ctx: null, pins: null, w: 0, h: 0, dpr: 1, bands: [], series: [], days: [], H: null, B: null,
  nx: 0, nz: 0, yaw: 0, pitch: 0.5, baseYaw: 0, drag: null, idle: 0, grow0: 0, raf: 0, visible: true, stems: [], hw: 8,
  raw: null, pinEls: [], peaks: [], D: 6, oy: 0, f: 300, max: 1, lens: null, lensBoxW: 0, lensAt: null };
const LENS_W = 96, LENS_PERIOD = 12000;
  // lens width (px) and one-way travel time (ms)

function initTerrain() {
  const t = terrain; t.el = $("#terrain"); if (!t.el) return;
  t.ctx = t.el.getContext("2d"); t.pins = $("#terrain-pins");
  new ResizeObserver(() => {
    const b = t.el.parentElement; t.w = b.clientWidth; t.h = b.clientHeight; t.dpr = Math.min(2, devicePixelRatio || 1);
    t.el.width = t.w * t.dpr; t.el.height = t.h * t.dpr;
    if (t.raw) buildTerrain(); terrainKick();
  }).observe(t.el.parentElement);
  new IntersectionObserver(([e]) => { t.visible = e.isIntersecting; terrainKick(); }).observe(t.el);
  t.el.addEventListener("pointerdown", (ev) => {
    t.drag = { x: ev.clientX, y: ev.clientY, yaw: t.yaw, pitch: t.pitch }; t.el.setPointerCapture(ev.pointerId); t.el.classList.add("dragging");
  });
  t.el.addEventListener("pointermove", (ev) => {
    if (!t.drag) return;
    t.yaw = clamp(t.drag.yaw + (ev.clientX - t.drag.x) * 0.0016, -0.35, 0.35);
    t.pitch = clamp(t.drag.pitch + (ev.clientY - t.drag.y) * 0.003, 0.22, 0.95);
    if (REDUCE) drawTerrain(performance.now());
  });
  const up = () => { if (t.drag) { t.baseYaw = t.yaw; t.idle = performance.now() + 5000; } t.drag = null; t.el.classList.remove("dragging"); };
  t.el.addEventListener("pointerup", up); t.el.addEventListener("pointercancel", up);
  // decorative light stems behind the terrain (the "data rain" of the drift shot)
  t.stems = Array.from({ length: 26 }, (_, i) => ({ x: -1 + 2 * hash01(i * 3.1 + 1), z: -1.9 - 0.7 * hash01(i * 7.7), h: 0.5 + 1.6 * hash01(i * 1.9), ph: hash01(i * 5.3) * TAU }));
}
function terrainKick() {
  const t = terrain;
  if (!t.ctx || !t.bands.length) return;
  if (REDUCE) { drawTerrain(performance.now()); return; }
  if (!t.raf && t.visible) t.raf = requestAnimationFrame(terrainFrame);
}
function terrainFrame(ts) {
  const t = terrain; t.raf = 0;
  if (!t.visible) return;
  if (!frameDue(t, ts)) { t.raf = requestAnimationFrame(terrainFrame); return; }
  if (!t.drag && ts > t.idle) {  // slow camera drift: a gentle orbit and breathing tilt
    const target = t.baseYaw * 0.995 + 0.09 * Math.sin(ts / 5200);
    t.yaw += (target - t.yaw) * 0.02; t.baseYaw *= 0.999;
    t.pitch += (0.5 + 0.05 * Math.sin(ts / 7100) - t.pitch) * 0.02;
  }
  drawTerrain(ts);
  if (motionOn() || t.drag) t.raf = requestAnimationFrame(terrainFrame);
}
function setTerrainData(bands, days, per) {
  terrain.raw = { bands, days, per }; buildTerrain();
  terrain.grow0 = performance.now(); terrainKick();
}
function buildTerrain() {
  const t = terrain, { bands, days, per } = t.raw;
  if (!t.w) return;
  // camera constants: chosen so the tallest pin tag stays inside the canvas
  // the front rows sit ~1.3 units closer to the camera, so the width is fitted at the front edge
  t.D = 6; t.HS = 1.7; t.oy = t.h * 0.7; t.f = Math.max(120, ((t.oy - 56) * t.D) / ((t.HS + 1.15) * 0.87)); t.hw = (t.w * 0.45 * (t.D - 1.35)) / t.f;
  const gap = t.hw * 0.012, Wd = t.hw * 2, usable = Wd - gap * (bands.length - 1);
  let x = -t.hw;
  t.bands = bands.map((b) => { const w = usable * b.share, o = { ...b, x0: x, x1: x + w }; x += w + gap; return o; });
  const nd = days.length;
  const series = t.bands.map((b) => days.map((d) => (per[b.key] && per[b.key][d]) || 0));
  const max = Math.max(1, ...series.flat());
  t.series = series; t.max = max; t.days = days;
  t.nx = clamp(Math.round(t.w / 7.5), 60, 220); t.nz = nd >= 3 ? clamp(nd * 5, 24, 46) : 18;
  const H = new Float32Array(t.nx * t.nz), B = new Int16Array(t.nx).fill(-1), bump = new Float32Array(t.nx);
  for (let ix = 0; ix < t.nx; ix++) {
    const xw = -t.hw + (Wd * ix) / (t.nx - 1);
    const k = t.bands.findIndex((b) => xw >= b.x0 && xw <= b.x1);
    if (k >= 0) { B[ix] = k; const u = (xw - t.bands[k].x0) / (t.bands[k].x1 - t.bands[k].x0); bump[ix] = Math.pow(Math.sin(Math.PI * u), 1.3); }
  }
  for (let iz = 0; iz < t.nz; iz++) {
    const zf = iz / (t.nz - 1), dp = nd > 1 ? zf * (nd - 1) : 0, d0 = Math.floor(dp), d1 = Math.min(nd - 1, d0 + 1);
    const s = dp - d0, w = s * s * (3 - 2 * s);
    for (let ix = 0; ix < t.nx; ix++) {
      const k = B[ix];
      const ripple = 0.025 * Math.sin(ix * 0.45 + iz * 0.7) * Math.sin(iz * 0.33);  // organic texture on the flats
      H[iz * t.nx + ix] = k < 0 ? 0 : Math.max(0, ((series[k][d0] * (1 - w) + series[k][d1] * w) / max) * bump[ix] + ripple * bump[ix]);
    }
  }
  t.H = H; t.B = B;
  // a pin per topic at its peak day; heights staggered so neighbouring tags do not collide
  t.peaks = t.bands.map((b, k) => {
    const s = series[k]; let di = 0; s.forEach((v, i) => { if (v > s[di]) di = i; });
    return { k, di, v: s[di] / max, x: (b.x0 + b.x1) / 2, z: nd > 1 ? -1 + (2 * di) / (nd - 1) : 0 };
  });
  t.peaks.forEach((p, i) => { p.stem = 0.32 + 0.38 * (i % 3); });
  t.pins.innerHTML = t.peaks.map((p) => {
    const b = t.bands[p.k], label = b.key === "other" ? "Other topics" : CAT_LABEL[b.key] || b.key;
    const day = days[p.di] ? days[p.di].slice(5).replace("-", "/") : "";
    return `<div class="tpin" data-k="${esc(b.key)}" style="--pc:${b.color}">
      <span class="sw"></span><b>${esc(label)}</b><span class="pv">${(b.share * 100).toFixed(1)}%</span>
      <small>${nd > 1 ? `peak ${esc(day)} · ${fmt(series[p.k][p.di])}/day` : `${fmt(b.n)} stories`}${b.critical ? ` · <em>${fmt(b.critical)} critical</em>` : ""}</small></div>`;
  }).join("");
  t.pinEls = [...t.pins.children];
  t.pinEls.forEach((el, i) => {
    const b = t.bands[i];
    el.addEventListener("mousemove", (ev) => showTip(ev, bandTip(b)));
    el.addEventListener("mouseleave", hideTip);
    el.addEventListener("click", () => { hideTip(); setFilter("category", b.key === "other" ? b.members.join(",") : (state.category === b.key ? "" : b.key)); });
  });
}
function drawTerrain(ts) {
  const t = terrain, c = t.ctx;
  if (!c || !t.w || !t.H) return;
  c.setTransform(t.dpr, 0, 0, t.dpr, 0, 0); c.clearRect(0, 0, t.w, t.h);
  const grow = REDUCE ? 1 : easeOut((ts - t.grow0) / 1600);
  const cyw = Math.cos(t.yaw), syw = Math.sin(t.yaw), cp = Math.cos(t.pitch), sp = Math.sin(t.pitch);
  const D = t.D, f = t.f, ox = t.w / 2, oy = t.oy, zs = 1.5;  // depth half-range in world units
  const P = (x, y, z) => {
    z *= zs;
    const X = x * cyw + z * syw, Z = -x * syw + z * cyw;
    const y1 = y * cp - Z * sp, z1 = y * sp + Z * cp, s = f / (D - z1);
    return [ox + X * s, oy - y1 * s, s];
  };
  const accent = cssVar("--accent"), hi = cssVar("--seq-6"), light = isLight();
  // Magnifier synced with the barcode lens: the stretch of terrain above the lens spreads out, rises and brightens.
  let zx = null, zr = 1;
  if (!REDUCE && t.lens && t.lensBoxW) {
    const u = 0.5 - 0.5 * Math.cos((ts / LENS_PERIOD) * Math.PI), lx = u * Math.max(0, t.lensBoxW - LENS_W);
    zx = -t.hw + ((lx + LENS_W / 2) / t.lensBoxW) * 2 * t.hw;
    zr = Math.max(0.5, (LENS_W / t.lensBoxW) * 2 * t.hw * 1.2);
    t.lens.style.transform = t.lensAt ? t.lensAt(lx) : `translateX(${lx.toFixed(1)}px)`;
  }
  const ZOOM = 0.55;
  const mag = (x) => {
    if (zx === null) return [x, 1, 0];
    const d = (x - zx) / zr; if (d <= -1 || d >= 1) return [x, 1, 0];
    const k = (1 - d * d) * (1 - d * d); return [x + (x - zx) * 0.35 * ZOOM * k, 1 + ZOOM * k, k];
  };
  // a faint glass floor with a glowing front rim and a back rim
  {
    const N = 192, front = [], back = [];
    for (let i = 0; i <= N; i++) { const x = -t.hw + (2 * t.hw * i) / N; front.push(P(x, 0, 1)); back.push(P(x, 0, -1)); }
    const gS = c.createLinearGradient(0, Math.min(...back.map((q) => q[1])), 0, Math.max(...front.map((q) => q[1])));
    gS.addColorStop(0, rgba(accent, 0)); gS.addColorStop(1, rgba(accent, light ? 0.1 : 0.12));
    c.beginPath(); front.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)));
    for (let i = N; i >= 0; i--) c.lineTo(back[i][0], back[i][1]);
    c.closePath(); c.fillStyle = gS; c.fill();
    const rim = (pts, a, w) => { c.strokeStyle = rgba(hi, a); c.lineWidth = w; c.beginPath(); pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); c.stroke(); };
    rim(front, light ? 0.12 : 0.1, 7); rim(front, light ? 0.55 : 0.6, 1.4); rim(back, 0.18, 1);
  }
  // floor ripples spreading from the centre
  for (let i = 0; i < 3; i++) {
    const ph = REDUCE ? (i + 1) / 4 : ((ts / 5200) + i / 3) % 1, r = ph * t.hw * 0.9;
    c.strokeStyle = rgba(accent, (1 - ph) * (light ? 0.25 : 0.32)); c.lineWidth = 1; c.beginPath();
    for (let a = 0; a <= 72; a++) {
      const th = (a / 72) * TAU, [x, y] = P(r * Math.cos(th), 0, (r * Math.sin(th)) / (t.hw * 0.6));
      a ? c.lineTo(x, y) : c.moveTo(x, y);
    }
    c.stroke();
  }
  // light stems at the back
  for (const s of t.stems) {
    const bob = REDUCE ? 0 : 0.08 * Math.sin(ts / 1500 + s.ph), sx = s.x * t.hw;
    const [x0, y0] = P(sx, 0, s.z), [x1, y1] = P(sx, s.h + bob, s.z);
    c.strokeStyle = rgba(accent, 0.16); c.lineWidth = 0.8; c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, y1); c.stroke();
    c.fillStyle = rgba(hi, 0.5); c.beginPath(); c.arc(x1, y1, 1.6, 0, TAU); c.fill();
  }
  // mesh rows (back to front) and the dot cloud, batched by topic and brightness
  const nx = t.nx, nz = t.nz, H = t.H, B = t.B, Wd = t.hw * 2;
  const MX = new Float32Array(nx), MH = new Float32Array(nx), MK = new Float32Array(nx);
  for (let ix = 0; ix < nx; ix++) { const [a, b2, k] = mag(-t.hw + (Wd * ix) / (nx - 1)); MX[ix] = a; MH[ix] = b2; MK[ix] = k; }
  // glass footprint of the lens on the floor, under the magnified stretch
  if (zx !== null) {
    // a soft beam rising from the lens below into the magnified stretch
    const [fx] = P(zx, 0, 1), gb = c.createLinearGradient(0, t.h, 0, t.h * 0.35);
    gb.addColorStop(0, rgba(hi, light ? 0.1 : 0.14)); gb.addColorStop(1, rgba(hi, 0));
    c.save(); c.beginPath(); c.moveTo(fx - 30, t.h); c.lineTo(fx + 30, t.h); c.lineTo(fx + 70, t.h * 0.35); c.lineTo(fx - 70, t.h * 0.35); c.closePath();
    c.clip(); c.fillStyle = gb; c.fillRect(fx - 70, t.h * 0.35, 140, t.h * 0.65); c.restore();
  }
  const bins = t.bands.map(() => [new Path2D(), new Path2D(), new Path2D(), new Path2D()]), flat = new Path2D();
  c.lineWidth = 0.6;
  for (let iz = 0; iz < nz; iz++) {
    const z = -1 + (2 * iz) / (nz - 1), depth = iz / (nz - 1);
    c.strokeStyle = rgba(accent, 0.035 + 0.09 * depth); c.beginPath();
    for (let ix = 0; ix < nx; ix++) {
      const h = H[iz * nx + ix] * grow * MH[ix], [sx, sy, s] = P(MX[ix], h * t.HS, z);
      ix ? c.lineTo(sx, sy) : c.moveTo(sx, sy);
      const r = (0.45 + s * 0.012 + h * 1.2) * (1 + 0.3 * MK[ix]), k = B[ix];
      if (k < 0 || h < 0.02) flat.rect(sx - r / 2, sy - r / 2, r, r);
      else bins[k][Math.min(3, Math.floor(h * 4 + depth * 1.2 + MK[ix] * 2))].rect(sx - r / 2, sy - r / 2, r, r);
    }
    c.stroke();
  }
  c.fillStyle = rgba(accent, light ? 0.28 : 0.22); c.fill(flat);
  t.bands.forEach((b, k) => [0.3, 0.5, 0.72, 0.95].forEach((a, i) => { c.fillStyle = rgba(b.color, a); c.fill(bins[k][i]); }));
  // pins: glass bead on the peak, a stem, and the HTML glass tag at the stem's top.
  // Tags are placed biggest topic first; one that would overlap a placed tag climbs on a longer stem.
  const placed = [];
  const order = t.peaks.map((p, i) => i).sort((a, b) => t.bands[t.peaks[b].k].n - t.bands[t.peaks[a].k].n);
  for (const i of order) {
    const p = t.peaks[i], b = t.bands[p.k], el = t.pinEls[i];
    // the bead follows the magnifier; the tag is placed from the un-magnified peak so tags never swap or jump
    const [px, pm] = mag(p.x), h = p.v * grow * t.HS * pm, [bx, by] = P(px, h, p.z);
    let [tx0, ty] = P(p.x, p.v * grow * t.HS + p.stem, p.z);  // un-magnified peak: tags hold still while the lens passes
    ty = Math.min(ty, by - 14);
    const w = el ? (el._w ||= el.offsetWidth) : 0, hh = el ? (el._h ||= el.offsetHeight) : 0;
    // candidate spots: straight up, climbing one tag-height per level, then side-steps when the top is reached.
    // Hysteresis keeps last frame's spot while it is still free, so tags never flip-flop; they glide between spots.
    const cands = [];
    for (let lv = 0; lv < 5; lv++) cands.push([0, lv]);
    for (const dx of [1, -1, 2, -2]) for (let lv = 0; lv < 4; lv++) cands.push([dx * (w * 0.55 + 8), lv]);
    const spot = ([dx, lv]) => {
      const x = clamp(tx0 + dx, w / 2 + 4, t.w - w / 2 - 4), y = Math.max(hh + 2, ty - lv * (hh + 6));
      return [x, y];
    };
    const hit = ([x, y]) => placed.some((r) => x - w / 2 < r.x1 + 6 && x + w / 2 + 6 > r.x0 && y - hh < r.y1 + 4 && y + 4 > r.y0);
    let ci = el && el._ci !== undefined && el._ci < cands.length && !hit(spot(cands[el._ci])) ? el._ci : -1;
    const first = cands.findIndex((cd) => !hit(spot(cd)));
    if (ci < 0 || (first >= 0 && first < ci && first <= 4 && ci > 4)) ci = first >= 0 ? first : -1;  // prefer going back to a straight stem
    // no free spot at all (many small topics crowded together): hide this tag, keep the bead; the strip below still has it
    const hidden = ci < 0; if (hidden) ci = 0;
    if (el) el._ci = hidden ? undefined : ci;
    const [txT, target] = spot(cands[ci]);
    let tx = txT;
    if (!REDUCE && el && el._y !== undefined) { tx = el._x + (txT - el._x) * 0.18; ty = el._y + (target - el._y) * 0.18; } else ty = target;
    if (el) { el._x = tx; el._y = ty; }
    if (!hidden) placed.push({ x0: txT - w / 2, x1: txT + w / 2, y0: target - hh, y1: target });
    const col = b.critical ? cssVar("--critical") : b.high ? cssVar("--serious") : resolveColor(b.color);
    const g = c.createLinearGradient(bx, by, tx, ty); g.addColorStop(0, rgba(col, 0.9)); g.addColorStop(1, rgba(col, 0.15));
    if (!hidden) { c.strokeStyle = g; c.lineWidth = 1.2; c.beginPath(); c.moveTo(bx, by); c.lineTo(tx0, Math.max(ty, by - (by - ty) * 0.85)); c.lineTo(tx, ty); c.stroke(); }
    if (b.critical && !REDUCE) {
      const ph = ((ts / 1800) + i * 0.3) % 1;
      c.strokeStyle = rgba(col, (1 - ph) * 0.8); c.beginPath(); c.ellipse(bx, by, 4 + 14 * ph, (4 + 14 * ph) * 0.45, 0, 0, TAU); c.stroke();
    }
    drawSprite(c, glowSprite(col, 3.2, t.dpr), bx, by);
    if (el) { el.style.transform = `translate(${tx.toFixed(1)}px, ${ty.toFixed(1)}px) translate(-50%, -100%)`; el.style.opacity = grow > 0.6 && !hidden ? 1 : 0; el.style.pointerEvents = hidden ? "none" : ""; }
  }
}
function bandTip(b) {
  const label = b.key === "other" ? "Other topics" : CAT_LABEL[b.key] || b.key;
  return `<b>${esc(label)}</b>${tipRow("Tagged stories", fmt(b.n), b.color)}${tipRow("Share of topic tags", (b.share * 100).toFixed(1) + "%")}` +
    `${tipRow("Critical", fmt(b.critical), "var(--critical)")}${tipRow("High", fmt(b.high), "var(--serious)")}` +
    (b.key === "other" ? `<div class="muted">${esc(b.members.map((m) => CAT_LABEL[m] || m).join(", "))}</div>` : `<div class="muted">Click to filter</div>`);
}

/* ---------- topic spectrum: terrain + barcode strip with a sweeping glass lens ---------- */
function dayList() {
  const days = [], end = new Date(); end.setUTCHours(0, 0, 0, 0);
  const n = Math.min(Math.max(Math.ceil(state.days), 1), 90);
  for (let i = n - 1; i >= 0; i--) days.push(new Date(end - i * 864e5).toISOString().slice(0, 10));
  return days;
}
async function renderSpectrum() {
  const [p, tl] = await Promise.all([api("pulse"), api("timeline")]);
  const box = $("#spectrum"); box.innerHTML = "";
  const bands = new Map();
  for (const t of p.topics) {
    const key = TOPIC_SLOTS.includes(t.category) ? t.category : "other";
    const b = bands.get(key) || { key, n: 0, critical: 0, high: 0, members: [] };
    b.n += t.n; b.critical += t.critical; b.high += t.high; b.members.push(t.category); bands.set(key, b);
  }
  const list = [...bands.values()].sort((a, b) => (a.key === "other") - (b.key === "other") || b.n - a.n);
  const total = list.reduce((s, b) => s + b.n, 0);
  if (!total) { box.innerHTML = `<div class="empty">No tagged stories in this range</div>`; terrain.bands = []; terrain.H = null; if (terrain.pins) terrain.pins.innerHTML = ""; terrain.ctx?.clearRect(0, 0, terrain.el.width, terrain.el.height); return; }
  list.forEach((b) => { b.share = b.n / total; b.color = topicColor(b.key); });
  // terrain: stories per topic per day
  const days = dayList(), per = {};
  for (const r of tl.rows) {
    const k = TOPIC_SLOTS.includes(r.category) ? r.category : "other";
    (per[k] ||= {})[r.day] = ((per[k] || {})[r.day] || 0) + r.n;
  }
  setTerrainData(list, days, per);

  // straight barcode strip: one line per tagged story (critical red, high orange), labels above, colour rail below
  const W = box.clientWidth || 900, bandH = 46, gap = 3, TOP = 32, Y0 = TOP, Y1 = TOP + bandH;
  const H = Math.ceil(Y1 + 14), f1 = (v) => v.toFixed(1);
  box.style.height = H + "px";
  const svg = svgEl("svg", { width: W, height: H, role: "img", "aria-label": "Share of stories per topic, with critical and high stories marked" }, box);
  const defs = svgEl("defs", {}, svg);
  const fg = svgEl("linearGradient", { id: "strip-floor", x1: 0, x2: 0, y1: 0, y2: 1 }, defs);
  svgEl("stop", { offset: 0, style: "stop-color:var(--accent);stop-opacity:.10" }, fg); svgEl("stop", { offset: 1, style: "stop-color:var(--accent);stop-opacity:0" }, fg);
  svgEl("rect", { x: 0, y: Y0 - 2, width: W, height: H - Y0 + 2, fill: "url(#strip-floor)" }, svg);
  let x = 0;
  const usable = W - gap * (list.length - 1);
  list.forEach((b, bi) => {
    const w = b.share * usable, label = b.key === "other" ? "Other topics" : CAT_LABEL[b.key] || b.key;
    const grp = svgEl("g", { class: "band" }, svg);
    svgEl("rect", { x: f1(x), y: 0, width: f1(Math.max(1, w)), height: H, class: "bg", fill: "transparent" }, grp);  // hover/click target
    const L = Math.max(1, Math.min(b.n, Math.floor(w / 1.7)));
    const nCrit = Math.round((L * b.critical) / b.n), nHigh = Math.round((L * b.high) / b.n);
    const order = Array.from({ length: L }, (_, i) => i).sort((p2, c) => hash01(p2 + bi * 977) - hash01(c + bi * 977));
    const kind = new Array(L).fill(0); order.slice(0, nCrit).forEach((i) => { kind[i] = 2; }); order.slice(nCrit, nCrit + nHigh).forEach((i) => { kind[i] = 1; });
    for (let i = 0; i < L; i++) {
      const lx = f1(x + ((i + 0.5) * w) / L), k = kind[i];
      const ln = svgEl("line", { x1: lx, y1: Y0, x2: lx, y2: Y1, "stroke-width": k ? 1.4 : 1, opacity: k ? 1 : 0.3 + 0.65 * hash01(i * 7 + bi * 131) }, grp);
      paint(ln, k === 2 ? "var(--critical)" : k === 1 ? "var(--serious)" : b.color, "stroke");
    }
    paint(svgEl("line", { x1: f1(x + 1.5), y1: Y1 + 5.5, x2: f1(x + Math.max(1.5, w - 1.5)), y2: Y1 + 5.5, "stroke-width": 3, "stroke-linecap": "round", class: "rail" }, grp), b.color, "stroke");
    if (w > 62) {
      const tp = svgEl("text", { x: f1(x + 2), y: Y0 - 19, class: "pct" }, grp);
      tp.textContent = `${(b.share * 100).toFixed(1)}%`;
      const t = svgEl("text", { x: f1(x + 2), y: Y0 - 5 }, grp);
      t.textContent = label.length * 6 > w ? label.slice(0, Math.floor(w / 6.2)) + "…" : label;
    }
    grp.addEventListener("mousemove", (ev) => showTip(ev, bandTip(b)));
    grp.addEventListener("mouseleave", hideTip);
    grp.addEventListener("click", () => { hideTip(); setFilter("category", b.key === "other" ? b.members.join(",") : (state.category === b.key ? "" : b.key)); });
    x += w + gap;
  });
  if (!REDUCE) {  // the lens is moved by the terrain loop, which magnifies the terrain above it
    const lens = document.createElement("div"); lens.className = "lens"; lens.setAttribute("aria-hidden", "true");
    box.appendChild(lens); terrain.lens = lens; terrain.lensBoxW = W;
    const ly = (Y0 + Y1) / 2 - 28;
    terrain.lensAt = (lx) => `translate(${f1(lx)}px, ${f1(ly)}px)`;
  } else { terrain.lens = null; terrain.lensAt = null; }
}

/* ---------- signal stream: glowing stems with glass beads on a glass floor ---------- */
const stream = { el: null, ctx: null, w: 0, h: 236, dpr: 1, d: null, raf: 0, visible: true, hover: -1, t0: 0 };
async function renderStream() {
  const p = await api("pulse");
  const box = $("#stream"), s = stream;
  const data = continuousBuckets(p);
  $("#stream-bucket").textContent = `· ${p.bucket_minutes >= 60 ? p.bucket_minutes / 60 + " h" : p.bucket_minutes + " min"} buckets`;
  if (!data.some((b) => b.n)) { s.d = null; s.el = null; box.innerHTML = `<div class="empty">No articles in this range</div>`; return; }
  if (!s.el || !box.contains(s.el)) {
    box.innerHTML = "";
    s.el = document.createElement("canvas");
    s.el.setAttribute("role", "img"); s.el.setAttribute("aria-label", "Stories per time bucket; high-priority stories are reflected below the floor, critical ones marked red");
    box.appendChild(s.el); s.ctx = s.el.getContext("2d");
    new IntersectionObserver(([e]) => { s.visible = e.isIntersecting; streamKick(); }).observe(s.el);
    s.el.addEventListener("mousemove", streamHover);
    s.el.addEventListener("mouseleave", () => { s.hover = -1; hideTip(); if (REDUCE) drawStream(performance.now()); });
  }
  s.w = box.clientWidth || 900; s.dpr = Math.min(2, devicePixelRatio || 1);
  s.el.width = s.w * s.dpr; s.el.height = s.h * s.dpr; s.el.style.width = s.w + "px"; s.el.style.height = s.h + "px";
  // scale to the typical range (95th percentile); taller columns are clipped and labelled with their real value
  const sorted = data.map((b) => b.n).filter(Boolean).sort((a, b) => a - b);
  const p95 = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))] || 1;
  s.d = { data, max: niceMax(Math.max(p95 * 1.25, 4)), bucket: p.bucket_minutes };
  s.t0 = performance.now(); streamKick();
}
function streamKick() {
  const s = stream;
  if (!s.d) return;
  if (REDUCE) { drawStream(performance.now()); return; }
  if (!s.raf && s.visible) s.raf = requestAnimationFrame(function loop(ts) {
    s.raf = 0; if (!s.visible || !s.d) return;
    if (!frameDue(s, ts)) { s.raf = requestAnimationFrame(loop); return; }
    drawStream(ts); if (motionOn()) s.raf = requestAnimationFrame(loop);
  });
}
const STREAM_M = { l: 34, r: 8, mid: 118, half: 84, floor: 8 };
function streamHover(ev) {
  const s = stream, d = s.d; if (!d) return;
  const r = s.el.getBoundingClientRect(), m = STREAM_M, step = (s.w - m.l - m.r) / d.data.length;
  const i = Math.floor((ev.clientX - r.left - m.l) / step);
  if (i < 0 || i >= d.data.length) { s.hover = -1; hideTip(); return; }
  s.hover = i;
  const b = d.data[i], t0 = new Date(b.t), t1 = new Date(b.t + d.bucket * 60e3), f = (x) => x.toISOString().slice(5, 16).replace("T", " ");
  showTip(ev, `<b>${f(t0)}–${f(t1).slice(6)} UTC</b>${tipRow("All stories", fmt(b.n), "var(--seq-4)")}${tipRow("High priority", fmt(b.high), "var(--serious)")}${tipRow("Critical", fmt(b.critical), "var(--critical)")}`);
  if (REDUCE) drawStream(performance.now());
}
function drawStream(ts) {
  const s = stream, c = s.ctx, d = s.d;
  if (!c || !d) return;
  const m = STREAM_M, W = s.w, Hh = s.h, n = d.data.length, iw = W - m.l - m.r, step = iw / n, max = d.max;
  const top0 = m.mid - m.floor, bot0 = m.mid + m.floor, el = performance.now() - s.t0;
  const seq = cssVar("--seq-4"), hi = cssVar("--seq-6"), ser = cssVar("--serious"), crit = cssVar("--critical"), accent = cssVar("--accent");
  const dim = cssVar("--text-dim"), sec = cssVar("--text-secondary"), grid = cssVar("--grid"), light = isLight();
  c.setTransform(s.dpr, 0, 0, s.dpr, 0, 0); c.clearRect(0, 0, W, Hh);
  // grid + labels
  c.font = "10px -apple-system, Segoe UI, sans-serif"; c.textAlign = "right"; c.fillStyle = dim; c.strokeStyle = grid; c.lineWidth = 1;
  [0.5, 1].forEach((f) => {
    for (const y of [top0 - m.half * f, bot0 + m.half * f]) {
      c.beginPath(); c.moveTo(m.l, y + 0.5); c.lineTo(W - m.r, y + 0.5); c.stroke();
      c.fillText(fmt(max * f), m.l - 6, y + 3.5);
    }
  });
  // glass floor with a light sweep travelling along it
  let g = c.createLinearGradient(0, top0 - 2, 0, bot0 + 2);
  g.addColorStop(0, rgba(accent, 0)); g.addColorStop(0.35, rgba(accent, light ? 0.16 : 0.2)); g.addColorStop(0.65, rgba(accent, light ? 0.08 : 0.1)); g.addColorStop(1, rgba(accent, 0));
  c.fillStyle = g; c.fillRect(m.l, top0 - 2, iw, bot0 - top0 + 4);
  c.strokeStyle = rgba(accent, 0.55); c.beginPath(); c.moveTo(m.l, top0 + 0.5); c.lineTo(W - m.r, top0 + 0.5); c.stroke();
  c.strokeStyle = rgba(accent, 0.2); c.beginPath(); c.moveTo(m.l, bot0 + 0.5); c.lineTo(W - m.r, bot0 + 0.5); c.stroke();
  const sweepX = REDUCE ? -1e9 : m.l + ((el / 6500) % 1.25) * iw;
  if (!REDUCE) {
    g = c.createRadialGradient(sweepX, m.mid, 0, sweepX, m.mid, 90);
    g.addColorStop(0, rgba(hi, light ? 0.35 : 0.45)); g.addColorStop(1, rgba(hi, 0));
    c.save(); c.translate(0, m.mid); c.scale(1, 0.14); c.translate(0, -m.mid); c.fillStyle = g; c.fillRect(sweepX - 90, m.mid - 90, 180, 180); c.restore();
  }
  // hover column (glass)
  if (s.hover >= 0) {
    const x0 = m.l + s.hover * step;
    g = c.createLinearGradient(0, 0, 0, Hh); g.addColorStop(0, rgba(hi, 0)); g.addColorStop(0.5, rgba(hi, 0.14)); g.addColorStop(1, rgba(hi, 0));
    c.fillStyle = g; c.fillRect(x0, 4, Math.max(step, 3), Hh - 8);
  }
  // stems: one gradient each for the top (all stories) and the reflection (high priority)
  const gTop = c.createLinearGradient(0, top0, 0, top0 - m.half);
  gTop.addColorStop(0, rgba(seq, 0.08)); gTop.addColorStop(1, rgba(seq, 0.95));
  const gBot = c.createLinearGradient(0, bot0, 0, bot0 + m.half);
  gBot.addColorStop(0, rgba(ser, 0.9)); gBot.addColorStop(1, rgba(ser, 0.15));
  // The moving light is a source on the floor; each stem is an optical fibre. Nearby fibres glow
  // (ambient), and as the source passes, a light packet runs up (and down) the fibre and flares at the tip.
  const core = light ? accent : "#ffffff";
  const gLitT = c.createLinearGradient(0, top0, 0, top0 - m.half);
  gLitT.addColorStop(0, rgba(core, 0.95)); gLitT.addColorStop(1, rgba(hi, 0.85));
  const gLitB = c.createLinearGradient(0, bot0, 0, bot0 + m.half);
  gLitB.addColorStop(0, rgba(core, 0.95)); gLitB.addColorStop(1, rgba(ser, 0.85));
  const sw = clamp(step * 0.42, 1.2, 4), stagger = Math.min(900 / n, 12);
  const beadTop = glowSprite(hi, sw > 2 ? 2.4 : 1.8, s.dpr), beadHigh = glowSprite(ser, 2, s.dpr), beadCrit = glowSprite(crit, 2.8, s.dpr);
  const flareTop = glowSprite(hi, 4.6, s.dpr), flareHigh = glowSprite(ser, 4.2, s.dpr), packet = glowSprite(core, 1.7, s.dpr);
  const v = (1.25 * iw) / 6500, R = 80, TRAVEL = 520, FADE = 900;  // px/ms of the source; fibre travel + flare times
  const fibre = (x, y0, len, dir, lit, flare, dtp, amb) => {
    if (amb > 0.02) { c.globalAlpha = amb * 0.9; c.fillStyle = lit; c.fillRect(x - sw / 2, dir < 0 ? y0 - len : y0, sw, len); c.globalAlpha = 1; }
    let f = amb * 0.75;
    if (dtp >= 0 && dtp < TRAVEL + FADE) {
      const q = Math.min(1, dtp / TRAVEL), y = y0 + dir * len * q, tail = Math.min(14, len * q);
      if (q < 1) {
        const g2 = c.createLinearGradient(0, y, 0, y - dir * tail); g2.addColorStop(0, rgba(core, 0.95)); g2.addColorStop(1, rgba(core, 0));
        c.fillStyle = g2; c.fillRect(x - sw / 2 - 0.5, dir < 0 ? y : y - tail, sw + 1, tail);
        drawSprite(c, packet, x, y);
      } else f = Math.max(f, 1 - (dtp - TRAVEL) / FADE);
    }
    if (f > 0.03) { c.globalAlpha = Math.min(1, f); drawSprite(c, flare, x, y0 + dir * len); c.globalAlpha = 1; }
  };
  let lastI = -1;
  c.textAlign = "center";
  for (let i = 0; i < n; i++) {
    const b = d.data[i]; if (!b.n) continue;
    lastI = i;
    const x = m.l + (i + 0.5) * step, gr = REDUCE ? 1 : easeOut((el - i * stagger) / 700);
    if (gr <= 0) continue;
    const dx = x - sweepX, amb = REDUCE ? 0 : Math.exp(-(dx * dx) / (R * R)), dtp = REDUCE ? -1 : -dx / v;
    const hn = Math.min(1, b.n / max) * m.half * gr, yt = top0 - hn;
    c.fillStyle = gTop; c.fillRect(x - sw / 2, yt, sw, hn);
    drawSprite(c, beadTop, x, yt);
    fibre(x, top0, hn, -1, gLitT, flareTop, dtp, amb);
    if (b.n > max && gr >= 1) { c.fillStyle = cssVar("--text-primary"); c.fillText(fmt(b.n), x, yt - 7); }
    let tip = bot0;
    if (b.high) {
      const hh = Math.min(1, b.high / max) * m.half * gr; tip = bot0 + hh;
      c.fillStyle = gBot; c.fillRect(x - sw / 2, bot0, sw, hh);
      drawSprite(c, beadHigh, x, tip);
      fibre(x, bot0, hh, 1, gLitB, flareHigh, dtp, amb);
    }
    if (b.critical) {
      const y = tip + 6;
      if (!REDUCE) { const ph = ((ts / 1600) + i * 0.13) % 1; c.strokeStyle = rgba(crit, (1 - ph) * 0.8); c.lineWidth = 1; c.beginPath(); c.arc(x, y, 3 + 9 * ph, 0, TAU); c.stroke(); }
      drawSprite(c, beadCrit, x, y);
      if (amb > 0.05) { c.globalAlpha = amb; drawSprite(c, glowSprite(crit, 4.4, s.dpr), x, y); c.globalAlpha = 1; }
    }
  }
  // the light source itself: a bright core riding the floor with a beam spreading along it
  if (!REDUCE && sweepX < W - m.r + 40) {
    g = c.createLinearGradient(sweepX - 240, 0, sweepX + 240, 0);
    g.addColorStop(0, rgba(hi, 0)); g.addColorStop(0.5, rgba(core, 0.95)); g.addColorStop(1, rgba(hi, 0));
    c.fillStyle = g; c.fillRect(Math.max(m.l, sweepX - 240), top0 - 0.5, Math.min(480, W - m.r - Math.max(m.l, sweepX - 240)), 2);
    c.globalAlpha = 0.5; c.fillRect(Math.max(m.l, sweepX - 240), bot0 - 0.5, Math.min(480, W - m.r - Math.max(m.l, sweepX - 240)), 1.5); c.globalAlpha = 1;
    drawSprite(c, glowSprite(hi, 7, s.dpr), sweepX, m.mid);
    drawSprite(c, glowSprite(core, 3, s.dpr), sweepX, m.mid);
  }
  // newest bucket breathes
  if (lastI >= 0 && !REDUCE) {
    const b = d.data[lastI], x = m.l + (lastI + 0.5) * step, y = top0 - Math.min(1, b.n / max) * m.half, ph = (ts / 1400) % 1;
    c.strokeStyle = rgba(hi, (1 - ph) * 0.9); c.lineWidth = 1.2; c.beginPath(); c.arc(x, y, 3 + 10 * ph, 0, TAU); c.stroke();
  }
  // time labels on the floor
  const every = state.days <= 1 ? 3 * 36e5 : state.days <= 7 ? 864e5 : state.days <= 30 ? 5 * 864e5 : 15 * 864e5;
  c.textAlign = "left"; c.font = "600 9.5px -apple-system, Segoe UI, sans-serif"; c.fillStyle = sec;
  d.data.forEach((b, i) => {
    if (b.t % every !== 0) return;
    const dt = new Date(b.t), x = m.l + i * step;
    c.fillStyle = rgba(accent, 0.6); c.fillRect(x, top0 - 3, 1, bot0 - top0 + 6);
    const label = state.days <= 1 ? `${String(dt.getUTCHours()).padStart(2, "0")}:00`
      : dt.toLocaleDateString(undefined, { weekday: state.days <= 7 ? "short" : undefined, month: state.days > 7 ? "short" : undefined, day: "numeric", timeZone: "UTC" });
    c.fillStyle = sec; c.fillText(label.toUpperCase(), x + 4, m.mid + 3.5);
  });
}

/* ---------- KPI card motion: count-up numbers, live sparklines, radar / globe / ring mini-visuals ---------- */
const KPI_PREV = {};
function countUp(el, key, to) {
  const from = KPI_PREV[key] ?? 0; KPI_PREV[key] = to;
  if (REDUCE || from === to) { el.textContent = fmt(to); return; }
  const t0 = performance.now(), dur = 1100;
  const step = (ts) => {
    const k = easeOut((ts - t0) / dur);
    el.textContent = fmt(Math.round(from + (to - from) * k));
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
// Sparkline sized to the card (so the running dot is not stretched): draws in, then a glow dot runs along it.
function kpiSpark(card, vals, color, ti) {
  const w = Math.max(60, card.clientWidth - 28), h = 30, line = sparkPath(vals, w, h);
  const svg = svgEl("svg", { class: "spark", viewBox: `0 0 ${w} ${h}`, width: w, height: h, "aria-hidden": "true" }, card);
  if (!line) return;
  const id = `kspark-${ti}`, defs = svgEl("defs", {}, svg), gr = svgEl("linearGradient", { id: `${id}-g`, x1: 0, x2: 0, y1: 0, y2: 1 }, defs);
  svgEl("stop", { offset: 0, style: `stop-color:${color};stop-opacity:.35` }, gr); svgEl("stop", { offset: 1, style: `stop-color:${color};stop-opacity:0` }, gr);
  svgEl("path", { d: `${line} L${w},${h} L0,${h} Z`, fill: `url(#${id}-g)`, class: "area" }, svg);
  paint(svgEl("path", { id, d: line, fill: "none", "stroke-width": 1.6, pathLength: 1, class: "line" }, svg), color, "stroke");
  const last = line.split(" ").pop().split(",").map(Number);
  paint(svgEl("circle", { cx: last[0], cy: last[1], r: 2.4, class: "end" }, svg), color);
  if (!REDUCE) {
    paint(svgEl("circle", { cx: last[0], cy: last[1], r: 2.4, class: "end-ring" }, svg), color, "stroke");
    const dot = svgEl("circle", { r: 2.2, class: "runner" }, svg);
    const mo = svgEl("animateMotion", { dur: `${4.5 + ti * 0.6}s`, begin: `${1.2 + ti * 0.3}s`, repeatCount: "indefinite", calcMode: "linear" }, dot);
    svgEl("mpath", { href: `#${id}` }, mo);
  }
}
function kpiRadar(n) {  // Exploited CVEs: a radar sweep; one blip per CVE flashes as the beam passes it
  const blips = Array.from({ length: Math.min(n, 18) }, (_, i) => {
    const a = hash01(i * 3.7 + 1) * 360, r = 8 + 17 * Math.sqrt(hash01(i * 9.1 + 2));
    const x = 30 + r * Math.cos(rad(a - 90)), y = 30 + r * Math.sin(rad(a - 90));
    return `<circle class="blip" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="1.8" style="animation-delay:${((a / 360) * 4 - 4).toFixed(2)}s"/>`;
  }).join("");
  return `<svg class="kviz radar" viewBox="0 0 60 60" aria-hidden="true">
    <defs><linearGradient id="kr-g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" style="stop-color:var(--kc);stop-opacity:0"/><stop offset="1" style="stop-color:var(--kc);stop-opacity:.55"/></linearGradient></defs>
    <circle cx="30" cy="30" r="27" class="ring"/><circle cx="30" cy="30" r="18" class="ring"/><circle cx="30" cy="30" r="9" class="ring"/>
    <path d="M30 3V57M3 30H57" class="ring"/>
    <g class="beam"><path d="M30 30 L30 3 A27 27 0 0 1 53.4 16.5 Z" fill="url(#kr-g)"/><path d="M30 30 L30 3" class="beam-edge"/></g>
    ${blips}</svg>`;
}
function kpiGlobe(n) {  // Countries: a wireframe globe spinning, with a satellite orbiting it
  return `<svg class="kviz mglobe" viewBox="0 0 60 60" aria-hidden="true">
    <circle cx="30" cy="30" r="22" class="sphere"/>
    <ellipse cx="30" cy="30" rx="22" ry="7" class="lat"/><ellipse cx="30" cy="22" rx="19" ry="5" class="lat"/><ellipse cx="30" cy="38" rx="19" ry="5" class="lat"/>
    ${[0, 1, 2, 3].map((i) => `<ellipse cx="30" cy="30" rx="22" ry="22" class="mer" style="animation-delay:${(-i * 1.5).toFixed(1)}s"/>`).join("")}
    <ellipse cx="30" cy="30" rx="29" ry="9" class="orbit" transform="rotate(-22 30 30)"/>
    <circle r="2.2" class="sat">${REDUCE ? "" : `<animateMotion dur="5s" repeatCount="indefinite" path="M59,30 A29,9 0 1,1 1,30 A29,9 0 1,1 59,30" rotate="0"/>`}</circle>
    <text x="30" y="33.5" text-anchor="middle" class="cnt">${fmt(n)}</text></svg>`;
}
function kpiRing(ok, total) {  // Sources healthy: gauge ring with a light chasing around the healthy arc
  const C = 2 * Math.PI * 23, share = total ? ok / total : 0;
  return `<svg class="kviz kring" viewBox="0 0 60 60" aria-hidden="true">
    <circle cx="30" cy="30" r="23" class="track"/>
    <circle cx="30" cy="30" r="23" class="arc" stroke-dasharray="${(C * share).toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 30 30)"/>
    <circle cx="30" cy="30" r="23" class="chase" stroke-dasharray="6 ${(C - 6).toFixed(1)}" transform="rotate(-90 30 30)"/>
    <circle cx="30" cy="30" r="17" class="ticks"/>
    <text x="30" y="33.5" text-anchor="middle" class="cnt">${Math.round(share * 100)}%</text></svg>`;
}

/* ---------- CVE reactor: 3D view of the CVEs in the news ----------
   Floor disc seen at an angle. Rings = what to act on (inner: exploited (CISA KEV) → CVSS ≥ 9 → 7–8.9 → the rest),
   wedges = the vendor's home country (labelled at the rim, vendors clustered inside), one light stem per CVE:
   height = CVSS, bead size = news stories, pulsing floor ring = exploited. A radar beam sweeps the floor.
   Hover links a CVE to the vendor's other CVEs; click opens it; clicking a country label swings its wedge to the front. */
const CVE_BANDS = [  // [inner, outer] radius of each priority ring
  { id: "kev", r0: 0.14, r1: 0.36, color: "--critical", label: "Exploited" },
  { id: "crit", r0: 0.42, r1: 0.6, color: "--serious", label: "CVSS 9+" },
  { id: "high", r0: 0.65, r1: 0.79, color: "--warning", label: "CVSS 7–8.9" },
  { id: "rest", r0: 0.84, r1: 1.0, color: "--text-dim", label: "Other" },
];
const cveViz = { el: null, ctx: null, w: 0, h: 0, dpr: 1, items: [], sectors: [], yaw: 0.6, pitch: 0.52, target: null,
  drag: null, idle: 0, raf: 0, visible: true, grow0: 0, hover: null, focus: "", last: 0, labelBoxes: [], cb: {} };
// stem height steps by CVSS severity (NVD bands), with a small rise inside each step so 10.0 still beats 9.1
const CVE_LEVELS = [
  { id: "critical", label: "Critical 9–10", min: 9, max: 10, h: 0.62, color: "--critical" },
  { id: "high", label: "High 7–8.9", min: 7, max: 8.9, h: 0.42, color: "--serious" },
  { id: "medium", label: "Medium 4–6.9", min: 4, max: 6.9, h: 0.25, color: "--warning" },
  { id: "low", label: "Low 0.1–3.9", min: 0.1, max: 3.9, h: 0.12, color: "--good" },
];
const CVE_STEP = 0.1;  // each step spans h … h + 0.1
function cveHeight(score) {
  if (score == null) return 0.04;  // not scored yet: a stub
  const L = CVE_LEVELS.find((l) => score >= l.min) || CVE_LEVELS[3];
  return L.h + CVE_STEP * clamp((score - L.min) / Math.max(0.1, L.max - L.min), 0, 1) * 0.7;
}
const cveBand = (r) => (r.in_kev ? 0 : (r.cvss_score ?? 0) >= 9 ? 1 : (r.cvss_score ?? 0) >= 7 ? 2 : 3);
const cveColor = (r) => {
  const s = r.cvss_score;
  return s == null ? cssVar("--text-dim") : s >= 9 ? cssVar("--critical") : s >= 7 ? cssVar("--serious") : s >= 4 ? cssVar("--warning") : cssVar("--good");
};

function initCveViz(cb) {
  const v = cveViz; v.el = $("#cve3d"); if (!v.el) return;
  v.ctx = v.el.getContext("2d"); v.cb = cb || {};
  new ResizeObserver(() => {
    const b = v.el.parentElement; v.w = b.clientWidth; v.h = b.clientHeight; v.dpr = Math.min(2, devicePixelRatio || 1);
    v.el.width = v.w * v.dpr; v.el.height = v.h * v.dpr; cveVizKick(true);
  }).observe(v.el.parentElement);
  new IntersectionObserver(([e]) => { v.visible = e.isIntersecting; cveVizKick(); }).observe(v.el);
  v.el.addEventListener("pointerdown", (ev) => {
    v.drag = { x: ev.clientX, y: ev.clientY, yaw: v.yaw, pitch: v.pitch, moved: false }; v.el.setPointerCapture(ev.pointerId);
  });
  v.el.addEventListener("pointermove", (ev) => {
    if (v.drag) {
      const dx = ev.clientX - v.drag.x, dy = ev.clientY - v.drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) { v.drag.moved = true; v.el.classList.add("dragging"); v.cb.leave && v.cb.leave(); }
      if (v.drag.moved) {
        v.yaw = v.drag.yaw - dx * 0.006; v.pitch = clamp(v.drag.pitch + dy * 0.004, 0.28, 1.15); v.target = null;
        if (REDUCE) drawCveViz(performance.now());
      }
      return;
    }
    const it = cveHit(ev), lab = it ? null : cveLabelHit(ev);
    v.el.style.cursor = it || lab ? "pointer" : "grab";
    if (it !== v.hover) { v.hover = it; if (REDUCE) drawCveViz(performance.now()); }
    if (it) v.cb.hover && v.cb.hover(ev, it.r); else v.cb.leave && v.cb.leave();
  });
  const up = (ev) => {
    const d = v.drag; v.drag = null; v.el.classList.remove("dragging");
    if (!d) return;
    if (d.moved) { v.idle = performance.now() + 6000; return; }
    const it = cveHit(ev);
    if (it) { v.cb.open && v.cb.open(it.r); return; }
    const lab = cveLabelHit(ev);
    if (lab) v.cb.country && v.cb.country(lab.cc === v.focus ? "" : lab.cc);
  };
  v.el.addEventListener("pointerup", up); v.el.addEventListener("pointercancel", () => { v.drag = null; });
  v.el.addEventListener("pointerleave", () => { if (!v.drag) { v.hover = null; v.cb.leave && v.cb.leave(); } });
}
function cveVizKick(redraw) {
  const v = cveViz;
  if (!v.ctx || !v.items.length) return;
  if (REDUCE || redraw && !v.visible) { drawCveViz(performance.now()); if (REDUCE) return; }
  if (!v.raf && v.visible) v.raf = requestAnimationFrame(cveVizFrame);
}
function cveVizFrame(ts) {
  const v = cveViz; v.raf = 0;
  if (!v.visible) return;
  if (!frameDue(v, ts)) { v.raf = requestAnimationFrame(cveVizFrame); return; }
  const dt = Math.min(64, ts - (v.last || ts)); v.last = ts;
  if (v.target != null) {  // swing a country's wedge to the front
    let d = ((v.target - v.yaw + Math.PI) % TAU + TAU) % TAU - Math.PI;
    v.yaw += d * Math.min(1, dt * 0.005); if (Math.abs(d) < 0.002) v.target = null;
  } else if (!v.drag && !v.focus && ts > v.idle && !v.hover) v.yaw += dt * 0.000035;  // slow turntable (~3 min a turn)
  drawCveViz(ts);
  if (motionOn() || v.drag || v.target != null) v.raf = requestAnimationFrame(cveVizFrame);
}

/* rows: /api/cves rows; countries: its vendor_countries (order = wedge order); focus: ISO code or "" */
function setCveViz(rows, countries, focus) {
  const v = cveViz;
  const order = countries.map((b) => b.country), by = {};
  for (const r of rows) (by[r.vendor_country || "?"] ||= []).push(r);
  for (const k of Object.keys(by)) if (!order.includes(k)) order.push(k);
  const keys = order.filter((k) => by[k]), total = rows.length || 1, GAP = 0.035;
  const weight = (k) => Math.max(by[k].length, total * 0.035);
  const W = keys.reduce((s, k) => s + weight(k), 0), span = TAU - GAP * keys.length;
  let a = -Math.PI / 2;
  const old = Object.fromEntries(v.items.map((it) => [it.r.cve, it]));
  v.sectors = []; v.items = [];
  for (const k of keys) {
    const a0 = a, a1 = a + (weight(k) / W) * span, meta = countries.find((b) => b.country === k) || { name: k, vendors: [] };
    v.sectors.push({ cc: k, a0, a1, n: by[k].length, x: by[k].filter((r) => r.in_kev).length,
      name: k === "?" ? "Vendor not identified" : k === "OSS" ? "Open source" : meta.name, vendors: (meta.vendors || []).map((x) => x.name) });
    CVE_BANDS.forEach((band, bi) => {
      const list = by[k].filter((r) => cveBand(r) === bi)
        .sort((p, q) => (p.vendor_name || "~").localeCompare(q.vendor_name || "~") || q.mentions - p.mentions);
      const rowsN = Math.max(1, Math.min(4, Math.ceil(list.length / Math.max(1, ((a1 - a0) * (band.r0 + band.r1) / 2) / 0.035))));
      const perRow = Math.ceil(list.length / rowsN);
      list.forEach((r, i) => {
        const row = i % rowsN, col = Math.floor(i / rowsN), seed = hash01(r.cve.length * 7 + i * 13.37 + k.charCodeAt(0));
        const th = a0 + 0.02 + ((col + 0.5 + (seed - 0.5) * 0.3) / perRow) * (a1 - a0 - 0.04);
        const rad = band.r0 + (band.r1 - band.r0) * ((row + 0.5) / rowsN + (seed - 0.5) * 0.12);
        v.items.push({ r, cc: k, th, rad, x: rad * Math.cos(th), z: rad * Math.sin(th),
          h: cveHeight(r.cvss_score), size: 2.6 + Math.sqrt(r.mentions) * 1.7,
          color: cveColor(r), ph: seed * TAU, isNew: r.first_seen && Date.now() - Date.parse(r.first_seen) < 2 * 86400e3,
          delay: old[r.cve] ? 0 : Math.min(900, v.items.length * 5), sx: 0, sy: 0, sr: 0 });
      });
    });
    a = a1 + GAP;
  }
  v.grow0 = performance.now(); v.hover = null;
  cveVizFocus(focus || "");
  cveVizKick(true);
}
function cveVizFocus(cc) {
  const v = cveViz; v.focus = cc;
  const s = v.sectors.find((x) => x.cc === cc);
  if (s) v.target = Math.PI / 2 - (s.a0 + s.a1) / 2;  // a wedge at angle θ faces the camera when yaw = π/2 − θ
  cveVizKick(true);
}
function cveVizHighlight(cve) {  // from the side list: light one CVE up (null clears)
  const v = cveViz; v.hover = cve ? v.items.find((it) => it.r.cve === cve) || null : null; cveVizKick(true);
}
function cveHit(ev) {
  const v = cveViz, b = v.el.getBoundingClientRect(), mx = ev.clientX - b.left, my = ev.clientY - b.top;
  let best = null, bd = 1e9;
  for (const it of v.items) {
    const d = Math.hypot(it.sx - mx, it.sy - my), lim = Math.max(7, it.sr + 4);
    if (d < lim && d < bd) { bd = d; best = it; }
  }
  return best;
}
function cveLabelHit(ev) {
  const v = cveViz, b = v.el.getBoundingClientRect(), mx = ev.clientX - b.left, my = ev.clientY - b.top;
  return v.labelBoxes.find((l) => mx >= l.x0 && mx <= l.x1 && my >= l.y0 && my <= l.y1) || null;
}

function drawCveViz(ts) {
  const v = cveViz, c = v.ctx;
  if (!c || !v.w) return;
  c.setTransform(v.dpr, 0, 0, v.dpr, 0, 0); c.clearRect(0, 0, v.w, v.h);
  if (!v.items.length) return;
  const light = isLight(), accent = cssVar("--accent"), hi = cssVar("--seq-6"), ink = cssVar("--text-secondary"), ink1 = cssVar("--text-primary");
  const cy = Math.cos(v.yaw), sy = Math.sin(v.yaw), cp = Math.cos(v.pitch), sp = Math.sin(v.pitch);
  // fit the camera: project the scene's bounds (rim labels at r 1.22, stem tops ≤ 0.72 over r 1) at unit scale,
  // then scale + centre them into the canvas. Both bounds are circles, so the fit does not change as the disc turns.
  const D = 4.2;
  let u0 = 1e9, u1 = -1e9, w0 = 1e9, w1 = -1e9;
  for (let i = 0; i < 48; i++) {
    const t = (i / 48) * TAU;
    for (const [r, y] of [[1.22, 0], [1.22, -0.06], [1.0, 0.72]]) {
      const Z = r * Math.sin(t), X = r * Math.cos(t), y1 = y * cp - Z * sp, z1 = y * sp + Z * cp, q = D / (D - z1);
      u0 = Math.min(u0, X * q); u1 = Math.max(u1, X * q); w0 = Math.min(w0, -y1 * q); w1 = Math.max(w1, -y1 * q);
    }
  }
  const k = Math.min((v.w - 140) / (u1 - u0), (v.h - 44) / (w1 - w0)), f = k * D;
  if (!(k > 0)) return;  // canvas narrower than the margins (mid-resize, hidden panel)
  const ox = v.w / 2 - (k * (u0 + u1)) / 2, oy = v.h / 2 - (k * (w0 + w1)) / 2 + 4;
  const P = (x, y, z) => {
    const X = x * cy - z * sy, Z = x * sy + z * cy;
    const y1 = y * cp - Z * sp, z1 = y * sp + Z * cp, s = f / (D - z1);
    return [ox + X * s, oy - y1 * s, s / (f / D), z1];
  };
  const path = (pts, close) => { c.beginPath(); pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); if (close) c.closePath(); };
  const circle = (r, y = 0, n = 120, a0 = 0, a1 = TAU) => Array.from({ length: n + 1 }, (_, i) => { const t = a0 + ((a1 - a0) * i) / n; return P(r * Math.cos(t), y, r * Math.sin(t)); });
  const grow = REDUCE ? 1 : easeOut((ts - v.grow0) / 1400);
  const sweep = REDUCE ? -1 : ((ts / 7000) * TAU) % TAU;
  const dim = (it) => (v.focus && it.cc !== v.focus) || (!v.focus && it.cc === "?" && it !== v.hover);
  const hv = v.hover;

  // floor: glass disc, glowing rim
  {
    const rim = circle(1.08);
    const g = c.createRadialGradient(ox, oy, 0, ox, oy, k * 1.2);
    g.addColorStop(0, rgba(accent, light ? 0.1 : 0.14)); g.addColorStop(1, rgba(accent, light ? 0.02 : 0.03));
    path(rim, true); c.fillStyle = g; c.fill();
    c.strokeStyle = rgba(hi, light ? 0.5 : 0.55); c.lineWidth = 1.3; path(rim); c.stroke();
    c.strokeStyle = rgba(hi, 0.12); c.lineWidth = 6; path(rim); c.stroke();
  }
  // priority rings: tinted bands
  CVE_BANDS.forEach((b) => {
    const col = cssVar(b.color), outer = circle(b.r1), inner = circle(b.r0).reverse();
    path([...outer, ...inner], true); c.fillStyle = rgba(col, light ? 0.06 : 0.07); c.fill();
    c.strokeStyle = rgba(col, light ? 0.45 : 0.4); c.lineWidth = 1; path(circle(b.r1)); c.stroke();
    c.setLineDash([2, 4]); c.strokeStyle = rgba(col, 0.25); path(circle(b.r0)); c.stroke(); c.setLineDash([]);
  });
  // country wedges: boundary spokes, focused wedge lit
  for (const s of v.sectors) {
    if (v.focus === s.cc || (hv && hv.cc === s.cc)) {
      const outer = circle(1.08, 0, 40, s.a0, s.a1), inner = circle(0.1, 0, 10, s.a0, s.a1).reverse();
      path([...outer, ...inner], true); c.fillStyle = rgba(accent, light ? 0.12 : 0.13); c.fill();
    }
    const [x0, y0] = P(0.1 * Math.cos(s.a0), 0, 0.1 * Math.sin(s.a0)), [x1, y1] = P(1.08 * Math.cos(s.a0), 0, 1.08 * Math.sin(s.a0));
    c.strokeStyle = rgba(hi, light ? 0.25 : 0.18); c.lineWidth = 1; c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, y1); c.stroke();
  }
  // radar beam sweeping the floor
  if (sweep >= 0) {
    for (let i = 0; i < 14; i++) {
      const a1 = sweep - i * 0.035, a0 = a1 - 0.035;
      path([P(0, 0, 0), ...circle(1.08, 0, 4, a0, a1)], true); c.fillStyle = rgba(accent, (light ? 0.16 : 0.2) * (1 - i / 14)); c.fill();
    }
    const [bx, by] = P(1.08 * Math.cos(sweep), 0, 1.08 * Math.sin(sweep)), [cx0, cy0] = P(0, 0, 0);
    c.strokeStyle = rgba(accent, 0.75); c.lineWidth = 1.4; c.beginPath(); c.moveTo(cx0, cy0); c.lineTo(bx, by); c.stroke();
  }
  // core
  { const [x, y, s] = P(0, 0, 0); drawSpriteScaled(c, glowSprite(accent, 6, v.dpr), x, y, 0.8 + 0.1 * s + (REDUCE ? 0 : 0.08 * Math.sin(ts / 600))); }
  // height scale: a post outside the rim (screen-left, it stays there as the disc turns) with one tick per severity
  {
    const th = Math.PI - v.yaw + 0.25, r = 1.13, px = r * Math.cos(th), pz = r * Math.sin(th);
    const [x0, y0] = P(px, 0, pz), [x1, y1] = P(px, 0.72, pz);
    c.strokeStyle = rgba(hi, light ? 0.45 : 0.4); c.lineWidth = 1.2; c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, y1); c.stroke();
    c.font = "600 10px system-ui, sans-serif"; c.textAlign = "right"; c.textBaseline = "middle";
    for (const L of CVE_LEVELS) {
      const col = cssVar(L.color), [ax, ay] = P(px, L.h, pz), [bx, by] = P(px, L.h + CVE_STEP * 0.7, pz);
      c.strokeStyle = rgba(col, 0.9); c.lineWidth = 3; c.beginPath(); c.moveTo(ax, ay); c.lineTo(bx, by); c.stroke();
      c.lineWidth = 1; c.beginPath(); c.moveTo(ax - 4, ay); c.lineTo(ax + 4, ay); c.stroke();
      c.fillStyle = rgba(col, light ? 0.95 : 0.9); c.fillText(L.label, ax - 8, (ay + by) / 2);
      // faint halo at this height over the whole disc, so a stem can be read against it
      c.strokeStyle = rgba(col, light ? 0.13 : 0.1); c.setLineDash([3, 6]); path(circle(1.0, L.h, 90)); c.stroke(); c.setLineDash([]);
    }
    c.fillStyle = ink; c.font = "10px system-ui, sans-serif"; c.fillText("CVSS", x1 - 6, y1 - 6);
  }
  // ring labels at the front-left, following the camera
  {
    const th = Math.PI / 2 - v.yaw + 1.05;
    c.font = "600 10px system-ui, sans-serif"; c.textAlign = "center"; c.textBaseline = "middle";
    CVE_BANDS.forEach((b) => {
      const [x, y] = P(((b.r0 + b.r1) / 2) * Math.cos(th), 0, ((b.r0 + b.r1) / 2) * Math.sin(th));
      c.fillStyle = rgba(cssVar(b.color), light ? 0.9 : 0.85); c.fillText(b.label.toUpperCase(), x, y);
    });
  }

  // CVEs: project, then draw far → near
  const drawn = [];
  for (const it of v.items) {
    const g = REDUCE ? 1 : easeOut((ts - v.grow0 - it.delay) / 900) * grow ** 0.2;
    const beam = sweep < 0 ? 0 : Math.max(0, 1 - (((sweep - it.th) % TAU + TAU) % TAU) / 0.6);  // lit just after the beam passes
    const lift = it.h * Math.max(0, g) * (1 + 0.06 * beam);
    const base = P(it.x, 0, it.z), top = P(it.x, lift, it.z);
    it.sx = top[0]; it.sy = top[1]; it.sr = it.size * top[2]; it.z1 = top[3]; it.beam = beam; it.g = g;
    drawn.push(it);
    it.base = base;
  }
  drawn.sort((a, b) => a.z1 - b.z1);
  // exploited: pulsing rings on the floor (under everything)
  for (const it of drawn) {
    if (!it.r.in_kev || it.g <= 0) continue;
    const reps = it.r.ransomware_use === "Known" ? 2 : 1;
    for (let j = 0; j < reps; j++) {
      const ph = REDUCE ? 0.4 : ((ts / 2200) + it.ph / TAU + j * 0.5) % 1, rr = 0.012 + ph * 0.06;
      const pts = Array.from({ length: 17 }, (_, i) => P(it.x + rr * Math.cos((i / 16) * TAU), 0, it.z + rr * Math.sin((i / 16) * TAU)));
      c.strokeStyle = rgba(cssVar("--critical"), (1 - ph) * (dim(it) ? 0.15 : 0.8)); c.lineWidth = 1.2; path(pts); c.stroke();
    }
  }
  const sibs = hv ? new Set(drawn.filter((it) => it !== hv && hv.r.vendor_name && it.r.vendor_name === hv.r.vendor_name)) : null;
  for (const it of drawn) {
    if (it.g <= 0) continue;
    const a = dim(it) ? (v.focus ? 0.14 : 0.32) : hv && it !== hv && !sibs.has(it) ? 0.35 : 1;
    const [bx, by] = it.base;
    const gr = c.createLinearGradient(bx, by, it.sx, it.sy);
    gr.addColorStop(0, rgba(it.color, 0.05 * a)); gr.addColorStop(1, rgba(it.color, (0.75 + 0.25 * it.beam) * a));
    c.strokeStyle = gr; c.lineWidth = it === hv ? 2.4 : 1.4;
    if (it.r.cvss_score == null) c.setLineDash([2, 2]);
    c.beginPath(); c.moveTo(bx, by); c.lineTo(it.sx, it.sy); c.stroke(); c.setLineDash([]);
    c.fillStyle = rgba(it.color, 0.5 * a); c.beginPath(); c.ellipse(bx, by, 2.2 * it.base[2], 1.1 * it.base[2], 0, 0, TAU); c.fill();
    c.globalAlpha = a;
    const pulse = it.isNew && !REDUCE ? 1 + 0.15 * Math.sin(ts / 300 + it.ph) : 1;
    drawSpriteScaled(c, glowSprite(it.color, 6, v.dpr), it.sx, it.sy, (it.sr / 6) * pulse * (it === hv ? 1.35 : 1) * (1 + 0.25 * it.beam));
    c.globalAlpha = 1;
  }
  // hover: arcs to the same vendor's other CVEs
  if (hv && sibs.size) {
    c.strokeStyle = rgba(accent, 0.8); c.lineWidth = 1.2;
    for (const it of sibs) {
      const mx = (hv.sx + it.sx) / 2, my = Math.min(hv.sy, it.sy) - 30 - Math.hypot(hv.sx - it.sx, hv.sy - it.sy) * 0.25;
      c.beginPath(); c.moveTo(hv.sx, hv.sy); c.quadraticCurveTo(mx, my, it.sx, it.sy); c.stroke();
    }
  }

  // country labels at the rim (click to focus)
  v.labelBoxes = [];
  c.textBaseline = "middle";
  const labels = v.sectors.map((s) => {
    const m = (s.a0 + s.a1) / 2, [x, y, sc, z] = P(1.2 * Math.cos(m), 0, 1.2 * Math.sin(m));
    return { s, x, y, sc, z };
  }).sort((a, b) => a.z - b.z);
  const taken = [];
  for (const L of labels) {
    const s = L.s, big = s.a1 - s.a0 > 0.32 || v.focus === s.cc;
    const flag = s.cc === "OSS" ? "🌐" : s.cc === "?" ? "?" : (typeof COUNTRY_FLAG !== "undefined" && COUNTRY_FLAG[s.cc]) || s.cc;
    const t1 = big ? `${flag} ${s.name}` : flag, t2 = `${s.n} CVE${s.n === 1 ? "" : "s"}${s.x ? ` · ${s.x} exploited` : ""}`;
    c.font = `600 ${big ? 12 : 13}px system-ui, sans-serif`;
    const w1 = c.measureText(t1).width; c.font = "10px system-ui, sans-serif";
    const w = Math.max(w1, big ? c.measureText(t2).width : 0), hgt = big ? 28 : 16;
    const box = { x0: L.x - w / 2 - 5, x1: L.x + w / 2 + 5, y0: L.y - hgt / 2 - 3, y1: L.y + hgt / 2 + 3, cc: s.cc };
    if (taken.some((b) => box.x0 < b.x1 && box.x1 > b.x0 && box.y0 < b.y1 && box.y1 > b.y0)) continue;
    taken.push(box); v.labelBoxes.push(box);
    const on = v.focus === s.cc, fade = clamp(0.55 + L.z * 0.5, 0.45, 1);
    c.fillStyle = rgba(light ? "#ffffff" : "#081118", on ? 0.9 : 0.6 * fade);
    c.strokeStyle = rgba(on ? accent : hi, on ? 0.9 : 0.25 * fade); c.lineWidth = 1;
    c.beginPath(); c.roundRect(box.x0, box.y0, box.x1 - box.x0, box.y1 - box.y0, 6); c.fill(); c.stroke();
    c.textAlign = "center"; c.globalAlpha = fade;
    c.font = `600 ${big ? 12 : 13}px system-ui, sans-serif`; c.fillStyle = ink1; c.fillText(t1, L.x, big ? L.y - 6 : L.y);
    if (big) { c.font = "10px system-ui, sans-serif"; c.fillStyle = s.x ? cssVar("--critical") : ink; c.fillText(t2, L.x, L.y + 8); }
    c.globalAlpha = 1;
  }
  // tags: the hovered CVE, else the most-reported exploited / critical ones in front
  const tagged = hv ? [hv] : drawn.filter((it) => !dim(it) && it.g > 0.9 && it.z1 > -0.2 && (it.r.in_kev || (it.r.cvss_score ?? 0) >= 9))
    .sort((a, b) => b.r.mentions - a.r.mentions || (b.r.cvss_score ?? 0) - (a.r.cvss_score ?? 0)).slice(0, 5);
  c.font = "600 11px ui-monospace, SFMono-Regular, Menlo, monospace"; c.textAlign = "left";
  for (const it of tagged) {
    const txt = `${it.r.cve}${it.r.cvss_score != null ? `  ${Number(it.r.cvss_score).toFixed(1)}` : ""}`, sub = it.r.vendor_name || "";
    const w = Math.max(c.measureText(txt).width, sub.length * 6) + 12, x = it.sx + 10, y = it.sy - 30;
    const box = { x0: x, x1: x + w, y0: y - 2, y1: y + (sub ? 30 : 18) };
    if (it !== hv && taken.some((b) => box.x0 < b.x1 && box.x1 > b.x0 && box.y0 < b.y1 && box.y1 > b.y0)) continue;
    taken.push(box);
    c.strokeStyle = rgba(it.color, 0.8); c.lineWidth = 1; c.beginPath(); c.moveTo(it.sx, it.sy); c.lineTo(x, y + 9); c.stroke();
    c.fillStyle = rgba(light ? "#ffffff" : "#081118", 0.85); c.beginPath(); c.roundRect(box.x0, box.y0, w, box.y1 - box.y0, 5); c.fill();
    c.strokeStyle = rgba(it.color, 0.7); c.stroke();
    c.fillStyle = ink1; c.font = "600 11px ui-monospace, SFMono-Regular, Menlo, monospace"; c.fillText(txt, x + 6, y + 8);
    if (sub) { c.fillStyle = ink; c.font = "10px system-ui, sans-serif"; c.fillText(sub, x + 6, y + 21); }
  }
}
function drawSpriteScaled(c, sp, x, y, k) { const R = sp.R * k; c.drawImage(sp.cv, x - R, y - R, R * 2, R * 2); }

/* ---------- Incident spread: 3D replay of how each watchlist incident spread ----------
   One lane per incident on a glass floor; every lane starts at the incident's first report (x = 0), so lanes compare
   how fast stories spread. x = time since the first report on a square-root scale (the first hours get room).
   One bead per report, coloured by source tier; reports close in time stack into columns (bursts rise);
   a company filing is a tall beacon. A playhead replays the spread; hover a bead for the report, click opens it. */
const INC_TIER = ["--series-1", "--series-2", "--series-3", "--series-4"];  // same as the cards' tier dots
const INC_LEVEL = { filing: "--accent", official: "--accent", confirmed: "--seq-6", corroborated: "--seq-4", claimed: "--warning", reported: "--text-dim" };
const INC_TICKS = [[0, "first report"], [1, "+1 h"], [6, "+6 h"], [24, "+1 day"], [72, "+3 days"], [168, "+7 days"], [336, "+14 days"]];
const incViz = { el: null, ctx: null, w: 0, h: 0, dpr: 1, lanes: [], beads: [], maxH: 1, yaw: -0.12, pitch: 0.82, drag: null,
  idle: 0, raf: 0, visible: true, play0: 0, hover: null, hoverLane: -1, sel: 0, labelBoxes: [], cb: {}, spanH: 24 };
const INC_PLAY = 7000;  // ms for one replay

function initIncViz(cb) {
  const v = incViz; v.el = $("#inc3d"); if (!v.el) return;
  v.ctx = v.el.getContext("2d"); v.cb = cb || {};
  new ResizeObserver(() => {
    const b = v.el.parentElement; v.w = b.clientWidth; v.h = b.clientHeight; v.dpr = Math.min(2, devicePixelRatio || 1);
    v.el.width = v.w * v.dpr; v.el.height = v.h * v.dpr; incVizKick(true);
  }).observe(v.el.parentElement);
  new IntersectionObserver(([e]) => {
    const was = v.visible; v.visible = e.isIntersecting;
    if (v.visible && !was && performance.now() - v.play0 > 60000) v.play0 = performance.now();  // replay on coming back into view
    incVizKick();
  }).observe(v.el);
  v.el.addEventListener("pointerdown", (ev) => { v.drag = { x: ev.clientX, y: ev.clientY, yaw: v.yaw, pitch: v.pitch, moved: false }; v.el.setPointerCapture(ev.pointerId); });
  v.el.addEventListener("pointermove", (ev) => {
    if (v.drag) {
      const dx = ev.clientX - v.drag.x, dy = ev.clientY - v.drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) { v.drag.moved = true; v.el.classList.add("dragging"); v.cb.leave && v.cb.leave(); }
      if (v.drag.moved) { v.yaw = clamp(v.drag.yaw + dx * 0.0025, -0.6, 0.6); v.pitch = clamp(v.drag.pitch + dy * 0.004, 0.25, 1.05); if (REDUCE) drawIncViz(performance.now()); }
      return;
    }
    const b = incHit(ev), lane = b ? -1 : incLaneHit(ev);
    v.el.style.cursor = b || lane >= 0 ? "pointer" : "grab";
    if (b !== v.hover || lane !== v.hoverLane) { v.hover = b; v.hoverLane = lane; if (REDUCE) drawIncViz(performance.now()); }
    if (b) v.cb.hover && v.cb.hover(ev, b.p, v.lanes[b.lane].inc);
    else if (lane >= 0) v.cb.laneHover && v.cb.laneHover(ev, v.lanes[lane].inc);
    else v.cb.leave && v.cb.leave();
  });
  const up = (ev) => {
    const d = v.drag; v.drag = null; v.el.classList.remove("dragging");
    if (!d) return;
    if (d.moved) { v.idle = performance.now() + 6000; return; }
    const b = incHit(ev);
    if (b) { v.cb.open && v.cb.open(b.p); return; }
    const lane = incLaneHit(ev);
    if (lane >= 0) { v.sel = lane; v.cb.select && v.cb.select(lane); incVizKick(true); }
  };
  v.el.addEventListener("pointerup", up); v.el.addEventListener("pointercancel", () => { v.drag = null; });
  v.el.addEventListener("pointerleave", () => { if (!v.drag) { v.hover = null; v.hoverLane = -1; v.cb.leave && v.cb.leave(); } });
}
function incVizKick(redraw) {
  const v = incViz;
  if (!v.ctx || !v.lanes.length) return;
  if (REDUCE || (redraw && !v.visible)) { drawIncViz(performance.now()); if (REDUCE) return; }
  if (!v.raf && v.visible) v.raf = requestAnimationFrame(function loop(ts) {
    v.raf = 0; if (!v.visible) return;
    if (!frameDue(v, ts)) { v.raf = requestAnimationFrame(loop); return; }
    if (!v.drag && ts > v.idle) v.yaw += (-0.12 + 0.1 * Math.sin(ts / 9000) - v.yaw) * 0.01;  // gentle sway
    const replaying = v.play0 && ts - v.play0 < INC_PLAY + 1500;
    drawIncViz(ts); if (motionOn() || v.drag || replaying) v.raf = requestAnimationFrame(loop);
  });
}
function incReplay() { incViz.play0 = performance.now(); incVizKick(true); }
function incSelect(i) { incViz.sel = i; incVizKick(true); }

function setIncViz(incidents, sel) {
  const v = incViz, now = Date.now();
  // the span of the axis: the longest incident (first report → now), at least 1 day, at most 14
  const age = (i) => (now - Date.parse(i.first_seen)) / 3600e3;
  v.spanH = clamp(Math.max(...incidents.map(age)), 24, 336);
  const X = (h) => -1.5 + 3.0 * Math.sqrt(clamp(h, 0, v.spanH) / v.spanH);
  v.X = X;
  const n = incidents.length, BINS = 56;
  v.lanes = incidents.map((inc, li) => {
    const z = n === 1 ? 0 : 0.95 - (1.9 * li) / (n - 1);  // first incident in front
    return { inc, z, color: INC_LEVEL[inc.level] || "--text-dim", end: X(age(inc)), last: X((Date.parse(inc.last_seen) - Date.parse(inc.first_seen)) / 3600e3) };
  });
  // beads, stacked per bin; tier 0 at the bottom of each stack
  v.beads = []; let maxStack = 1;
  v.lanes.forEach((L, li) => {
    const t0 = Date.parse(L.inc.first_seen), bins = {};
    const pts = [...L.inc.timeline].sort((a, b) => a.tier - b.tier || Date.parse(a.t) - Date.parse(b.t));
    for (const p of pts) {
      const hrs = (Date.parse(p.t) - t0) / 3600e3, x = X(hrs), b = Math.round(((x + 1.5) / 3.0) * BINS);
      const k = (bins[b] = (bins[b] || 0) + 1);
      maxStack = Math.max(maxStack, k);
      v.beads.push({ p, lane: li, x: -1.5 + (3.0 * b) / BINS, z: L.z, k: k - 1, hrs, reveal: Math.sqrt(clamp(hrs, 0, v.spanH) / v.spanH),
        color: cssVar(INC_TIER[p.tier] || "--text-dim"), ph: hash01(li * 31 + k * 7.1 + hrs) * TAU, sx: 0, sy: 0, sr: 0 });
    }
  });
  v.step = Math.min(0.07, 0.6 / maxStack);
  v.maxY = Math.max(0.2, ...v.beads.map((b) => 0.03 + b.k * v.step + (b.p.filing ? 0.42 : 0))) + 0.08;
  v.sel = clamp(sel || 0, 0, n - 1); v.hover = null; v.hoverLane = -1;
  v.play0 = performance.now(); incVizKick(true);
}
function incHit(ev) {
  const v = incViz, r = v.el.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
  let best = null, bd = 1e9;
  for (const b of v.beads) {
    if (!b.shown) continue;
    const d = Math.hypot(b.sx - mx, b.sy - my);
    if (d < Math.max(7, b.sr + 3) && d < bd) { bd = d; best = b; }
  }
  return best;
}
function incLaneHit(ev) {
  const v = incViz, r = v.el.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
  const l = v.labelBoxes.find((b) => mx >= b.x0 && mx <= b.x1 && my >= b.y0 && my <= b.y1);
  return l ? l.lane : -1;
}

function drawIncViz(ts) {
  const v = incViz, c = v.ctx;
  if (!c || !v.w) return;
  c.setTransform(v.dpr, 0, 0, v.dpr, 0, 0); c.clearRect(0, 0, v.w, v.h);
  if (!v.lanes.length) return;
  const light = isLight(), accent = cssVar("--accent"), hi = cssVar("--seq-6"), ink = cssVar("--text-secondary"), ink1 = cssVar("--text-primary");
  const cy = Math.cos(v.yaw), sy = Math.sin(v.yaw), cp = Math.cos(v.pitch), sp = Math.sin(v.pitch), D = 5;
  const topY = v.maxY;  // headroom: the tallest column or filing beacon
  // fit: project the floor box corners (+ column headroom) at unit scale, then fit into the canvas (labels need the left)
  let u0 = 1e9, u1 = -1e9, w0 = 1e9, w1 = -1e9;
  for (const x of [-1.5, 1.55]) for (const z of [-1.15, 1.15]) for (const y of [0, topY]) {
    const X = x * cy + z * sy, Z = -x * sy + z * cy, y1 = y * cp - Z * sp, z1 = y * sp + Z * cp, q = D / (D - z1);
    u0 = Math.min(u0, X * q); u1 = Math.max(u1, X * q); w0 = Math.min(w0, -y1 * q); w1 = Math.max(w1, -y1 * q);
  }
  const LM = 215, RM = 20;
  const k = Math.min((v.w - LM - RM) / (u1 - u0), (v.h - 56) / (w1 - w0)), f = k * D;
  const ox = LM + (v.w - LM - RM) / 2 - (k * (u0 + u1)) / 2, oy = v.h / 2 - (k * (w0 + w1)) / 2 - 6;
  const P = (x, y, z) => {
    const X = x * cy + z * sy, Z = -x * sy + z * cy;
    const y1 = y * cp - Z * sp, z1 = y * sp + Z * cp, s = f / (D - z1);
    return [ox + X * s, oy - y1 * s, s / (f / D), z1];
  };
  const line = (a, b, col, w) => { c.strokeStyle = col; c.lineWidth = w; c.beginPath(); c.moveTo(a[0], a[1]); c.lineTo(b[0], b[1]); c.stroke(); };
  const play = REDUCE ? 1.2 : (ts - v.play0) / INC_PLAY;  // 0 → 1 sweeps the axis; > 1 = done

  // floor
  {
    const q = [P(-1.6, 0, 1.15), P(1.6, 0, 1.15), P(1.6, 0, -1.15), P(-1.6, 0, -1.15)];
    const g = c.createLinearGradient(0, q[2][1], 0, q[0][1]);
    g.addColorStop(0, rgba(accent, 0.02)); g.addColorStop(1, rgba(accent, light ? 0.1 : 0.12));
    c.beginPath(); q.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); c.closePath(); c.fillStyle = g; c.fill();
    line(q[0], q[1], rgba(hi, light ? 0.55 : 0.6), 1.3); line(q[3], q[2], rgba(hi, 0.18), 1);
  }
  // time ticks across the floor
  c.font = "10px system-ui, sans-serif"; c.textAlign = "center"; c.textBaseline = "top";
  let lastLab = -1e9;
  for (const [h, lab] of INC_TICKS) {
    if (h > v.spanH * 1.01) continue;
    const x = v.X(h), a = P(x, 0, 1.15), b = P(x, 0, -1.15);
    line(a, b, rgba(hi, h === 0 ? 0.5 : light ? 0.2 : 0.14), h === 0 ? 1.4 : 1);
    const w = c.measureText(lab).width;
    if (a[0] - w / 2 < lastLab + 8) continue;  // too close to the previous label
    c.fillStyle = h === 0 ? ink1 : ink; c.fillText(lab, a[0], a[1] + 6); lastLab = a[0] + w / 2;
  }
  // playhead
  if (play >= 0 && play <= 1) {
    const x = -1.5 + 3.0 * play, a = P(x, 0, 1.15), b = P(x, 0, -1.15), top = P(x, 0.5, -1.15);
    const g = c.createLinearGradient(a[0], a[1], top[0], top[1]); g.addColorStop(0, rgba(accent, 0.5)); g.addColorStop(1, rgba(accent, 0));
    c.fillStyle = g; c.beginPath(); c.moveTo(a[0], a[1]); c.lineTo(b[0], b[1]); c.lineTo(top[0], top[1]); c.closePath(); c.fill();
    line(a, b, rgba(accent, 0.9), 1.6);
  }

  // lanes: track to "now", a lit fuse over the reporting period with a spark running along it
  v.lanes.forEach((L, li) => {
    const col = cssVar(L.color), on = li === v.sel || li === v.hoverLane;
    const a = P(-1.5, 0, L.z), e = P(L.end, 0, L.z), l = P(Math.max(L.last, -1.47), 0, L.z);
    if (on) {  // selected lane: a lit strip
      const q = [P(-1.55, 0, L.z + 0.09), P(L.end + 0.04, 0, L.z + 0.09), P(L.end + 0.04, 0, L.z - 0.09), P(-1.55, 0, L.z - 0.09)];
      c.beginPath(); q.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); c.closePath(); c.fillStyle = rgba(col, light ? 0.14 : 0.13); c.fill();
    }
    c.setLineDash([2, 5]); line(a, e, rgba(col, 0.35), 1); c.setLineDash([]);
    line(a, l, rgba(col, 0.25), 6); line(a, l, rgba(col, on ? 0.95 : 0.7), 1.6);
    if (!REDUCE) {
      const u = ((ts / 2600) + li * 0.37) % 1, sx = -1.5 + (Math.max(L.last, -1.47) + 1.5) * u, sp1 = P(sx, 0, L.z);
      drawSpriteScaled(c, glowSprite(col, 4, v.dpr), sp1[0], sp1[1], 0.55 * sp1[2]);
    }
    // "now" marker at the end of the lane
    const nb = P(L.end, 0, L.z), nt = P(L.end, 0.06, L.z);
    line(nb, nt, rgba(ink, 0.7), 1);
    // first-report ripple
    const ph = REDUCE ? 0.5 : ((ts / 2400) + li * 0.21) % 1, rr = 0.03 + ph * 0.1;
    const ring = Array.from({ length: 21 }, (_, i) => P(-1.5 + rr * Math.cos((i / 20) * TAU), 0, L.z + rr * 0.6 * Math.sin((i / 20) * TAU)));
    c.strokeStyle = rgba(col, (1 - ph) * 0.8); c.lineWidth = 1.2; c.beginPath(); ring.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); c.stroke();
  });

  // beads, far → near
  for (const b of v.beads) {
    const t = REDUCE ? 1 : clamp((play - b.reveal) * INC_PLAY / 450, 0, 1);  // drop-in after the playhead passes
    b.shown = t > 0;
    const drop = (1 - easeOut(t)) * 0.35;
    const y = 0.03 + b.k * v.step + drop + (REDUCE ? 0 : 0.008 * Math.sin(ts / 900 + b.ph));
    const q = P(b.x, y, b.z); b.sx = q[0]; b.sy = q[1]; b.sr = (b.p.filing ? 6 : 4.2) * q[2]; b.z1 = q[3]; b.t = t; b.base = P(b.x, 0, b.z);
  }
  const order = v.beads.filter((b) => b.shown).sort((a, b) => a.z1 - b.z1), tags = [];
  for (const b of order) {
    const L = v.lanes[b.lane], dim = v.hoverLane >= 0 && b.lane !== v.hoverLane ? 0.35 : 1;
    c.globalAlpha = b.t * dim;
    if (b.k === 0) {  // a column: a faint stem from the floor
      const top = v.beads.filter((x) => x.lane === b.lane && x.x === b.x).reduce((m, x) => Math.max(m, x.k), 0);
      if (top > 0) { const tp = P(b.x, 0.03 + top * v.step, b.z); line(b.base, tp, rgba(cssVar(L.color), 0.35), 1); }
    }
    if (b.p.filing) {  // a filing: a beacon pillar with a document tag
      const tp = P(b.x, 0.03 + b.k * v.step + 0.4, b.z);
      const g = c.createLinearGradient(b.base[0], b.base[1], tp[0], tp[1]); g.addColorStop(0, rgba(b.color, 0.9)); g.addColorStop(1, rgba(b.color, 0));
      c.strokeStyle = g; c.lineWidth = 3; c.beginPath(); c.moveTo(b.base[0], b.base[1]); c.lineTo(tp[0], tp[1]); c.stroke();
      tags.push([tp[0], tp[1], b.t * dim]);
    }
    const land = REDUCE || b.t >= 1 ? 0 : 1 - b.t;  // landing ripple
    if (land > 0 && b.k === 0) {
      const rr = 0.015 + (1 - land) * 0.06, pts = Array.from({ length: 17 }, (_, i) => P(b.x + rr * Math.cos((i / 16) * TAU), 0, b.z + rr * 0.6 * Math.sin((i / 16) * TAU)));
      c.strokeStyle = rgba(b.color, land); c.lineWidth = 1; c.beginPath(); pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); c.stroke();
    }
    drawSpriteScaled(c, glowSprite(b.color, 6, v.dpr), b.sx, b.sy, (b.sr / 6) * (b === v.hover ? 1.6 : 1));
    c.globalAlpha = 1;
  }
  // filing tags on top of everything
  c.font = "600 10.5px system-ui, sans-serif"; c.textAlign = "center"; c.textBaseline = "bottom";
  for (const [x, y, a] of tags) {
    c.globalAlpha = a; c.fillStyle = rgba(light ? "#ffffff" : "#081118", 0.8);
    c.beginPath(); c.roundRect(x - 30, y - 18, 60, 16, 4); c.fill();
    c.fillStyle = ink1; c.fillText("📄 filing", x, y - 3); c.globalAlpha = 1;
  }
  // hovered report: tag
  if (v.hover) {
    const b = v.hover, txt = b.p.outlet || "", sub = b.hrs < 1 ? "within the first hour" : `+${b.hrs < 48 ? Math.round(b.hrs) + " h" : Math.round(b.hrs / 24) + " days"} after the first report`;
    c.font = "600 11px system-ui, sans-serif"; const w = Math.max(c.measureText(txt).width, sub.length * 5.6) + 14, x = b.sx + 12, y = b.sy - 34;
    line([b.sx, b.sy], [x, y + 14], rgba(b.color, 0.8), 1);
    c.fillStyle = rgba(light ? "#ffffff" : "#081118", 0.9); c.beginPath(); c.roundRect(x, y, w, 30, 5); c.fill(); c.strokeStyle = rgba(b.color, 0.7); c.stroke();
    c.textAlign = "left"; c.textBaseline = "middle"; c.fillStyle = ink1; c.fillText(txt, x + 7, y + 10);
    c.font = "10px system-ui, sans-serif"; c.fillStyle = ink; c.fillText(sub, x + 7, y + 22);
  }
  // lane labels at the left end (click to select)
  v.labelBoxes = [];
  v.lanes.forEach((L, li) => {
    const [x, y, sc] = P(-1.62, 0, L.z), inc = L.inc, on = li === v.sel, col = cssVar(L.color);
    const flag = (typeof COUNTRY_FLAG !== "undefined" && COUNTRY_FLAG[inc.entity.country]) || "";
    const t1 = `${flag} ${inc.entity.name}`, t2 = `${inc.reports} report${inc.reports === 1 ? "" : "s"} · ${inc.outlets} outlet${inc.outlets === 1 ? "" : "s"} · ${inc.level}`;
    const fs = clamp(11 * sc, 10, 13.5);
    c.font = `600 ${fs}px system-ui, sans-serif`; const w1 = c.measureText(t1).width; c.font = "10px system-ui, sans-serif";
    const w = Math.max(w1, c.measureText(t2).width) + 22, x1 = x - 8, x0 = x1 - w, y0 = y - 16, y1 = y + 16;
    v.labelBoxes.push({ x0, x1, y0, y1, lane: li });
    c.fillStyle = rgba(light ? "#ffffff" : "#081118", on ? 0.92 : 0.7); c.strokeStyle = rgba(on ? col : hi, on ? 0.95 : 0.3); c.lineWidth = on ? 1.5 : 1;
    c.beginPath(); c.roundRect(x0, y0, w, y1 - y0, 7); c.fill(); c.stroke();
    c.fillStyle = col; c.beginPath(); c.roundRect(x0, y0, 4, y1 - y0, [7, 0, 0, 7]); c.fill();
    c.textAlign = "left"; c.textBaseline = "middle";
    c.font = `600 ${fs}px system-ui, sans-serif`; c.fillStyle = ink1; c.fillText(t1, x0 + 12, y - 6);
    c.font = "10px system-ui, sans-serif"; c.fillStyle = ink; c.fillText(t2, x0 + 12, y + 8);
    line([x1, y], [x + 2, y], rgba(col, 0.6), 1);
  });
}

MOTION.kicks.push(() => terrainKick(), () => streamKick(), () => cveVizKick(), () => incVizKick(), () => requestRender());

/* ---------- Ransomware groups: 3D attack map ----------
   Groups stand on an outer ring as pillars (height = leak-site claims in the range, a ring at the top = news
   coverage); victim countries lie on the floor inside, grouped by region (one wedge per region, APAC first).
   An arc joins a group to every country it claimed victims in (width = claims), with pulses travelling from the
   group to the country. Hover a group or a country to light its arcs; click to filter; drag to turn. */
const GRP_REGIONS = ["APAC", "Europe", "Americas", "Middle East", "Africa", "Other"];
const grpViz = { el: null, ctx: null, w: 0, h: 0, dpr: 1, groups: [], places: [], links: [], yaw: 0.35, pitch: 0.62,
  drag: null, idle: 0, raf: 0, visible: true, grow0: 0, hover: null, last: 0, sectors: [], cb: {}, maxC: 1, maxL: 1 };

function initGrpViz(cb) {
  const v = grpViz; v.el = $("#grp3d"); if (!v.el) return;
  v.ctx = v.el.getContext("2d"); v.cb = cb || {};
  new ResizeObserver(() => {
    const b = v.el.parentElement; v.w = b.clientWidth; v.h = b.clientHeight; v.dpr = Math.min(2, devicePixelRatio || 1);
    v.el.width = v.w * v.dpr; v.el.height = v.h * v.dpr; grpVizKick(true);
  }).observe(v.el.parentElement);
  new IntersectionObserver(([e]) => { v.visible = e.isIntersecting; grpVizKick(); }).observe(v.el);
  MOTION.kicks.push(() => grpVizKick());
  v.el.addEventListener("pointerdown", (ev) => {
    v.drag = { x: ev.clientX, y: ev.clientY, yaw: v.yaw, pitch: v.pitch, moved: false }; v.el.setPointerCapture(ev.pointerId);
  });
  v.el.addEventListener("pointermove", (ev) => {
    if (v.drag) {
      const dx = ev.clientX - v.drag.x, dy = ev.clientY - v.drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) { v.drag.moved = true; v.el.classList.add("dragging"); v.cb.leave && v.cb.leave(); }
      if (v.drag.moved) { v.yaw = v.drag.yaw - dx * 0.006; v.pitch = clamp(v.drag.pitch + dy * 0.004, 0.25, 1.2); if (REDUCE) drawGrpViz(performance.now()); }
      return;
    }
    const it = grpHit(ev);
    v.el.style.cursor = it ? "pointer" : "grab";
    if (it !== v.hover) { v.hover = it; grpVizKick(true); }
    if (it) v.cb.hover && v.cb.hover(ev, it); else v.cb.leave && v.cb.leave();
  });
  const up = (ev) => {
    const d = v.drag; v.drag = null; v.el.classList.remove("dragging");
    if (!d) return;
    if (d.moved) { v.idle = performance.now() + 6000; return; }
    const it = grpHit(ev);
    if (it) v.cb.open && v.cb.open(it);
  };
  v.el.addEventListener("pointerup", up); v.el.addEventListener("pointercancel", () => { v.drag = null; });
  v.el.addEventListener("pointerleave", () => { if (!v.drag) { v.hover = null; v.cb.leave && v.cb.leave(); grpVizKick(true); } });
}
function grpVizKick(redraw) {
  const v = grpViz;
  if (!v.ctx || !v.groups.length) { if (v.ctx && v.w) { v.ctx.setTransform(v.dpr, 0, 0, v.dpr, 0, 0); v.ctx.clearRect(0, 0, v.w, v.h); } return; }
  if (REDUCE || redraw && !v.visible) { drawGrpViz(performance.now()); if (REDUCE) return; }
  if (!v.raf && v.visible) v.raf = requestAnimationFrame(grpVizFrame);
}
function grpVizFrame(ts) {
  const v = grpViz; v.raf = 0;
  if (!v.visible) return;
  if (!frameDue(v, ts)) { v.raf = requestAnimationFrame(grpVizFrame); return; }
  const dt = Math.min(64, ts - (v.last || ts)); v.last = ts;
  if (!v.drag && !v.hover && ts > v.idle) v.yaw += dt * 0.00004;  // slow turntable
  drawGrpViz(ts);
  if (motionOn() || v.drag) v.raf = requestAnimationFrame(grpVizFrame);
}

/* d: /api/actors (groups with countries {cc: claims}, places {cc: {region, name}}); focus: the Group filter */
function setGrpViz(d, focus) {
  const v = grpViz;
  const groups = d.groups.filter((g) => g.claims || g.news).slice(0, 24), pl = d.places || {};
  v.maxC = Math.max(1, ...groups.map((g) => g.claims));
  // victim countries, by region; each country's claims over the drawn groups
  const tot = {};
  for (const g of groups) for (const [cc, n] of Object.entries(g.countries)) tot[cc] = (tot[cc] || 0) + n;
  const places = Object.keys(tot).map((cc) => ({ cc, n: tot[cc], name: (pl[cc] || {}).name || cc,
    region: GRP_REGIONS.includes((pl[cc] || {}).region) ? pl[cc].region : "Other" }));
  const regions = GRP_REGIONS.filter((r) => places.some((p) => p.region === r));
  const W = (r) => Math.max(places.filter((p) => p.region === r).length, 2) + (r === "APAC" ? 2 : 0);
  const sumW = regions.reduce((s, r) => s + W(r), 0), GAP = 0.06, span = TAU - GAP * regions.length;
  let a = -Math.PI / 2;
  v.sectors = []; v.places = [];
  for (const r of regions) {
    const a0 = a, a1 = a + (W(r) / sumW) * span, list = places.filter((p) => p.region === r).sort((p, q) => q.n - p.n);
    v.sectors.push({ region: r, a0, a1, n: list.reduce((s, p) => s + p.n, 0) });
    const perRow = Math.max(1, Math.ceil(list.length / 3));
    list.forEach((p, i) => {  // up to three rows: biggest on the outer row, nearest the groups
      const row = Math.floor(i / perRow), col = i % perRow, nIn = Math.min(perRow, list.length - row * perRow);
      const th = a0 + ((col + 0.5) / nIn) * (a1 - a0), rad = 0.6 - row * 0.15 + (hash01(i + r.length) - 0.5) * 0.03;
      v.places.push({ ...p, th, x: rad * Math.cos(th), z: rad * Math.sin(th), sx: 0, sy: 0, sr: 0, type: "country" });
    });
    a = a1 + GAP;
  }
  const at = Object.fromEntries(v.places.map((p) => [p.cc, p]));
  // groups around the rim, most active first, so neighbours on the ring are comparable
  v.groups = groups.map((g, i) => {
    const th = -Math.PI / 2 + (i / groups.length) * TAU;
    return { ...g, type: "group", th, x: 1.0 * Math.cos(th), z: 1.0 * Math.sin(th),
      h: 0.08 + 0.62 * Math.sqrt(g.claims / v.maxC), ph: hash01(i * 3.1) * TAU, sx: 0, sy: 0, sr: 0,
      on: focus === g.id };
  });
  v.links = [];
  for (const g of v.groups) for (const [cc, n] of Object.entries(g.countries)) if (at[cc]) v.links.push({ g, p: at[cc], n, ph: hash01(n + g.th * 9) });
  v.maxL = Math.max(1, ...v.links.map((l) => l.n));
  v.grow0 = performance.now(); v.hover = null;
  grpVizKick(true);
}
function grpHit(ev) {
  const v = grpViz, b = v.el.getBoundingClientRect(), mx = ev.clientX - b.left, my = ev.clientY - b.top;
  let best = null, bd = 1e9;
  for (const it of [...v.groups, ...v.places]) {
    const d = Math.hypot(it.sx - mx, it.sy - my), lim = Math.max(9, it.sr + 5);
    if (d < lim && d < bd) { bd = d; best = it; }
  }
  return best;
}

function drawGrpViz(ts) {
  const v = grpViz, c = v.ctx;
  if (!c || !v.w) return;
  c.setTransform(v.dpr, 0, 0, v.dpr, 0, 0); c.clearRect(0, 0, v.w, v.h);
  if (!v.groups.length) return;
  const light = isLight(), accent = cssVar("--accent"), hi = cssVar("--seq-6"), ink = cssVar("--text-secondary"), ink1 = cssVar("--text-primary");
  const claimC = cssVar("--serious"), crit = cssVar("--critical");
  const cy = Math.cos(v.yaw), sy = Math.sin(v.yaw), cp = Math.cos(v.pitch), sp = Math.sin(v.pitch), D = 4.4;
  // camera fit: the rim (labels at r 1.25) and the tallest pillar (≤ 0.78) at unit scale, then scale into the canvas
  let u0 = 1e9, u1 = -1e9, w0 = 1e9, w1 = -1e9;
  for (let i = 0; i < 48; i++) {
    const t = (i / 48) * TAU;
    for (const [r, y] of [[1.25, 0], [1.0, 0.86]]) {
      const Z = r * Math.sin(t), X = r * Math.cos(t), y1 = y * cp - Z * sp, z1 = y * sp + Z * cp, q = D / (D - z1);
      u0 = Math.min(u0, X * q); u1 = Math.max(u1, X * q); w0 = Math.min(w0, -y1 * q); w1 = Math.max(w1, -y1 * q);
    }
  }
  const k = Math.min((v.w - 60) / (u1 - u0), (v.h - 30) / (w1 - w0)), f = k * D;
  if (!(k > 0)) return;  // canvas narrower than the margins (mid-resize, hidden panel)
  const ox = v.w / 2 - (k * (u0 + u1)) / 2, oy = v.h / 2 - (k * (w0 + w1)) / 2 + 6;
  const P = (x, y, z) => {
    const X = x * cy - z * sy, Z = x * sy + z * cy, y1 = y * cp - Z * sp, z1 = y * sp + Z * cp, s = f / (D - z1);
    return [ox + X * s, oy - y1 * s, s / (f / D), z1];
  };
  const path = (pts, close) => { c.beginPath(); pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); if (close) c.closePath(); };
  const circle = (r, y = 0, n = 120, a0 = 0, a1 = TAU) => Array.from({ length: n + 1 }, (_, i) => { const t = a0 + ((a1 - a0) * i) / n; return P(r * Math.cos(t), y, r * Math.sin(t)); });
  const grow = REDUCE ? 1 : easeOut((ts - v.grow0) / 1400);
  const hv = v.hover, focus = v.groups.find((g) => g.on);
  const lit = (l) => hv ? (hv.type === "group" ? l.g === hv : l.p === hv) : focus ? l.g === focus : true;
  const litNode = (it) => {
    if (hv) return it === hv || v.links.some((l) => lit(l) && (l.g === it || l.p === it));
    if (focus) return it === focus || v.links.some((l) => l.g === focus && l.p === it);
    return true;
  };

  // floor: glass disc, rim, region wedges
  {
    const rim = circle(1.12), g = c.createRadialGradient(ox, oy, 0, ox, oy, k * 1.25);
    g.addColorStop(0, rgba(crit, light ? 0.07 : 0.1)); g.addColorStop(1, rgba(accent, light ? 0.02 : 0.03));
    path(rim, true); c.fillStyle = g; c.fill();
    c.strokeStyle = rgba(hi, light ? 0.5 : 0.5); c.lineWidth = 1.3; path(rim); c.stroke();
    c.strokeStyle = rgba(hi, 0.1); c.lineWidth = 6; path(rim); c.stroke();
    c.setLineDash([2, 5]); c.strokeStyle = rgba(hi, 0.22); c.lineWidth = 1; path(circle(1.0)); c.stroke(); c.setLineDash([]);
  }
  for (const s of v.sectors) {
    const apac = s.region === "APAC", outer = circle(0.7, 0, 40, s.a0, s.a1), inner = circle(0.22, 0, 12, s.a0, s.a1).reverse();
    path([...outer, ...inner], true); c.fillStyle = rgba(apac ? accent : hi, apac ? (light ? 0.12 : 0.11) : (light ? 0.05 : 0.04)); c.fill();
    c.strokeStyle = rgba(apac ? accent : hi, apac ? 0.5 : 0.18); c.lineWidth = 1; path(outer); c.stroke();
  }
  // region names on the floor, just inside each wedge
  c.textAlign = "center"; c.textBaseline = "middle";
  for (const s of v.sectors) {
    const m = (s.a0 + s.a1) / 2, [x, y, , z] = P(0.76 * Math.cos(m), 0, 0.76 * Math.sin(m));
    c.globalAlpha = clamp(0.5 + z * 0.6, 0.35, 1);
    c.font = `700 ${s.region === "APAC" ? 11 : 10}px system-ui, sans-serif`;
    c.fillStyle = s.region === "APAC" ? accent : ink; c.fillText(s.region.toUpperCase(), x, y);
    c.globalAlpha = 1;
  }

  // project nodes
  for (const p of v.places) { const q = P(p.x, 0, p.z); p.sx = q[0]; p.sy = q[1]; p.sz = q[3]; p.sr = (2.6 + Math.sqrt(p.n) * 1.6) * q[2]; }
  for (const g of v.groups) {
    const gg = REDUCE ? 1 : easeOut((ts - v.grow0 - 40 * v.groups.indexOf(g)) / 900) * grow ** 0.2;
    g.g = Math.max(0, gg); g.top = P(g.x, g.h * g.g, g.z); g.base = P(g.x, 0, g.z);
    g.sx = g.top[0]; g.sy = g.top[1]; g.sz = g.top[3]; g.sr = (4 + Math.sqrt(g.claims / v.maxC) * 6) * g.top[2];
  }

  // arcs: group top → country, lifted midway; pulses travel towards the victim
  const arcPt = (l, t) => {
    const g = l.g, p = l.p, x = g.x + (p.x - g.x) * t, z = g.z + (p.z - g.z) * t;
    const y = g.h * g.g * (1 - t) + Math.sin(Math.PI * t) * (0.18 + 0.1 * (l.n / v.maxL));
    return P(x, y, z);
  };
  const links = [...v.links].sort((a, b) => lit(a) - lit(b));
  for (const l of links) {
    if (l.g.g <= 0.05) continue;
    const on = lit(l), pts = Array.from({ length: 21 }, (_, i) => arcPt(l, i / 20));
    const a = on ? (hv || focus ? 0.85 : 0.22 + 0.45 * (l.n / v.maxL)) : 0.05;
    c.strokeStyle = rgba(on && (hv || focus) ? crit : claimC, a); c.lineWidth = (0.6 + 2.2 * Math.sqrt(l.n / v.maxL)) * (on && (hv || focus) ? 1.3 : 1);
    path(pts); c.stroke();
    // pulses towards the victim: on the traced arcs, or (nothing traced) only on the busier ones, so it stays readable
    if (!REDUCE && on && l.g.g > 0.9 && (hv || focus || l.n >= Math.max(2, v.maxL * 0.12))) {
      const reps = Math.min(3, 1 + Math.floor(l.n / Math.max(2, v.maxL / 3)));
      for (let j = 0; j < reps; j++) {
        const t = ((ts / 2600) + l.ph + j / reps) % 1, [x, y, s] = arcPt(l, t);
        drawSpriteScaled(c, glowSprite(crit, 3, v.dpr), x, y, (0.55 + 0.4 * s) * (hv || focus ? 1.2 : 0.85));
      }
    }
  }

  // countries (floor beads) and groups (pillars), far → near
  const nodes = [...v.places, ...v.groups].sort((a, b) => a.sz - b.sz);
  for (const it of nodes) {
    const a = litNode(it) ? 1 : 0.18;
    c.globalAlpha = a;
    if (it.type === "country") {
      const col = it.region === "APAC" ? accent : hi;
      drawSpriteScaled(c, glowSprite(col, 5, v.dpr), it.sx, it.sy, it.sr / 5 * (it === hv ? 1.4 : 1));
    } else {
      if (it.g <= 0) { c.globalAlpha = 1; continue; }
      const [bx, by] = it.base, gr = c.createLinearGradient(bx, by, it.sx, it.sy);
      gr.addColorStop(0, rgba(claimC, 0.08)); gr.addColorStop(1, rgba(claimC, 0.95));
      c.strokeStyle = gr; c.lineWidth = (it === hv || it.on ? 4 : 2.6) * it.top[2]; c.beginPath(); c.moveTo(bx, by); c.lineTo(it.sx, it.sy); c.stroke();
      c.fillStyle = rgba(claimC, 0.4); c.beginPath(); c.ellipse(bx, by, 4 * it.base[2], 2 * it.base[2], 0, 0, TAU); c.fill();
      const pulse = REDUCE ? 1 : 1 + 0.08 * Math.sin(ts / 500 + it.ph);
      drawSpriteScaled(c, glowSprite(claimC, 6, v.dpr), it.sx, it.sy, it.sr / 6 * pulse * (it === hv || it.on ? 1.35 : 1));
      if (it.news) {  // news coverage: a ring around the top, wider with more reports
        c.strokeStyle = rgba(accent, 0.9); c.lineWidth = 1.4;
        c.beginPath(); c.ellipse(it.sx, it.sy, it.sr + 3 + Math.sqrt(it.news) * 1.5, (it.sr + 3 + Math.sqrt(it.news) * 1.5) * 0.45, 0, 0, TAU); c.stroke();
      }
    }
    c.globalAlpha = 1;
  }

  // labels: every group (front ones bolder), the biggest / lit countries
  const taken = [];
  const label = (it, t1, t2, col, under) => {
    c.font = "600 11px system-ui, sans-serif";
    const w = Math.max(c.measureText(t1).width, t2 ? (c.font = "10px system-ui, sans-serif", c.measureText(t2).width) : 0) + 10;
    const hgt = t2 ? 28 : 16, x = it.sx, y = under ? it.sy + it.sr + 4 + hgt / 2 : it.sy - it.sr - 6 - hgt / 2;
    const box = { x0: x - w / 2, x1: x + w / 2, y0: y - hgt / 2, y1: y + hgt / 2 };
    if (it !== hv && taken.some((b) => box.x0 < b.x1 && box.x1 > b.x0 && box.y0 < b.y1 && box.y1 > b.y0)) return;
    taken.push(box);
    const fade = it === hv || it.on ? 1 : clamp(0.55 + it.sz * 0.6, 0.4, 1) * (litNode(it) ? 1 : 0.3);
    c.globalAlpha = fade;
    c.fillStyle = rgba(light ? "#ffffff" : "#081118", 0.72); c.strokeStyle = rgba(col, it === hv || it.on ? 0.9 : 0.35); c.lineWidth = 1;
    c.beginPath(); c.roundRect(box.x0, box.y0, w, hgt, 5); c.fill(); c.stroke();
    c.textAlign = "center"; c.textBaseline = "middle";
    c.font = "600 11px system-ui, sans-serif"; c.fillStyle = ink1; c.fillText(t1, x, t2 ? y - 6 : y);
    if (t2) { c.font = "10px system-ui, sans-serif"; c.fillStyle = ink; c.fillText(t2, x, y + 7); }
    c.globalAlpha = 1;
  };
  const flag = (cc) => (typeof COUNTRY_FLAG !== "undefined" && COUNTRY_FLAG[cc]) || cc;
  if (hv) label(hv, hv.type === "group" ? `🏴 ${hv.name}` : `${flag(hv.cc)} ${hv.name}`,
    hv.type === "group" ? `${hv.claims} claims · ${hv.news} news` : `${hv.n} claims`, hv.type === "group" ? claimC : accent, hv.type === "country");
  for (const g of [...v.groups].sort((a, b) => b.sz - a.sz)) if (g !== hv && g.g > 0.5) label(g, `🏴 ${g.name}`, g.sz > 0 ? `${g.claims} claims` : "", claimC, false);
  for (const p of [...v.places].sort((a, b) => b.n - a.n).slice(0, 14)) if (p !== hv) label(p, `${flag(p.cc)} ${p.n}`, "", p.region === "APAC" ? accent : hi, true);
}
