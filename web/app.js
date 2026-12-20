/* THOTH (Threat Horizon Observation & Tracking Hub) dashboard: plain JS, canvas globe + hand-drawn SVG, no dependencies. */
"use strict";

const state = { days: 7, region: "", country: "", company: "", actor: "", category: "", kind: "", intel: "", priority: "", severity: "", q: "", sort: "", offset: 0 };
const RANGES = [...document.querySelectorAll("#range button")].map((b) => +b.dataset.days);  // 1, 7, 30, 90
const FILTER_KEYS = ["region", "country", "company", "actor", "category", "kind", "intel", "priority", "severity", "q"];
let META = { categories: [], countries: [] };
const CAT_LABEL = {};
// Fixed topic -> colour slot (colour follows the topic, never its rank). Others fold into "Other topics".
const TOPIC_SLOTS = ["ransomware", "breach", "vulnerability", "cyberattack", "malware", "fraud", "ot"];
const topicColor = (c) => { const i = TOPIC_SLOTS.indexOf(c); return i >= 0 ? `var(--series-${i + 1})` : "var(--series-other)"; };
// Flag emoji from the ISO code (regional-indicator letters); EU and INT have their own.
const FLAG_SPECIAL = { EU: "🇪🇺", INT: "🌐", XP: "🌏", XA: "🌍", XL: "🌎", XM: "🌍" };
const COUNTRY_FLAG = new Proxy({}, { get: (_, cc) => typeof cc === "string" && (FLAG_SPECIAL[cc] ||
  (/^[A-Z]{2}$/.test(cc) ? String.fromCodePoint(...[...cc].map((ch) => 0x1f1a5 + ch.charCodeAt(0))) : "")) });
// Marker position per country [lon, lat] (capital or main news hub). Countries not listed here use the centre of
// their outline from countries.json; small ones without an outline are listed. INT has no place on the map.
const GEO_FIXED = { TW: [121.0, 23.8], JP: [139.7, 35.7], KR: [127.0, 37.5], SG: [103.8, 1.35], MY: [101.7, 3.1], ID: [106.8, -6.2],
  PH: [121.0, 14.6], VN: [105.8, 21.0], TH: [100.5, 13.75], IN: [77.2, 28.6], AU: [149.1, -35.3], US: [-77.0, 38.9],
  GB: [-0.13, 51.5], DE: [13.4, 52.5], FR: [2.35, 48.85], ES: [-3.7, 40.4], IL: [35.2, 31.8], EU: [4.35, 50.85],
  HK: [114.2, 22.3], CN: [116.4, 39.9], NZ: [174.8, -41.3], CA: [-75.7, 45.4], NO: [10.75, 59.9], RU: [37.6, 55.75],
  LU: [6.13, 49.6], MT: [14.5, 35.9], CY: [33.4, 35.15], MU: [57.5, -20.2], BH: [50.6, 26.2], BN: [114.9, 4.9],
  MO: [113.55, 22.2], MV: [73.5, 4.2], SC: [55.45, -4.6], WS: [-171.8, -13.8], TO: [-175.2, -21.1], VU: [168.3, -17.7],
  SB: [160.0, -9.4], KI: [173.0, 1.45], BB: [-59.6, 13.1], BS: [-77.35, 25.05], TT: [-61.5, 10.65], PS: [35.2, 31.9],
  QA: [51.5, 25.3], AE: [54.4, 24.45], KW: [47.98, 29.37], CV: [-23.5, 14.9],
  XP: [103.8, 1.35], XA: [38.75, 9.0], XL: [-77.0, 38.9], XM: [39.2, 21.5] };  // regional bodies: seat (Singapore, Addis Ababa, Washington, Jeddah)
const GEO = new Proxy(GEO_FIXED, { get: (t, cc) => t[cc] || (typeof cc === "string" && SHAPES && SHAPES[cc] && SHAPES[cc].center) || undefined });
const REGION_VIEW = { "": [95, 18], APAC: [118, 10], Europe: [10, 42], Americas: [-75, 10], "Middle East": [48, 32], Africa: [18, 3], Global: [60, 20] };

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// #42: only an absolute http(s) link becomes an href. Anything else stored before the ingest check (javascript:, data:,
// a relative path) renders as plain text: an <a> without href is not a link.
const isWeb = (u) => { try { return ["http:", "https:"].includes(new URL(String(u ?? "")).protocol); } catch { return false; } };
const href = (u) => (isWeb(u) ? `href="${esc(u)}"` : "");
const fmt = (n) => Number(n || 0).toLocaleString();
const TAU = Math.PI * 2, rad = (d) => (d * Math.PI) / 180;
const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

function params(extra = {}, omit = []) {
  const p = { days: state.days };
  for (const k of FILTER_KEYS) if (state[k] && !omit.includes(k)) p[k] = state[k];
  Object.assign(p, extra);
  return new URLSearchParams(p).toString();
}
/* Client cache: identical requests within 60 s come from memory; concurrent duplicates share one fetch. */
const CLIENT_TTL = 60_000;
const memo = new Map();
async function getJSON(url) {
  const hit = memo.get(url);
  if (hit && Date.now() - hit.t < CLIENT_TTL) return hit.p;
  const p = fetch(url).then((r) => { if (!r.ok) throw new Error(`${url}: ${r.status}`); return r.json(); });
  memo.set(url, { t: Date.now(), p });
  p.catch(() => memo.delete(url));
  if (memo.size > 200) memo.delete(memo.keys().next().value);
  return p;
}
/* Every refresh() bumps GEN. A response that arrives after the filters changed again is dropped (rejects with STALE),
   so a slow answer for the previous country or range never paints over the current one. */
let GEN = 0;
const STALE = new Error("stale response (filters changed)");
const rangeName = (days) => (days <= 1 ? "24 hours" : `${days} days`);
const api = (name, extra, omit) => {
  const g = GEN;
  return getJSON(`/api/${name}?${params(extra, omit)}`).then((d) => { if (g !== GEN) throw STALE; return d; });
};
addEventListener("unhandledrejection", (e) => { if (e.reason === STALE) e.preventDefault(); });

/* ---------- tooltip ---------- */
const tip = $("#tip");
function showTip(ev, html) {
  tip.innerHTML = html; tip.hidden = false;
  const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
  let x = ev.clientX + pad, y = ev.clientY + pad;
  if (x + w > innerWidth - 8) x = ev.clientX - w - pad;
  if (y + h > innerHeight - 8) y = ev.clientY - h - pad;
  tip.style.left = x + "px"; tip.style.top = y + "px";
}
const hideTip = () => { tip.hidden = true; };
const tipRow = (label, value, color) =>
  `<div class="row"><span>${color ? `<i style="background:${color}"></i>` : ""}${esc(label)}</span><b>${value}</b></div>`;

function svgEl(tag, attrs = {}, parent) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.appendChild(el);
  return el;
}
const paint = (el, color, prop = "fill") => { el.style[prop] = color; return el; };
function niceMax(v) { if (v <= 5) return 5; const p = 10 ** Math.floor(Math.log10(v)); return Math.ceil(v / p) * p; }
function timeAgo(iso) {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}
function cssVar(name) { return getComputedStyle($(".viz-root")).getPropertyValue(name).trim(); }
// Deterministic pseudo-random in [0,1) so decorative jitter is stable between renders.
function hash01(n) { const x = Math.sin(n * 12.9898 + 78.233) * 43758.5453; return x - Math.floor(x); }

/* ---------- KPIs (big neon numbers + sparklines) ---------- */
function sparkPath(values, w, h) {
  if (values.length < 2) return "";
  const max = Math.max(...values, 1), step = w / (values.length - 1);
  const pts = values.map((v, i) => [i * step, h - 2 - (v / max) * (h - 4)]);
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 1; i < pts.length; i++) {
    const [x0, y0] = pts[i - 1], [x1, y1] = pts[i], mx = (x0 + x1) / 2;
    d += ` C${mx},${y0} ${mx},${y1} ${x1},${y1}`;
  }
  return d;
}
function downsample(values, n = 36) {
  if (values.length <= n) return values;
  const out = [], k = values.length / n;
  for (let i = 0; i < n; i++) out.push(values.slice(Math.floor(i * k), Math.floor((i + 1) * k)).reduce((a, b) => a + b, 0));
  return out;
}
async function renderKpis() {
  const [o, p] = await Promise.all([api("overview"), api("pulse")]);
  const series = continuousBuckets(p);
  const delta = o.previous >= 20 ? Math.round(((o.articles - o.previous) / o.previous) * 100) : null;
  const tiles = [
    { key: "articles", label: "Articles", n: o.articles, color: "var(--seq-5)", spark: series.map((b) => b.n),
      sub: o.previous === null ? `no earlier ${rangeName(state.days)} to compare yet` : delta === null ? "too few earlier stories to compare" : `${delta >= 0 ? "▲" : "▼"} ${Math.abs(delta)}% vs previous ${rangeName(state.days)}` },
    { key: "critical", label: "Critical", n: o.critical, color: "var(--critical)", spark: series.map((b) => b.critical),
      sub: "exploited, CVSS 9+ or score 11+", filter: ["severity", "critical"] },
    { key: "high", label: "High priority", n: o.high_priority, color: "var(--serious)", spark: series.map((b) => b.high),
      sub: "importance score 8 or more", sort: "score" },
    { key: "kev", label: "Exploited CVEs", n: o.kev_cves_in_news, color: "var(--warning)", sub: "in the news · listed in CISA KEV", jump: ".cve-panel",
      viz: () => kpiRadar(o.kev_cves_in_news) },
    { key: "countries", label: "Countries", n: o.countries, color: "var(--seq-4)", sub: "reporting in this view", jump: "#country-list",
      viz: () => kpiGlobe(o.countries) },
    { key: "sources", label: "Sources healthy", n: o.sources_healthy, suffix: `<small>/ ${fmt(o.sources_enabled)}</small>`, color: "var(--good)",
      sub: `${fmt(o.sources_total)} configured`, jump: "#src-health", viz: () => kpiRing(o.sources_healthy, o.sources_enabled) },
  ];
  const box = $("#kpis"); box.innerHTML = "";
  tiles.forEach((t, ti) => {
    const el = document.createElement("div");
    el.className = "kpi" + (t.filter || t.sort || t.jump ? " clickable" : "") + (t.viz ? " has-viz" : "");
    el.style.setProperty("--kc", t.color); el.style.setProperty("--ki", ti);
    el.innerHTML = `<div class="label"><i></i>${esc(t.label)}</div><div class="value"><span class="num">${fmt(t.n)}</span>${t.suffix || ""}</div><div class="delta">${esc(t.sub)}</div>`;
    box.appendChild(el);
    if (t.viz) el.insertAdjacentHTML("beforeend", t.viz());
    if (t.spark) kpiSpark(el, downsample(t.spark), t.color, ti);
    countUp(el.querySelector(".num"), t.key, t.n);
    if (t.filter) el.addEventListener("click", () => setFilter(...t.filter));
    if (t.sort) el.addEventListener("click", () => { state.sort = t.sort; syncControls(); renderFeed(); $("#feed").scrollIntoView({ behavior: "smooth" }); });
    if (t.jump) el.addEventListener("click", () => $(t.jump).scrollIntoView({ behavior: "smooth", block: "center" }));
  });
  const live = $("#live"), age = o.last_run ? (Date.now() - new Date(o.last_run)) / 36e5 : null;
  const due = (o.interval_minutes || 60) / 60 + 1;  // one collection interval plus an hour of slack
  live.className = "live " + (age === null ? "" : age < due ? "ok" : "stale");
  $("#last-run").textContent = o.last_run ? `Live · last collection ${timeAgo(o.last_run)}` : "No collection yet";
}

/* ---------- pulse buckets as a continuous series (quiet periods show as gaps) ---------- */
function continuousBuckets(p) {
  const step = p.bucket_minutes * 60e3, end = Math.floor(Date.now() / step) * step;
  const start = Math.floor((Date.now() - state.days * 864e5) / step) * step;
  const by = new Map(p.buckets.map((b) => [new Date(b.t).getTime(), b]));
  const out = [];
  for (let t = start; t <= end; t += step) out.push({ ...(by.get(t) || { n: 0, high: 0, critical: 0 }), t });  // numeric t wins over the API's ISO string
  return out;
}

/* ---------- globe ---------- */
const globe = { el: null, ctx: null, w: 0, h: 0, dpr: 1, R: 0, cx: 0, cy: 0, lon: 95, lat: 18, target: null,
  dots: null, markers: [], links: [], screen: [], hover: null, drag: null, idleUntil: 0, colors: {}, running: false, last: 0 };

