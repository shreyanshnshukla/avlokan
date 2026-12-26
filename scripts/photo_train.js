// How the photo check in web/photo/head.json was taught, on 27 December 2026.
// It ran in a browser on the project's laptop, because CLIP runs there as it
// does for visitors. Paste into the console of any page after loading
// transformers.js as `T`; kept so the work can be repeated and questioned.
//
// 1. Photos: Wikimedia Commons categories "Landslides in <country>", "<year>
//    floods in India", "Floods in <country>", "Earthquake damage in <country>",
//    "Collapsed buildings in <country>", "Cracked buildings", and about 55
//    categories of ordinary places, most of them Indian. At most 8 a category.
// 2. Labels: a category name is not a label. "Landslides in Sri Lanka" holds
//    warships and relief meetings. All 330 South Asian disaster photos, and the
//    638 others the first model disagreed with, were looked at one by one and
//    kept, moved to another class or dropped. 208 were dropped.
// 3. Features: CLIP ViT-B/32 image embeddings, scaled to length 1.
// 4. Classifier: the softmax regression below.
// 5. Test: five folds that keep every country, and every ordinary category,
//    whole, so a photo is never judged by a model that saw its neighbours.
//    The labels were corrected with a model's help, which flatters the score.
const K = ["landslide", "flood", "damage", "ordinary"];

export function fit(rows, { l2 = 3e-4, steps = 250 } = {}) {       // rows: { e: Float32Array(512), y: class name }
  const n = rows.length, p = 512, k = K.length, S = 20, W = new Float64Array(k * (p + 1)), m = W.slice(), v = W.slice();
  const y = rows.map((d) => K.indexOf(d.y)), weight = K.map((c) => n / (k * Math.max(rows.filter((d) => d.y === c).length, 1)));
  for (let t = 1; t <= steps; t++) {
    const g = new Float64Array(W.length);
    rows.forEach(({ e }, i) => {
      const z = K.map((_, c) => { let s = W[c * (p + 1) + p]; for (let j = 0; j < p; j++) s += W[c * (p + 1) + j] * e[j] * S; return s; });
      const top = Math.max(...z), q = z.map((x) => Math.exp(x - top)), sum = q.reduce((a, b) => a + b);
      q.forEach((x, c) => { const err = ((x / sum - (c === y[i])) * weight[y[i]]) / n; for (let j = 0; j < p; j++) g[c * (p + 1) + j] += err * S * e[j]; g[c * (p + 1) + p] += err; });
    });
    const rate = 0.02 * (t < steps * 0.7 ? 1 : 0.2);
    for (let i = 0; i < W.length; i++) {
      const G = g[i] + (i % (p + 1) === p ? 0 : l2 * W[i] * S);
      m[i] = 0.9 * m[i] + 0.1 * G; v[i] = 0.999 * v[i] + 0.001 * G * G;
      W[i] -= (rate * (m[i] / (1 - 0.9 ** t))) / (Math.sqrt(v[i] / (1 - 0.999 ** t)) + 1e-8);
    }
  }
  return { classes: K, weights: K.map((_, c) => Array.from(W.slice(c * (p + 1), c * (p + 1) + p), (x) => x * S)), bias: K.map((_, c) => W[c * (p + 1) + p]) };
}

export function folds(rows, model, parts = 5) {                    // rows also carry g: country or category
  const at = (d) => { let h = 7; for (const c of d.g) h = (h * 31 + c.charCodeAt(0)) % 1009; return h % parts; };
  return Array.from({ length: parts }, (_, f) => [model(rows.filter((d) => at(d) !== f)), rows.filter((d) => at(d) === f)]);
}
