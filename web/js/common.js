export const $ = (s, root = document) => root.querySelector(s);
export const $$ = (s, root = document) => [...root.querySelectorAll(s)];
export function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) k.startsWith("on") ? e.addEventListener(k.slice(2), v) : e.setAttribute(k, v === true ? "" : v);
  e.append(...kids.flat().filter((x) => x != null && x !== false));
  return e;
}
export const day = (t, o = { day: "numeric", month: "long", year: "numeric" }) => new Date(t).toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", ...o });
export const clock = (t) => new Date(t).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit" });
export function ago(t) {
  const m = Math.round((Date.now() - new Date(t)) / 6e4);
  return m < 2 ? "just now" : m < 60 ? `${m} minutes ago` : m < 120 ? "1 hour ago" : m < 1440 ? `${Math.round(m / 60)} hours ago` : m < 2880 ? "yesterday" : `${Math.floor(m / 1440)} days ago`;
}
export const safe = (u) => (/^https?:\/\//.test(u || "") ? u : null);
export const keep = { get(k) { try { return localStorage.getItem("avlokan-" + k); } catch { return null; } }, set(k, v) { try { localStorage.setItem("avlokan-" + k, v); } catch { /* private window */ } } };
if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
