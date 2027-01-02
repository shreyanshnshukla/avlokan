import { $, $$, day, el } from "./common.js?ffdfe39615";
import { Relief, divider, loadDisaster } from "./relief.js?ffdfe39615";
import * as G from "./ground.js?ffdfe39615";

const SHORT = { day: "numeric", month: "short", year: "numeric" };
const SPAN = 7000, relief = new Relief($("#model"));
const line = divider(relief, $("#divider"), 0);
let now = null, turn = 0;                                    // turn: a newer choice always wins
const busy = (t) => { $("#busy").textContent = t || ""; $("#busy").hidden = !t; };
const pressed = (id) => $(id).getAttribute("aria-pressed") === "true";
const km = (m) => (m >= 995 ? `${(m / 1000).toFixed(1)} km` : `${Math.max(Math.round(m / 10) * 10, 10)} m`);
const whole = (m) => Math.round(m).toLocaleString("en-IN");

function show() {
  relief.set("steep", pressed("#steep") ? 1 : 0); relief.set("lines", pressed("#lines") ? 1 : 0);
  relief.overlay(now && pressed("#water") ? (now.drawn ??= G.streams(now.water, now.ground.n)) : null);
  $("#key").hidden = !pressed("#steep");
}
for (const id of ["#steep", "#water", "#lines"]) $(id).addEventListener("click", (e) => { e.currentTarget.setAttribute("aria-pressed", String(!pressed(id))); show(); });

function side(which) {
  for (const id of ["#divider", "#was", "#now"]) $(id).hidden = which !== "case";
  $$(".tools .btn").forEach((b) => { if (b.id !== "lines") b.hidden = which === "case" && b.id === "water"; });
}

async function visit(lat, lon, name) {
  const mine = ++turn;
  busy(`Building the ground around ${name}…`); $("#about").replaceChildren(); $("#found").hidden = true;
  try {
    const f = G.frame(lat, lon, SPAN);
    const [ground, pic] = await Promise.all([G.heights(f), G.picture(f)]);
    if (mine !== turn) return;
    now = { f, ground, name, slope: G.slopes(ground), water: G.water(ground) };
    relief.unpin(); relief.route(null); relief.touched = false;
    relief.ground(ground); relief.pictures(pic); line.put(0); side("place"); show();
    relief.look({ from: facing(ground), tilt: 34, far: 2.05 });
    busy(""); mark(0.5, 0.5, name);
    history.replaceState(null, "", `#${lat.toFixed(4)},${lon.toFixed(4)},${encodeURIComponent(name)}`);
  } catch (e) {
    console.warn(e);
    if (mine === turn) busy("The ground for this place could not be loaded. Check the connection and try again.");
  }
}

// Stand on the low side, so the slopes face the viewer.
function facing({ heights: h, n }) {
  let x = 0, y = 0;
  for (let r = 0; r < n; r += 4) for (let c = 0; c < n; c += 4) { const v = h[r * n + c]; x += v * (c / (n - 1) - 0.5); y += v * (0.5 - r / (n - 1)); }
  return ((Math.atan2(-x, -y) * 180) / Math.PI + 360) % 360;
}

