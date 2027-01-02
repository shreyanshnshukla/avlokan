import { $, ago, clock, day, el, keep, safe } from "./common.js?ffdfe39615";

const fill = (id, rows) => $(id).replaceChildren(...rows);
const sentence = (t) => (t === t.toUpperCase() ? t.charAt(0) + t.slice(1).toLowerCase() : t);

async function hero() {
  const box = $("#model");
  try {
    const { Relief, divider, loadDisaster } = await import("./relief.js?ffdfe39615");
    const d = await loadDisaster("wayanad"), m = new Relief(box, { zoom: false });
    m.ground(d.ground); m.pictures(d.after, d.before);
    $("#day0").textContent = day(d.about.before); $("#day1").textContent = day(d.about.after);
    const place = () => {
      const wide = innerWidth > 960;
      m.look(wide ? { from: 34, tilt: 34, far: 1.78, at: [0.5, 0.47], lift: 0.08 } : { from: 34, tilt: 40, far: 1.6, at: [0.5, 0.5], lift: -0.02 });
      const w = box.clientWidth, h = box.clientHeight;
      m.camera.setViewOffset(w, h, wide ? -w * 0.19 : 0, wide ? -h * 0.06 : 0, w, h); m.draw();
    };
    place();
    m.controls.addEventListener("start", () => { m.touched = true; });
    addEventListener("resize", () => { if (!m.touched) place(); });
    const pin = (text, u, v) => m.pin(el("div", {}, el("b", {}, text)), u, v, 20);
    pin("Where it broke away", ...d.about.way[2]);
    pin("Mundakkai", 0.535, 0.535); pin("Chooralmala", 0.645, 0.25);
    const line = divider(m, $("#divider"), 1);
    // It starts on the day before, crosses the slide and stops just past it.
    m.camera.updateMatrixWorld();
    const edge = Math.min(...d.about.way.map(([u, v]) => (m.point(u, v).project(m.camera).x + 1) / 2));
    line.sweep(Math.max(edge - 0.035, 0.08), 3200);
    window.relief = m;
  } catch (e) {
    console.warn(e);
    box.style.background = "url(3d/wayanad/after.jpg) center/cover"; $("#divider").hidden = true;
    $("#day0").parentElement.hidden = true;
  }
}

let warnings = [], open = false;
function showWarnings() {
  const s = $("#state").value, here = warnings.filter((w) => !s || w.state === s), some = open ? here : here.slice(0, 7);
  fill("#warnings", some.length ? some.map((w) => el("li", { class: `warn ${w.severity}` }, el("div", {},
    el("p", {}, safe(w.link) ? el("a", { href: w.link, rel: "noopener" }, sentence(w.title)) : sentence(w.title)),
    el("p", { class: "note" }, [w.by, w.severity && w.severity !== "Unknown" && w.severity.toLowerCase(), w.until ? `until ${clock(w.until)}, ${day(w.until, { day: "numeric", month: "short" })}` : w.at && ago(w.at)].filter(Boolean).join(", ")),
    ["Severe", "Extreme"].includes(w.severity) && w.do && w.do.length > 32 && el("p", { class: "do" }, w.do))))
    : [el("li", {}, s ? `No warnings in force for ${s} in the national feed.` : "No warnings in force in the national feed.")]);
  $("#allwarnings").hidden = here.length <= 7;
  $("#allwarnings").textContent = open ? "Show fewer" : `Show all ${here.length}`;
}