async function initGlobe() {
  const g = globe; g.el = $("#globe"); g.ctx = g.el.getContext("2d");
  readGlobeColors();
  const resize = () => {
    const box = g.el.parentElement; g.w = box.clientWidth; g.h = box.clientHeight;
    g.dpr = Math.min(2, devicePixelRatio || 1);
    g.el.width = g.w * g.dpr; g.el.height = g.h * g.dpr;
    g.R = Math.min(g.w * 0.5, g.h * 0.5) * 0.93; g.cx = g.w / 2; g.cy = g.h * 0.47;
    requestRender();
  };
  new ResizeObserver(resize).observe(g.el.parentElement);
  g.visible = true;
  new IntersectionObserver(([e]) => { g.visible = e.isIntersecting; if (g.visible) requestRender(); }).observe(g.el);
  try {
    const d = await (await fetch("/land-dots.json")).json();
    const n = d.points.length / 2, lam = new Float32Array(n), sphi = new Float32Array(n), cphi = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const lo = rad(d.points[2 * i] / d.scale), la = rad(d.points[2 * i + 1] / d.scale);
      lam[i] = lo; sphi[i] = Math.sin(la); cphi[i] = Math.cos(la);
    }
    g.dots = { n, lam, sphi, cphi };
  } catch (e) { console.error("land dots", e); }
  g.shapes = await loadShapes();

  const pos = (ev) => { const r = g.el.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };
  g.el.addEventListener("pointerdown", (ev) => {
    g.drag = { x: ev.clientX, y: ev.clientY, lon: g.lon, lat: g.lat, moved: false }; g.target = null;
    g.el.setPointerCapture(ev.pointerId); g.el.classList.add("dragging"); requestRender();
  });
  g.el.addEventListener("pointermove", (ev) => {
    if (g.drag) {
      const dx = ev.clientX - g.drag.x, dy = ev.clientY - g.drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) g.drag.moved = true;
      const k = 90 / g.R;
      g.lon = g.drag.lon - dx * k; g.lat = Math.max(-60, Math.min(70, g.drag.lat + dy * k));
      hideTip(); requestRender(); return;
    }
    const [x, y] = pos(ev);
    const hit = globeHit(x, y);
    g.hover = hit ? hit.code : null;
    g.el.style.cursor = hit ? "pointer" : "grab";
    if (hit) {
      const m = hit.data;
      showTip(ev, `<b>${COUNTRY_FLAG[m.country] || ""} ${esc(m.name)}</b>${tipRow("Stories", fmt(m.n))}` +
        `${tipRow("Critical", fmt(m.critical), "var(--critical)")}${tipRow("High", fmt(m.high), "var(--serious)")}<div class="muted">Click to filter</div>`);
    } else hideTip();
    g.idleUntil = performance.now() + 2500;
  });
  const end = (ev) => {
    if (!g.drag) return;
    const click = !g.drag.moved; g.drag = null; g.el.classList.remove("dragging");
    g.idleUntil = performance.now() + 4000;
    if (click) {
      const [x, y] = pos(ev);
      const hit = globeHit(x, y);
      if (hit) setFilter("country", state.country === hit.code ? "" : hit.code);
    }
  };
  g.el.addEventListener("pointerup", end);
  g.el.addEventListener("pointercancel", end);
  g.el.addEventListener("pointerleave", () => { g.hover = null; hideTip(); });
}
function globeHit(x, y) {
  const g = globe;
  for (let i = g.screen.length - 1; i >= 0; i--) {
    const s = g.screen[i];
    if (s.tag && x >= s.tag.x && x <= s.tag.x + s.tag.w && y >= s.tag.y && y <= s.tag.y + s.tag.h) return s;
    if (s.top && g.ctx.isPointInPath(s.top, x * g.dpr, y * g.dpr)) return s;
    if ((s.x - x) ** 2 + (s.y - y) ** 2 <= (s.r + 5) ** 2) return s;
  }
  return null;
}
function readGlobeColors() {
  globe.colors = { land: cssVar("--globe-land"), atmo: cssVar("--globe-atmo"), sea1: cssVar("--globe-sea-1"), sea2: cssVar("--globe-sea-2"),
    crit: cssVar("--critical"), serious: cssVar("--serious"), seq: cssVar("--seq-4"), seqHi: cssVar("--seq-6"), text: cssVar("--text-secondary"),
    textHi: cssVar("--text-primary"), surface: cssVar("--surface-1"), prism: cssVar(isLight() ? "--seq-4" : "--seq-5"), light: isLight() };
}
function setGlobeData(countries, links) {
  globe.markers = countries.filter((c) => GEO[c.country]);
  const vec = (lo, la) => [Math.cos(rad(la)) * Math.cos(rad(lo)), Math.cos(rad(la)) * Math.sin(rad(lo)), Math.sin(rad(la))];
  globe.links = links.filter((l) => GEO[l.a] && GEO[l.b]).map((l) => {
    const a = vec(...GEO[l.a]), b = vec(...GEO[l.b]);
    const w = Math.acos(Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2])), sw = Math.sin(w) || 1, pts = [];
    for (let i = 0; i <= 48; i++) {
      const t = i / 48, k1 = Math.sin((1 - t) * w) / sw, k2 = Math.sin(t * w) / sw;
      const v = [k1 * a[0] + k2 * b[0], k1 * a[1] + k2 * b[1], k1 * a[2] + k2 * b[2]];
      const la = Math.asin(Math.max(-1, Math.min(1, v[2]))), lo = Math.atan2(v[1], v[0]);
      pts.push([lo, Math.sin(la), Math.cos(la), (0.05 + 0.1 * (w / Math.PI)) * Math.sin(Math.PI * t)]);
    }
    return { ...l, pts };
  });
  const view = state.country && GEO[state.country] ? GEO[state.country] : REGION_VIEW[state.region] || REGION_VIEW[""];
  globe.target = [view[0], Math.max(-35, Math.min(45, view[1]))];
  globe.grow0 = performance.now();
  requestRender();
}
function requestRender() { if (!globe.running) { globe.running = true; globe.last = performance.now(); requestAnimationFrame(globeFrame); } }
function globeFrame(ts) {
  const g = globe, dt = Math.min(64, ts - g.last); g.last = ts;
  if (g.target && !g.drag) {
    let dl = ((g.target[0] - g.lon + 540) % 360) - 180;
    const k = REDUCE ? 1 : 1 - Math.pow(0.0025, dt / 1000);
    g.lon += dl * k; g.lat += (g.target[1] - g.lat) * k;
    if (Math.abs(dl) < 0.05 && Math.abs(g.target[1] - g.lat) < 0.05) { g.target = null; g.idleUntil = ts + 3500; }
  } else if (!REDUCE && !g.drag && !g.hover && ts > g.idleUntil) g.lon += dt * 0.0035;
  // idle auto-rotation is slow, so ~30 fps is enough; interaction and transitions draw every frame
  const busy = g.target || g.drag || ts - (g.grow0 || 0) < 1500;
  if (busy || ts - (g.drawn || 0) > 30) { drawGlobe(ts); g.drawn = ts; }
  if (!g.visible && !busy) { g.running = false; return; }  // off-screen: stop until it scrolls back into view
  if (busy || (!REDUCE && motionOn())) requestAnimationFrame(globeFrame); else g.running = false;  // asleep: last frame stays
}
function drawGlobe(ts) {
  const g = globe, c = g.ctx, col = g.colors, R = g.R, cx = g.cx, cy = g.cy;
  if (!c || !R) return;
  c.setTransform(g.dpr, 0, 0, g.dpr, 0, 0); c.clearRect(0, 0, g.w, g.h);
  const l0 = rad(g.lon), p0 = rad(g.lat), sp0 = Math.sin(p0), cp0 = Math.cos(p0);
  const proj = (lam, sphi, cphi) => {
    const dl = lam - l0, cdl = Math.cos(dl);
    return [cphi * Math.sin(dl), cp0 * sphi - sp0 * cphi * cdl, sp0 * sphi + cp0 * cphi * cdl];
  };
  // Vertices behind the horizon are pinned to the rim, so shapes crossing the limb close cleanly.
  const P = (x, y, z, k = 1) => { if (z < 0) { const n = Math.hypot(x, y) || 1; x /= n; y /= n; } return [cx + R * k * x, cy - R * k * y]; };
  const dark = !col.light;
  // atmosphere: wide cyan halo
  let grd = c.createRadialGradient(cx, cy, R * 0.95, cx, cy, R * 1.34);
  grd.addColorStop(0, `rgba(${col.atmo},${dark ? 0.6 : 0.35})`); grd.addColorStop(0.22, `rgba(${col.atmo},0.2)`); grd.addColorStop(1, `rgba(${col.atmo},0)`);
  c.fillStyle = grd; c.beginPath(); c.arc(cx, cy, R * 1.34, 0, TAU); c.fill();
  // ocean, lit from the upper left
  grd = c.createRadialGradient(cx - R * 0.38, cy - R * 0.42, R * 0.04, cx, cy, R * 1.04);
  grd.addColorStop(0, col.sea1); grd.addColorStop(1, col.sea2);
  c.fillStyle = grd; c.beginPath(); c.arc(cx, cy, R, 0, TAU); c.fill();
  // graticule
  c.strokeStyle = `rgba(${col.land},0.06)`; c.lineWidth = 0.6; c.beginPath();
  const line = (pts) => { let on = false; for (const [lo, la] of pts) {
    const [x, y, z] = proj(rad(lo), Math.sin(rad(la)), Math.cos(rad(la)));
    if (z > 0) { on ? c.lineTo(cx + R * x, cy - R * y) : c.moveTo(cx + R * x, cy - R * y); on = true; } else on = false; } };
  for (let la = -60; la <= 60; la += 30) line(Array.from({ length: 91 }, (_, i) => [-180 + i * 4, la]));
  for (let lo = -180; lo < 180; lo += 30) line(Array.from({ length: 41 }, (_, i) => [lo, -80 + i * 4]));
  c.stroke();
  // countries: filled land with borders
  if (g.shapes) {
    const land = new Path2D();
    for (const sh of Object.values(g.shapes)) for (const r of sh.rings) {
      let vis = false; const pts = [];
      for (let i = 0; i < r.n; i++) { const [x, y, z] = proj(r.lam[i], r.sphi[i], r.cphi[i]); if (z > 0) vis = true; pts.push(P(x, y, z)); }
      if (!vis) continue;
      land.moveTo(pts[0][0], pts[0][1]); for (let i = 1; i < pts.length; i++) land.lineTo(pts[i][0], pts[i][1]); land.closePath();
    }
    c.fillStyle = `rgba(${col.land},${dark ? 0.16 : 0.2})`; c.fill(land);
    c.strokeStyle = `rgba(${col.land},${dark ? 0.32 : 0.4})`; c.lineWidth = 0.5; c.stroke(land);
  }
  // land dots as texture ("city lights")
  if (g.dots) {
    const d = g.dots, bins = [new Path2D(), new Path2D(), new Path2D(), new Path2D()], sizes = [0.9, 1.1, 1.3, 1.5];
    for (let i = 0; i < d.n; i++) {
      const [x, y, z] = proj(d.lam[i], d.sphi[i], d.cphi[i]);
      if (z <= 0.02) continue;
      const b = Math.min(3, Math.floor(z * 4)), sz = sizes[b];
      bins[b].rect(cx + R * x - sz / 2, cy - R * y - sz / 2, sz, sz);
    }
    [0.1, 0.18, 0.28, 0.4].forEach((a, b) => { c.fillStyle = `rgba(${col.land},${a})`; c.fill(bins[b]); });
  }
  // day/night shading and a bright rim: makes the disc read as a sphere
  c.save(); c.beginPath(); c.arc(cx, cy, R, 0, TAU); c.clip();
  grd = c.createLinearGradient(cx - R * 0.75, cy - R * 0.75, cx + R * 0.85, cy + R * 0.85);
  grd.addColorStop(0, `rgba(255,255,255,${dark ? 0.07 : 0.25})`); grd.addColorStop(0.5, "rgba(0,0,0,0)"); grd.addColorStop(1, `rgba(0,0,0,${dark ? 0.5 : 0.12})`);
  c.fillStyle = grd; c.fillRect(cx - R, cy - R, R * 2, R * 2);
  grd = c.createRadialGradient(cx, cy, R * 0.8, cx, cy, R);
  grd.addColorStop(0, `rgba(${col.atmo},0)`); grd.addColorStop(1, `rgba(${col.atmo},${dark ? 0.5 : 0.35})`);
  c.fillStyle = grd; c.fillRect(cx - R, cy - R, R * 2, R * 2);
  c.restore();
  // bright rim: layered strokes instead of shadowBlur (much cheaper per frame)
  [[9, 0.07], [5, 0.14], [2.5, 0.35], [1.4, 0.95]].forEach(([w, a]) => {
    c.strokeStyle = `rgba(${col.atmo},${a})`; c.lineWidth = w; c.beginPath(); c.arc(cx, cy, R, 0, TAU); c.stroke(); });
  // arcs: countries reporting the same CVE / story
  const maxL = Math.max(1, ...g.links.map((l) => l.n));
  g.links.forEach((l, li) => {
    const pts = l.pts.map(([lam, sphi, cphi, h]) => {
      const [x, y, z] = proj(lam, sphi, cphi), s = 1 + h, X = x * s, Y = y * s;
      return { X: cx + R * X, Y: cy - R * Y, vis: z > 0 || X * X + Y * Y > 1 };
    });
    c.strokeStyle = `rgba(${col.atmo},${(dark ? 0.35 : 0.18) + (dark ? 0.45 : 0.3) * (l.n / maxL)})`; c.lineWidth = 0.8 + 1.4 * (l.n / maxL);
    c.beginPath(); let on = false;
    for (const p of pts) { if (p.vis) { on ? c.lineTo(p.X, p.Y) : c.moveTo(p.X, p.Y); on = true; } else on = false; }
    c.stroke();
    if (!REDUCE) {
      const p = pts[Math.floor((((ts / 2600) + li * 0.37) % 1) * (pts.length - 1))];
      if (p.vis) drawSprite(c, glowSprite(col.seqHi, 1.8, g.dpr), p.X, p.Y);
    }
  });
  // reporting countries rise as translucent glass blocks: height = stories, red = has critical stories
  g.screen = [];
  const grow = REDUCE ? 1 : easeOut((ts - (g.grow0 || 0)) / 1300);
  const maxN = Math.max(1, ...g.markers.map((m) => m.n));
  const ranked = [...g.markers].sort((a, b) => b.n - a.n).slice(0, 8).map((m) => m.country);
  const items = g.markers.map((m) => {
    const ll = GEO[m.country] || (g.shapes && g.shapes[m.country] && g.shapes[m.country].center);
    if (!ll) return null;
    const [x, y, z] = proj(rad(ll[0]), Math.sin(rad(ll[1])), Math.cos(rad(ll[1])));
    return { m, x, y, z };
  }).filter((o) => o && o.z > 0.03).sort((a, b) => a.z - b.z);
  c.font = "600 10px -apple-system, Segoe UI, sans-serif"; c.textBaseline = "middle";
  const tags = [];
  for (const o of items) {
    const m = o.m, sel = state.country === m.country || g.hover === m.country, hot = m.critical > 0;
    const base = hot ? col.crit : col.prism, k = 1 + (0.015 + 0.1 * Math.sqrt(m.n / maxN)) * grow;
    const shape = g.shapes && g.shapes[m.country];
    let top = null, bx0 = 1e9, bx1 = -1e9, by0 = 1e9, by1 = -1e9;
    if (shape) {
      top = new Path2D(); const walls = new Path2D();
      for (const r of shape.rings) {
        const pb = [], pt = [], zs = []; let vis = false;
        for (let i = 0; i < r.n; i++) {
          const [x, y, z] = proj(r.lam[i], r.sphi[i], r.cphi[i]); zs.push(z); if (z > 0) vis = true;
          pb.push(P(x, y, z)); const q = P(x, y, z, k); pt.push(q);
          bx0 = Math.min(bx0, q[0]); bx1 = Math.max(bx1, q[0]); by0 = Math.min(by0, q[1]); by1 = Math.max(by1, q[1]);
        }
        if (!vis) continue;
        for (let i = 0; i < r.n; i++) {
          const j = (i + 1) % r.n; if (zs[i] <= 0 || zs[j] <= 0) continue;
          walls.moveTo(pb[i][0], pb[i][1]); walls.lineTo(pb[j][0], pb[j][1]); walls.lineTo(pt[j][0], pt[j][1]); walls.lineTo(pt[i][0], pt[i][1]); walls.closePath();
        }
        top.moveTo(pt[0][0], pt[0][1]); for (let i = 1; i < r.n; i++) top.lineTo(pt[i][0], pt[i][1]); top.closePath();
      }
      c.fillStyle = rgba(base, sel ? 0.2 : 0.12); c.fill(walls);
      c.strokeStyle = rgba(base, 0.3); c.lineWidth = 0.5; c.stroke(walls);
      c.fillStyle = rgba(base, sel ? 0.6 : 0.42); c.fill(top);
      c.lineJoin = "round"; c.strokeStyle = rgba(base, sel ? 0.35 : 0.2); c.lineWidth = sel ? 6 : 4; c.stroke(top);  // glow halo
      c.strokeStyle = sel ? col.textHi : rgba(base, 0.95); c.lineWidth = sel ? 1.4 : 0.9; c.stroke(top);
    }
    const [hx, hy] = P(o.x, o.y, o.z, k), [gx, gy] = P(o.x, o.y, o.z, 1);
    // tiny or shapeless places (Singapore, Hong Kong, EU): a glass pillar so they stay visible
    if (!shape || (bx1 - bx0) * (by1 - by0) < 36) {
      c.strokeStyle = rgba(base, 0.4); c.lineWidth = 5; c.lineCap = "round";
      c.beginPath(); c.moveTo(gx, gy); c.lineTo(hx, hy); c.stroke(); c.lineCap = "butt";
    }
    if (hot && !REDUCE) {
      const ph = ((ts / 2200) + o.z) % 1;
      c.strokeStyle = rgba(col.crit, (1 - ph) * 0.75); c.lineWidth = 1;
      c.beginPath(); c.ellipse(gx, gy, 5 + 16 * ph, (5 + 16 * ph) * 0.6, 0, 0, TAU); c.stroke();
    }
    drawSprite(c, glowSprite(base, 2.6, g.dpr), hx, hy);
    const entry = { code: m.country, x: hx, y: hy, r: 6, top, data: m };
    if (o.z > 0.3 && (ranked.includes(m.country) || sel)) tags.push({ o, m, hx, hy, base, sel, entry });
    g.screen.push(entry);
  }
  // glass pins + tags for the top countries, drawn last so they sit above every block
  // biggest first; a tag that would overlap one already placed climbs higher on a longer pin
  const placed = [];
  tags.sort((a, b) => b.m.n - a.m.n);
  for (const t of tags) {
    const label = `${t.m.country}  ${fmt(t.m.n)}`, w = c.measureText(label).width + 16, h = 18, x = t.hx - w / 2;
    let ty = t.hy - (18 + 22 * Math.sqrt(t.m.n / maxN) * grow);
    for (let k = 0; k < 6 && placed.some((r) => x < r.x + r.w + 3 && x + w + 3 > r.x && ty - h < r.y + r.h + 3 && ty + 3 > r.y); k++) ty -= h + 4;
    const gr = c.createLinearGradient(t.hx, t.hy, t.hx, ty); gr.addColorStop(0, rgba(t.base, 0.9)); gr.addColorStop(1, rgba(t.base, 0.2));
    c.strokeStyle = gr; c.lineWidth = 1; c.beginPath(); c.moveTo(t.hx, t.hy); c.lineTo(t.hx, ty); c.stroke();
    const y = ty - h;
    placed.push({ x, y, w, h });
    c.strokeStyle = rgba(t.base, 0.18); c.lineWidth = 5; c.beginPath(); c.roundRect(x, y, w, h, 9); c.stroke();
    c.fillStyle = rgba(col.surface, col.light ? 0.85 : 0.7); c.beginPath(); c.roundRect(x, y, w, h, 9); c.fill();
    c.strokeStyle = t.sel ? col.textHi : rgba(t.base, 0.7); c.lineWidth = 1; c.beginPath(); c.roundRect(x + 0.5, y + 0.5, w - 1, h - 1, 9); c.stroke();
    c.fillStyle = rgba(t.base, 1); c.beginPath(); c.arc(x + 8, y + h / 2, 2.5, 0, TAU); c.fill();
    c.fillStyle = col.textHi; c.fillText(label, x + 13, y + h / 2 + 0.5);
    t.entry.tag = { x, y, w, h };
  }
  c.textBaseline = "alphabetic";
}