async function mark(u, v, name) {
  const p = G.readPoint(now.ground, now.slope, now.water, u, v), [lat, lon] = G.toLatLon(now.f, u, v), mine = ++turn;
  relief.unpin(); relief.pin(el("div", {}, el("b", {}, name || `${whole(p.height)} m`)), u, v);
  relief.route(p.slope > 3 || p.above > 40 ? G.wayDown(now.water, now.ground.n, u, v) : null, "#ffffff", 10);
  const rain = el("dd", {}, "reading…");
  const fact = (t, d) => el("div", {}, el("dt", {}, t), d instanceof Node ? d : el("dd", {}, d));
  $("#about").replaceChildren(
    el("h2", {}, name || "The point you chose"),
    el("p", { class: "note" }, `${Math.abs(lat).toFixed(4)}° ${lat < 0 ? "S" : "N"}, ${Math.abs(lon).toFixed(4)}° ${lon < 0 ? "W" : "E"}`),
    el("dl", { class: "facts" }, fact("Height above the sea", `${whole(p.height)} m`), fact("Slope here", `${Math.round(p.slope)}°`),
      fact("Ground rises within 1 km", `${whole(p.above)} m`), fact("Steep ground just above", `${Math.round(p.steep * 100)}%`),
      fact("Nearest stream", p.stream ? (p.stream.m < 30 ? "right beside it" : `${km(p.stream.m)} away`) : "none within 1 km"), fact("Rain and snow, next 3 days", rain)),
    ...says(p).map((t) => el("p", { class: "says" }, t)),
    el("p", { class: "note" }, "Click anywhere on the model to read that point. The white line is the way water would run from it."),
    el("p", { class: "note" }, "Heights are about 30 m apart, so a cut behind one house does not show. This describes the shape of the ground. It isn't a safety report: for official landslide maps see ", el("a", { href: "https://bhusanket.gsi.gov.in" }, "Bhusanket"), "."));
  try {
    const j = await (await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${lat.toFixed(3)}&longitude=${lon.toFixed(3)}&daily=precipitation_sum&forecast_days=3&timezone=Asia%2FKolkata`)).json();
    rain.textContent = `${Math.round(j.daily.precipitation_sum.reduce((a, b) => a + (b || 0), 0))} mm`;
  } catch { rain.textContent = "not available"; }
}

function says({ height, slope, above, steep, stream }) {
  if (height > 4800) return ["This is above almost every village in India. Up here the dangers are avalanches, falling ice and glacial lakes, which this map does not judge."];
  const out = [];
  if (above < 30 && slope < 8) out.push("The ground here is close to flat. Landslides are not the worry, but low flat ground can flood: watch for a river or drain nearby.");
  else {
    if (steep > 0.3) out.push(`Much of the ground just above is steeper than 30°. In long or very heavy rain, sleep on the side of the house away from the slope or, better, somewhere else.`);
    else if (slope >= 25) out.push("This spot is itself on a steep slope. Cutting into it for a road or a house takes away its support.");
    else if (above > 150) out.push(`Hills rise ${whole(above)} m within a kilometre. Look for old slide scars and boulders on the slopes above.`);
    if (stream && stream.m <= 150 && above > 150) out.push(`A stream draining ${stream.km2.toFixed(1)} km² or more passes ${stream.m < 30 ? "right beside this point" : km(stream.m) + " away"}. In the hills, mud and rock follow streams far beyond the slope that fell. Move up and away from it, not along it.`);
    if (!out.length) out.push("Nothing in the shape of the ground stands out here at this level of detail.");
  }
  return out;
}

async function disaster(place) {
  const mine = ++turn;
  busy("Loading the before and after pictures…"); $("#about").replaceChildren(); $("#found").hidden = true;
  try {
    const d = await loadDisaster(place), a = d.about;
    if (mine !== turn) return;
    now = null; relief.unpin(); relief.touched = false;
    relief.ground(d.ground); relief.pictures(d.after, d.before); side("case"); show(); busy("");
    $("#was").textContent = "Before: " + day(a.before, SHORT); $("#now").textContent = "After: " + day(a.after, SHORT);
    const view = place === "wayanad" ? { from: 34, tilt: 34, far: 2.0 } : { from: 352, tilt: 48, far: 1.95 };
    relief.look(view); line.put(1); line.sweep(0.5, 2200);
    const follow = el("button", { class: "btn main" }, "Follow the debris down");
    follow.addEventListener("click", () => {
      line.put(0); relief.route(a.way, "#b92f25", 12);
      const n = a.way.length, seat = (i) => { const p = a.way[Math.floor(i * (n - 1))], q = a.way[Math.min(Math.floor(i * (n - 1)) + 14, n - 1)]; return { at: p, from: (Math.atan2(p[0] - q[0], q[1] - p[1]) * 180) / Math.PI + 180, tilt: 24, far: 0.55 }; };
      relief.touched = true;
      const steps = [0, 0.3, 0.6, 0.9]; let k = 0;
      const next = () => { if (turn !== mine) return; if (k < steps.length) { relief.fly(seat(steps[k++]), 2000); setTimeout(next, 2100); } else relief.fly(view, 2200); };
      next();
    });
    $("#about").replaceChildren(el("h2", {}, a.event),
      el("dl", { class: "facts" }, ...[["Ground stripped bare", `at least ${a.area_ha} hectares`], ["Path of the debris", `about ${(a.run_m / 1000).toFixed(1)} km`], ["Drop from top to end", `about ${a.drop_m} m`]].map(([t, v]) => el("div", {}, el("dt", {}, t), el("dd", {}, v)))),
      el("p", {}, follow), el("p", {}, STORY[place]),
      el("p", { class: "note" }, "Measured by Avlokan from Sentinel-2 pictures, 10 m to a pixel. The position was checked against ", el("a", { href: a.source }, "a published report"), "."));
  } catch (e) { console.warn(e); if (mine === turn) busy("These pictures could not be loaded. Check the connection and try again."); }
}
const STORY = {
  wayanad: "After days of heavy rain the slope above Mundakkai failed at night. The debris did not stop at the foot of the hill. It ran on along the stream, where the houses stood. Compare the rows of roofs beside the stream before and after.",
  dharali: "Mud and rock came down the Kheer Gad stream and spread over the fan of flat land where it meets the Bhagirathi, which is where Dharali was built. The bare ground at the river's edge is new. The grey-white patches high up in the later picture are snow.",
};

let down;
relief.renderer.domElement.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; relief.touched = true; });
relief.renderer.domElement.addEventListener("pointerup", (e) => {
  if (!now || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
  const p = relief.pick(e.clientX, e.clientY);
  if (p) mark(...p.map((x) => Math.min(Math.max(x, 0), 1)));
});

$("#find").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("#q").value.trim(), at = q.match(/^(-?\d+(?:\.\d+)?)[\s,]+(-?\d+(?:\.\d+)?)$/), list = $("#found");
  if (at && Math.abs(at[1]) < 80 && Math.abs(at[2]) <= 180) return visit(+at[1], +at[2], "Your point");
  if (q.length < 2) return;
  list.hidden = false; list.replaceChildren(el("li", { style: "padding:.6rem .9rem" }, "Looking…"));
  try {
    const ask = async (extra) => (await (await fetch(`https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(q)}&count=10&language=en${extra}`)).json()).results || [];
    let some = await ask("&countryCode=IN"); if (!some.length) some = await ask("");
    const lived = (p) => (p.feature_code || "").startsWith("PPL");      // the town before the peak of the same name
    some = [...some.filter(lived), ...some.filter((p) => !lived(p))].slice(0, 6);
    list.replaceChildren(...(some.length ? some.map((p) => { const name = [p.name, p.admin2 && p.admin2 !== p.name && p.admin2, p.admin1, p.country_code !== "IN" && p.country].filter(Boolean).join(", ") + (["MT", "PK", "MTS"].includes(p.feature_code) ? " (mountain)" : ""); return el("li", {}, el("button", { type: "button", onclick: () => { $("#q").value = p.name; visit(p.latitude, p.longitude, [p.name, p.admin1].filter(Boolean).join(", ")); } }, name)); })
      : [el("li", { style: "padding:.6rem .9rem" }, "No place by that name. Try the nearest town, or paste coordinates such as 30.55, 79.56.")]));
  } catch { list.replaceChildren(el("li", { style: "padding:.6rem .9rem" }, "The search could not be reached. Coordinates still work, such as 30.55, 79.56.")); }
});
$$("[data-at]").forEach((b) => b.addEventListener("click", () => {
  if (b.dataset.at !== "here") return visit(...b.dataset.at.split(",").map(Number), b.dataset.name);
  busy("Waiting for your location…");
  navigator.geolocation.getCurrentPosition((p) => visit(p.coords.latitude, p.coords.longitude, "Your location"), () => busy("Your location was not shared. Type a place name instead."), { timeout: 15000 });
}));
$$("[data-case]").forEach((b) => b.addEventListener("click", () => disaster(b.dataset.case)));

const start = () => {
  const h = decodeURIComponent(location.hash.slice(1)), m = h.match(/^(-?[\d.]+),(-?[\d.]+),?(.*)$/);
  if (h === "wayanad" || h === "dharali") return disaster(h);
  return m ? visit(+m[1], +m[2], m[3] || "Your point") : visit(30.5554, 79.5644, "Joshimath, Uttarakhand");
};
addEventListener("hashchange", start);
start();
window.relief = relief;
