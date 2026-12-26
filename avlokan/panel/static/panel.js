"use strict";
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "on") for (const [e, f] of Object.entries(v)) n.addEventListener(e, f);
    else if (k in n && k !== "list" && k !== "style") n[k] = v; else n.setAttribute(k, v);
  }
  n.append(...kids.filter((x) => x != null));
  return n;
};
const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs = {}, ...kids) => {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  n.append(...kids);
  return n;
};
const STATIC = window.AVLOKAN || null;       // a published, read-only copy carries its data with it
const api = async (path, options) => {
  if (STATIC) return STATIC.answers[path] ?? Promise.reject(new Error("Not part of this copy."));
  let r;
  try { r = await fetch(path, options); }
  catch { throw new Error("The panel has stopped. Start Avlokan again, then reload this page."); }
  const body = await r.json();
  if (!r.ok) throw new Error(body.error || "That request didn't work.");
  return body;
};
const STATUS = { new: "Not reviewed", checking: "Being checked", confirmed: "Confirmed", dismissed: "Dismissed", sent: "Report sent", resolved: "Resolved" };
const ACTION = { checking: "Start checking", confirmed: "Confirm", dismissed: "Dismiss", sent: "Mark report as sent", resolved: "Mark resolved" };
const COLOUR = { "Open water": "var(--water)", "Covered by plants": "var(--plants)" };
const day = (s) => new Date(s + "T00:00:00Z");
const nice = (s) => day(s).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const amount = (v, unit) => unit === "%" ? `${Math.round(v)}%` : `${v.toLocaleString("en-IN", { maximumFractionDigits: v < 100 ? 1 : 0 })} ${unit}`;
const memory = { get(k) { try { return localStorage.getItem(k) || ""; } catch { return ""; } }, set(k, v) { try { localStorage.setItem(k, v); } catch { /* private window */ } } };

let sites = [], site = null, picked = null, shown = { left: 0, right: 0, classes: false }, overlays = [], swipeAt = 0.5;

// ---- map ----
const map = L.map("map", { zoomControl: false, zoomSnap: 0.25 });
map.attributionControl.setPrefix(false);
map.attributionControl.addAttribution("Contains modified Copernicus Sentinel data. Water outline: JRC. Land cover: Impact Observatory, Microsoft, Esri.");
L.control.zoom({ position: "topright" }).addTo(map);
if (!STATIC?.plain) L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
  { maxZoom: 18, attribution: "Background: Esri, Maxar, Earthstar Geographics." }).addTo(map);
map.createPane("left").style.zIndex = 350;
map.createPane("right").style.zIndex = 360;
map.createPane("layers").style.zIndex = 370;

function clip() {
  const pane = map.getPane("right");
  if ($("swipe").hidden) { pane.style.clipPath = ""; return; }
  const size = map.getSize(), nw = map.containerPointToLayerPoint([0, 0]), x = nw.x + size.x * swipeAt;
  // Panes have no size of their own, so the clip is drawn in layer coordinates.
  pane.style.clipPath = `polygon(${x}px ${nw.y}px, ${nw.x + size.x}px ${nw.y}px, ${nw.x + size.x}px ${nw.y + size.y}px, ${x}px ${nw.y + size.y}px)`;
}
map.on("move zoom zoomend moveend resize viewreset", clip);
$("swipe-at").addEventListener("input", (e) => { swipeAt = e.target.value / 1000; $("swipe").style.setProperty("--at", `${swipeAt * 100}%`); clip(); });
new ResizeObserver(() => map.invalidateSize({ animate: false })).observe($("map"));

const file = (name) => STATIC ? `files/${site.key}/${name}` : `/files/${site.key}/${name}`;
function drawPictures() {
  overlays.forEach((o) => o.remove());
  overlays = [];
  const F = site.frames;
  $("swipe").hidden = F.length < 2;
  if (!F.length) return clip();
  const add = (f, pane) => {
    overlays.push(L.imageOverlay(file(f.rgb), f.bounds, { pane, alt: `Satellite picture, ${nice(f.date)}` }).addTo(map));
    if (shown.classes && f.classes) overlays.push(L.imageOverlay(file(f.classes), f.bounds, { pane }).addTo(map));
  };
  add(F[shown.left], "left");
  if (F.length > 1) add(F[shown.right], "right");
  clip();
}

