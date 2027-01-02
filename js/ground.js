// Any place on Earth as a relief model, and what its shape says: slope, height
// above, streams. Everything is worked out here, in the visitor's browser.
//   height   Terrain Tiles on AWS (SRTM and others), about 30 m detail in India
//   picture  Sentinel-2 cloudless by EOX, 10 m detail, a blend of 2024

const TERRAIN = (z, x, y) => `https://s3.amazonaws.com/elevation-tiles-prod/terrarium/${z}/${x}/${y}.png`;
const PICTURE = (z, x, y) => `https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/${z}/${y}/${x}.jpg`;
const R = 6378137, RAD = Math.PI / 180;

const mercator = (lat, lon) => [(lon + 180) / 360, (1 - Math.asinh(Math.tan(lat * RAD)) / Math.PI) / 2];
export const lonlat = (x, y) => [Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) / RAD, x * 360 - 180];

// The square of `span` metres around a place, in web map units (0 to 1).
export function frame(lat, lon, span) {
  const [x, y] = mercator(lat, lon), half = span / (2 * Math.PI * R * Math.cos(lat * RAD)) / 2;
  return { x0: x - half, y0: y - half, size: half * 2, lat, lon, span };
}
export const toLatLon = (f, u, v) => lonlat(f.x0 + u * f.size, f.y0 + v * f.size);

async function mosaic(f, z, url, px, smooth) {
  const n = 2 ** z, ts = 256, x0 = Math.floor(f.x0 * n), y0 = Math.floor(f.y0 * n);
  const x1 = Math.floor((f.x0 + f.size) * n), y1 = Math.floor((f.y0 + f.size) * n);
  const big = document.createElement("canvas");
  big.width = (x1 - x0 + 1) * ts; big.height = (y1 - y0 + 1) * ts;
  const g = big.getContext("2d", { willReadFrequently: !smooth });
  let missing = 0;
  const jobs = [];
  for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) jobs.push((async () => {
    for (let i = 0; i < 3; i++) {
      try {
        const r = await fetch(url(z, ((x % n) + n) % n, y));
        if (!r.ok) throw new Error(r.status);
        const b = await createImageBitmap(await r.blob(), { colorSpaceConversion: "none", premultiplyAlpha: "none" });
        return g.drawImage(b, (x - x0) * ts, (y - y0) * ts);
      } catch { await new Promise((ok) => setTimeout(ok, 400 * (i + 1))); }
    }
    missing++;
  })());
  await Promise.all(jobs);
  if (missing > jobs.length / 3) throw new Error("tiles");
  const cut = { x: (f.x0 * n - x0) * ts, y: (f.y0 * n - y0) * ts, s: f.size * n * ts };
  if (!smooth) return { data: g.getImageData(0, 0, big.width, big.height), cut };
  const out = document.createElement("canvas");
  out.width = out.height = px;
  const o = out.getContext("2d"); o.imageSmoothingQuality = "high";
  o.drawImage(big, cut.x, cut.y, cut.s, cut.s, 0, 0, px, px);
  return out;
}

export async function heights(f, n = 321) {
  const { data: { data, width, height }, cut } = await mosaic(f, 13, TERRAIN);
  const m = (x, y) => { const i = (Math.min(Math.max(y, 0), height - 1) * width + Math.min(Math.max(x, 0), width - 1)) * 4; return data[i] * 256 + data[i + 1] + data[i + 2] / 256 - 32768; };
  const out = new Float32Array(n * n);
  let low = Infinity;
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    const x = cut.x + (c / (n - 1)) * cut.s - 0.5, y = cut.y + (r / (n - 1)) * cut.s - 0.5, a = Math.floor(x), b = Math.floor(y), p = x - a, q = y - b;
    const h = (m(a, b) * (1 - p) + m(a + 1, b) * p) * (1 - q) + (m(a, b + 1) * (1 - p) + m(a + 1, b + 1) * p) * q;
    out[r * n + c] = h; if (h < low) low = h;
  }
  return { heights: out, n, span: f.span, low };
}

export const picture = (f, px = 1536) => mosaic(f, 14, PICTURE, px, true);

export function slopes({ heights: h, n, span }) {
  const d = span / (n - 1), out = new Float32Array(n * n);
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    const c0 = Math.max(c - 1, 0), c1 = Math.min(c + 1, n - 1), r0 = Math.max(r - 1, 0), r1 = Math.min(r + 1, n - 1);
    out[r * n + c] = Math.atan(Math.hypot((h[r * n + c1] - h[r * n + c0]) / ((c1 - c0) * d), (h[r1 * n + c] - h[r0 * n + c]) / ((r1 - r0) * d))) / RAD;
  }
  return out;
}

