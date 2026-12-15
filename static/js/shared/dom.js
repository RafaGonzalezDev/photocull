export const $ = id => document.getElementById(id);
export function show(id, on) { $(id).classList.toggle("hidden", !on); }
export function esc(s) { return String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
