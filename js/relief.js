// A piece of the Earth as a solid model: true height, real satellite picture,
// a cut edge with height lines. Draws only when something changes.
import * as T from "../vendor/three.js?ffdfe39615";

T.ColorManagement.enabled = false;

const VERT = `
attribute float side;
varying vec3 vP; varying vec3 vN; varying vec2 vUv; varying float vSide;
void main(){ vP = position; vN = normal; vUv = uv; vSide = side;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;

const FRAG = `
precision highp float;
uniform sampler2D before; uniform sampler2D after; uniform sampler2D over;
uniform float split; uniform float width; uniform float steep; uniform float lines; uniform float hasOver;
uniform float low; uniform float step; uniform vec3 sun;
varying vec3 vP; varying vec3 vN; varying vec2 vUv; varying float vSide;
vec3 ramp(float d){
  vec3 a = vec3(0.80,0.88,0.76), b = vec3(0.95,0.80,0.42), c = vec3(0.88,0.47,0.20), e = vec3(0.62,0.12,0.14);
  return d < 15.0 ? a : d < 25.0 ? mix(a,b,(d-15.0)/10.0) : d < 35.0 ? mix(b,c,(d-25.0)/10.0) : mix(c,e,min((d-35.0)/15.0,1.0)); }
void main(){
  float h = vP.y * 1000.0 + low;
  float k = h / step, w = fwidth(k);
  float line = 1.0 - smoothstep(0.0, 1.4, abs(fract(k - 0.5) - 0.5) / max(w, 1e-5));
  line *= 1.0 - smoothstep(0.25, 0.6, w);
  if (vSide > 0.5) {
    float shade = 0.86 + 0.14 * abs(vN.x);
    vec3 c = mix(vec3(0.89,0.83,0.75), vec3(0.74,0.60,0.47), clamp(line, 0.0, 1.0)) * shade;
    gl_FragColor = vec4(c, 1.0);
  } else {
    vec3 n = normalize(vN);
    vec3 c = gl_FragCoord.x < split * width ? texture2D(before, vUv).rgb : texture2D(after, vUv).rgb;
    float light = clamp(dot(n, sun), 0.0, 1.0);
    c *= 0.80 + 0.42 * light;
    float d = degrees(acos(clamp(n.y, 0.0, 1.0)));
    c = mix(c, ramp(d) * (0.55 + 0.55 * light), steep * 0.82);
    c = mix(c, vec3(0.42,0.24,0.12), line * lines * 0.55);
    if (hasOver > 0.5) { vec4 o = texture2D(over, vUv); c = mix(c, o.rgb, o.a); }
    gl_FragColor = vec4(c, 1.0);
  }
}`;

export const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

export class Relief {
  constructor(box, { zoom = true } = {}) {
    this.box = box;
    const r = this.renderer = new T.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    r.outputColorSpace = "srgb-linear";      // the pictures are shown as they are
    r.setPixelRatio(Math.min(devicePixelRatio, 2));
    r.domElement.setAttribute("aria-hidden", "true");
    box.prepend(r.domElement);
    this.scene = new T.Scene();
    this.camera = new T.PerspectiveCamera(32, 1, 0.05, 200);
    const c = this.controls = new T.OrbitControls(this.camera, r.domElement);
    c.enableDamping = !still; c.dampingFactor = 0.08; c.maxPolarAngle = 1.45; c.minPolarAngle = 0.12;
    c.enableZoom = zoom; c.enablePan = zoom; c.rotateSpeed = 0.55; c.zoomSpeed = 0.7;
    if (!zoom) r.domElement.style.touchAction = "pan-y";
    c.addEventListener("change", () => this.draw());
    this.uniforms = { before: { value: null }, after: { value: null }, over: { value: null }, hasOver: { value: 0 }, split: { value: 0 },
      width: { value: 1 }, steep: { value: 0 }, lines: { value: 0 }, low: { value: 0 }, step: { value: 100 },
      sun: { value: new T.Vector3(-0.55, 0.7, -0.45).normalize() } };
    this.pins = [];
    new ResizeObserver(() => this.size()).observe(box);
    this.size();
    r.domElement.addEventListener("webglcontextlost", (e) => e.preventDefault());
    r.domElement.addEventListener("webglcontextrestored", () => this.draw());
  }

  size() {
    const w = this.box.clientWidth, h = this.box.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.uniforms.width.value = this.renderer.domElement.width;
    if (this.view) this.look(this.view, true);
    this.draw();
  }

  // heights: metres, n × n, row 0 in the north. One unit in the scene is 1 km.
  ground({ heights, n, span, low }) {
    if (this.mesh) { this.scene.remove(this.mesh); this.mesh.geometry.dispose(); this.mesh.material.dispose(); }
    Object.assign(this, { heights, n, km: span / 1000, low });
    const km = this.km, base = -0.06 * km, rim = 4 * n, count = n * n + rim * 2;
    const pos = new Float32Array(count * 3), uv = new Float32Array(count * 2), side = new Float32Array(count), nor = new Float32Array(count * 3);
    const at = (r, c) => (heights[r * n + c] - low) / 1000, d = (2 * km) / (n - 1);
    for (let r = 0, i = 0; r < n; r++) for (let c = 0; c < n; c++, i++) {
      pos.set([(c / (n - 1) - 0.5) * km, at(r, c), (r / (n - 1) - 0.5) * km], i * 3);
      uv.set([c / (n - 1), 1 - r / (n - 1)], i * 2);
      const c0 = Math.max(c - 1, 0), c1 = Math.min(c + 1, n - 1), r0 = Math.max(r - 1, 0), r1 = Math.min(r + 1, n - 1);
      const x = (at(r, c0) - at(r, c1)) / (d * (c1 - c0) / 2), z = (at(r0, c) - at(r1, c)) / (d * (r1 - r0) / 2), l = Math.hypot(x, 1, z);
      nor.set([x / l, 1 / l, z / l], i * 3);
    }
    const idx = new Uint32Array((n - 1) * (n - 1) * 6 + (n - 1) * 4 * 6);
    let k = 0;
    for (let r = 0; r < n - 1; r++) for (let c = 0; c < n - 1; c++) { const a = r * n + c; idx.set([a, a + n, a + 1, a + 1, a + n, a + n + 1], k); k += 6; }
    let v = n * n;
    const wall = (get, nx, nz, flip) => {
      const from = v;
      for (let i = 0; i < n; i++, v += 2) {
        const [r, c] = get(i), x = (c / (n - 1) - 0.5) * km, z = (r / (n - 1) - 0.5) * km;
        pos.set([x, at(r, c), z, x, base, z], v * 3); side.set([1, 1], v); nor.set([nx, 0, nz, nx, 0, nz], v * 3);
      }
      for (let i = 0; i < n - 1; i++, k += 6) { const a = from + i * 2; idx.set(flip ? [a, a + 2, a + 1, a + 1, a + 2, a + 3] : [a, a + 1, a + 2, a + 2, a + 1, a + 3], k); }
    };
    wall((i) => [n - 1, i], 0, 1, false); wall((i) => [0, i], 0, -1, true);
    wall((i) => [i, 0], -1, 0, false); wall((i) => [i, n - 1], 1, 0, true);
    const g = new T.BufferGeometry();
    g.setAttribute("position", new T.BufferAttribute(pos, 3)); g.setAttribute("uv", new T.BufferAttribute(uv, 2));
    g.setAttribute("normal", new T.BufferAttribute(nor, 3)); g.setAttribute("side", new T.BufferAttribute(side, 1));
    g.setIndex(new T.BufferAttribute(idx, 1)); g.computeBoundingSphere();
    const m = new T.ShaderMaterial({ vertexShader: VERT, fragmentShader: FRAG, uniforms: this.uniforms, side: T.DoubleSide });
    this.mesh = new T.Mesh(g, m);
    this.uniforms.low.value = low;
    let top = -Infinity; for (const x of heights) if (x > top) top = x;
    this.high = top; this.uniforms.step.value = top - low > 600 ? 100 : top - low > 150 ? 50 : 10;
    this.scene.add(this.mesh);
  }

  texture(image) {
    const t = new T.CanvasTexture(image);
    t.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
    t.minFilter = T.LinearMipmapLinearFilter; t.generateMipmaps = true;
    return t;
  }

  pictures(after, before = after) {
    for (const k of ["before", "after"]) this.uniforms[k].value?.dispose();
    this.uniforms.after.value = this.texture(after);
    this.uniforms.before.value = before === after ? this.uniforms.after.value : this.texture(before);
    this.draw();
  }

  overlay(canvas) {
    this.uniforms.over.value?.dispose();
    this.uniforms.over.value = canvas ? this.texture(canvas) : null;
    this.uniforms.hasOver.value = canvas ? 1 : 0;
    this.draw();
  }

  set(name, value) { this.uniforms[name].value = value; this.draw(); }

  // u and v run 0 to 1 from the north-west corner.
  height(u, v) {
    const n = this.n, x = Math.min(Math.max(u, 0), 1) * (n - 1), y = Math.min(Math.max(v, 0), 1) * (n - 1);
    const c = Math.min(Math.floor(x), n - 2), r = Math.min(Math.floor(y), n - 2), a = x - c, b = y - r, H = this.heights;
    return (H[r * n + c] * (1 - a) + H[r * n + c + 1] * a) * (1 - b) + (H[(r + 1) * n + c] * (1 - a) + H[(r + 1) * n + c + 1] * a) * b;
  }

  point(u, v, up = 0) { return new T.Vector3((u - 0.5) * this.km, (this.height(u, v) - this.low + up) / 1000, (v - 0.5) * this.km); }

  // from: compass direction the viewer stands in, tilt: degrees above the ground.
  look({ from = 160, tilt = 32, far = 2.5, at = [0.5, 0.5], lift = 0 }, keep = false) {
    if (keep && this.touched) return;
    this.view = { from, tilt, far, at, lift };
    const a = (from * Math.PI) / 180, b = (tilt * Math.PI) / 180;
    const wide = Math.max(1, 1.25 / Math.max(this.camera.aspect, 0.3)), d = far * this.km * wide;
    const c = this.point(...at); c.y += lift * this.km;
    this.controls.target.copy(c);
    this.camera.position.set(c.x + d * Math.sin(a) * Math.cos(b), c.y + d * Math.sin(b), c.z - d * Math.cos(a) * Math.cos(b));
    this.controls.minDistance = this.km * 0.25; this.controls.maxDistance = this.km * 7;
    this.controls.update();
    this.draw();
  }

  fly(view, ms = 1600) {
    if (still || !this.mesh) return this.look(view);
    const p0 = this.camera.position.clone(), t0 = this.controls.target.clone();
    this.look(view);
    const p1 = this.camera.position.clone(), t1 = this.controls.target.clone(), start = performance.now();
    this.flight = (now) => {
      const k = Math.min((now - start) / ms, 1), e = k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2;
      this.camera.position.lerpVectors(p0, p1, e); this.controls.target.lerpVectors(t0, t1, e); this.controls.update();
      if (k === 1) this.flight = null;
      return k < 1;
    };
    this.draw();
  }

  route(points, color = "#c8372d", up = 14) {
    this.routeMesh && (this.scene.remove(this.routeMesh), this.routeMesh.geometry.dispose());
    this.routeMesh = null;
    if (points?.length > 2) {
      const curve = new T.CatmullRomCurve3(points.map(([u, v]) => this.point(u, v, up)));
      this.routeMesh = new T.Mesh(new T.TubeGeometry(curve, Math.min(points.length * 3, 600), this.km * 0.0021, 6), new T.MeshBasicMaterial({ color }));
      this.scene.add(this.routeMesh);
    }
    this.draw();
  }

  pin(el, u, v, up = 0) { el.classList.add("pin"); this.box.append(el); const p = { el, p: this.point(u, v, up) }; this.pins.push(p); this.draw(); return p; }
  unpin(which) { this.pins = this.pins.filter((p) => { if (!which || p === which) { p.el.remove(); return false; } return true; }); this.draw(); }

  pick(x, y) {
    const b = this.renderer.domElement.getBoundingClientRect(), r = new T.Raycaster();
    r.setFromCamera(new T.Vector2(((x - b.left) / b.width) * 2 - 1, 1 - ((y - b.top) / b.height) * 2), this.camera);
    const hit = r.intersectObject(this.mesh)[0];
    return hit && hit.uv && hit.face.normal && hit.point.y > -0.05 * this.km ? [hit.point.x / this.km + 0.5, hit.point.z / this.km + 0.5] : null;
  }

  draw() { if (!this.waiting) { this.waiting = true; requestAnimationFrame((t) => this.frame(t)); } }

  frame(now) {
    this.waiting = false;
    if (!this.mesh) return;
    let more = false;
    if (this.flight) more = this.flight(now);
    else if (this.controls.enableDamping) more = this.controls.update();
    this.renderer.render(this.scene, this.camera);
    const w = this.box.clientWidth, h = this.box.clientHeight, v = new T.Vector3();
    for (const { el, p } of this.pins) {
      v.copy(p).project(this.camera);
      el.style.transform = `translate(${((v.x + 1) / 2) * w}px, ${((1 - v.y) / 2) * h}px)`;
      el.hidden = v.z > 1;
    }
    this.onframe?.();
    if (more) this.draw();
  }
}

export const loadImage = async (url) => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status} ${url}`);
  return createImageBitmap(await r.blob(), { imageOrientation: "flipY", colorSpaceConversion: "none" });
};