// ---- controls under the map ----
const swatch = (c) => el("i", { style: `background:${Array.isArray(c) ? `rgb(${c})` : c}` });
function drawControls() {
  const box = $("controls");
  box.replaceChildren();
  if (site.frames.length > 1) {
    const chooser = (side, label) => el("label", {}, label, el("select", {
      on: { change: (e) => { shown[side] = +e.target.value; drawPictures(); drawStrip(); } },
    }, ...site.frames.map((f, i) => el("option", { value: i, selected: i === shown[side] }, nice(f.date)))));
    box.append(chooser("left", "Left"), chooser("right", "Right"));
    if (site.frames.some((f) => f.classes)) box.append(el("label", {}, el("input", { type: "checkbox", checked: shown.classes, on: { change: (e) => { shown.classes = e.target.checked; drawPictures(); } } }), "Show what was detected"));
  }
  site.layers.forEach((l) => {
    const layer = L.imageOverlay(file(l.file), l.bounds, { pane: "layers" });
    const on = l.id === "construction" || l.id === "slides";
    if (on) layer.addTo(map);
    overlays.push(layer);
    box.append(el("label", {}, el("input", { type: "checkbox", checked: on, on: { change: (e) => e.target.checked ? layer.addTo(map) : layer.remove() } }), l.name),
      el("span", { className: "key" }, ...l.key.map((k) => el("span", {}, swatch(k.colour), k.label))));
  });
}

