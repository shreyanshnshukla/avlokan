import { $, day, el } from "./common.js";

// The picture is turned into 512 numbers by CLIP, in this browser. A small
// classifier trained for Avlokan (photo/head.json) turns those into an answer.
const LIB = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2/dist/transformers.min.js";
const MODEL = "Xenova/clip-vit-base-patch32";
let ready;

function load(tell) {
  return ready ??= (async () => {
    const [T, head] = await Promise.all([import(LIB), fetch("photo/head.json").then((r) => r.json())]);
    T.env.allowLocalModels = false;
    const seen = {}, progress_callback = (p) => { if (p.status === "progress" && p.file.endsWith(".onnx")) { seen[p.file] = [p.loaded, p.total]; const v = Object.values(seen); tell(v.reduce((a, b) => a + b[0], 0), v.reduce((a, b) => a + b[1], 0)); } };
    const prep = await T.AutoProcessor.from_pretrained(MODEL);
    const open = (device) => T.CLIPVisionModelWithProjection.from_pretrained(MODEL, { device, dtype: "q4f16", progress_callback });
    const gpu = await navigator.gpu?.requestAdapter?.().catch(() => null);
    let net;
    try { net = await open(gpu?.features.has("shader-f16") ? "webgpu" : "wasm"); } catch { net = await open("wasm"); }
    return { T, head, prep, net };
  })().catch((e) => { ready = null; throw e; });
}

export function classify(v, head) {
  const len = Math.hypot(...v), z = head.classes.map((_, k) => head.bias[k] + head.weights[k].reduce((s, w, i) => s + (w * v[i]) / len, 0)), top = Math.max(...z);
  const e = z.map((x) => Math.exp(x - top)), sum = e.reduce((a, b) => a + b, 0);
  return head.classes.map((name, k) => ({ name, p: e[k] / sum })).sort((a, b) => b.p - a.p);
}

const SAY = {
  landslide: { name: "Landslide", say: "This looks like a landslide", id: "landslide", todo: ["If it's fresh, keep well away. More can fall without warning.", "Tell people below it and beside the stream.", "Call 112 if anyone may be trapped or a road is blocked. Otherwise tell your district control room on 1077."] },
  flood: { name: "Flood", say: "This looks like flooding", id: "flood", todo: ["Don't walk or drive into it, however shallow it looks.", "Move people and animals to higher ground now, while the way is open.", "Stay away from wires and poles standing in water. Call 112 if someone is cut off."] },
  damage: { name: "Damaged building", say: "This looks like damage to a building or road", id: "earthquake", todo: ["Stay out of a building that has shifted, leans or has wide new cracks.", "New cracks on a hillside can mean the ground itself is moving. Leave, and tell the district control room on 1077.", "Have a civil engineer look before anyone sleeps there again."] },
  ordinary: { name: "Nothing unusual", say: "Nothing here looks like a disaster", id: "landslide", todo: ["The check can miss things, above all small cracks and early signs.", "Go by what you see and hear on the spot, not by this answer."] },
};

async function check(file) {
  if (!file) return;
  if (!file.type.startsWith("image/")) return void $("#out").replaceChildren(el("p", {}, "That file isn't a photo. Choose a JPG, PNG or WebP picture."));
  const url = URL.createObjectURL(file), pic = $("#pic");
  const shown = new Promise((ok, no) => { pic.onload = ok; pic.onerror = no; });
  pic.src = url; pic.hidden = false; $("#empty").hidden = true;
  const bar = el("progress", { max: 1 }), note = el("p", {}, "Looking at the photo…");
  $("#out").replaceChildren(note, bar);
  try {
    await shown;
    const c = document.createElement("canvas"), s = Math.min(1, 1024 / Math.max(pic.naturalWidth, pic.naturalHeight));
    c.width = Math.max(1, Math.round(pic.naturalWidth * s)); c.height = Math.max(1, Math.round(pic.naturalHeight * s));
    const g = c.getContext("2d", { willReadFrequently: true }); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(pic, 0, 0, c.width, c.height);
    const { T, head, prep, net } = await load((got, all) => { bar.value = got / all; note.textContent = `Downloading the model, ${Math.round(got / 1e6)} of ${Math.round(all / 1e6)} MB. This happens once.`; });
    note.textContent = "Looking at the photo…"; bar.removeAttribute("value");
    const o = await net(await prep(new T.RawImage(g.getImageData(0, 0, c.width, c.height).data, c.width, c.height, 4).rgb()));
    const got = classify(Array.from(o.image_embeds.data), head);
    window.lastCheck = got;
    show(got, head);
    where(file);
  } catch (e) {
    console.warn(e);
    const shownOk = pic.naturalWidth > 0;
    $("#out").replaceChildren(el("p", {}, shownOk ? "The model could not be loaded. Check the connection and choose the photo again. An old phone may not have enough memory for it." : "This browser can't open that photo format. Save it as JPG and try again."));
  }
}