/* ---------- hero: country list + gauges ---------- */
async function renderHero() {
  // The globe and country list ignore the country filter so the selection is shown among all countries.
  const [p] = await Promise.all([api("pulse", {}, ["country"]), loadShapes()]);
  const rows = p.countries;
  setGlobeData(rows, p.links);
  const max = Math.max(1, ...rows.map((r) => r.n));
  // each row: a glass block in the country's shape, its height = stories (same encoding as the globe)
  $("#country-list").innerHTML = rows.length ? rows.map((r, i) => `
    <li data-c="${esc(r.country)}" style="--i:${i}" class="${state.country === r.country ? "on" : ""}${r.critical ? " hot" : ""}" title="${esc(r.name)}: ${fmt(r.n)} stories${r.critical ? `, ${r.critical} critical` : ""}">
      <span class="ic">${glassIcon(r.country, Math.sqrt(r.n / max), r.critical ? "var(--critical)" : "var(--seq-5)")}</span>
      <span class="nm">${COUNTRY_FLAG[r.country] || ""} ${esc(r.name)}${r.critical ? `<span class="crit">● ${r.critical}</span>` : ""}</span>
      <span class="n">${fmt(r.n)}</span><span class="bar"><span style="width:${(100 * r.n) / max}%"></span></span></li>`).join("")
    : `<li class="empty">No data</li>`;
  $("#country-list").querySelectorAll("li[data-c]").forEach((li) =>
    li.addEventListener("click", () => setFilter("country", state.country === li.dataset.c ? "" : li.dataset.c)));

  const q = await api("pulse");
  const total = Object.values(q.severity).reduce((a, b) => a + b, 0) || 1;
  const gauges = [["medium", "Medium", "var(--warning)"], ["high", "High", "var(--serious)"], ["critical", "Critical", "var(--critical)"]];
  const C = 2 * Math.PI * 42;
  $("#gauges").innerHTML = gauges.map(([k, label, color]) => {
    const v = q.severity[k] || 0, share = v / total, arc = Math.max(share > 0 ? 0.02 : 0, share) * C * 0.75;
    return `<div class="gauge" title="${label}: ${fmt(v)} stories, ${(share * 100).toFixed(1)}% of ${fmt(total)}">
      <svg viewBox="0 0 100 100" aria-hidden="true">
        <circle cx="50" cy="50" r="46" fill="none" stroke="currentColor" stroke-opacity=".18" stroke-dasharray="1 3.2"/>
        <circle cx="50" cy="50" r="42" fill="none" style="stroke:var(--surface-3)" stroke-width="4" stroke-linecap="round"
                stroke-dasharray="${C * 0.75} ${C}" transform="rotate(135 50 50)"/>
        <circle cx="50" cy="50" r="42" fill="none" style="stroke:${color};filter:drop-shadow(0 0 4px ${color})" stroke-width="4" stroke-linecap="round"
                stroke-dasharray="${arc} ${C}" transform="rotate(135 50 50)"/>
      </svg>
      <div><div class="num">${fmt(v)}</div><div class="lbl">${label}</div><div class="pct">${(share * 100).toFixed(1)}%</div></div></div>`;
  }).join("");
}

/* signal stream + topic spectrum live in viz3d.js */

/* ---------- threat flow: country cards → topics ---------- */
async function renderFlow() {
  const [p, hm, cs] = await Promise.all([api("pulse"), api("heatmap"), api("countries")]);
  const box = $("#flow"); box.innerHTML = "";
  const top = p.countries.slice(0, 5);
  if (!top.length) { box.innerHTML = `<div class="empty" style="grid-column:1/-1">No data</div>`; return; }
  const avg = Object.fromEntries(cs.rows.map((r) => [r.country, r.avg_score]));
  const val = {}, topicTotals = {};
  for (const r of hm.rows) {
    if (!top.some((t) => t.country === r.country)) continue;
    val[`${r.country}|${r.category}`] = r.n; topicTotals[r.category] = (topicTotals[r.category] || 0) + r.n;
  }
  const topics = Object.entries(topicTotals).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([k]) => k);
  const colC = document.createElement("div"); colC.className = "col-c";
  colC.innerHTML = top.map((c) => {
    const sc = c.critical ? "var(--critical)" : c.high ? "var(--serious)" : "var(--seq-3)";
    const meter = (v, color) => `<span class="meter"><span style="width:${Math.min(100, v)}%;--mc:${color}"></span></span>`;
    return `<div class="ccard" data-c="${esc(c.country)}" style="--sc:${sc}">
      <div class="h"><span>${COUNTRY_FLAG[c.country] || ""} ${esc(c.name)}</span><b>${fmt(c.n)}</b></div>
      <div class="s"><span>stories</span><span>${c.critical ? `<span style="color:var(--critical)">${c.critical} critical</span>` : `${c.high} high`}</span></div>
      <div class="stripes"></div>
      <div class="rows">
        <div class="row"><b>${((100 * c.critical) / c.n).toFixed(0)}%</b>${meter((100 * c.critical) / c.n, "var(--critical)")}<span>Critical</span></div>
        <div class="row"><b>${((100 * c.high) / c.n).toFixed(0)}%</b>${meter((100 * c.high) / c.n, "var(--serious)")}<span>High</span></div>
        <div class="row"><b>${avg[c.country] ?? "–"}</b>${meter(((avg[c.country] || 0) / 15) * 100, "var(--seq-4)")}<span>Avg score</span></div>
      </div></div>`;
  }).join("");
  const colT = document.createElement("div"); colT.className = "col-t";
  colT.innerHTML = topics.map((t) => `<div class="tpill" data-t="${esc(t)}"><span class="l"><i style="background:${topicColor(t)}"></i>${esc(CAT_LABEL[t] || t)}</span><b>${fmt(topicTotals[t])}</b></div>`).join("");
  const links = svgEl("svg", { class: "links", "aria-hidden": "true" });
  box.append(links, colC, colT);
  colC.querySelectorAll(".ccard").forEach((el) => el.addEventListener("click", () => setFilter("country", state.country === el.dataset.c ? "" : el.dataset.c)));
  colT.querySelectorAll(".tpill").forEach((el) => el.addEventListener("click", () => setFilter("category", state.category === el.dataset.t ? "" : el.dataset.t)));
  const draw = () => {
    links.innerHTML = "";
    const base = box.getBoundingClientRect();
    const maxV = Math.max(1, ...Object.values(val));
    top.forEach((c) => {
      const card = colC.querySelector(`[data-c="${c.country}"]`).getBoundingClientRect();
      const mine = topics.filter((t) => val[`${c.country}|${t}`]);
      mine.forEach((t, k) => {
        const v = val[`${c.country}|${t}`], pill = colT.querySelector(`[data-t="${t}"]`).getBoundingClientRect();
        const x1 = card.right - base.left, y1 = card.top - base.top + 14 + ((card.height - 28) * (k + 0.5)) / mine.length;
        const x2 = pill.left - base.left, y2 = pill.top - base.top + pill.height / 2, dx = (x2 - x1) * 0.5;
        const d = `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`;
        const color = topicColor(t);
        const path = paint(svgEl("path", { d, "stroke-width": 1 + 7 * (v / maxV), opacity: 0.28, "stroke-linecap": "round" }, links), color, "stroke");
        if (!REDUCE) paint(svgEl("path", { d, "stroke-width": 1.3, opacity: 0.9, "stroke-dasharray": "1 13", class: "pulse", "stroke-linecap": "round" }, links), color, "stroke").style.pointerEvents = "none";
        path.addEventListener("mousemove", (ev) => { path.setAttribute("opacity", 0.6); showTip(ev, `<b>${COUNTRY_FLAG[c.country] || ""} ${esc(c.name)} → ${esc(CAT_LABEL[t] || t)}</b>${tipRow("Stories", fmt(v), color)}<div class="muted">Click to filter</div>`); });
        path.addEventListener("mouseleave", () => { path.setAttribute("opacity", 0.28); hideTip(); });
        path.addEventListener("click", () => { hideTip(); state.country = c.country; state.category = t; syncControls(); refresh(); });
      });
    });
  };
  requestAnimationFrame(draw);
  box._redraw = draw;
}

