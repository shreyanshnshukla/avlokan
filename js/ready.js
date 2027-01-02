import { $, $$, keep } from "./common.js?ffdfe39615";

function speak(lang) {
  document.documentElement.classList.toggle("hi", lang === "hi");
  $$("[data-lang]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === lang)));
  keep.set("lang", lang); hold();
}
const tabs = $$('[role="tab"]');
function open(id, move) {
  tabs.forEach((t) => { const on = t.getAttribute("aria-controls") === id; t.setAttribute("aria-selected", String(on)); t.tabIndex = on ? 0 : -1; $("#" + t.getAttribute("aria-controls")).hidden = !on; if (on && move) t.focus(); });
}
tabs.forEach((t, i) => {
  t.addEventListener("click", () => { const id = t.getAttribute("aria-controls"); open(id); history.replaceState(null, "", "#" + id); });
  t.addEventListener("keydown", (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) open(tabs[(i + d + tabs.length) % tabs.length].getAttribute("aria-controls"), true); });
});

// Infinite slope method: strength over pull for a soil layer of even thickness.
// Soil: 19 kN/m³, friction 32°, cohesion 4 kPa, 2 m deep. Roots add 5 kPa,
// houses load the ground with 10 kPa, drains let out just over half the water.
export function safety({ angle, rain, trees, drains, cut, house }) {
  const b = ((angle + (cut ? 7 : 0)) * Math.PI) / 180, z = 2, w = 19 * z + (house ? 10 : 0), wet = rain * (drains ? 0.45 : 1);
  return (4 + (trees ? 5 : 0) + (w - 9.81 * z * wet) * Math.cos(b) ** 2 * Math.tan((32 * Math.PI) / 180)) / (w * Math.sin(b) * Math.cos(b));
}

