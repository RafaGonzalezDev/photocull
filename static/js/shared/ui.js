import { esc } from "./dom.js";
import { reviewUrl } from "../api/reviews.js";
import { paths } from "./icons.js";

export function icon(name) {
  const shape = paths[name];
  if (!shape) return "";
  return `<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" class="lucide lucide-${name}"
    width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${shape}</svg>`;
}

export function brand() {
  return `<div class="brand">${icon("aperture")}PhotoCull</div>`;
}

// Only pass application-authored markup in content and attrs. Escape any file or user text first.
export function button(
  cmd,
  content,
  cls = "",
  value = "",
  title = "",
  attrs = "",
) {
  const label = title
    ? ` aria-label="${esc(title)}" title="${esc(title)}"`
    : "";
  return `<button type="button" class="${esc(cls)}" data-cmd="${esc(cmd)}" data-value="${esc(value)}"${label} ${attrs}>${content}</button>`;
}

export function imageTag(photo, cls = "", loading = "lazy") {
  const path = photo.preview
    .replaceAll("\\", "/")
    .split("/")
    .map(encodeURIComponent)
    .join("/");
  return `<img class="${esc(cls)}" src="${esc(reviewUrl("/" + path))}" alt="${esc(photo.file)}" loading="${loading}" draggable="false">`;
}