/* ---------- topic momentum: glowing ribbons with motion ---------- */
// Each topic: gradient area + a bundle of swaying strands + the main glowing line (drawn in on load)
// + a comet that runs along it + a pulsing end point. Today's partial day is dashed so a half-day
// does not read as a crash. Motion is decoration only and stops under prefers-reduced-motion.
const topicName = (k) => (k === "other" ? "Other topics" : CAT_LABEL[k] || k);
function smoothSegments(pts, floor) {
  const segs = [];
  for (let i = 1; i < pts.length; i++) {
    const p0 = pts[i - 2] || pts[i - 1], p1 = pts[i - 1], p2 = pts[i], p3 = pts[i + 1] || p2;
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, Math.min(floor, p1[1] + (p2[1] - p0[1]) / 6)];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, Math.min(floor, p2[1] - (p3[1] - p1[1]) / 6)];
    segs.push(` C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`);
  }
  return segs;
}
async function renderWaves() {
  const { rows } = await api("timeline");
  const box = $("#waves"); box.innerHTML = "";
  const days = []; const end = new Date(); end.setUTCHours(0, 0, 0, 0);
  const n = Math.min(Math.max(Math.ceil(state.days), 1), 90);
  for (let i = n - 1; i >= 0; i--) days.push(new Date(end - i * 864e5).toISOString().slice(0, 10));
  const keys = [...TOPIC_SLOTS, "other"];
  const by = Object.fromEntries(keys.map((k) => [k, Object.fromEntries(days.map((d) => [d, 0]))]));
  for (const r of rows) { const k = TOPIC_SLOTS.includes(r.category) ? r.category : "other"; if (by[k][r.day] !== undefined) by[k][r.day] += r.n; }
  const present = keys.filter((k) => days.some((d) => by[k][d]));
  const total = Object.fromEntries(present.map((k) => [k, days.reduce((s, d) => s + by[k][d], 0)]));
  // momentum = last full day vs the average of the full days before it
  const trend = (k) => {
    if (days.length < 3) return null;
    const last = by[k][days[days.length - 2]], prev = days.slice(0, -2).map((d) => by[k][d]);
    const avg = prev.reduce((a, b) => a + b, 0) / prev.length;
    return avg < 1 ? null : Math.round(((last - avg) / avg) * 100);
  };
  const legend = $("#legend-waves");
  legend.innerHTML = present.map((k) => {
    const t = trend(k);
    return `<span data-k="${k}" class="lg" title="${esc(topicName(k))}: ${fmt(total[k])} stories${t === null ? "" : `, last full day ${t >= 0 ? "+" : ""}${t}% vs earlier average`}"><i style="background:${topicColor(k)}"></i>${esc(topicName(k))}</span>`;
  }).join("");
  if (days.length < 3) { box.innerHTML = `<div class="empty">Choose 7d or longer to see daily momentum</div>`; return; }
  if (!present.length) { box.innerHTML = `<div class="empty">No articles in this range</div>`; return; }

  const W = box.clientWidth || 500, H = 340, m = { t: 14, r: 130, b: 26, l: 34 }, iw = W - m.l - m.r, ih = H - m.t - m.b, floor = m.t + ih;
  const max = niceMax(Math.max(...present.flatMap((k) => days.map((d) => by[k][d]))));
  const X = (i) => m.l + (iw * i) / (days.length - 1), Y = (v) => m.t + ih - (v / max) * ih;
  const svg = svgEl("svg", { width: W, height: H, class: REDUCE ? "" : "anim", role: "img", "aria-label": "Stories per day by topic" }, box);
  const defs = svgEl("defs", {}, svg);
  const f = svgEl("filter", { id: "wglow", x: "-20%", y: "-60%", width: "140%", height: "220%" }, defs);
  svgEl("feGaussianBlur", { stdDeviation: 3.2, result: "b" }, f);
  const mg = svgEl("feMerge", {}, f); svgEl("feMergeNode", { in: "b" }, mg); svgEl("feMergeNode", { in: "SourceGraphic" }, mg);
  const clip = svgEl("clipPath", { id: "wclip" }, defs); svgEl("rect", { x: m.l, y: 0, width: iw + 1, height: floor + 1 }, clip);
  const sweepG = svgEl("linearGradient", { id: "wsweep", x1: 0, x2: 1, y1: 0, y2: 0 }, defs);
  [[0, 0], [0.7, 0.10], [1, 0]].forEach(([o, a]) => svgEl("stop", { offset: o, style: `stop-color:var(--accent);stop-opacity:${a}` }, sweepG));

  // grid + axes
  for (let i = 0; i <= 4; i++) {
    const y = m.t + ih - (ih * i) / 4;
    svgEl("line", { x1: m.l, x2: m.l + iw, y1: y, y2: y, class: "grid-line" }, svg);
    svgEl("text", { x: m.l - 6, y: y + 4, "text-anchor": "end" }, svg).textContent = fmt((max * i) / 4);
  }
  const every = Math.ceil(days.length / 8);
  days.forEach((d, i) => {
    if (i % every && i !== days.length - 1) return;
    svgEl("text", { x: X(i), y: H - 8, "text-anchor": "middle" }, svg).textContent = i === days.length - 1 ? "today" : d.slice(5).replace("-", "/");
  });
  // "today so far" band
  svgEl("rect", { x: X(days.length - 2), y: m.t, width: X(days.length - 1) - X(days.length - 2), height: ih, class: "today" }, svg);
  if (!REDUCE) svgEl("rect", { x: m.l - 90, y: m.t, width: 90, height: ih, fill: "url(#wsweep)", class: "sweep", style: `--sw:${iw + 90}px` },
    svgEl("g", { "clip-path": "url(#wclip)" }, svg));

  // series, largest total at the back so small topics stay visible
  const order = [...present].sort((a, b) => total[b] - total[a]);
  const layer = svgEl("g", { class: "series-layer", "clip-path": "url(#wclip)" }, svg);
  const ends = [];
  order.forEach((k, si) => {
    const color = topicColor(k), id = `wl-${k}`, minor = k === "other";
    const pts = days.map((d, i) => [X(i), Y(by[k][d])]), segs = smoothSegments(pts, floor), last = pts.length - 1;
    const full = `M${pts[0][0]},${pts[0][1]}${segs.join("")}`;
    const solid = `M${pts[0][0]},${pts[0][1]}${segs.slice(0, -1).join("")}`;
    const partial = `M${pts[last - 1][0]},${pts[last - 1][1]}${segs[last - 1]}`;
    const g = svgEl("g", { class: "series", "data-k": k, style: `--i:${si}` }, layer);
    const grad = svgEl("linearGradient", { id: `wg-${k}`, x1: 0, x2: 0, y1: 0, y2: 1 }, defs);
    svgEl("stop", { offset: 0, style: `stop-color:${color};stop-opacity:${minor ? 0.08 : 0.26}` }, grad);
    svgEl("stop", { offset: 1, style: `stop-color:${color};stop-opacity:0` }, grad);
    svgEl("path", { d: `${full} L${pts[last][0]},${floor} L${pts[0][0]},${floor} Z`, fill: `url(#wg-${k})`, class: "area", style: `transform-origin:0 ${floor}px` }, g);
    // ribbon strands: faint copies that sway around the line (the "wave bundle")
    const strandPath = svgEl("path", { id, d: full, fill: "none" }, defs);
    if (!minor) for (let s = 0; s < 4; s++) {
      paint(svgEl("use", { href: `#${id}`, class: "strand", fill: "none", "stroke-width": 1, style: `--o:${(s - 1.5) * 3.4}px;--dur:${5 + s * 1.3}s;--dl:${-s * 0.9 - si * 0.4}s` }, g), color, "stroke");
    }
    const len = strandPath.getTotalLength ? strandPath.getTotalLength() : 1000;
    const main = paint(svgEl("path", { d: solid, fill: "none", "stroke-width": minor ? 1.3 : 2.2, filter: "url(#wglow)", class: "line", style: `--len:${len}` }, g), color, "stroke");
    paint(svgEl("path", { d: partial, fill: "none", "stroke-width": minor ? 1.1 : 1.8, "stroke-dasharray": "3 4", class: "line-today" }, g), color, "stroke");
    main.setAttribute("stroke-linecap", "round");
    // comet: a bright dash + head dot travelling the whole line
    if (!REDUCE && !minor) {
      const dur = 5.5 + si * 0.7, begin = `${(1.6 + si * 0.45).toFixed(2)}s`, tail = Math.min(70, len * 0.18);
      const comet = paint(svgEl("path", { d: full, fill: "none", "stroke-width": 2.6, "stroke-linecap": "round", class: "comet", filter: "url(#wglow)",
        "stroke-dasharray": `${tail} ${len + tail}`, "stroke-dashoffset": tail }, g), color, "stroke");
      svgEl("animate", { attributeName: "stroke-dashoffset", from: tail, to: -len, dur: `${dur}s`, begin, repeatCount: "indefinite" }, comet);
      const head = svgEl("circle", { r: 2.6, class: "head", cx: 0, cy: 0, opacity: 0 }, g);
      const mo = svgEl("animateMotion", { dur: `${dur}s`, begin, repeatCount: "indefinite", calcMode: "linear" }, head);
      svgEl("mpath", { href: `#${id}` }, mo);
      svgEl("set", { attributeName: "opacity", to: 1, begin }, head);
    }
    ends.push({ k, x: pts[last][0], y: pts[last][1], ax: pts[last - 1][0], ay: pts[last - 1][1], color, minor });
  });

  // pulsing end points + direct labels (top 4 by total), nudged apart so they never overlap
  const endLayer = svgEl("g", {}, svg);
  ends.forEach((e) => {
    const g = svgEl("g", { class: "end", "data-k": e.k }, endLayer);
    if (!e.minor) paint(svgEl("circle", { cx: e.x, cy: e.y, r: 4, class: "ring" }, g), e.color, "stroke");
    paint(svgEl("circle", { cx: e.x, cy: e.y, r: e.minor ? 2 : 3 }, g), e.color);
  });
  // labels anchor on the last full day (today is partial and pulls every line towards zero)
  const labelled = order.filter((k) => k !== "other").slice(0, 4).map((k) => ({ ...ends.find((e) => e.k === k) }));
  labelled.sort((a, b) => a.ay - b.ay);
  for (let i = 0; i < labelled.length; i++) labelled[i].ly = Math.max(labelled[i].ay, i ? labelled[i - 1].ly + 30 : m.t + 6);
  for (let i = labelled.length - 1; i >= 0; i--) labelled[i].ly = Math.min(labelled[i].ly, i < labelled.length - 1 ? labelled[i + 1].ly - 30 : floor - 14);
  labelled.forEach((e) => {
    const g = svgEl("g", { class: "dlabel", "data-k": e.k }, endLayer);
    const lx = m.l + iw + 14;
    paint(svgEl("circle", { cx: e.ax, cy: e.ay, r: 2.5 }, g), e.color);
    paint(svgEl("path", { d: `M${e.ax + 3},${e.ay} C${e.ax + 30},${e.ay} ${lx - 22},${e.ly - 4} ${lx - 4},${e.ly - 4}`, fill: "none", "stroke-width": 0.8, "stroke-dasharray": "2 3", opacity: 0.7 }, g), e.color, "stroke");
    svgEl("text", { x: lx, y: e.ly - 2, class: "dl-name" }, g).textContent = topicName(e.k);
    const t = trend(e.k);
    const v = svgEl("text", { x: lx, y: e.ly + 10, class: "dl-val" }, g);
    v.textContent = `${fmt(by[e.k][days[days.length - 2]])} yesterday`;
    if (t !== null) { const s = svgEl("tspan", { class: t >= 0 ? "up" : "down", dx: 5 }, v); s.textContent = `${t >= 0 ? "▲" : "▼"}${Math.abs(t)}%`; }
  });

  // interaction: crosshair + per-topic dots, nearest line is highlighted
  const cross = svgEl("line", { y1: m.t, y2: floor, class: "cross", visibility: "hidden" }, svg);
  const dots = svgEl("g", { visibility: "hidden" }, svg);
  const dotFor = Object.fromEntries(order.map((k) => [k, paint(svgEl("circle", { r: 4, class: "hdot" }, dots), topicColor(k))]));
  const focus = (k) => { svg.classList.toggle("focus", !!k); svg.querySelectorAll("[data-k]").forEach((el) => el.classList.toggle("on", el.dataset.k === k));
    legend.querySelectorAll("[data-k]").forEach((el) => el.classList.toggle("on", el.dataset.k === k)); legend.classList.toggle("focus", !!k); };
  const hit = svgEl("rect", { x: m.l, y: m.t, width: iw, height: ih, class: "hit" }, svg);
  hit.addEventListener("mousemove", (ev) => {
    const r = svg.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
    const i = Math.max(0, Math.min(days.length - 1, Math.round(((mx - m.l) / iw) * (days.length - 1))));
    cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i)); cross.setAttribute("visibility", "visible"); dots.setAttribute("visibility", "visible");
    let near = null, best = 1e9;
    order.forEach((k) => { const y = Y(by[k][days[i]]); dotFor[k].setAttribute("cx", X(i)); dotFor[k].setAttribute("cy", y);
      if (Math.abs(y - my) < best) { best = Math.abs(y - my); near = k; } });
    focus(best < 24 ? near : null);
    const lines = present.map((k) => [k, by[k][days[i]]]).sort((a, b) => b[1] - a[1])
      .map(([k, v]) => tipRow(topicName(k), fmt(v), topicColor(k)).replace('class="row"', `class="row${k === near && best < 24 ? " hl" : ""}"`)).join("");
    showTip(ev, `<b>${days[i]}${i === days.length - 1 ? " · today so far" : ""}</b>${lines}`);
  });
  hit.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); dots.setAttribute("visibility", "hidden"); focus(null); hideTip(); });
  hit.addEventListener("click", () => { const k = svg.querySelector(".series.on")?.dataset.k; if (k && k !== "other") setFilter("category", state.category === k ? "" : k); });
  legend.querySelectorAll("[data-k]").forEach((el) => {
    el.addEventListener("mouseenter", () => focus(el.dataset.k));
    el.addEventListener("mouseleave", () => focus(null));
    el.addEventListener("click", () => { if (el.dataset.k !== "other") setFilter("category", state.category === el.dataset.k ? "" : el.dataset.k); });
  });
}