// ---- the record: one stripe per clear satellite pass ----
function drawStrip() {
  const box = $("strip");
  box.replaceChildren();
  if (!site.series.length) return;
  const S = site.series, W = Math.max(280, box.parentElement.clientWidth - (innerWidth > 900 ? 40 : 32)), H = 160, top = 20, base = H - 30;
  const t0 = +day(S[0][0]), t1 = +day(S.at(-1)[0]), pad = 6;
  const x = (d) => pad + (+day(d) - t0) / (t1 - t0) * (W - 2 * pad);
  const full = site.outline_ha || Math.max(...S.map((r) => r[1] + r[2] + r[3]));
  const h = (v) => v / full * (base - top);
  const read = el("p", { id: "read" });
  const rest = `${site.images.used} clear images of ${site.images.total}. Gaps are the monsoon, when cloud hides the lake.`;
  read.textContent = rest;
  const pic = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Open water, plants and bare ground in ${site.name}, ${S[0][0].slice(0, 4)} to ${S.at(-1)[0].slice(0, 4)}` });
  for (let y = +S[0][0].slice(0, 4) + 1; y <= +S.at(-1)[0].slice(0, 4); y++) {
    const gx = x(`${y}-01-01`);
    pic.append(svg("line", { x1: gx, x2: gx, y1: top - 4, y2: H - 2, stroke: "var(--rule)" }), Object.assign(svg("text", { x: gx + 4, y: H - 4 }), { textContent: y }));
  }
  const events = site.alerts.filter((a) => a.first_date);
  for (const a of events) {
    const x0 = x(a.first_date), w = Math.max(4, x(a.last_date) - x0);
    const g = svg("g", { class: "event", tabindex: 0, role: "button", "aria-pressed": picked === a.id, "aria-label": `${a.title}, ${a.period}` },
      svg("rect", { class: "wash", x: x0 - 2, y: top - 6, width: w + 4, height: base - top + 6 }),
      svg("rect", { x: x0, y: 4, width: w, height: 7 }), svg("rect", { x: x0 - 2, y: 0, width: w + 4, height: 16, style: "opacity:0" }));
    g.addEventListener("click", () => openAlert(a.id));
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openAlert(a.id); } });
    pic.append(g);
  }
  for (const [d, water, plants, bare] of S) {
    let y = base;
    for (const [v, c] of [[water, "var(--water)"], [plants, "var(--plants)"], [bare, "var(--bare)"]]) {
      y -= h(v);
      pic.append(svg("rect", { x: x(d) - 1.2, y, width: 2.4, height: h(v), fill: c }));
    }
  }
  pic.append(svg("line", { x1: 0, x2: W, y1: base, y2: base, stroke: "var(--ink)" }));
  site.frames.forEach((f, i) => {
    const on = i === shown.left || i === shown.right, fx = x(f.date);
    const g = svg("g", { class: "frame" }, svg("path", { d: `M${fx} ${base + 2}l6 9h-12z`, fill: on ? "var(--ink)" : "var(--sheet)", stroke: "var(--ink)" }));
    g.append(Object.assign(svg("title"), { textContent: `Picture from ${nice(f.date)}` }));
    g.addEventListener("click", () => { shown[Math.abs(i - shown.left) <= Math.abs(i - shown.right) ? "left" : "right"] = i; drawPictures(); drawControls(); drawStrip(); });
    pic.append(g);
  });
  const cursor = svg("line", { y1: top - 4, y2: base, stroke: "var(--ink)", "stroke-width": 1, visibility: "hidden" });
  pic.append(cursor);
  pic.addEventListener("pointermove", (e) => {
    const r = pic.getBoundingClientRect(), px = (e.clientX - r.left) / r.width * W;
    const n = S.reduce((a, b) => Math.abs(x(b[0]) - px) < Math.abs(x(a[0]) - px) ? b : a);
    cursor.setAttribute("x1", x(n[0])); cursor.setAttribute("x2", x(n[0])); cursor.setAttribute("visibility", "visible");
    read.textContent = `${nice(n[0])}: ${amount(n[1], "ha")} water, ${amount(n[2], "ha")} plants, ${amount(n[3], "ha")} bare`;
  });
  pic.addEventListener("pointerleave", () => { cursor.setAttribute("visibility", "hidden"); read.textContent = rest; });
  box.append(el("div", { className: "head" },
    el("p", { className: "key" }, el("span", {}, swatch("var(--water)"), "Open water"), el("span", {}, swatch("var(--plants)"), "Plants"), el("span", {}, swatch("var(--bare)"), "Bare"), el("span", {}, swatch("var(--mark)"), "Alert")), read), pic);
}

// ---- right-hand sheet ----
const statusTag = (s) => el("span", { className: `status ${s}` }, STATUS[s]);
function alertList(items, limit = 60) {
  const ul = el("ul", { className: "alerts" });
  const add = (from, to) => items.slice(from, to).forEach((a) => ul.append(el("li", {}, el("button", { on: { click: () => openAlert(a.id) } },
    el("strong", {}, a.title), STATIC || (a.past && a.kind === "landslide") ? el("span") : statusTag(a.status), el("small", {}, a.period[0].toUpperCase() + a.period.slice(1))))));
  add(0, limit);
  if (items.length <= limit) return ul;
  const more = el("button", { className: "quiet", style: "margin-top:12px", on: { click: () => { add(limit, items.length); more.remove(); } } }, `Show the other ${items.length - limit}`);
  return el("div", {}, ul, more);
}
function drawList() {
  picked = null;
  const s = $("sheet"), b = site.briefing;
  const undecided = (a) => a.status === "new" || a.status === "checking" || a.status === "confirmed" || a.status === "sent";
  const now = site.alerts.filter((a) => !a.past && undecided(a)), past = site.alerts.filter((a) => a.past && undecided(a)), done = site.alerts.filter((a) => !undecided(a));
  if (!site.ready) {
    s.replaceChildren(...[el("h2", {}, `${site.name} hasn't been surveyed yet`),
      site.checked || site.kind !== "lake" ? null : el("p", {}, "Its position came from public sources. The survey first finds the lake itself in the satellite water record, so the white frame may move."),
      el("p", {}, site.kind === "hills" ? `A survey compares cloud-free pictures from this season and the same season last year, and looks for slopes that lost their plants. It first proves itself on a known disaster: ${site.test}.` : site.kind === "mountains" ? "This reads the rain forecast for 16 landslide districts and compares each with its own past monsoons. The first time takes a few minutes." : site.kind === "city" ? "A survey maps new construction since 2017, flags what is close to water, and builds a flood history from radar." : "A survey measures every clear satellite image since 2017, one at a time. The first one takes about half an hour."),
      el("p", {}, "You can stop at any point. The next start carries on from there."), surveyBox()].filter(Boolean));
  } else {
    s.replaceChildren(el("h2", {}, b ? b.headline : site.name));
    if (b) b.lines.forEach((l) => s.append(el("p", {}, l)));
    if (site.rain) return drawRain(s);
    if (site.latest || site.kind !== "lake") s.append(surveyBox());
    if (site.outlook) s.append(outlook(site.outlook));
    s.append(el("h3", {}, "Needs attention"), now.length ? alertList(now) : el("p", { className: "by" }, "Nothing right now."));
    if (past.length) s.append(el("h3", {}, "Earlier, from the record"), el("p", { className: "more", style: "margin:0 0 10px" }, site.kind === "hills" ? "Known disasters, to show what a real one looks like here." : "What the same rules would have raised at the time, using only what was known then."), alertList(past));
    if (done.length) s.append(el("h3", {}, "Closed"), alertList(done));
  }
  s.scrollTop = 0;
  drawStrip();
}
function outlook(o) {
  const past = o.years, max = Math.max(o.high, ...past.map((y) => y[1])) * 1.2, pc = (v) => `${v / max * 100}%`;
  const verdict = o.expected < 0.9 * o.usual ? "less than usual" : o.expected > 1.1 * o.usual ? "more than usual" : "about usual";
  return el("section", { className: "outlook" + (o.warn ? " warn" : "") }, el("h3", {}, `Outlook for summer ${o.year}`),
    el("p", { style: "margin:0" }, el("b", {}, `About ${Math.round(o.expected)} ha of open water, ${verdict}.`), ` Could be anywhere from ${Math.round(o.low)} to ${Math.round(o.high)} ha.`),
    el("div", { className: "years", role: "img", "aria-label": past.map(([y, v]) => `${y}: ${v} ha`).join(", ") + `, ${o.year} expected: ${o.expected} ha` },
      ...past.map(([, v]) => el("span", { style: `height:${pc(v)}` }, el("em", {}, Math.round(v)))),
      el("span", { className: "guess", style: `height:${pc(o.expected)}` }, el("i", { style: `bottom:${o.low / o.expected * 100}%;height:${(o.high - o.low) / o.expected * 100}%` }))),
    el("div", { className: "yearlabels" }, ...past.map(([y]) => el("span", {}, `'${String(y).slice(2)}`)), el("span", {}, `'${String(o.year).slice(2)}`)),
    el("p", { className: "more" }, `Worked out from the ${Math.round(o.from_ha)} ha measured ${o.from}. Tested on ${o.tested_on} past summers, it was off by ${Math.round(o.miss)} ha on average; assuming a usual summer was off by ${Math.round(o.plain_miss)}. The range is its biggest miss so far.${o.from === "after the monsoon" ? " Winter images will narrow it down." : ""}`));
}

