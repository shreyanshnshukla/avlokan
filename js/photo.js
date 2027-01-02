import { $, day, el } from "./common.js?ffdfe39615";

// SigLIP 2, an image model by Google, turns the picture into 768 numbers here
// in the browser. A small network trained for Avlokan (photo/head.*) turns those
// into an answer, and a second one says which parts of the photo led to it.
const LIB = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2/dist/transformers.min.js";
const MODEL = "onnx-community/siglip2-base-patch16-224-ONNX", SIDE = 224;
let ready;

// head.bin holds the numbers one after another, in the order given in head.json.
export function readHead(info, buf) {
  const f = new Float32Array(buf), out = { ...info };
  let at = 0;
  for (const [name, n] of info.parts) { out[name] = f.subarray(at, at + n); at += n; }
  if (at !== f.length) throw new Error("head.bin doesn't match head.json");
  return out;
}

function load(tell) {
  return ready ??= (async () => {
    const got = (r) => { if (!r.ok) throw new Error(r.url); return r; };
    const [T, info] = await Promise.all([import(LIB), fetch("photo/head.json").then((r) => got(r).json())]);
    const head = readHead(info, await (await fetch(`photo/head.bin?${info.made}`).then(got)).arrayBuffer());
    T.env.allowLocalModels = false;
    const seen = {}, progress_callback = (p) => { if (p.status === "progress" && p.file.endsWith(".onnx")) { seen[p.file] = [p.loaded, p.total]; const v = Object.values(seen); tell(v.reduce((a, b) => a + b[0], 0), v.reduce((a, b) => a + b[1], 0)); } };
    const open = (device) => T.SiglipVisionModel.from_pretrained(MODEL, { device, dtype: "q4f16", progress_callback });
    const gpu = await navigator.gpu?.requestAdapter?.().catch(() => null);
    let net;
    try { net = await open(gpu?.features.has("shader-f16") ? "webgpu" : "wasm"); } catch { net = await open("wasm"); }
    return { T, head, net };
  })().catch((e) => { ready = null; throw e; });
}

const softmax = (z) => { const top = Math.max(...z), e = z.map((x) => Math.exp(x - top)), sum = e.reduce((a, b) => a + b, 0); return e.map((x) => x / sum); };

export function classify(v, head) {
  const d = v.length, k = Math.sqrt(d) / Math.hypot(...v), c = head.classes.length, h = head.hidden, mean = new Array(c).fill(0);
  for (let m = 0; m < head.nets; m++) {
    const a1 = m * h * d, a2 = m * c * h, mid = new Float32Array(h), z = [];
    for (let i = 0; i < h; i++) { let s = head.b1[m * h + i]; for (let j = 0; j < d; j++) s += head.w1[a1 + i * d + j] * v[j] * k; mid[i] = Math.max(s, 0); }
    for (let i = 0; i < c; i++) { let s = head.b2[m * c + i]; for (let j = 0; j < h; j++) s += head.w2[a2 + i * h + j] * mid[j]; z.push(s / head.calm); }
    softmax(z).forEach((p, i) => { mean[i] += p / head.nets; });
  }
  return head.classes.map((name, i) => ({ name, p: mean[i] })).sort((a, b) => b.p - a.p);
}

// How strongly each of the 14 x 14 parts of the photo speaks for this answer and against "ordinary".
export function parts(tokens, d, name, head) {
  const k = head.classes.indexOf(name) * d, o = head.classes.indexOf("ordinary") * d, out = [];
  for (let t = 0; t < tokens.length; t += d) {
    let len = 0, s = 0;
    for (let j = 0; j < d; j++) { const x = tokens[t + j]; len += x * x; s += x * (head.wp[k + j] - head.wp[o + j]); }
    out.push(s / Math.sqrt(len));
  }
  return out;
}

const SAY = {
  landslide: { name: "Landslide", say: "This looks like a landslide", id: "landslide", todo: ["If it's fresh, keep well away. More can fall without warning.", "Tell people below it and beside the stream.", "Call 112 if anyone may be trapped or a road is blocked. Otherwise tell your district control room on 1077."] },
  flood: { name: "Flood", say: "This looks like flooding", id: "flood", todo: ["Don't walk or drive into it, however shallow it looks.", "Move people and animals to higher ground now, while the way is open.", "Stay away from wires and poles standing in water. Call 112 if someone is cut off."] },
  fire: { name: "Fire", say: "This looks like a fire", id: "fire", todo: ["Get everyone out and away from the smoke. Never go back in.", "Call 101 for the fire service or 112.", "In a forest, move away early, downhill if you can, to bare or wet ground."] },
  damage: { name: "Damaged building", say: "This looks like damage to a building or road", id: "earthquake", todo: ["Stay out of a building that has shifted, leans or has wide new cracks.", "New cracks on a hillside can mean the ground itself is moving. Leave, and tell the district control room on 1077.", "Have a civil engineer look before anyone sleeps there again."] },
  crack: { name: "Crack", say: "This looks like a crack", id: "landslide", todo: ["Mark both ends with a pencil and write the date. A crack that grows needs an engineer.", "Wider than a pencil, slanting, or with one side pushed out: ask a civil engineer now.", "New cracks in the ground, or in several houses on one slope, can mean the hill is moving. Leave, and tell the district control room on 1077."] },
  ordinary: { name: "Nothing unusual", say: "Nothing here looks like a disaster", id: "landslide", todo: ["The check can miss things, above all small cracks and early signs.", "Go by what you see and hear on the spot, not by this answer."] },
};