/* ---------- CVE table ---------- */
const CVE_LANES = [
  { id: "kev", label: "Exploited in the wild", sub: "On CISA's Known Exploited Vulnerabilities list: patch first", color: "var(--critical)",
    test: (r) => r.in_kev },
  { id: "crit", label: "Critical, not known exploited", sub: "CVSS 9.0 or higher", color: "var(--serious)",
    test: (r) => (r.cvss_score ?? 0) >= 9 },
  { id: "high", label: "High", sub: "CVSS 7.0 to 8.9", color: "var(--warning)", test: (r) => (r.cvss_score ?? 0) >= 7 },
  { id: "rest", label: "Medium, low or not scored yet", sub: "CVSS below 7, or NVD has not scored it", color: "var(--text-dim)", test: () => true },
];
const cveOpen = new Set();
let cveCountry = "", cveView = localStorage.getItem("cveView") || "3d", cveData = null, cveVizData = null;
const ccName = (cc) => { const m = META && META.countries && META.countries.find((c) => c.id === cc); return m ? m.name : cc; };
const subregionOf = (codes) => [...(META.subregions || []), ...(META.political_regions || [])].find((s) => s.countries.join(",") === codes);
const filterPlace = () => !state.country ? "" : subregionOf(state.country)?.name || state.country.split(",").map(ccName).join(", ");
function cveTip(r) {
  return `<b>${esc(r.cve)}</b>${r.kev_name ? `<div>${esc(r.kev_name)}</div>` : ""}` +
    (r.vendor_name ? tipRow("Vendor", `${vendorFlag(r.vendor_country)} ${esc(r.vendor_name)}${r.vendor_country && r.vendor_country !== "OSS" ? ` (${esc(r.vendor_country)})` : ""}${r.entity ? " ★ watchlist" : ""}`) : "") +
    (r.product ? tipRow("Product", esc(r.product)) : "") +
    (r.here ? tipRow(`Why in ${esc(filterPlace())}`, { news: "reported in its news or about a company based there", vendor: "vendor based there", both: "vendor based there, reported in its news" }[r.here]) : "") +
    tipRow("CVSS (NVD)", r.cvss_score != null ? `${r.cvss_score} ${esc(r.cvss_severity || "")}` : esc(r.nvd_status || "not scored")) +
    (r.in_kev ? tipRow("CISA KEV", `exploited · added ${esc(r.kev_added || "")}${r.kev_due ? ` · due ${esc(r.kev_due)}` : ""}${r.ransomware_use === "Known" ? " · used by ransomware" : ""}`, "var(--critical)") : "") +
    tipRow("In the news", `${fmt(r.mentions)} stories · ${fmt(r.countries)} countries · first ${timeAgo(r.first_seen)}`) +
    (r.description ? `<div class="muted">${esc(r.description)}${r.description.length >= 320 ? "…" : ""}</div>` : "") +
    (r.top_title ? `<div><b>Top story:</b> ${esc(r.top_title)}${r.top_outlet ? ` <span class="muted">(${esc(r.top_outlet)})</span>` : ""}</div>` : "") +
    `<div class="muted">Click to show its stories</div>`;
}
/* 3D view side list: what to patch first (exploited by news attention, then CVSS 9+), linked to the scene */
function renderPatchFirst(rows, cc, vc) {
  const side = $("#cve3d-side");
  const pick = [...rows].filter((r) => r.in_kev || (r.cvss_score ?? 0) >= 9)
    .sort((a, b) => b.in_kev - a.in_kev || (b.ransomware_use === "Known") - (a.ransomware_use === "Known") || b.mentions - a.mentions || (b.cvss_score ?? 0) - (a.cvss_score ?? 0))
    .slice(0, 8);
  const where = cc ? (cc === "?" ? "vendor not identified" : cc === "OSS" ? "open source" : `vendors based in ${(vc.find((b) => b.country === cc) || {}).name || cc}`) : "all vendors";
  const vendors = cc ? ((vc.find((b) => b.country === cc) || {}).vendors || []) : [];
  side.innerHTML = `<h3>Patch first <span class="muted">${esc(where)}</span></h3>` +
    (pick.length ? `<ol>${pick.map((r, i) => {
      const sev = (r.cvss_severity || "").toLowerCase();
      return `<li data-cve="${esc(r.cve)}" tabindex="0" style="--i:${i}">
        <div class="l1"><span class="id">${esc(r.cve)}</span>${r.cvss_score != null ? `<span class="sev sev-${esc(sev)}">${Number(r.cvss_score).toFixed(1)}</span>` : `<span class="sev na">n/a</span>`}</div>
        <div class="l2">${r.vendor_name ? `${vendorFlag(r.vendor_country)} <b>${esc(r.vendor_name)}</b>` : `<span class="muted">vendor not identified</span>`}${r.entity ? ` <span class="tag watch">★</span>` : ""}
          <span class="muted">${esc(r.product || cveBlurb(r))}</span></div>
        <div class="l3">${r.in_kev ? `<span class="tag kev">Exploited</span>` : ""}${r.ransomware_use === "Known" ? `<span class="tag rw">Ransomware</span>` : ""}${r.kev_due ? `<span class="due">due ${esc(String(r.kev_due).slice(5))}</span>` : ""}
          <span class="n">${fmt(r.mentions)} ${r.mentions === 1 ? "story" : "stories"}</span></div></li>`;
    }).join("")}</ol>` : `<div class="empty">Nothing exploited or critical here</div>`) +
    (vendors.length ? `<div class="vend"><h4>Vendors</h4>${vendors.map((x) => `<span>${esc(x.name)} <b>${x.cves}</b></span>`).join("")}</div>` : "");
  const byId = Object.fromEntries(rows.map((r) => [r.cve, r]));
  side.querySelectorAll("li[data-cve]").forEach((li) => {
    const r = byId[li.dataset.cve];
    li.addEventListener("mouseenter", () => cveVizHighlight(r.cve));
    li.addEventListener("focus", () => cveVizHighlight(r.cve));
    li.addEventListener("mouseleave", () => cveVizHighlight(null));
    li.addEventListener("blur", () => cveVizHighlight(null));
    li.addEventListener("click", () => openCve(r));
    li.addEventListener("keydown", (ev) => { if (ev.key === "Enter") openCve(r); });
  });
}
function openCve(r) { hideTip(); state.q = r.cve; syncControls(); refresh(); $("#feed").scrollIntoView({ behavior: "smooth" }); }
const vendorFlag = (cc) => cc === "OSS" ? "🌐" : (COUNTRY_FLAG[cc] || "");
const vendorLine = (r) => r.vendor_name ? `<div class="vendor" title="Vendor (from ${esc(r.vendor_via || "")})${r.vendor_country ? ` · based in ${esc(r.vendor_country === "OSS" ? "open source" : r.vendor_country)}` : ""}">
    <span class="vf">${vendorFlag(r.vendor_country)}</span><b>${esc(r.vendor_name)}</b>${r.vendor_country && r.vendor_country !== "OSS" ? `<small>${esc(r.vendor_country)}</small>` : ""}
    ${r.entity ? `<span class="tag watch" title="On your watchlist">★ ${esc(r.entity_name || r.entity)}</span>` : ""}</div>` : `<div class="vendor muted">Vendor not identified yet</div>`;
// no vendor/product yet: the top headline, unless it is just the CVE id; then NVD's description
const cveBlurb = (r) => (r.top_title && !r.top_title.trim().toUpperCase().startsWith(r.cve) ? r.top_title : r.description) || "No description yet";
function cveCard(r, maxM) {
  const sev = (r.cvss_severity || "").toLowerCase();
  const cc = (r.country_list || "").split(",").filter(Boolean);
  const flags = cc.slice(0, 6).map((c) => `<span title="${esc(c)}">${COUNTRY_FLAG[c] || esc(c)}</span>`).join("") + (cc.length > 6 ? `<span class="muted">+${cc.length - 6}</span>` : "");
  const product = r.product ? [r.vendor_name, r.product].filter(Boolean).join(" · ") : (r.kev_name || "");
  const isNew = r.first_seen && Date.now() - Date.parse(r.first_seen) < 2 * 86400e3;
  const due = r.kev_due ? `<span class="due" title="CISA deadline for US federal agencies">due ${esc(String(r.kev_due).slice(5))}</span>` : "";
  return `<article class="cve-card" data-cve="${esc(r.cve)}" tabindex="0" style="--w:${Math.max(6, (r.mentions / maxM) * 100).toFixed(0)}%">
    <div class="c1"><a href="https://nvd.nist.gov/vuln/detail/${esc(r.cve)}" target="_blank" rel="noopener" class="id">${esc(r.cve)}</a>
      ${r.cvss_score != null ? `<span class="sev sev-${esc(sev)}" title="CVSS ${esc(r.cvss_score)} (NVD)">${Number(r.cvss_score).toFixed(1)}</span>` : `<span class="sev na" title="${esc(r.nvd_status || "not looked up yet")}">n/a</span>`}</div>
    ${vendorLine(r)}
    ${product ? `<div class="prod" title="${esc(r.kev_name || product)}">${esc(product)}</div>`
      : `<div class="prod hl" title="${esc(cveBlurb(r))}">${esc(cveBlurb(r))}</div>`}
    <div class="flags-row">${r.in_kev ? `<span class="tag kev">Exploited</span>` : ""}${r.ransomware_use === "Known" ? `<span class="tag rw">Ransomware</span>` : ""}${isNew ? `<span class="tag new">New</span>` : ""}${due}</div>
    <div class="att"><span class="bar"><i></i></span><span class="n">${fmt(r.mentions)} ${r.mentions === 1 ? "story" : "stories"}</span><span class="fl">${flags}</span></div>
  </article>`;
}
async function renderCves() {
  cveData = await api("cves");
  drawCves();
}
function drawCves() {
  const data = cveData; if (!data) return;
  const { total, vendor_countries: vc = [] } = data;
  const all = data.rows;
  const box = $("#cves"), sum = $("#cve-summary"), vbox = $("#cve-vendors");
  if (cveCountry && !vc.some((b) => b.country === cveCountry)) cveCountry = "";
  vbox.innerHTML = vc.length ? `<span class="vl">Vendor based in</span>` + [{ country: "", name: "All", cves: total, exploited: data.counts.kev, vendors: [] }, ...vc].map((b) =>
    `<button class="vc${b.country === cveCountry ? " on" : ""}" data-cc="${esc(b.country)}" title="${esc(b.vendors.map((v) => `${v.name} ${v.cves}`).join(" · "))}">
      ${b.country && b.country !== "?" ? vendorFlag(b.country) + " " : ""}${esc(b.country === "?" ? "Not identified" : b.country === "OSS" ? "Open source" : b.country ? b.name : "All")}
      <span class="n">${b.cves}</span>${b.exploited ? `<span class="x" title="exploited in the wild">${b.exploited}</span>` : ""}</button>`).join("") : "";
  vbox.querySelectorAll("button.vc").forEach((b) => b.addEventListener("click", () => { cveCountry = b.dataset.cc; drawCves(); }));
  // totals for the whole range: the API sends only the most reported CVEs of each severity
  const counts = cveCountry ? vc.find((b) => b.country === cveCountry).counts : data.counts;
  const rows = cveCountry ? all.filter((r) => (r.vendor_country || "?") === cveCountry) : all;
  const is3d = cveView === "3d";
  const place = filterPlace();
  $("#cve-scope").hidden = !data.scope;
  if (data.scope) $("#cve-scope").innerHTML = `Filtered to <b>${esc(place)}</b>: ${fmt(data.scope.news)} CVE${data.scope.news === 1 ? "" : "s"} reported in its news or about its companies · ${fmt(data.scope.vendor)} in products by vendors based there`;
  $("#cve3d-wrap").hidden = !is3d || !all.length; box.hidden = is3d && all.length > 0;
  if (is3d && all.length) {
    if (cveVizData !== data) { cveVizData = data; setCveViz(all, vc, cveCountry); } else cveVizFocus(cveCountry);
    renderPatchFirst(rows, cveCountry, vc);
  }
  if (!rows.length) {
    sum.innerHTML = ""; box.hidden = false;
    box.innerHTML = `<div class="empty">${place ? `No CVEs in ${esc(place)}'s news, and none in products by vendors based there, in the last ${rangeName(state.days)}.
      <button class="ghost wide-out" id="cve-all">Show CVEs from every country</button>` : "No CVEs mentioned in this range"}</div>`;
    const b = $("#cve-all"); if (b) b.addEventListener("click", () => setFilter("country", ""));
    return;
  }
  const lanes = CVE_LANES.map((l) => ({ ...l, rows: [] }));
  for (const r of rows) lanes.find((l) => l.test(r)).rows.push(r);
  lanes.forEach((l) => l.rows.sort((a, b) => b.mentions - a.mentions || (b.cvss_score ?? 0) - (a.cvss_score ?? 0)));
  const maxM = Math.max(...rows.map((r) => r.mentions));
  const tiles = [
    [counts.kev, "exploited in the wild", "var(--critical)"],
    [counts.ransomware, "used by ransomware", "var(--critical)"],
    [counts.crit, "critical, not yet exploited", "var(--serious)"],
    [counts.new, "new in the last 48 h", "var(--accent)"],
    [CVE_LANES.reduce((sum, l) => sum + counts[l.id], 0), "CVEs in the news", "var(--text-dim)"],
  ];
  sum.innerHTML = tiles.map(([v, l, c]) => `<div class="tile" style="--c:${c}"><b>${fmt(v)}</b><span>${l}</span></div>`).join("");
  box.innerHTML = lanes.filter((l) => l.rows.length).map((l) => {
    const open = cveOpen.has(l.id), cap = 6, shown = open ? l.rows : l.rows.slice(0, cap);
    return `<div class="lane" style="--lane:${l.color}">
      <div class="lh"><b>${esc(l.label)}</b><span class="cnt">${fmt(counts[l.id])}</span><small>${esc(l.sub)}${counts[l.id] > l.rows.length ? ` · the ${l.rows.length} most reported are listed` : ""}</small>
        ${l.rows.length > cap ? `<button class="ghost more" data-lane="${l.id}">${open ? "Show fewer" : `Show ${counts[l.id] > l.rows.length ? "" : "all "}${l.rows.length}`}</button>` : ""}</div>
      <div class="cards">${shown.map((r) => cveCard(r, maxM)).join("")}</div></div>`;
  }).join("");
  const byId = Object.fromEntries(rows.map((r) => [r.cve, r]));
  box.querySelectorAll(".cve-card").forEach((el) => {
    const r = byId[el.dataset.cve];
    el.addEventListener("mousemove", (ev) => showTip(ev, cveTip(r)));
    el.addEventListener("mouseleave", hideTip);
    const go = (ev) => { if (ev.target.closest("a")) return; openCve(r); };
    el.addEventListener("click", go);
    el.addEventListener("keydown", (ev) => { if (ev.key === "Enter") go(ev); });
  });
  box.querySelectorAll("button.more").forEach((b) => b.addEventListener("click", () => {
    cveOpen.has(b.dataset.lane) ? cveOpen.delete(b.dataset.lane) : cveOpen.add(b.dataset.lane); drawCves();
  }));
}