export async function loadDisaster(place) {
  const dir = `3d/${place}/`;
  const [about, bin, before, after] = await Promise.all([
    fetch(dir + "about.json").then((r) => r.json()), fetch(dir + "height.bin").then((r) => r.arrayBuffer()),
    loadImage(dir + "before.jpg"), loadImage(dir + "after.jpg")]);
  const raw = new Uint16Array(bin), heights = new Float32Array(raw.length);
  for (let i = 0; i < raw.length; i++) heights[i] = raw[i] / 10 + about.low_m;
  return { about, before, after, ground: { heights, n: about.mesh, span: about.span_m, low: about.low_m } };
}

// The dividing line between before and after: drag it, or use the arrow keys.
export function divider(relief, handle, start = 0.5) {
  let at = start;
  const put = (x) => {
    at = x = Math.min(Math.max(x, 0), 1);
    relief.set("split", x); handle.style.left = x * 100 + "%";
    handle.setAttribute("aria-valuenow", Math.round(x * 100));
  };
  let timer;
  const stop = () => { cancelAnimationFrame(timer); };
  handle.addEventListener("pointerdown", (e) => {
    stop(); handle.setPointerCapture(e.pointerId); e.preventDefault(); handle.focus({ preventScroll: true });
    const b = relief.box.getBoundingClientRect(), move = (m) => put((m.clientX - b.left) / b.width);
    handle.addEventListener("pointermove", move);
    const end = () => { handle.removeEventListener("pointermove", move); };
    handle.addEventListener("pointerup", end, { once: true }); handle.addEventListener("pointercancel", end, { once: true });
  });
  handle.addEventListener("keydown", (e) => {
    const d = { ArrowLeft: -0.04, ArrowRight: 0.04, Home: -1, End: 1 }[e.key];
    if (d) { stop(); put(at + d); e.preventDefault(); }
  });
  put(start);
  return { put, sweep(to, ms) {
    if (still) return put(to);
    const from = at, t0 = performance.now();
    const go = (t) => { const k = Math.min(Math.max((t - t0) / ms, 0), 1), e = 1 - (1 - k) ** 3; put(from + (to - from) * e); if (k < 1) timer = requestAnimationFrame(go); };
    timer = requestAnimationFrame(go);
  } };
}