// Where water goes: fill hollows from the edges inwards, lowest first, so every
// point has a way out; then add up the ground that drains through each point.
export function water({ heights: h, n, span }) {
  const N = n * n, to = new Int32Array(N).fill(-1), order = new Int32Array(N), key = new Float32Array(N), heap = new Int32Array(N + 1);
  let size = 0, k = 0;
  const push = (i) => { let p = ++size; while (p > 1 && key[heap[p >> 1]] > key[i]) { heap[p] = heap[p >> 1]; p >>= 1; } heap[p] = i; };
  const pop = () => {
    const top = heap[1], last = heap[size--]; let p = 1;
    for (;;) { let c = p * 2; if (c > size) break; if (c < size && key[heap[c + 1]] < key[heap[c]]) c++; if (key[heap[c]] >= key[last]) break; heap[p] = heap[c]; p = c; }
    heap[p] = last; return top;
  };
  for (let i = 0; i < n; i++) for (const j of [i, N - n + i, i * n, i * n + n - 1]) if (to[j] < 0) { to[j] = j; key[j] = h[j]; push(j); }
  while (size) {
    const i = pop(), r = (i / n) | 0, c = i % n; order[k++] = i;
    for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
      const a = r + dr, b = c + dc, j = a * n + b;
      if (a < 0 || b < 0 || a >= n || b >= n || to[j] >= 0) continue;
      to[j] = i; key[j] = Math.max(h[j], key[i] + 1e-3); push(j);
    }
  }
  // Away from hollows, water takes the steepest way down.
  for (let i = 0; i < N; i++) {
    if (key[i] > h[i] || to[i] === i) continue;
    const r = (i / n) | 0, c = i % n; let best = 0, j = to[i];
    for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
      const a = r + dr, b = c + dc; if ((!dr && !dc) || a < 0 || b < 0 || a >= n || b >= n) continue;
      const s = (key[i] - key[a * n + b]) / (dr && dc ? Math.SQRT2 : 1); if (s > best) { best = s; j = a * n + b; }
    }
    to[i] = j;
  }
  const cell = (span / (n - 1)) ** 2 / 1e6, area = new Float32Array(N).fill(cell);
  const down = Array.from(order).sort((a, b) => key[b] - key[a]);
  for (const i of down) if (to[i] !== i) area[to[i]] += area[i];
  return { to, area };
}

export function wayDown(w, n, u, v, most = 2000) {
  let i = Math.round(v * (n - 1)) * n + Math.round(u * (n - 1));
  const out = [];
  while (out.length < most) { out.push([(i % n) / (n - 1), ((i / n) | 0) / (n - 1)]); if (w.to[i] === i) break; i = w.to[i]; }
  return out;
}

// Streams with at least `min` km² above them, as blue lines over the picture.
export function streams(w, n, min = 0.6, px = 1536) {
  const c = document.createElement("canvas"); c.width = c.height = px;
  const g = c.getContext("2d"), s = px / (n - 1); g.strokeStyle = "rgba(38,132,214,.92)"; g.lineCap = "round";
  for (let i = 0; i < n * n; i++) if (w.area[i] >= min && w.to[i] !== i) {
    const j = w.to[i]; g.lineWidth = Math.min(1.6 + Math.sqrt(w.area[i]) * 0.9, 9);
    g.beginPath(); g.moveTo((i % n) * s, ((i / n) | 0) * s); g.lineTo((j % n) * s, ((j / n) | 0) * s); g.stroke();
  }
  return c;
}

export function readPoint(ground, slope, w, u, v) {
  const { heights: h, n, span } = ground, d = span / (n - 1), c0 = Math.round(u * (n - 1)), r0 = Math.round(v * (n - 1)), i = r0 * n + c0;
  let above = 0, steep = 0, seen = 0, stream = null, sum = 0, few = 0;
  const far = Math.ceil(1000 / d);
  for (let r = Math.max(0, r0 - far); r <= Math.min(n - 1, r0 + far); r++) for (let c = Math.max(0, c0 - far); c <= Math.min(n - 1, c0 + far); c++) {
    const m = Math.hypot(r - r0, c - c0) * d, j = r * n + c;
    if (m > 1000) continue;
    above = Math.max(above, h[j] - h[i]);
    if (m <= 45) { sum += slope[j]; few++; }
    if (m <= 500 && h[j] > h[i]) { seen++; if (slope[j] >= 30) steep++; }
    if (w.area[j] >= 1 && (!stream || m < stream.m)) stream = { m, km2: w.area[j] };
  }
  return { height: h[i], slope: sum / few, above, steep: seen ? steep / seen : 0, stream };
}