/* ---------- source health: one strip per region (or source type), one tick per source, plus what needs fixing ---------- */
const SRC_STATES = [
  ["healthy", "Healthy", "var(--good)"], ["quiet", "OK, no stories in range", "color-mix(in srgb, var(--good) 35%, var(--surface-3))"],
  ["empty", "Empty", "var(--text-dim)"], ["backoff", "Backing off", "var(--serious)"], ["error", "Failing", "var(--critical)"],
];
const SRC_RANK = Object.fromEntries(SRC_STATES.map(([k], i) => [k, i]));
const SRC_GROUPS = {
  region: { label: "By region", order: ["APAC", "Europe", "Americas", "Middle East", "Africa", "Global"],
            name: { Global: "International" }, of: (r) => r.region },
  kind: { label: "By type", order: ["official", "research", "press", "media"],
          name: { official: "Government & CERT", research: "Research & threat intel", press: "Security & tech press", media: "National & investigative media" },
          of: (r) => (["gov", "cert"].includes(r.kind) ? "official" : ["research", "vendor", "community"].includes(r.kind) ? "research"
            : ["news", "tech"].includes(r.kind) ? "press" : "media") },
  // intelligence category (config `intel`); labels come from /api/meta
  intel: { label: "By intelligence", order: [], name: { general: "General news" }, of: (r) => r.intel || "general" },
};
let srcGroupBy = "region";
function sourceState(r) {
  if (r.next_attempt_at && new Date(r.next_attempt_at) > Date.now()) return "backoff";
  if (r.last_status === "error") return "error";
  if (r.last_status === "empty" || !r.last_status) return "empty";
  return r.recent > 0 ? "healthy" : "quiet";
}
function srcTip(ev, s) {
  const st = sourceState(s), [, label, color] = SRC_STATES[SRC_RANK[st]];
  showTip(ev, `<b>${COUNTRY_FLAG[s.country] || ""} ${esc(s.name)}</b>` +
    `${tipRow("Type", `${esc(s.kind)} · P${s.priority}`)}${s.intel ? tipRow("Intelligence", esc(SRC_GROUPS.intel.name[s.intel] || s.intel)) : ""}${tipRow("Status", esc(label), color)}` +
    `${tipRow(`Stories (${state.days}d)`, fmt(s.recent))}${tipRow("Last success", s.last_success_at ? timeAgo(s.last_success_at) : "—")}` +
    (s.last_error ? `<div class="muted">${esc(s.last_error.slice(0, 160))}</div>` : ""));
}
async function renderSources() {
  const { rows } = await api("sources");
  const on = rows.filter((r) => r.enabled);
  on.forEach((r) => { r._st = sourceState(r); });
  const counts = {}; on.forEach((r) => { counts[r._st] = (counts[r._st] || 0) + 1; });
  const bad = on.filter((r) => r._st === "error" || r._st === "backoff");
  $("#src-summary").textContent = `${filterPlace() || state.region || "All"} · ${on.length} enabled · ${bad.length} failing`;
  $("#src-legend").innerHTML = SRC_STATES.filter(([k]) => counts[k]).map(([k, l, c]) => `<span><i style="background:${c}"></i>${l} ${counts[k]}</span>`).join("");
  const box = $("#src-health"); box.innerHTML = "";
  // switch
  const seg = document.createElement("div"); seg.className = "seg sm"; seg.setAttribute("role", "group"); seg.setAttribute("aria-label", "Group sources");
  for (const [k, g] of Object.entries(SRC_GROUPS)) {
    const b = document.createElement("button"); b.textContent = g.label; if (k === srcGroupBy) b.className = "on";
    b.addEventListener("click", () => { srcGroupBy = k; renderSources(); }); seg.appendChild(b);
  }
  box.appendChild(seg);
  // strips
  const G = SRC_GROUPS[srcGroupBy], groups = {};
  on.forEach((r) => (groups[G.of(r)] ||= []).push(r));
  const keys = [...G.order.filter((k) => groups[k]), ...Object.keys(groups).filter((k) => !G.order.includes(k))];
  const list = document.createElement("div"); list.className = "src-rows"; box.appendChild(list);
  keys.forEach((k, gi) => {
    const g = groups[k].sort((a, b) => SRC_RANK[a._st] - SRC_RANK[b._st] || a.priority - b.priority || b.recent - a.recent);
    const ok = g.filter((r) => r._st === "healthy" || r._st === "quiet").length, fail = g.filter((r) => SRC_RANK[r._st] >= 3).length;
    const pct = Math.round((ok / g.length) * 100), stories = g.reduce((n, r) => n + (r.recent || 0), 0);
    const row = document.createElement("div"); row.className = "src-row"; row.style.setProperty("--i", gi);
    row.innerHTML = `<div class="nm">${esc(G.name[k] || k)}<small>${fmt(g.length)} sources · ${fmt(stories)} stories</small></div>
      <div class="strip" role="img" aria-label="${esc(G.name[k] || k)}: ${ok} of ${g.length} working${fail ? `, ${fail} failing` : ""}"></div>
      <div class="pc"><b>${pct}%</b><small>${fail ? `<em>${fail} failing</em>` : "none failing"}</small></div>`;
    const strip = row.querySelector(".strip"); if (g.length > 90) strip.classList.add("dense");
    g.forEach((s, i) => {
      const t = document.createElement("i"); t.style.background = SRC_STATES[SRC_RANK[s._st]][2]; t.style.setProperty("--d", `${Math.min(i, 160) * 4}ms`);
      t.addEventListener("mousemove", (ev) => srcTip(ev, s)); t.addEventListener("mouseleave", hideTip);
      strip.appendChild(t);
    });
    list.appendChild(row);
  });
  // what needs fixing
  const fix = document.createElement("div"); fix.className = "src-fix";
  if (!bad.length) fix.innerHTML = `<div class="ok">✓ Every enabled source answered on its last run</div>`;
  else {
    bad.sort((a, b) => (b.consecutive_failures || 0) - (a.consecutive_failures || 0) || a.priority - b.priority);
    fix.innerHTML = `<h3>Needs attention <span class="muted">${bad.length}</span></h3><ul>` + bad.slice(0, 6).map((s) => {
      const [, label, color] = SRC_STATES[SRC_RANK[s._st]];
      return `<li><i style="background:${color}" aria-hidden="true"></i><span class="n">${COUNTRY_FLAG[s.country] || ""} ${esc(s.name)}</span>
        <span class="e">${esc(label)} · ${esc((s.last_error || "no response").slice(0, 70))}</span>
        <span class="t">${s.consecutive_failures ? `${s.consecutive_failures}× · ` : ""}last ok ${s.last_success_at ? timeAgo(s.last_success_at) : "never"}</span></li>`;
    }).join("") + `</ul>` + (bad.length > 6 ? `<div class="muted more">+${bad.length - 6} more</div>` : "");
  }
  box.appendChild(fix);
}

/* ---------- keywords ---------- */
async function renderKeywords() {
  const { rows } = await api("keywords");
  const box = $("#keywords");
  $("#keywords-hint").textContent = rows.some((r) => r.prev !== null) ? "vs the previous period · click to search" : "click to search";
  if (!rows.length) { box.innerHTML = `<div class="empty">No keywords yet</div>`; return; }
  box.innerHTML = rows.map((r) => {
    const d = r.n - r.prev;
    const trend = r.prev === null ? "" : r.prev === 0 ? `<span class="up">new</span>` : d > 0 ? `<span class="up">▲${d}</span>` : d < 0 ? `<span class="down">▼${-d}</span>` : "";
    return `<span class="chip" data-k="${esc(r.keyword)}">${esc(r.keyword)} <span class="n">${r.n}</span>${trend}</span>`;
  }).join("");
  box.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => { state.q = c.dataset.k; syncControls(); refresh(); }));
}

/* ---------- watchlist incidents: one card per company incident, confidence + sources in trust order ---------- */
const WATCH_LEVEL = { filing: "✓✓", official: "✓✓", confirmed: "✓", corroborated: "≈", claimed: "?", reported: "·" };
const LANG_NAME = new Intl.DisplayNames(["en"], { type: "language" });
const when = (t) => new Date(t).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Taipei" }) + " Taipei";
const plural = (n, w) => `<b>${fmt(n)}</b> ${w}${n === 1 ? "" : "s"}`;
const trLink = (text, lang) => `<a class="tr" href="https://translate.google.com/?sl=${lang === "zh-Hant" ? "zh-TW" : lang === "zh-Hans" ? "zh-CN" : "auto"}&tl=en&text=${encodeURIComponent(text)}" target="_blank" rel="noopener">Translate</a>`;
let watchView = localStorage.getItem("watchView") || "3d", watchData = null, watchVizData = null, watchSel = 0;
const INC_LANES = 12;  // the 3D view draws this many incidents; the Cards view lists them all
async function renderWatch() {
  watchData = await api("watch");
  drawWatch();
}
function drawWatch() {
  const d = watchData; if (!d) return;
  const box = $("#watch"), wrap = $("#inc3d-wrap");
  const place = filterPlace() || (state.region ? state.region : "");
  const total = d.total ?? d.incidents.length, is3dView = watchView === "3d";
  const prof = $("#co-profile");
  prof.hidden = !d.company;
  if (d.company) {
    const e = d.company.entity;
    prof.innerHTML = `${COUNTRY_FLAG[e.country] || ""} <b>${esc(e.name)}</b>${e.ticker ? ` <small>${esc(e.ticker)}</small>` : ""}` +
      `${e.sector ? ` · ${esc(e.sector)}` : ""} · ${plural(d.incidents.length ? 1 + (d.incidents[0].others || []).length : 0, "incident")} · ` +
      `${plural(d.company.cves, "CVE")} (${fmt(d.company.product_cves)} in its products, the rest named in its reports)` +
      `${d.company.exploited ? ` · <b>${d.company.exploited}</b> exploited` : ""} in the last ${rangeName(d.days)}` +
      ` · <a href="#cve-panel">CVEs below ↓</a>`;
  }
  const shown = is3dView ? Math.min(total, INC_LANES) : d.incidents.length;
  $("#watch-hint").textContent = `${d.watched} companies watched (config/watchlist.toml) · last ${rangeName(d.days)}` +
    (state.region === "Global" && !state.country ? " · international sources" : place ? ` · companies based in ${place}` : " · reports grouped per incident, sources in trust order") +
    (state.q ? ` · matching “${state.q}”` : "") +
    (total > shown ? ` · showing ${shown} of ${total} companies${is3dView ? ": Cards lists " + (total > d.incidents.length ? d.incidents.length : "all") : ""}` : "") +
    " · biggest first (verified, then outlets)";
  // incidents at companies elsewhere that this country's news covered: one line, not a lane/card of their own
  const cov = d.covered || [], covBox = $("#watch-covered");
  covBox.hidden = !cov.length;
  covBox.innerHTML = cov.length ? `<span class="cl">${state.region === "Global" && !state.country ? "Reported by international sources" : `Also in ${esc(place)}'s news`}:</span>` + cov.map((c) =>
    `<a href="#" data-q="${esc(c.alias)}" title="${esc(c.outlets.join(", "))} · click to list these reports">${COUNTRY_FLAG[c.entity.country] || ""} ${esc(c.entity.name)}
      <small>${fmt(c.local_reports)} of ${fmt(c.reports)} report${c.reports === 1 ? "" : "s"}</small></a>`).join("") : "";
  covBox.querySelectorAll("a[data-q]").forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault(); state.q = a.dataset.q; syncControls(); refresh(); $("#feed").scrollIntoView({ behavior: "smooth" });
  }));
  const is3d = watchView === "3d" && d.incidents.length > 0;
  wrap.hidden = !is3d; box.hidden = is3d;
  if (!d.incidents.length) {
    box.innerHTML = state.region === "Global" && !state.country
      ? `<div class="empty">International sources report on companies from every region: the companies they covered are listed above.<br><small>Pick a region or country to see the incidents at companies based there.</small></div>`
      : `<div class="empty">No incidents at watched companies${place ? ` based in ${esc(place)}` : ""} in the last ${rangeName(d.days)}` +
      (place && !d.watched_here ? `<br><small>The watchlist has no companies based in ${esc(place)} yet: add them to config/watchlist.toml</small>` : "") + `</div>`;
    return;
  }
  if (is3d) {
    if (watchVizData !== d) { watchVizData = d; watchSel = 0; setIncViz(d.incidents.slice(0, INC_LANES), 0); }
    showIncident(watchSel);
    return;
  }
  box.innerHTML = d.incidents.map((i, n) => incidentCard(i, n)).join("");
  bindIncidentLinks(box);
}
function showIncident(n) {
  const d = watchData; if (!d || !d.incidents[n]) return;
  watchSel = n; incSelect(n);
  const side = $("#inc3d-side");
  side.innerHTML = incidentCard(d.incidents[n], 0);
  bindIncidentLinks(side);
}
function bindIncidentLinks(root) {
  root.querySelectorAll("a.all").forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault(); state.q = a.dataset.q; state.sort = "score"; syncControls(); refresh();
    $("#feed").scrollIntoView({ behavior: "smooth" });
  }));
}
function incidentCard(i, n) {
  {
    const t0 = Date.parse(i.first_seen), t1 = Math.max(Date.parse(i.last_seen), t0 + 3600e3);
    const dots = i.timeline.map((p) => `<i class="t${p.tier}" style="left:${(((Date.parse(p.t) - t0) / (t1 - t0)) * 100).toFixed(1)}%"></i>`).join("");
    const tiers = i.tiers.map((t) => `<div class="tier"><span class="tl">${esc(t.label)}</span><span class="ts">${t.sources.map((x) =>
      `<a ${href(x.url)} target="_blank" rel="noopener" lang="${esc(x.language)}" title="${esc(x.title)}${x.title_en ? ` (${esc(x.title_en)})` : ""}">${x.filing ? "📄 " : ""}${esc(x.outlet)}</a>`).join("")}${t.more ? `<span class="muted">+${t.more}</span>` : ""}</span></div>`).join("");
    const filing = i.tiers[0] && i.tiers[0].sources.find((x) => x.filing);
    const langs = i.languages.map((l) => { try { return LANG_NAME.of(l); } catch { return l; } });
    const alias = i.entity.aliases[0];
    return `<article class="incident lv-${esc(i.level)}" style="--i:${n}">
      <div class="top"><span class="co">${COUNTRY_FLAG[i.entity.country] || ""} ${esc(i.entity.name)}${i.entity.ticker ? ` <small>${esc(i.entity.ticker)}</small>` : ""}${i.entity.unwatched ? ` <small title="Not on the watchlist: shown because the company filed an incident">filing</small>` : ""}${i.entity.subregion || (i.entity.political_regions || []).length ? ` <small class="muted" title="${esc((i.entity.political_regions || []).join(" · "))}">${esc(i.entity.subregion || (i.entity.political_regions || []).join(" · "))}</small>` : ""}${(i.operates_in || []).length ? ` <small class="muted" title="Based in ${esc(ccName(i.entity.country))}; shown because it also operates here">operates in ${esc(i.operates_in.map(ccName).join(", "))}</small>` : ""}${i.entity.sanctions ? ` <span class="badge sanctions" title="Based in a country under broad US/EU sanctions programmes: screen before any business use">⚖ Sanctions screening</span>` : ""}</span>
        <span class="conf" title="How sure we are that this happened">${WATCH_LEVEL[i.level]} ${esc(i.confidence)}</span></div>
      <h3><a ${href(i.headline_url)} target="_blank" rel="noopener" lang="${esc(i.headline_language)}">${esc(i.headline)}</a> <span class="muted">${esc(i.headline_outlet)}</span>
        ${i.headline_language !== "en" ? trLink(i.headline, i.headline_language) : ""}</h3>
      ${filing && filing.url !== i.headline_url ? `<p class="filing">📄 <a ${href(filing.url)} target="_blank" rel="noopener" lang="${esc(filing.language)}">${esc(filing.title)}</a>
        ${filing.language !== "en" ? `· ${trLink(filing.title, filing.language)}` : ""}</p>` : ""}
      <div class="stats">${plural(i.reports, "report")} · ${plural(i.outlets, "outlet")} · ${plural(i.languages.length, "language")} · ${plural(i.countries, "country").replace("countrys", "countries")}
        <span class="muted" title="${esc(langs.join(", "))}">· first: ${esc(i.first_outlet)}, ${when(i.first_seen)} · latest ${timeAgo(i.last_seen)}</span></div>
      <div class="spread" role="img" aria-label="Reports over time, coloured by source tier">${dots}</div>
      ${i.others && i.others.length ? `<p class="earlier"><span class="tl">Other incidents</span> ${i.others.slice(0, 4).map((e) =>
        `<a ${href(e.headline_url)} target="_blank" rel="noopener" title="${esc(e.headline)}">${new Date(e.first_seen).toLocaleDateString("en-GB", { day: "numeric", month: "short" })} · ${plural(e.reports, "report")}</a>`).join("")}${i.others.length > 4 ? `<span class="muted">+${i.others.length - 4}</span>` : ""}</p>` : ""}
      <div class="tiers">${tiers}</div>
      ${i.actors && i.actors.length ? `<div class="inc-actors" title="Ransomware groups named in its reports: a claim or attribution, not proof">🏴 ${i.actors.map((a) =>
        `<button type="button" data-actor="${esc(a.id)}">${esc(a.name)}</button>`).join("")}</div>` : ""}
      ${i.cves && i.cves.length ? `<div class="inc-cves"><span class="tl">CVEs</span><span class="ts">${i.cves.map(cveBadge).join("")}</span></div>` : ""}
      <div class="foot"><span class="tags">${i.topics.slice(0, 4).map((t) => `<span class="badge" style="border-color:${topicColor(t)}">${esc(CAT_LABEL[t] || t)}</span>`).join("")}
        <span class="sev sev-${esc(i.severity)}">${esc(i.severity)}</span></span>
        <a href="#" class="all" data-q="${esc(alias)}">All ${fmt(i.reports)} reports →</a></div>
    </article>`;
  }
}

