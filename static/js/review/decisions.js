import { data } from "./state.js";

export function differs(p) {
  if (p.ref === "either") {                 // close call: fine when the right number of the set is kept
    const g = data.groups.find(g => g.photos.includes(p));
    const kept = g.photos.filter(q => q.refset === p.refset && q.status === "keep").length;
    return kept !== p.refkeep;
  }
  return p.ref && ((p.ref === "keep") !== (p.status === "keep"));
}
export function refText(p) {
  return p.ref === "either" ? `Close call: keep ${p.refkeep} of these` : p.ref === "keep" ? "You kept this" : "You dropped this";
}

export function isBest(p) { return !!data.best_ready && p.status === "keep" && p.best; }

export function decisions() {
  const d = {}; data.groups.forEach(g => g.photos.forEach(p => d[p.file] = p.status)); return d;
}