// The model wants 224 x 224. Halving step by step keeps thin cracks from vanishing.
function small(pic) {
  let w = pic.naturalWidth, h = pic.naturalHeight, from = pic;
  const paint = (cw, ch) => { const c = document.createElement("canvas"); c.width = cw; c.height = ch; const g = c.getContext("2d", { willReadFrequently: true }); g.fillStyle = "#fff"; g.fillRect(0, 0, cw, ch); g.imageSmoothingQuality = "high"; g.drawImage(from, 0, 0, cw, ch); return c; };
  while (w > SIDE * 2 || h > SIDE * 2) { w = Math.max(SIDE, Math.round(w / 2)); h = Math.max(SIDE, Math.round(h / 2)); from = paint(w, h); }
  const px = paint(SIDE, SIDE).getContext("2d").getImageData(0, 0, SIDE, SIDE).data, x = new Float32Array(3 * SIDE * SIDE), n = SIDE * SIDE;
  for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) x[c * n + i] = px[i * 4 + c] / 127.5 - 1;
  return x;
}

let turn = 0;
async function check(file, credit) {
  if (!file) return;
  if (!file.type.startsWith("image/")) return void $("#out").replaceChildren(el("p", {}, "That file isn't a photo. Choose a JPG, PNG or WebP picture."));
  const mine = ++turn, url = URL.createObjectURL(file), pic = $("#pic");
  const shown = new Promise((ok, no) => { pic.onload = ok; pic.onerror = no; });
  pic.src = url; $("#shot").hidden = false; $("#empty").hidden = true; $("#where").hidden = true; $("#wherebar").hidden = true;
  $("#credit").replaceChildren(...(credit ? [credit.author + ", ", el("a", { href: credit.page }, "Wikimedia Commons"), ", " + credit.licence] : []));
  const bar = el("progress", { max: 1 }), note = el("p", {}, ready ? "Looking at the photo…" : "Getting the model ready…");
  $("#out").replaceChildren(note, bar);
  try {
    await shown;
    const x = small(pic);
    const { T, head, net } = await load((got, all) => { bar.value = got / all; note.textContent = `Downloading the model, ${Math.round(got / 1e6)} of ${Math.round(all / 1e6)} MB. This happens once.`; });
    if (mine !== turn) return;
    note.textContent = "Looking at the photo…"; bar.removeAttribute("value");
    const o = await net({ pixel_values: new T.Tensor("float32", x, [1, 3, SIDE, SIDE]) });
    if (mine !== turn) return;
    const v = Array.from(o.pooler_output.data), got = classify(v, head);
    window.lastCheck = got;
    show(got, head);
    if (got[0].p >= head.sure && got[0].name !== "ordinary") light(parts(o.last_hidden_state.data, v.length, got[0].name, head), SAY[got[0].name].name.toLowerCase());
    where(file, got, head);
  } catch (e) {
    if (mine !== turn) return;
    console.warn(e);
    const shownOk = pic.naturalWidth > 0;
    $("#out").replaceChildren(el("p", {}, shownOk ? "The model could not be loaded. Check the connection and choose the photo again. An old phone may not have enough memory for it." : "This browser can't open that photo format. Save it as JPG and try again."));
  } finally { setTimeout(() => URL.revokeObjectURL(url), 6e4); }
}

// One bright spot alone means little, so each part is averaged with its neighbours.
export function smooth(s) {
  const n = Math.sqrt(s.length), k = [1, 2, 1];
  return s.map((_, i) => {
    let sum = 0, all = 0;
    for (let a = -1; a < 2; a++) for (let b = -1; b < 2; b++) { const r = Math.floor(i / n) + a, c = (i % n) + b; if (r >= 0 && c >= 0 && r < n && c < n) { const w = k[a + 1] * k[b + 1]; sum += w * s[r * n + c]; all += w; } }
    return sum / all;
  });
}