const RARE = { Warning: "very unusual", Watch: "unusual", Normal: "normal" };
function showRain(r) {
  if (!r.places) return fill("#rain", [el("li", { class: "note" }, "The rain forecast could not be read today.")]);
  const odd = r.places.filter((p) => p.level > 0), some = odd.length ? odd.slice(0, 7) : r.places.slice(0, 4);
  fill("#rain", [...some.map((p) => el("li", { class: p.level_name }, el("span", {}, el("strong", {}, p.district), ", " + p.state),
    el("span", {}, `${Math.round(p.mm)} mm in ${p.hours} h, ${RARE[p.level_name]}`), el("span", { class: "bar", "aria-hidden": "true" }, el("i", { style: `width:${Math.min(p.share, 1.4) / 1.4 * 100}%` })))),
    el("li", { class: "note" }, odd.length ? `The other ${r.places.length - some.length} of ${r.places.length} districts watched are ${odd.length > some.length ? "less unusual" : "normal"}.` : `All ${r.places.length} hill districts watched are normal.`)]);
}

function showNews(n) {
  fill("#news", n.list?.length ? n.list.slice(0, 14).map((a) => el("li", {}, el("p", {}, el("a", { href: safe(a.link), rel: "noopener" }, a.title)), el("p", { class: "note" }, `${a.by.replace(/^www\./, "")}, ${ago(a.at)}`)))
    : [el("li", { class: "note" }, "No headlines could be read today.")]);
}

async function today() {
  $("#todayhead").textContent = `Today in India, ${day(Date.now(), { day: "numeric", month: "long" })}`;
  try {
    const t = await (await fetch("data/today.json", { cache: "no-cache" })).json();
    warnings = t.warnings?.list || [];
    const states = [...new Set(warnings.map((w) => w.state).filter(Boolean))].sort(), mine = keep.get("state");
    if (mine && !states.includes(mine)) states.push(mine);
    $("#state").append(...states.sort().map((s) => el("option", { value: s }, `${s} (${warnings.filter((w) => w.state === s).length})`)));
    if (mine) $("#state").value = mine;
    if (t.warnings?.list) showWarnings();
    else fill("#warnings", [el("li", {}, "The national feed could not be read. See ", el("a", { href: "https://sachet.ndma.gov.in" }, "sachet.ndma.gov.in"), " for warnings in force.")]);
    showRain(t.rain || {}); showNews(t.news || {});
    const old = Date.now() - new Date(t.at) > 30 * 36e5;
    $("#read").textContent = (warnings.length ? `${warnings.length} official warnings in force. ` : "") + `Last read ${ago(t.at)}.` + (old ? " This is out of date: check the official sites." : "");
  } catch (e) {
    console.warn(e);
    $("#read").textContent = "Today's page could not be read.";
    fill("#warnings", [el("li", {}, "For warnings in force, see ", el("a", { href: "https://sachet.ndma.gov.in" }, "sachet.ndma.gov.in"), ".")]);
    showRain({}); showNews({});
  }
}

async function quakes() {
  try {
    const from = new Date(Date.now() - 7 * 864e5).toISOString().slice(0, 19);
    const j = await (await fetch(`https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime=${from}&minlatitude=6&maxlatitude=37.5&minlongitude=67&maxlongitude=98.5&minmagnitude=4&orderby=time&limit=30`)).json();
    const few = j.features.sort((a, b) => b.properties.time - a.properties.time).slice(0, 5);
    fill("#quakes", [...few.map(({ properties: p }) => el("li", {}, el("p", {}, el("strong", {}, `Magnitude ${p.mag.toFixed(1)}`), ` ${p.place}`), el("p", { class: "note" }, `${day(p.time, { weekday: "long", day: "numeric", month: "short" })}, ${clock(p.time)}`))),
      el("li", { class: "note" }, few.length ? "In and around India, magnitude 4 and above. " : "None of magnitude 4 or above in or around India. ", "Source: ", el("a", { href: "https://earthquake.usgs.gov/earthquakes/map/" }, "USGS"))]);
  } catch { fill("#quakes", [el("li", { class: "note" }, "The earthquake list could not be read. See ", el("a", { href: "https://seismo.gov.in" }, "seismo.gov.in"), ".")]); }
}

$("#state").addEventListener("change", (e) => { keep.set("state", e.target.value); open = false; showWarnings(); });
$("#allwarnings").addEventListener("click", () => { open = !open; showWarnings(); });
hero(); today(); quakes();
