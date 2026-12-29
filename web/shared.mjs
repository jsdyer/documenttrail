export const $ = (id) => document.getElementById(id);
export function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
export function link(text, url) {
  const a = el("a", text);
  const u = new URL(url, location.href);
  if (u.origin === location.origin || u.protocol === "https:") a.href = u.href;
  return a;
}
export async function get(url) {
  const r = await fetch(url);
  if (!r.ok) throw Error("Archive request failed");
  return r.json();
}
export function select(id, options, value) {
  const s = $(id);
  s.replaceChildren(...options.map(([v, t]) => new Option(t, v)));
  if (options.some(([v]) => String(v) === String(value))) s.value = value;
  return s.value;
}
export const query = () => new URLSearchParams(location.search);
export function state(obj) {
  const u = new URL(location.href);
  u.search = "";
  for (const [k, v] of Object.entries(obj))
    if (v != null && v !== "") u.searchParams.set(k, v);
  history.replaceState(null, "", u);
  if ($("share")) $("share").href = u.href;
}
export function fail(e) {
  console.error(e);
  $("notice").hidden = false;
  $("notice").textContent =
    "These saved records could not load. Try reloading or open the collection status below.";
}
export function status(d) {
  $("notice").hidden = !d.errors?.length;
  if (d.errors?.length) {
    const failed = Object.values(d.documents || {}).filter(doc => doc.error);
    const attempts = el("details");
    attempts.append(el("summary", d.errors.length + " incomplete source " +
      (d.errors.length === 1 ? "check" : "checks") + " · Saved editions remain available"));
    attempts.append(el("p", "Check the publisher for newer wording."));
    const list = el("ul");
    for (const doc of failed) {
      const item = el("li");
      const denied = /HTTP Error 403\b/.test(doc.error);
      item.append(link(doc.name, doc.url),
        denied ? " · Publisher denied the automated request (HTTP 403)." : " · Refresh incomplete.",
        doc.checked ? " Last verified " + stamp(doc.checked) + "." : " No successful check recorded.");
      list.append(item);
    }
    attempts.append(list, link("Collection status", "./data/status.json"));
    $("notice").replaceChildren(attempts);
  }
  if ($("checked"))
    $("checked").textContent = "Full check attempted " + stamp(d.attempted) +
      (d.crtc_recheck ? " · CRTC recheck " + stamp(d.crtc_recheck.attempted) : "") +
      (d.crtc_recheck?.method === "vps_digest"
        ? " · " + d.crtc_recheck.documents.length + " unchanged by file comparison" : "");
}
export const stamp = (s) =>
  s
    ? s.slice(0, 16).replace("T", " ") + (s.includes("T") ? " UTC" : "")
    : "Date unavailable";
export const fmt = (x) =>
  Number(x).toLocaleString("en-CA", { maximumFractionDigits: 2 });
export const fold = (s) =>
  String(s ?? "")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase();
export function download(name, text, type) {
  const a = el("a");
  a.download = name;
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
export function svg(tag, attrs = {}, text) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (text != null) n.textContent = text;
  return n;
}