/* CVE badge used in the feed and on incident cards: id, CVSS, exploited, vendor + home country */
function cveBadge(d) {
  const sev = d.kev ? "critical" : d.severity || "";
  const tip = [d.cvss != null ? `CVSS ${d.cvss}` : "not scored yet", d.kev ? "exploited in the wild (CISA KEV)" : "",
    d.ransomware ? "used by ransomware" : "", d.vendor ? `vendor ${d.vendor}${d.vendor_country ? ` (${d.vendor_country === "OSS" ? "open source" : d.vendor_country})` : ""}` : "",
    d.product ? `product ${d.product}` : "", d.in_reports === false ? "in this company's products (not named in these reports)" : ""].filter(Boolean).join(" · ");
  return `<a class="cvb sev-b-${esc(sev)}" href="https://nvd.nist.gov/vuln/detail/${esc(d.cve)}" target="_blank" rel="noopener" title="${esc(tip)}">
    <span class="id">${esc(d.cve)}</span>${d.cvss != null ? `<span class="sc">${Number(d.cvss).toFixed(1)}</span>` : ""}${d.kev ? `<span class="kx">KEV</span>` : ""}
    ${d.vendor ? `<span class="vd">${vendorFlag(d.vendor_country)} ${esc(d.vendor)}</span>` : ""}</a>`;
}

/* ---------- activity feed ---------- */
function storyHtml(a) {
  const translate = a.language !== "en"
    ? `<a href="https://translate.google.com/translate?sl=auto&tl=en&u=${encodeURIComponent(a.url)}" target="_blank" rel="noopener">Translate</a>` : "";
  const cats = a.categories.map((c) => `<span class="badge" style="border-color:${topicColor(c)}">${esc(CAT_LABEL[c] || c)}</span>`).join("");
  const info = Object.fromEntries((a.cve_info || []).map((d) => [d.cve, d]));
  const cves = a.cves.map((c) => cveBadge(info[c] || { cve: c })).join("");
  return `<article class="story s-${esc(a.severity)}">
    <div class="meta">
      <span title="${esc(a.published_at)}">${timeAgo(a.published_at)}</span>
      <span class="sev sev-${esc(a.severity)}" title="Severity (score ${a.score})">${esc(a.severity)}</span>
      <span class="badge cc">${COUNTRY_FLAG[a.country] || ""} ${esc(a.country)}</span>
      <span class="badge ${esc(a.kind)}">${esc(a.kind)}</span>
      <span>${esc(a.publisher || a.source_name)}</span>
      ${a.via_company ? `<span class="badge via" title="Listed here because it is about a company based in ${esc(filterPlace() || state.region || "the filtered place")}">about ${esc(a.via_company)}</span>` : ""}
      ${a.copies > 1 ? `<span title="Same headline from other sources">+${a.copies - 1} similar</span>` : ""}
      <span class="actions"><a href="#" data-detail="${a.id}">Details</a>${translate}</span>
    </div>
    <h3><a ${href(a.url)} target="_blank" rel="noopener" lang="${esc(a.language)}">${esc(a.title)}</a></h3>
    ${a.title_en ? `<p><b>EN:</b> ${esc(a.title_en)}</p>` : a.summary ? `<p lang="${esc(a.language)}">${esc(a.summary)}</p>` : ""}
    <div class="tags">${cats}${cves}</div>
  </article>`;
}
let feedRequest = 0;
async function renderFeed(append = false) {
  const request = ++feedRequest;  // only the latest request may draw: a sort or filter change can overtake an append
  if (!append) state.offset = 0;
  const data = await api("articles", { limit: 25, offset: state.offset, ...(state.sort ? { sort: state.sort } : {}) });
  if (request !== feedRequest) return;
  const box = $("#feed");
  const html = data.items.map(storyHtml).join("");
  box.innerHTML = append ? box.innerHTML + html : html || `<div class="empty">No stories match these filters</div>`;
  $("#feed-count").textContent = `(${fmt(data.total)})`;
  state.offset += data.items.length;
  $("#more").hidden = state.offset >= data.total;
}
/* One page per click: the button is off until the page it asked for has arrived. */
async function loadMore() {
  const more = $("#more");
  if (more.disabled) return;
  more.disabled = true;
  try { await renderFeed(true); more.textContent = "Load more"; }
  catch (e) { if (e !== STALE) { console.error(e); more.textContent = "Could not load more. Try again"; } }
  finally { more.disabled = false; }
}

/* ---------- story details ---------- */
async function openDetail(id) {
  const d = await getJSON(`/api/article/${id}`);
  const a = d.article;
  const cves = d.cves.map((c) => `<tr><td><a href="https://nvd.nist.gov/vuln/detail/${esc(c.cve)}" target="_blank" rel="noopener">${esc(c.cve)}</a></td>
    <td class="num">${c.cvss_score != null ? `<span class="sev sev-${esc((c.severity || "").toLowerCase())}">${c.cvss_score}</span>` : "—"}</td>
    <td>${c.in_kev ? `<span class="badge kev">KEV${c.due_date ? ` · due ${esc(c.due_date)}` : ""}</span>` : ""}</td>
    <td class="muted">${esc((c.description || c.nvd_status || "").slice(0, 220))}</td></tr>`).join("");
  const related = d.related.map((r) => `<li><a ${href(r.url)} target="_blank" rel="noopener">${esc(r.title)}</a>
    <span class="muted">${COUNTRY_FLAG[r.country] || ""} ${esc(r.publisher || "")} · ${timeAgo(r.published_at)}</span></li>`).join("");
  $("#detail-body").innerHTML = `
    <div class="meta"><span class="sev sev-${esc(a.severity)}">${esc(a.severity)}</span>
      <span>${COUNTRY_FLAG[a.country] || ""} ${esc(a.publisher || a.source_name)}</span><span>${esc(a.published_at.slice(0, 16).replace("T", " "))} UTC</span>
      <span>score ${a.score}</span></div>
    <h3 lang="${esc(a.language)}"><a ${href(a.url)} target="_blank" rel="noopener">${esc(a.title)}</a></h3>
    ${a.summary ? `<p lang="${esc(a.language)}">${esc(a.summary)}</p>` : ""}
    <div class="tags">${a.categories.map((c) => `<span class="badge" style="border-color:${topicColor(c)}">${esc(CAT_LABEL[c] || c)}</span>`).join("")}
      ${a.keywords.map((k) => `<span class="badge muted">${esc(k)}</span>`).join("")}</div>
    ${cves ? `<h4>CVEs</h4><table><thead><tr><th>CVE</th><th class="num">CVSS</th><th></th><th>NVD description</th></tr></thead><tbody>${cves}</tbody></table>` : ""}
    ${related ? `<h4>Same story elsewhere</h4><ul class="related">${related}</ul>` : ""}`;
  $("#detail").showModal();
}

/* ---------- ransomware groups ---------- */
let grpView = localStorage.getItem("grpView") || "3d", grpData = null;
async function renderGroups() {
  const d = grpData = await api("actors");
  const k = d.incidents || {};
  $("#groups-kpi").innerHTML =
    `<div class="k ok" title="Ransomware incidents at watched companies confirmed by a filing, an official source or the company"><b>${fmt(k.confirmed)}</b>confirmed ransomware incidents</div>` +
    `<div class="k claim" title="Watched companies whose only evidence is a group's claim"><b>${fmt(k.claimed)}</b>claimed only (watched companies)</div>` +
    `<div class="k" title="Press reports of a ransomware attack without confirmation"><b>${fmt(k.reported)}</b>reported, not confirmed</div>` +
    `<div class="k claim" title="Victims posted on ransomware leak sites (ransomware.live); unverified"><b>${fmt(d.claims)}</b>leak-site claims (unverified)</div>` +
    `<div class="k" title="News reports naming a tracked group"><b>${fmt(d.news)}</b>news reports naming a group</div>`;
  const max = Math.max(1, ...d.groups.map((g) => g.claims));
  $("#groups").innerHTML = d.groups.length ? d.groups.slice(0, 25).map((g) => {
    const cc = Object.entries(g.countries);
    return `<div class="grp${g.id === state.actor ? " on" : ""}">
      <button type="button" class="nm" data-actor="${esc(g.id)}" title="${esc(g.note)}">🏴 ${esc(g.name)}</button>
      <div><div class="bar" style="width:${(100 * g.claims / max).toFixed(1)}%"></div>
        <span class="cnt">${fmt(g.claims)} claim${g.claims === 1 ? "" : "s"} · ${fmt(g.news)} news</span></div>
      <div class="cc" title="${esc(cc.map(([c, n]) => `${ccName(c)} ${n}`).join(", "))}">${cc.slice(0, 7).map(([c, n]) => `${COUNTRY_FLAG[c] || c}<small>${n}</small>`).join(" ") || '<span class="muted">—</span>'}</div>
      <div class="vic">${g.victims.slice(0, 3).map((v) => `${COUNTRY_FLAG[v.country] || ""} <a ${href(v.url)} target="_blank" rel="noopener" title="${esc(when(v.published_at))}">${esc(v.name)}</a>`).join(" · ")}</div>
    </div>`;
  }).join("") : `<p class="muted">No ransomware group named in this range${filterPlace() ? ` for ${esc(filterPlace())}` : ""}.</p>`;
  drawGroupsView();
  $("#groups-unlisted").hidden = !d.unlisted.length;
  $("#groups-unlisted").textContent = d.unlisted.length ? `Groups with claims that are not tracked yet: ${d.unlisted.map((u) => `${u.name} ${u.claims}`).join(" · ")}` : "";
}

function drawGroupsView() {
  const d = grpData; if (!d) return;
  const is3d = grpView === "3d" && d.groups.length > 0;
  $("#grp3d-wrap").hidden = !is3d; $("#groups").hidden = is3d && d.groups.length > 0;
  if (is3d) setGrpViz(d, state.actor);
}
function grpTip(it) {
  if (it.type === "group") {
    const cc = Object.entries(it.countries);
    return `<b>🏴 ${esc(it.name)}</b>${it.note ? `<div class="muted">${esc(it.note)}</div>` : ""}` +
      tipRow("Leak-site claims", `${fmt(it.claims)} (unverified)`, "var(--serious)") + tipRow("News reports", fmt(it.news), "var(--accent)") +
      (cc.length ? tipRow("Victims in", cc.slice(0, 8).map(([c, n]) => `${COUNTRY_FLAG[c] || c} ${n}`).join(" ")) : "") +
      (it.victims.length ? `<div style="margin-top:4px">${it.victims.slice(0, 4).map((v) => `${COUNTRY_FLAG[v.country] || ""} ${esc(v.name)}`).join("<br>")}</div>` : "") +
      `<div class="muted">Click to follow this group</div>`;
  }
  const by = grpViz.links.filter((l) => l.p === it).sort((a, b) => b.n - a.n);
  return `<b>${COUNTRY_FLAG[it.cc] || ""} ${esc(it.name)}</b>` + tipRow("Leak-site claims", fmt(it.n), "var(--serious)") +
    tipRow("Region", esc(it.region)) + `<div style="margin-top:4px">${by.slice(0, 6).map((l) => `🏴 ${esc(l.g.name)} ${l.n}`).join("<br>")}</div>` +
    `<div class="muted">Click to filter to ${esc(it.name)}</div>`;
}

/* ---------- company filter ---------- */
let COMPANIES = [], COMPANY_BY_ID = {};
const COMPANY_KEY = new Map();
const coKey = (s) => (s || "").normalize("NFKC").trim().toLowerCase();
async function loadCompanies() {
  try {
    COMPANIES = (await getJSON(`/api/companies?days=${state.days}`)).companies;
  } catch (e) { console.error(e); return; }
  COMPANY_BY_ID = Object.fromEntries(COMPANIES.map((c) => [c.id, c]));
  for (const c of COMPANIES) for (const k of [c.id, c.name, c.ticker, ...c.aliases]) if (k && !COMPANY_KEY.has(coKey(k))) COMPANY_KEY.set(coKey(k), c.id);
  // companies with CVEs in the range first, so the list suggests the ones there is something to see for
  const sorted = [...COMPANIES].sort((a, b) => (b.cves > 0) - (a.cves > 0) || a.name.localeCompare(b.name));
  $("#companies").innerHTML = sorted.map((c) => `<option value="${esc(c.name)}">${esc([COUNTRY_FLAG[c.country] || c.country, c.sector,
    c.ticker, c.aliases.slice(0, 2).join(" / "), c.cves ? `${c.cves} CVE${c.cves === 1 ? "" : "s"}` : ""].filter(Boolean).join(" · "))}</option>`).join("");
  syncControls();
}
/* a typed name, alias (any script) or ticker → watchlist id */
function companyFor(text) {
  const k = coKey(text);
  if (!k) return "";
  if (COMPANY_KEY.has(k)) return COMPANY_KEY.get(k);
  const hits = COMPANIES.filter((c) => [c.name, ...c.aliases].some((a) => coKey(a).startsWith(k)));
  return hits.length === 1 ? hits[0].id : "";
}