// ---- surveys ----
let job = null, polling = null;
function surveyBox() {
  const box = el("div", { className: "survey", id: "survey" });
  fillSurvey(box);
  return box;
}
function fillSurvey(box = $("survey")) {
  if (!box) return;
  const running = job?.status === "running", mine = running && job.site === site.key, last = mine ? null : job?.results?.[site.key];
  const error = (e) => box.append(el("p", { className: "error", role: "alert" }, e.message));
  const send = (path, body) => api(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  const start = (key) => async () => { try { job = (await send("/api/survey", { site: key })).job; fillSurvey(); watch(); } catch (e) { error(e); } };
  const stop = el("button", { on: { click: async () => { try { job = (await send("/api/survey/stop", {})).job; fillSurvey(); } catch (e) { error(e); } } } }, "Stop");
  const label = site.kind === "mountains" ? "Check the rain now" : site.kind === "hills" ? (site.ready ? "Look again" : "Look for landslides") : !site.ready ? (site.kind === "city" ? "Survey the city" : "Survey this lake") : site.kind === "city" ? "Run the survey again" : "Get new images";
  const latest = site.latest ? el("p", { className: "small" }, `Latest image: ${nice(site.latest)}`) : null;
  const waiting = running && job.queue.length ? el("p", { className: "small" }, `After this: ${job.queue.map((q) => q.name).join(", ")}.`) : null;
  if (STATIC) return box.replaceChildren(...[latest].filter(Boolean));
  if (mine) {
    const n = job.of ? `${job.done} of ${job.of}` : "";
    return box.replaceChildren(...[el("p", { style: "margin:0" }, el("b", {}, job.doing), n ? `, ${n}` : ""),
      el("progress", job.of ? { max: job.of, value: job.done, "aria-label": job.doing } : { "aria-label": job.doing }),
      el("p", { className: "small", style: "margin-top:4px" }, job.steps > 1 ? `Step ${job.step} of ${job.steps}. ` : "", job.tail.at(-1) || "Starting"),
      waiting, el("div", { className: "actions" }, stop)].filter(Boolean));
  }
  const parts = [latest];
  if (last?.status === "failed") parts.push(el("p", { className: "error" }, last.why), el("p", {}, "What it had finished is saved."),
    el("details", {}, el("summary", {}, "Technical details"), el("pre", {}, last.tail.join("\n"))));
  if (last?.status === "stopped") parts.push(el("p", {}, "Stopped. What it had finished is saved."));
  if (last?.status === "done") parts.push(el("p", {}, "Up to date."));
  if (running) parts.push(el("p", { className: "small" }, `${job.name} is being surveyed now.`), waiting, el("div", { className: "actions" }, stop));
  else parts.push(el("div", { className: "actions" },
    el("button", { className: site.ready ? "" : "main", on: { click: start(site.key) } }, last?.status === "failed" ? "Try again" : last?.status === "stopped" ? "Continue" : label),
    el("button", { on: { click: start("all") } }, "Survey everything")));
  box.replaceChildren(...parts.filter(Boolean));
}
function watch() {
  if (polling || STATIC) return;
  let ended = Object.keys(job?.results || {}).length, at = job?.site;
  polling = setInterval(async () => {
    try { job = (await api("/api/survey")).job; } catch (e) { clearInterval(polling); polling = null; return fail(e); }
    const running = job?.status === "running", n = Object.keys(job?.results || {}).length;
    if (running && n === ended && job.site === at) return fillSurvey();
    const was = at;
    ended = n; at = job?.site;
    if (!running) { clearInterval(polling); polling = null; }
    await loadSites();
    // Don't pull the page away from someone in the middle of writing a note.
    if (site.key === was && !picked) openSite(site.key); else { drawPlaces(); fillSurvey(); }
  }, 1500);
}
function measure(m) {
  const box = el("div", { className: "measure", style: `--c:${COLOUR[m.name] || "var(--mark)"}` },
    el("header", {}, el("span", {}, m.name, m.usual == null ? null : el("span", { className: "small" }, `, usually ${amount(m.usual, m.unit)}`)), el("b", {}, amount(m.value, m.unit))));
  if (m.years.length > 1) {
    const max = Math.max(...m.years.map((y) => y[1])) * 1.28 || 1;
    box.append(el("div", { className: "years", role: "img", "aria-label": m.years.map(([y, v]) => `${y}: ${amount(v, m.unit)}`).join(", ") },
      ...m.years.map(([, v], i) => el("span", { className: i === m.years.length - 1 ? "now" : "", style: `height:${v / max * 100}%` }, el("em", {}, Math.round(v))))),
      el("div", { className: "yearlabels" }, ...m.years.map(([y]) => el("span", {}, y))));
  }
  return box;
}
async function openAlert(id) {
  let a;
  try { a = await api(`/api/alerts/${encodeURIComponent(id)}`); } catch (e) { return fail(e); }
  picked = id;
  if (site.kind === "lake" && site.frames.length > 1 && a.last_date) {
    const mid = (+day(a.first_date) + +day(a.last_date)) / 2, near = site.frames.reduce((best, f, i) => Math.abs(day(f.date) - mid) < Math.abs(day(site.frames[best].date) - mid) ? i : best, 0);
    if (Math.abs(day(site.frames[near].date) - mid) < 75 * 864e5) { shown.right = near; if (shown.left === near) shown.left = near ? 0 : 1; drawPictures(); drawControls(); }
  }
  if (a.kind === "encroachment") map.setView([a.lat, a.lon], 16);
  if (a.pictures) {
    const [l, r] = a.pictures.map((d) => site.frames.findIndex((f) => f.date === d));
    if (l >= 0 && r >= 0) { shown.left = l; shown.right = r; drawPictures(); drawControls(); }
    if (way) way.remove();
    way = a.way.length > 1 ? L.polyline(a.way, { color: "#7fd3ff", weight: 2.5, dashArray: "5 5" }).bindTooltip("Where water and debris run from here").addTo(markers) : null;
    map.fitBounds(L.latLngBounds([[a.lat, a.lon], a.foot]).pad(0.6), { maxZoom: 16 });
  }
  drawAlert(a);
  drawStrip();
}
function drawAlert(a) {
  const s = $("sheet");
  s.replaceChildren(...[el("button", { className: "back", on: { click: drawList } }, `All of ${site.name}`),
    el("h2", {}, a.title), el("p", { className: "by" }, `${a.place}, ${a.period}`), ...a.measures.map(measure),
    el("p", {}, a.basis), a.zone ? el("p", {}, `Zone: ${a.zone}.`) : null, el("p", { className: "more" }, a.limits)].filter(Boolean));
  if (STATIC) return void (s.scrollTop = 0);
  const err = el("p", { className: "error", role: "alert", hidden: true });
  const name = el("input", { value: memory.get("avlokan-name"), autocomplete: "name", maxLength: 80, required: true });
  const note = el("textarea", { maxLength: 2000, placeholder: "What did you check, and what did you find?" });
  const decide = async (status) => {
    err.hidden = true;
    memory.set("avlokan-name", name.value.trim());
    try {
      const fresh = await api(`/api/alerts/${encodeURIComponent(a.id)}/decisions`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ status, person: name.value, note: note.value }) });
      const i = site.alerts.findIndex((q) => q.id === a.id);
      site.alerts[i].status = fresh.status;
      drawAlert(fresh);
      drawPlaces(await loadSites());
    } catch (e) { err.textContent = e.message; err.hidden = false; }
  };
  const report = el("a", { href: `/report/${encodeURIComponent(a.id)}`, target: "_blank" }, a.status === "confirmed" ? "Open the report" : "Preview the report");
  s.append(el("h3", {}, "Decision"), el("p", { style: "margin:0" }, statusTag(a.status)));
  s.append(el("form", { on: { submit: (e) => e.preventDefault() } }, el("label", {}, "Your name", name), el("label", {}, "Note", note), err,
    el("div", { className: "actions" }, ...a.next.map((n, i) => el("button", { type: "button", className: i === 0 ? "main" : "", on: { click: () => decide(n) } }, a.status === "dismissed" || a.status === "resolved" ? "Reopen" : ACTION[n])),
      report)));
  if (a.send.ready) s.append(sendBox(a)); else if (a.status === "new" || a.status === "checking" || a.past) s.append(el("p", { className: "more" }, a.send.why));
  if (a.history.length) s.append(el("h3", {}, "Record"), el("ol", { className: "log" }, ...a.history.map((h) => el("li", {}, statusTag(h.status), el("div", { className: "small" }, `${h.person}, ${new Date(h.at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}`), h.note ? el("div", {}, h.note) : null))));
  s.scrollTop = 0;
}

