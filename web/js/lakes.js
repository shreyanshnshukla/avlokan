import { $, $$, day, el } from "./common.js";

const NS = "http://www.w3.org/2000/svg", SHORT = { day: "numeric", month: "short", year: "numeric" };
const s = (tag, a = {}, ...kids) => { const e = document.createElementNS(NS, tag); for (const k in a) e.setAttribute(k, a[k]); e.append(...kids); return e; };
const ha = (v) => (v < 20 ? v.toFixed(1) : Math.round(v)) + " ha";
const words = ["None", "One", "Two", "Three", "All"];
let all, lake, x = 50, tick;

function lead() {
  const low = all.lakes.filter((l) => l.share && l.share < 0.75), date = all.lakes.map((l) => l.date).sort().at(-1);
  if (low.length) {
    const worst = [...low].sort((a, b) => a.share - b.share)[0];
    $("#lead").textContent = `${words[low.length]} of the four hold${low.length === 1 ? "s" : ""} far less open water than is usual for the time of year. ${worst.name} has ${Math.round(worst.share * 100)}% of its usual amount. Last picture: ${day(date)}.`;
  } else $("#lead").textContent = `None of the four is far below its usual level for the time of year. Last picture: ${day(date)}.`;
}

function picks() {
  $("#picks").replaceChildren(...all.lakes.map((l) => {
    const b = el("button", { "data-key": l.key, "aria-pressed": "false", class: l.share && l.share < 0.75 ? "low" : "" },
      el("strong", {}, l.name), el("span", { class: "amount" }, l.share ? `${Math.round(l.share * 100)}% of usual` : ha(l.now_ha)),
      el("span", { class: "tank", "aria-hidden": "true" }, el("i", { style: `width:${Math.min(l.now_ha / l.outline_ha, 1) * 100}%` }), l.usual_ha && el("b", { style: `left:${(l.usual_ha / l.outline_ha) * 100}%` })),
      el("span", { class: "note" }, `${ha(l.now_ha)} of open water now${l.usual_ha ? `, usually ${ha(l.usual_ha)}` : ""}`));
    b.addEventListener("click", () => { choose(l.key); history.replaceState(null, "", "#" + l.key); if (innerWidth <= 960) $("#compare").scrollIntoView({ block: "center" }); });
    return b;
  }), el("p", { class: "note tankkey" }, "The bar is the whole lake bed. The dark mark is the usual level for this date."));
}

function put(v) {
  x = Math.min(Math.max(v, 0), 100);
  $("#then").style.clipPath = `inset(0 ${100 - x}% 0 0)`; $("#divider").style.left = x + "%"; $("#divider").setAttribute("aria-valuenow", Math.round(x));
}