// Darken the parts of the photo that did not lead to the answer.
function light(raw, name) {
  const s = smooth(raw), n = Math.sqrt(s.length), sorted = [...s].sort((a, b) => a - b), lo = sorted[Math.floor(s.length * 0.5)], hi = sorted[Math.floor(s.length * 0.93)];
  const c = document.createElement("canvas"); c.width = c.height = n;
  const g = c.getContext("2d"), im = g.createImageData(n, n);
  s.forEach((v, i) => { const t = Math.min(1, Math.max(0, (v - lo) / (hi - lo || 1))); im.data.set([12, 24, 28, 175 * (1 - t * t * (3 - 2 * t))], i * 4); });
  g.putImageData(im, 0, 0);
  const out = $("#where"), pic = $("#pic"); out.width = 560; out.height = Math.round(560 * pic.naturalHeight / pic.naturalWidth);
  const h = out.getContext("2d"); h.imageSmoothingEnabled = true; h.imageSmoothingQuality = "high"; h.clearRect(0, 0, out.width, out.height); h.drawImage(c, 0, 0, out.width, out.height);
  const b = $("#wherebtn"), set = (on) => { out.hidden = !on; b.setAttribute("aria-pressed", String(on)); b.textContent = on ? "Show the plain photo" : "Show where"; };
  $("#wherenote").textContent = `The brighter parts are what most made the check say ${name}. It's a rough guide, not an outline.`;
  b.onclick = () => set(out.hidden); set(true); $("#wherebar").hidden = false;
}

function show(got, head) {
  const [a, b] = got, sure = a.p >= head.sure, s = SAY[a.name];
  $("#out").replaceChildren(
    el("h2", { class: "verdict" }, sure ? s.say : "The check can't tell"),
    el("p", {}, sure ? (a.p >= 0.9 ? "The check is fairly sure of this." : "The check is not very sure. Look again yourself.") : `It could be ${SAY[a.name].name.toLowerCase()} or ${SAY[b.name].name.toLowerCase()}. A closer or wider photo in daylight may help.`),
    el("dl", { class: "scores" }, ...got.map((r, i) => el("div", { class: i === 0 && sure ? "top " + r.name : "" }, el("dt", {}, SAY[r.name].name), el("dd", { class: "bar" }, el("i", { style: `width:${r.p * 100}%` })), el("dd", {}, Math.round(r.p * 100) + "%")))),
    ...(sure ? [el("h3", {}, "What to do"), el("ul", {}, ...s.todo.map((t) => el("li", {}, t))), el("p", {}, el("a", { href: `ready.html#${s.id}` }, a.name === "ordinary" || a.name === "crack" ? "Signs to watch for" : "Full advice"))] : []),
    el("div", { id: "place" }), el("div", { id: "tell" }));
}