// ---- telling an office ----
function sendBox(a) {
  const best = a.offices.find((o) => o.email) || {}, key = `avlokan-to-${a.site}`;
  const to = el("input", { type: "email", value: memory.get(key) || best.email || "", placeholder: "office@example.gov.in" });
  const text = el("textarea", { style: "min-height:260px" });
  text.value = a.send.body;
  const save = () => memory.set(key, to.value.trim());
  const gmail = el("button", { type: "button", className: "main", on: { click: () => { save(); open(`https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(to.value.trim())}&su=${encodeURIComponent(a.send.subject)}&body=${encodeURIComponent(text.value)}`, "_blank", "noopener"); } } }, "Open in Gmail");
  const other = el("button", { type: "button", on: { click: () => { save(); location.href = `/pack/${encodeURIComponent(a.id)}.eml?to=${encodeURIComponent(to.value.trim())}`; } } }, "Open in another mail app");
  return el("section", {}, el("h3", {}, "Tell the office"),
    el("p", {}, "You send this, from your own mail. Only official agencies may warn the public, so don't post it."),
    a.offices.length ? el("ul", { className: "offices" }, ...a.offices.map((o) => el("li", {}, el("strong", {}, o.name), o.phone ? el("div", {}, `Call ${o.phone}`) : null, o.email ? el("div", {}, o.email) : null, o.how ? el("div", {}, o.how) : null,
      el("a", { href: o.source, target: "_blank", rel: "noopener" }, "Where this contact comes from")))) : el("p", {}, `Look up the contact for: ${a.department}.`),
    a.offices.length ? el("p", {}, "Contacts change. Call first and ask where to send it.") : null,
    el("form", { on: { submit: (e) => e.preventDefault() } }, el("label", {}, "Send to", to), el("label", {}, "Message", text),
      el("ol", { className: "steps" }, el("li", {}, el("a", { href: `/pack/${encodeURIComponent(a.id)}.zip` }, "Download the evidence"), " (report with pictures, map pin, CAP draft)."), el("li", {}, "Open the message, attach the evidence, read it once more, and send."), el("li", {}, "Come back and press ", el("b", {}, "Mark report as sent"), ".")),
      el("div", { className: "actions" }, gmail, other)));
}