function year(p) {
  $("#then").src = p.src; $("#then").alt = `${lake.name} from space on ${day(p.date)}`; $("#thenday").textContent = day(p.date, SHORT);
  $$("#years button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.date === p.date)));
}

function choose(key) {
  lake = all.lakes.find((l) => l.key === key) || all.lakes[0];
  $$("#picks button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.key === lake.key)));
  const last = lake.pictures.at(-1), older = lake.pictures.slice(0, -1);
  $("#now").src = last.src; $("#now").alt = `${lake.name} from space on ${day(last.date)}`; $("#nowday").textContent = day(last.date, SHORT);
  const newYear = last.date.slice(0, 4), before = older.filter((p) => p.date.slice(0, 4) !== newYear);
  $("#years").replaceChildren(el("span", { class: "note" }, "Compare with"), ...before.map((p) => { const b = el("button", { "data-date": p.date }, p.date.slice(0, 4)); b.addEventListener("click", () => { year(p); if (x < 25) put(50); }); return b; }));
  year(before.at(-1)); chart();
}

function chart() {
  const W = Math.max(320, Math.min($("#chart").clientWidth, 1180)), small = W < 640, H = small ? 300 : 380, L = 44, R = 12, T = 14, rainH = small ? 64 : 84, B = rainH + 52, y0 = 2017;
  const end = new Date(lake.points.at(-1)[0]), y1 = end.getFullYear() + 1, top = lake.outline_ha, X = (d) => { const t = new Date(d), y = t.getFullYear(); return L + ((y - y0 + (t - new Date(y, 0, 1)) / 31557600000) / (y1 - y0)) * (W - L - R); };
  const Y = (v) => T + (1 - v / top) * (H - T), svg = s("svg", { viewBox: `0 0 ${W} ${H + B}`, width: W, height: H + B, role: "img", "aria-label": `Open water in ${lake.name}, ${y0} to ${y1 - 1}, with the monsoon rain of each year below` });
  const step = [1, 2, 5, 10, 20, 50, 100].find((k) => top / k <= 5);
  for (let v = 0; v < top * 0.97; v += step) svg.append(s("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "#b9c9b5" }), s("text", { x: L - 8, y: Y(v) + 5, "text-anchor": "end" }, v));
  svg.append(s("text", { x: 0, y: T - 2, class: "unit" }, "hectares"));
  const dots = s("g");
  for (const [d, v] of lake.points) dots.append(s("circle", { cx: X(d), cy: Y(v), r: small ? 2.2 : 3.2, fill: d >= `${y1 - 1}-07` ? "#b92f25" : "#1b659c", "fill-opacity": 0.75 }));
  svg.append(dots);
  const base = H + 34 + rainH, most = Math.max(...Object.values(all.rain.mm)), band = (W - L - R) / (y1 - y0);
  for (let y = y0; y < y1; y++) {
    const cx = L + (y - y0 + 0.5) * band, mm = all.rain.mm[y];
    if (mm) { const h = (mm / most) * rainH; svg.append(s("rect", { x: cx - band * 0.3, width: band * 0.6, y: base - h, height: h, fill: y === y1 - 1 && mm < 0.8 * all.rain.typical_mm ? "#b92f25" : "#8fb3cc" }), s("text", { x: cx, y: base - h - 5, "text-anchor": "middle", class: "mm" }, mm)); }
    svg.append(s("text", { x: cx, y: base + 18, "text-anchor": "middle" }, small ? "’" + String(y).slice(2) : y));
  }
  const hit = s("circle", { r: 6, fill: "none", stroke: "#16282b", "stroke-width": 2, visibility: "hidden" }); svg.append(hit);
  svg.addEventListener("pointermove", (e) => {
    const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) * (W / b.width), py = (e.clientY - b.top) * (W / b.width);
    let best, far = 900; for (const p of lake.points) { const q = (X(p[0]) - px) ** 2 + (Y(p[1]) - py) ** 2; if (q < far) { far = q; best = p; } }
    if (!best) return;
    hit.setAttribute("cx", X(best[0])); hit.setAttribute("cy", Y(best[1])); hit.setAttribute("visibility", "visible");
    $("#reading").textContent = `${day(best[0])}: ${ha(best[1])} of open water.`;
  });
  $("#charthead").textContent = `${lake.name}: open water since 2017`;
  $("#reading").textContent = "Each dot is one clear satellite picture; red is since the last monsoon. The bars are the monsoon rain of each year in mm.";
  $("#chart").replaceChildren(svg);
}

const line = $("#divider");
line.addEventListener("pointerdown", (e) => {
  line.setPointerCapture(e.pointerId); e.preventDefault(); line.focus({ preventScroll: true });
  const b = $("#compare").getBoundingClientRect(), move = (m) => put(((m.clientX - b.left) / b.width) * 100), end = () => line.removeEventListener("pointermove", move);
  line.addEventListener("pointermove", move); line.addEventListener("pointerup", end, { once: true }); line.addEventListener("pointercancel", end, { once: true });
});
line.addEventListener("keydown", (e) => { const d = { ArrowLeft: -4, ArrowRight: 4, Home: -100, End: 100 }[e.key]; if (d) { put(x + d); e.preventDefault(); } });
addEventListener("resize", () => { clearTimeout(tick); tick = setTimeout(() => lake && chart(), 150); });
addEventListener("hashchange", () => choose(location.hash.slice(1)));

try {
  all = await (await fetch("data/lakes/index.json", { cache: "no-cache" })).json();
  lead(); picks(); put(50); choose(location.hash.slice(1));
} catch (e) { console.warn(e); $("#lead").textContent = "The lake record could not be loaded. Check the connection and reload the page."; }