/* ---------- controls ---------- */
function setFilter(key, value) { state[key] = value; syncControls(); refresh(); }
function syncControls() {
  $("#f-country").value = state.country; $("#f-category").value = META.categories.some((c) => c.id === state.category) ? state.category : "";
  $("#f-kind").value = state.kind; $("#f-intel").value = state.intel; $("#f-priority").value = state.priority;
  $("#f-severity").value = state.severity; $("#f-q").value = state.q;
  const co = COMPANY_BY_ID[state.company];
  if (document.activeElement !== $("#f-company")) $("#f-company").value = co ? co.name : "";
  $("#f-company").classList.toggle("on", !!co);
  $("#f-actor").value = state.actor; $("#f-actor").classList.toggle("on", !!state.actor);
  document.querySelectorAll("#range button").forEach((b) => b.classList.toggle("on", +b.dataset.days === state.days));
  document.querySelectorAll("#regions button").forEach((b) => b.classList.toggle("on", b.dataset.region === state.region));
  document.querySelectorAll("#sort button").forEach((b) => b.classList.toggle("on", b.dataset.sort === state.sort));
  const url = new URLSearchParams(Object.entries(state).filter(([k, v]) => v && k !== "offset"));
  history.replaceState(null, "", url.toString() ? `?${url}` : location.pathname);
}
/* every panel the search box filters shows the search term, so a filtered chart is not mistaken for the whole picture */
function markSearch() {
  document.querySelectorAll(".panel h2.eyebrow").forEach((h) => {
    const panel = h.closest(".panel");
    if (panel.querySelector("#src-health")) return;  // source health lists every source whatever the search
    let chip = h.parentElement.querySelector(":scope > .qchip:not(.co):not(.ga)");
    if (!state.q) { chip?.remove(); return; }
    if (!chip) {
      chip = document.createElement("button");
      chip.type = "button"; chip.className = "qchip";
      chip.addEventListener("click", () => { state.q = ""; syncControls(); refresh(); });
      h.after(chip);
    }
    chip.title = `Filtered by the search "${state.q}" · click to clear`;
    chip.innerHTML = `<span aria-hidden="true">⌕</span> ${esc(state.q)} <span aria-hidden="true">×</span>`;
  });
  // the Company filter: the same reminder on every panel it narrows
  const co = COMPANY_BY_ID[state.company];
  document.querySelectorAll(".panel h2.eyebrow").forEach((h) => {
    const panel = h.closest(".panel");
    if (panel.querySelector("#src-health")) return;
    let chip = h.parentElement.querySelector(":scope > .qchip.co");
    if (!co) { chip?.remove(); return; }
    if (!chip) {
      chip = document.createElement("button");
      chip.type = "button"; chip.className = "qchip co";
      chip.addEventListener("click", () => setFilter("company", ""));
      h.after(chip);
    }
    chip.title = `Filtered to ${co.name}: its reports, incidents and the CVEs in its products · click to clear`;
    chip.innerHTML = `<span aria-hidden="true">🏢</span> ${esc(co.name)} <span aria-hidden="true">×</span>`;
  });
  const ga = (META.actors || []).find((a) => a.id === state.actor);
  document.querySelectorAll(".panel h2.eyebrow").forEach((h) => {
    if (h.closest(".panel").querySelector("#src-health")) return;
    let chip = h.parentElement.querySelector(":scope > .qchip.ga");
    if (!ga) { chip?.remove(); return; }
    if (!chip) {
      chip = document.createElement("button");
      chip.type = "button"; chip.className = "qchip ga";
      chip.addEventListener("click", () => setFilter("actor", ""));
      h.after(chip);
    }
    chip.title = `Filtered to reports naming the ${ga.name} ransomware group · click to clear`;
    chip.innerHTML = `<span aria-hidden="true">🏴</span> ${esc(ga.name)} <span aria-hidden="true">×</span>`;
  });
}

/* What each request fills. A section that failed to load is hidden: its old content belongs to the previous filters. */
const SECTIONS = [[renderKpis, "#kpis"], [renderWatch, "#watch"], [renderHero, ".hero"], [renderStream, "#stream"],
  [renderSpectrum, "#spectrum"], [renderFlow, "#flow"], [renderWaves, "#waves"], [renderCves, "#cve-panel"],
  [renderGroups, "#groups-panel"], [renderSources, "#src-health"], [renderKeywords, "#keywords"], [renderFeed, "#feed"]];
function showLoadError(text) {
  $("#load-error").hidden = !text;
  $("#load-error span").textContent = text;
}
async function refresh() {
  const gen = ++GEN;
  markSearch();
  const results = await Promise.allSettled(SECTIONS.map(([render]) => render()));
  if (gen !== GEN) return;  // a newer refresh draws the page
  let failed = 0;
  results.forEach((r, i) => {
    const bad = r.status === "rejected" && r.reason !== STALE;
    if (bad) { failed++; console.error(r.reason); }
    const el = $(SECTIONS[i][1]);
    (el.closest(".panel") || el).classList.toggle("load-failed", bad);
  });
  showLoadError(!failed ? "" : failed === SECTIONS.length ? "Could not load the dashboard data."
    : `Could not load ${failed} of ${SECTIONS.length} sections.`);
}

async function init() {
  const saved = localStorage.getItem("cno-theme");
  if (saved) document.documentElement.dataset.theme = saved;
  // time range: the one last picked in this browser, unless the link names one (?days=90)
  const savedDays = +localStorage.getItem("thoth-days");
  if (RANGES.includes(savedDays)) state.days = savedDays;
  for (const [k, v] of new URLSearchParams(location.search)) if (k in state) state[k] = k === "days" ? +v : v;

  META = await getJSON("/api/meta");
  META.categories.forEach((c) => { CAT_LABEL[c.id] = c.label; });
  (META.intel || []).forEach((x) => { SRC_GROUPS.intel.name[x.id] = x.label; SRC_GROUPS.intel.order.push(x.id); });
  SRC_GROUPS.intel.order.push("general");
  $("#f-intel").insertAdjacentHTML("beforeend", (META.intel || []).map((x) => `<option value="${esc(x.id)}">${esc(x.label)}</option>`).join(""));
  $("#f-country").insertAdjacentHTML("beforeend",
    ((META.subregions || []).length ? `<optgroup label="Subregions">${META.subregions.map((r) =>
      `<option value="${esc(r.countries.join(","))}" title="${esc(r.countries.map(ccName).join(", "))}">${esc(r.name)} (${r.countries.length})</option>`).join("")}</optgroup>` : "") +
    ((META.political_regions || []).length ? `<optgroup label="Political blocs">${META.political_regions.map((r) =>
      `<option value="${esc(r.countries.join(","))}" title="${esc(r.countries.map(ccName).join(", "))}">${esc(r.name)} (${r.countries.length})</option>`).join("")}</optgroup>` : "") +
    `<optgroup label="Countries">${META.countries.map((c) => `<option value="${esc(c.id)}">${COUNTRY_FLAG[c.id] || ""} ${esc(c.name)}</option>`).join("")}</optgroup>`);
  $("#f-category").insertAdjacentHTML("beforeend", META.categories.map((c) => `<option value="${esc(c.id)}">${esc(c.label)}</option>`).join(""));
  $("#f-actor").insertAdjacentHTML("beforeend", [...(META.actors || [])].sort((a, b) => a.name.localeCompare(b.name))
    .map((a) => `<option value="${esc(a.id)}">🏴 ${esc(a.name)}</option>`).join(""));
  await loadCompanies();
  await initGlobe();
  initTerrain();
  initIncViz({
    hover: (ev, p, inc) => showTip(ev, `<b>${esc(p.outlet)}</b> ${p.filing ? "📄 filing" : ""}<div>${esc(p.title)}</div>` +
      tipRow("Incident", `${COUNTRY_FLAG[inc.entity.country] || ""} ${esc(inc.entity.name)}`) +
      tipRow("Source", esc(["Official / filing", "Security press & research", "Tech & investigative media", "National media"][p.tier] || ""), `var(--series-${p.tier + 1})`) +
      tipRow("Published", `${when(p.t)} · ${timeAgo(p.t)}`) + tipRow("From", `${COUNTRY_FLAG[p.cc] || ""} ${esc(p.cc || "")} · ${esc(p.lang || "")}`) +
      `<div class="muted">Click to open the report</div>`),
    laneHover: (ev, inc) => showTip(ev, `<b>${COUNTRY_FLAG[inc.entity.country] || ""} ${esc(inc.entity.name)}</b><div>${esc(inc.headline)}</div>` +
      tipRow("Confidence", esc(inc.confidence)) + tipRow("Spread", `${fmt(inc.reports)} reports · ${fmt(inc.outlets)} outlets · ${inc.languages.length} languages`) +
      `<div class="muted">Click to show the incident</div>`),
    leave: hideTip,
    open: (p) => { hideTip(); if (isWeb(p.url)) window.open(p.url, "_blank", "noopener"); },
    select: (n) => showIncident(n),
  });
  document.querySelectorAll("#watch-view button").forEach((b) => {
    b.classList.toggle("on", b.dataset.view === watchView);
    b.addEventListener("click", () => {
      watchView = b.dataset.view; localStorage.setItem("watchView", watchView);
      document.querySelectorAll("#watch-view button").forEach((x) => x.classList.toggle("on", x === b)); drawWatch();
    });
  });
  $("#inc-replay").addEventListener("click", incReplay);
  initGrpViz({ hover: (ev, it) => showTip(ev, grpTip(it)), leave: hideTip,
    open: (it) => { hideTip(); if (it.type === "group") setFilter("actor", state.actor === it.id ? "" : it.id); else setFilter("country", state.country === it.cc ? "" : it.cc); } });
  document.querySelectorAll("#grp-view button").forEach((b) => {
    b.classList.toggle("on", b.dataset.view === grpView);
    b.addEventListener("click", () => {
      grpView = b.dataset.view; localStorage.setItem("grpView", grpView);
      document.querySelectorAll("#grp-view button").forEach((x) => x.classList.toggle("on", x === b)); drawGroupsView();
    });
  });
  initCveViz({ hover: (ev, r) => showTip(ev, cveTip(r)), leave: hideTip, open: openCve,
    country: (cc) => { cveCountry = cc; drawCves(); } });
  document.querySelectorAll("#cve-view button").forEach((b) => {
    b.classList.toggle("on", b.dataset.view === cveView);
    b.addEventListener("click", () => {
      cveView = b.dataset.view; localStorage.setItem("cveView", cveView);
      document.querySelectorAll("#cve-view button").forEach((x) => x.classList.toggle("on", x === b)); drawCves();
    });
  });

  document.querySelectorAll("#range button").forEach((b) => b.addEventListener("click", () => {
    localStorage.setItem("thoth-days", b.dataset.days);  // remembered per browser for the next visit
    setFilter("days", +b.dataset.days);
  }));
  document.querySelectorAll("#regions button").forEach((b) => b.addEventListener("click", () => { state.country = ""; setFilter("region", b.dataset.region); }));
  document.querySelectorAll("#sort button").forEach((b) => b.addEventListener("click", () => { state.sort = b.dataset.sort; syncControls(); renderFeed(); }));
  $("#f-country").addEventListener("change", (e) => setFilter("country", e.target.value));
  // Company: type a name or alias in any script, pick it from the list; clearing the box clears the filter
  $("#f-company").addEventListener("change", (e) => {
    const id = companyFor(e.target.value);
    if (id || !e.target.value.trim()) setFilter("company", id || "");
  });
  $("#f-company").addEventListener("input", (e) => { if (!e.target.value) setFilter("company", ""); });
  $("#f-actor").addEventListener("change", (e) => setFilter("actor", e.target.value));
  // a group named on an incident card or in the groups panel: follow it
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-actor]");
    if (b) { e.preventDefault(); setFilter("actor", state.actor === b.dataset.actor ? "" : b.dataset.actor); }
  });
  $("#f-category").addEventListener("change", (e) => setFilter("category", e.target.value));
  $("#f-kind").addEventListener("change", (e) => setFilter("kind", e.target.value));
  $("#f-intel").addEventListener("change", (e) => setFilter("intel", e.target.value));
  $("#f-priority").addEventListener("change", (e) => setFilter("priority", e.target.value));
  $("#f-severity").addEventListener("change", (e) => setFilter("severity", e.target.value));
  const openFrom = (e) => {
    const el = e.target.closest("[data-detail]");
    if (el) { e.preventDefault(); openDetail(el.dataset.detail).catch(console.error); }
  };
  $("#feed").addEventListener("click", openFrom);
  $("#detail-close").addEventListener("click", () => $("#detail").close());
  let t; $("#f-q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => setFilter("q", e.target.value.trim()), 350); });
  // Reset clears the filters; the remembered time range is a view preference and stays
  $("#reset").addEventListener("click", () => { Object.assign(state, { days: RANGES.includes(+localStorage.getItem("thoth-days")) ? +localStorage.getItem("thoth-days") : 7, region: "", country: "", category: "", kind: "", intel: "", priority: "", severity: "", q: "", sort: "", company: "", actor: "" }); syncControls(); refresh(); });
  $("#more").addEventListener("click", loadMore);
  $("#theme").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next; localStorage.setItem("cno-theme", next);
    readGlobeColors(); requestRender();
  });
  let rt; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => {
    renderStream(); renderSpectrum(); renderWaves(); renderSources(); const f = $("#flow"); if (f._redraw) f._redraw();
  }, 200); });
  syncControls();
  ready = true;
  refresh();
}
let ready = false;  // until the first load succeeds there is nothing to refresh, so a retry starts over
$("#load-error button").addEventListener("click", () => (ready ? refresh() : location.reload()));
init().catch((e) => { console.error(e); showLoadError("Could not load the dashboard. The THOTH API did not answer."); });