// ---- rain in the hills ----
const RAIN = ["#6f8f86", "#e0a63a", "#c8372d"];
function drawRain(s) {
  const r = site.rain, when = new Date(r.at).toLocaleString("en-IN", { weekday: "short", hour: "numeric", minute: "2-digit" });
  s.append(surveyBox(), el("p", { className: "small" }, `Forecast read ${when}. While Avlokan is open it is read again every 3 hours.`),
    el("ul", { className: "rain" }, ...r.places.map((p) => {
      const top = Math.max(20, ...p.days.map((d) => d[1]));
      return el("li", {}, el("button", { on: { click: () => map.setView([p.lat, p.lon], 11) } },
        el("strong", {}, p.district, el("small", {}, ` ${p.state}`)), el("span", { className: "level", style: `--c:${RAIN[p.level]}` }, p.level_name),
        el("small", {}, `${Math.round(p.mm)} mm in ${p.hours} hours at most. Warning starts at ${Math.round(Math.max(p.warning_mm, 20))} mm.`),
        el("span", { className: "bars", role: "img", "aria-label": p.days.map(([d, v]) => `${nice(d)}: ${v} mm`).join(", ") }, ...p.days.map(([d, v], i) => el("i", { className: i >= 7 ? "ahead" : "", title: `${nice(d)}: ${v} mm`, style: `height:${Math.max(2, v / top * 100)}%` })))));
    })),
    el("h3", {}, "Official warnings"), el("p", {}, "Before you act, read what the agencies say: ", el("a", { href: "https://bhusanket.gsi.gov.in", target: "_blank", rel: "noopener" }, "Geological Survey landslide forecast"), " and ", el("a", { href: "https://sachet.ndma.gov.in", target: "_blank", rel: "noopener" }, "Sachet national alerts"), ". In an emergency call 112."),
    el("p", { className: "more" }, "Weather data by Open-Meteo.com, CC BY 4.0. Bars show rain per day; the pale ones are forecast."));
  s.scrollTop = 0;
  drawStrip();
}