// Position and time from the photo's EXIF block, if the camera wrote them.
export function readExif(buf) {
  const v = new DataView(buf);
  if (v.byteLength < 12 || v.getUint16(0) !== 0xffd8) return {};
  for (let p = 2; p + 4 < v.byteLength;) {
    const m = v.getUint16(p), size = v.getUint16(p + 2);
    if (m === 0xffe1 && v.getUint32(p + 4) === 0x45786966) {
      const t = p + 10, le = v.getUint16(t) === 0x4949, u16 = (o) => v.getUint16(t + o, le), u32 = (o) => v.getUint32(t + o, le);
      const dir = (o) => { const out = {}; for (let i = 0, n = u16(o); i < n; i++) { const e = o + 2 + i * 12; out[u16(e)] = { type: u16(e + 2), n: u32(e + 4), at: e + 8 }; } return out; };
      const str = (e) => { const o = e.n > 4 ? u32(e.at) : e.at; let s = ""; for (let i = 0; i < e.n - 1; i++) s += String.fromCharCode(v.getUint8(t + o + i)); return s; };
      const deg = (e) => { const o = u32(e.at), r = [0, 8, 16].map((k) => u32(o + k) / (u32(o + k + 4) || 1)); return r[0] + r[1] / 60 + r[2] / 3600; };
      const main = dir(u32(4)), out = {};
      if (main[0x8769]) { const x = dir(u32(main[0x8769].at)); if (x[0x9003]) out.taken = str(x[0x9003]); }
      if (main[0x8825]) { const g = dir(u32(main[0x8825].at)); if (g[2] && g[4]) { const lat = deg(g[2]) * (g[1] && str(g[1]) === "S" ? -1 : 1), lon = deg(g[4]) * (g[3] && str(g[3]) === "W" ? -1 : 1); if ((lat || lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) Object.assign(out, { lat, lon }); } }
      return out;
    }
    if ((m & 0xff00) !== 0xff00) break;
    p += 2 + size;
  }
  return {};
}

async function where(file, got, head) {
  let x = {};
  try { x = readExif(await file.slice(0, 262144).arrayBuffer()); } catch { /* a damaged EXIF block tells nothing */ }
  const box = $("#place"), d = x.taken?.match(/^(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d)/);
  if (!box) return;
  const when = d ? `${day(`${d[1]}-${d[2]}-${d[3]}T12:00:00+05:30`)} at ${d[4]}:${d[5]}` : "", taken = when ? `Taken on ${when}. ` : "";
  if (got[0].p >= head.sure && got[0].name !== "ordinary") tell(got[0], x, when);
  if (x.lat == null) return void box.append(el("h3", {}, "Where it was taken"), el("p", {}, taken + "The file doesn't say where. Turn on location in the camera app, and use the original file instead of one sent through WhatsApp."));
  const rain = el("span"), at = `${x.lat.toFixed(4)}, ${x.lon.toFixed(4)}`;
  box.append(el("h3", {}, "Where it was taken"), el("p", {}, `${taken}The camera saved this position: ${at}. `, rain), el("p", {}, el("a", { class: "btn", href: `explore.html#${x.lat.toFixed(4)},${x.lon.toFixed(4)},${encodeURIComponent("Where the photo was taken")}` }, "See this place in 3D")));
  try {
    const j = await (await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${x.lat.toFixed(3)}&longitude=${x.lon.toFixed(3)}&daily=precipitation_sum&forecast_days=3&timezone=auto`)).json();
    rain.textContent = `About ${Math.round(j.daily.precipitation_sum.reduce((a, b) => a + (b || 0), 0))} mm of rain is forecast there in the next three days.`;
  } catch { /* the position is still useful alone */ }
}

// A message the person can edit and send themselves. Nothing leaves the page on its own.
export function message(name, at, when) {
  const what = { landslide: "a landslide", flood: "flooding", fire: "a fire", damage: "damage to a building or road", crack: "a crack in a wall or in the ground" }[name];
  return [`I have a photo that seems to show ${what}.`, at ? `Place: https://maps.google.com/?q=${at.lat.toFixed(5)},${at.lon.toFixed(5)}` : "Place: ", when ? `Photo taken: ${when}` : "", "I have not been able to confirm it. Please check.", "Emergency number: 112"].filter(Boolean).join("\n");
}

function tell(a, at, when) {
  const text = el("textarea", { rows: 6, "aria-label": "Message to send" }), said = el("span", { role: "status", class: "note" });
  text.value = message(a.name, at.lat != null ? at : null, when);
  const copy = el("button", { class: "btn", onclick: async () => { try { await navigator.clipboard.writeText(text.value); said.textContent = "Copied."; } catch { text.select(); said.textContent = "Press Ctrl+C to copy."; } } }, "Copy");
  const send = navigator.share && el("button", { class: "btn main", onclick: () => navigator.share({ text: text.value }).catch(() => {}) }, "Share");
  const here = at.lat == null && navigator.geolocation && el("button", { class: "btn", onclick: () => { said.textContent = "Finding your position…"; navigator.geolocation.getCurrentPosition((p) => { text.value = message(a.name, { lat: p.coords.latitude, lon: p.coords.longitude }, when); said.textContent = "Added where you are now. Change it if the photo is from somewhere else."; }, () => { said.textContent = "Your position isn't available. Type the place instead."; }, { timeout: 15000 }); } }, "Add my location");
  $("#tell").replaceChildren(el("h3", {}, "Tell someone"), el("p", {}, "If people are in danger, call 112 first. Otherwise you can send this to your panchayat, ward office or family."), text, el("p", { class: "pickers" }, send, copy, here), said);
}

async function samples() {
  try {
    const list = await (await fetch("photo/samples.json")).json();
    $("#samples").replaceChildren(...list.map((x) => el("button", { "aria-label": `Try the photo: ${x.alt}`, onclick: async () => { const b = await (await fetch(`photo/${x.file}`)).blob(); check(new File([b], x.file, { type: "image/jpeg" }), x); if (innerWidth <= 960) $("#drop").scrollIntoView({ block: "start" }); } }, el("img", { src: `photo/${x.file}`, alt: "", loading: "lazy", width: 160, height: 120 }))));
    $("#try").hidden = false;
  } catch { /* the page works without samples */ }
}
samples();

for (const id of ["#file", "#cam"]) $(id).addEventListener("change", (e) => { check(e.target.files[0]); e.target.value = ""; });
const drop = $("#drop");
for (const t of ["dragover", "dragenter"]) drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); });
for (const t of ["dragleave", "drop"]) drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); });
drop.addEventListener("drop", (e) => check(e.dataTransfer.files[0]));
addEventListener("paste", (e) => { const f = [...(e.clipboardData?.files || [])][0]; if (f) check(f); });
window.checkPhoto = check;