function drawHill(s, gone) {
  const a = (s.angle * Math.PI) / 180, x0 = 130, x1 = 610, run = x1 - x0, drop = Math.min(run * Math.tan(a), 372), top = 418 - drop, xe = x0 + drop / Math.tan(a);
  const at = (t, d = 0) => [x0 + (xe - x0) * t - d * Math.sin(a), top + drop * t + d * Math.cos(a)], P = (l) => l.map((p) => p.map((v) => v.toFixed(1)).join(",")).join(" ");
  const D = 46, wet = s.rain * (s.drains ? 0.45 : 1) * D, ang = (a * 180) / Math.PI;
  const tree = (t) => { const [x, y] = at(t); return `<g transform="translate(${x} ${y})"><path d="M0 4v-26" stroke="#6b4526" stroke-width="5"/><path d="M0-66c17 0 23 15 15 26 6 14-8 21-15 21s-21-7-15-21c-8-11-2-26 15-26z" fill="#3b7a46"/><path d="M0 2c-2 14-13 20-20 34M0 2c1 16 8 24 6 42M0 2c5 11 18 13 25 25" stroke="#6b4526" stroke-width="3" fill="none"/></g>`; };
  const house = (t) => { const [x, y] = at(t); return `<g transform="translate(${x} ${y})"><path d="M-25 8v-38h46v52z" fill="#f7f3ea" stroke="#16282b" stroke-width="1.5"/><path d="M-31-29L-2-52l29 23z" fill="#b92f25"/><path d="M-9-2v-18h13V4z" fill="#4b5f60"/></g>`; };
  const pipes = s.drains ? [0.3, 0.55, 0.8].map((t) => { const [x, y] = at(t, 6); return `<g transform="translate(${x} ${y}) rotate(4)"><path d="M-118 0H2" stroke="#1b659c" stroke-width="6"/><path d="M-118 0H2" stroke="#fff" stroke-width="2" stroke-dasharray="3 9"/><path d="M3 0c9 2 11 10 12 20" stroke="#1b659c" stroke-width="3" fill="none"/></g>`; }).join("") : "";
  const drops = Array.from({ length: Math.round(s.rain * 46) }, (_, i) => { const x = (i * 173) % 800, y = (i * 97) % 230; return `M${x} ${y}l-5 17`; }).join("");
  const foot = s.cut ? 0.86 : 1, [fx, fy] = at(foot);
  const layer = P([at(0), at(foot), ...(s.cut ? [[fx - 2, fy + D * 0.9]] : []), at(foot === 1 ? 1 : foot - 0.02, D), at(0, D)]);
  const damp = P([at(0, D - wet), at(foot, D - wet), at(foot === 1 ? 1 : foot - 0.02, D), at(0, D)]);
  const svg = $("#hill"), road = s.cut ? `<path d="M${fx - 3} ${fy + D * 0.9}H${xe + 46}V${470}H${fx - 3}z" fill="#cdb99d"/><path d="M${fx - 3} ${fy + D * 0.9}h${xe - fx + 49}" stroke="#3d4a4b" stroke-width="9"/>` : "";
  svg.innerHTML = `<path d="${drops}" stroke="#1b659c" stroke-width="1.6" opacity=".55"/>
    <path d="M0 ${top}L${x0} ${top}L${xe} 418L800 418V470H0z" fill="#cdb99d"/><path d="M0 ${top + 50}H${x0 - 26}L${xe - 60} 470H0z" fill="#b79a78"/>${road}
    <g id="layer"><polygon points="${layer}" fill="#96683f"/><polygon points="${damp}" fill="#1b659c" opacity=".62"/>
      <polyline points="${P([at(0), at(foot)])}" stroke="#4d8a4a" stroke-width="7" fill="none" stroke-linecap="round"/>${pipes}${s.house ? house(0.42) + house(0.62) : ""}${s.trees ? [0.12, 0.29, 0.52, 0.76].map(tree).join("") : ""}</g>
    <path d="M0 ${top}H${x0}" stroke="#4d8a4a" stroke-width="7"/><path d="M${s.cut ? xe + 46 : xe} 418H800" stroke="#4d8a4a" stroke-width="7"/>`;
  svg.style.setProperty("--slid", `translate(${(150 * Math.cos(a)).toFixed(0)}px, ${(150 * Math.sin(a)).toFixed(0)}px)`);
  if (gone) { svg.classList.remove("slid"); void svg.getBoundingClientRect(); requestAnimationFrame(() => svg.classList.add("slid")); } else svg.classList.remove("slid");
}

const SAY = { en: ["The slope holds, with some strength to spare.", "Only just holding. A little more rain or a cut would do it.", "The soil layer slides."], hi: ["ढलान टिकी है, और कुछ ताक़त बाक़ी है।", "बस किसी तरह टिकी है। थोड़ी और बारिश या कटाई से गिर सकती है।", "मिट्टी की परत खिसक गई।"] };
let was = null;
function hold() {
  const on = (id) => $(id).checked, s = { angle: +$("#angle").value, rain: +$("#rain").value / 100, trees: on("#trees"), drains: on("#drains"), cut: on("#cut"), house: on("#house") };
  const f = safety(s), k = f < 1 ? 2 : f < 1.25 ? 1 : 0, hi = document.documentElement.classList.contains("hi");
  $("#o1").textContent = s.angle + "°"; $("#o2").textContent = Math.round(s.rain * 100) + "%";
  $("#num").textContent = (Math.floor(f * 100) / 100).toFixed(2); $("#fs").className = "fs " + ["", "near", "gone"][k]; $("#verdict").textContent = SAY[hi ? "hi" : "en"][k];
  const now = JSON.stringify(s); if (now !== was) { was = now; drawHill(s, k === 2); }
}
for (const id of ["#angle", "#rain", "#trees", "#drains", "#cut", "#house"]) $(id).addEventListener("input", hold);
$$("[data-lang]").forEach((b) => b.addEventListener("click", () => speak(b.dataset.lang)));
const first = () => { const id = location.hash.slice(1); if (tabs.some((t) => t.getAttribute("aria-controls") === id)) open(id); };
addEventListener("hashchange", first);
open("landslide"); first(); speak(keep.get("lang") === "hi" ? "hi" : "en");