// ---- places ----
const loadSites = async () => (sites = await api("/api/sites"));
function drawPlaces() {
  const tab = (p) => el("button", { className: p.ready ? "ready" : "", "aria-current": site?.key === p.key, title: p.ready ? "" : "Not surveyed yet", hidden: !!STATIC && !p.ready, on: { click: () => { location.hash = p.key; } } }, p.name, p.open ? el("b", { title: `${p.open} open` }, p.open) : null);
  // Lakes found in the water record wait in a list until someone surveys them.
  const more = sites.filter((p) => p.extra && !p.ready && p.key !== site?.key && !STATIC);
  const pick = more.length ? el("select", { "aria-label": "Other lakes in the city", on: { change: (e) => { location.hash = e.target.value; } } },
    el("option", { value: "" }, more.length === 1 ? "1 more lake" : `${more.length} more lakes`), ...more.map((p) => el("option", { value: p.key }, p.name))) : null;
  $("places").replaceChildren(...[...sites.filter((p) => !more.includes(p)).map(tab), pick].filter(Boolean));
  $("places").querySelector("[aria-current=true]")?.scrollIntoView({ block: "nearest", inline: "center" });
}
let markers = L.layerGroup().addTo(map), way = null;
async function openSite(key) {
  try { site = await api(`/api/sites/${key}`); } catch (e) { return fail(e); }
  overlays.forEach((o) => o.remove());
  overlays = [];
  markers.clearLayers();
  shown = { left: site.kind === "hills" ? Math.max(0, site.frames.length - 2) : 0, right: Math.max(0, site.frames.length - 1), classes: false };
  drawPlaces();
  drawPictures();
  drawControls();
  drawList();
  for (const a of site.alerts) if (a.kind === "encroachment" || a.kind === "landslide") L.circleMarker([a.lat, a.lon], { radius: 6, color: "#fff", weight: 1.5, fillColor: "#c8372d", fillOpacity: 1 }).bindTooltip(`${a.title}, ${a.period}`).on("click", () => openAlert(a.id)).addTo(markers);
  if (site.rain) for (const p of site.rain.places) L.circleMarker([p.lat, p.lon], { radius: [6, 8, 11][p.level], color: "#fff", weight: 1.5, fillColor: RAIN[p.level], fillOpacity: 1 }).bindTooltip(`${p.district}: ${p.level_name}`).addTo(markers);
  if (!site.ready) L.rectangle(site.bounds, { color: "#fff", weight: 2, fill: false }).addTo(markers);
  map.invalidateSize({ animate: false });
  map.fitBounds(site.bounds, { animate: false, padding: [0, 0] });
}
const fail = (e) => $("sheet").replaceChildren(el("h2", {}, "Something went wrong"), el("p", {}, e.message));
const fromHash = () => { const k = location.hash.slice(1); openSite(sites.some((s) => s.key === k) ? k : (sites.find((s) => s.ready) || sites[0]).key); };
// Avlokan runs without a window of its own, so it needs a way out.
$("quit").hidden = !!STATIC;
$("quit").addEventListener("click", async (e) => {
  if (job?.status === "running" && !e.target.dataset.sure) { e.target.dataset.sure = 1; e.target.textContent = "Stop the survey and close?"; return; }
  clearInterval(polling);
  await api("/api/quit", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" }).catch(() => {});
  document.querySelector("main").replaceChildren(el("div", { style: "padding:40px 24px" }, el("h2", {}, "Avlokan is closed"), el("p", {}, "You can close this tab. To open it again, double-click Start Avlokan.")));
  $("places").replaceChildren(); e.target.remove(); site = null;
});
addEventListener("hashchange", fromHash);
addEventListener("resize", () => site && drawStrip());
loadSites().then(async () => { if (!STATIC) { job = (await api("/api/survey")).job; if (job?.status === "running") watch(); } fromHash(); }).catch(fail);