function show(got, head) {
  const [a, b] = got, sure = a.p >= head.sure, s = SAY[a.name];
  $("#out").replaceChildren(
    el("h2", { class: "verdict" }, sure ? s.say : "The check can't tell"),
    el("p", {}, sure ? (a.p >= 0.9 ? "The check is fairly sure of this." : "The check is not very sure. Look again yourself.") : `It could be ${SAY[a.name].name.toLowerCase()} or ${SAY[b.name].name.toLowerCase()}. A closer or wider photo in daylight may help.`),
    el("dl", { class: "scores" }, ...got.map((r, i) => el("div", { class: i === 0 && sure ? "top " + r.name : "" }, el("dt", {}, SAY[r.name].name), el("dd", { class: "bar" }, el("i", { style: `width:${r.p * 100}%` })), el("dd", {}, Math.round(r.p * 100) + "%")))),
    ...(sure ? [el("h3", {}, "What to do"), el("ul", {}, ...s.todo.map((t) => el("li", {}, t))), el("p", {}, el("a", { href: `ready.html#${s.id}` }, a.name === "ordinary" ? "Signs to watch for" : "Full advice"))] : []),
    el("div", { id: "place" }));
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

async function where(file) {
  let x = {};
  try { x = readExif(await file.slice(0, 262144).arrayBuffer()); } catch { /* a damaged EXIF block tells nothing */ }
  const box = $("#place"), d = x.taken?.match(/^(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d)/);
  const taken = d ? `Taken on ${day(`${d[1]}-${d[2]}-${d[3]}T12:00:00+05:30`)} at ${d[4]}:${d[5]}. ` : "";
  if (x.lat == null) return void box.append(el("h3", {}, "Where it was taken"), el("p", {}, taken + "The file doesn't say where. Turn on location in the camera app, and use the original file instead of one sent through WhatsApp."));
  const rain = el("span"), at = `${x.lat.toFixed(4)}, ${x.lon.toFixed(4)}`;
  box.append(el("h3", {}, "Where it was taken"), el("p", {}, `${taken}The camera saved this position: ${at}. `, rain), el("p", {}, el("a", { class: "btn", href: `explore.html#${x.lat.toFixed(4)},${x.lon.toFixed(4)},${encodeURIComponent("Where the photo was taken")}` }, "See this place in 3D")));
  try {
    const j = await (await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${x.lat.toFixed(3)}&longitude=${x.lon.toFixed(3)}&daily=precipitation_sum&forecast_days=3&timezone=auto`)).json();
    rain.textContent = `About ${Math.round(j.daily.precipitation_sum.reduce((a, b) => a + (b || 0), 0))} mm of rain is forecast there in the next three days.`;
  } catch { /* the position is still useful alone */ }
}

for (const id of ["#file", "#cam"]) $(id).addEventListener("change", (e) => { check(e.target.files[0]); e.target.value = ""; });
const drop = $("#drop");
for (const t of ["dragover", "dragenter"]) drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); });
for (const t of ["dragleave", "drop"]) drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); });
drop.addEventListener("drop", (e) => check(e.dataTransfer.files[0]));
addEventListener("paste", (e) => { const f = [...(e.clipboardData?.files || [])][0]; if (f) check(f); });
window.checkPhoto = check;
