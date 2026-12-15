import { selectRun } from "../api/reviews.js";
import { $, esc } from "../shared/dom.js";
import { button, icon } from "../shared/ui.js";

const shortDate = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric" });

function dateSpan({ first, last }) {
  if (!first || !last) return "";
  const start = new Date(first + "T12:00:00"), end = new Date(last + "T12:00:00");
  if (isNaN(start) || isNaN(end) || start > end) return "";
  return shortDate.formatRange(start, end);
}

function runLabel(name) {
  const parts = /^(\d{4}-\d\d-\d\d)(?:_to_(\d{4}-\d\d-\d\d))?(?:_(\d+))?$/.exec(name);
  if (!parts) return name;
  const [, first, last = first, number] = parts;
  const date = dateSpan({ first, last });
  return date ? date + (number ? ` · ${number}` : "") : name;
}

async function openReview(name) {
  const result = await selectRun(name);
  if (!result.ok) throw new Error("Run is no longer available");
  location.href = "/review?run=" + encodeURIComponent(name);
}

function photo(url) {
  return `<img src="${esc(url)}" alt="" loading="lazy" decoding="async">`;
}

// The card may contain many days. Only request six representative previews.
function sample(urls) {
  if (urls.length <= 6) return urls;
  return Array.from({ length: 6 }, (_, index) => urls[Math.round(index * (urls.length - 1) / 5)]);
}

function renderStrip(id, urls) {
  const strip = $(id);
  const images = sample(urls);
  const key = JSON.stringify(images);
  if (strip.dataset.images === key) return;
  strip.dataset.images = key;
  strip.hidden = !images.length;
  strip.innerHTML = images.map(photo).join("");
}

// Removable media can disappear between a poll and an image request.
document.addEventListener("error", event => {
  const img = event.target;
  if (!(img instanceof HTMLImageElement)) return;
  const container = img.parentElement;
  if (!container) return;
  img.remove();
  if (container.classList.contains("run-cover")) container.innerHTML = icon("images");
  else if (!container.childElementCount) container.hidden = true;
}, true);

let previousRuns;
function renderRuns(runs) {
  const done = runs.filter(r => r.finished).reverse();
  const key = JSON.stringify(done);
  if (key === previousRuns) return;
  previousRuns = key;
  $("runsCount").textContent = done.length;
  $("runs").innerHTML = done.map((run, index) => {
    const best = run.best == null ? "" : ` · ${run.best} best`;
    const reviewed = run.reviewed ? `<span class="reviewed">${icon("check")}Reviewed</span>` : "";
    const content = `<span class="run-cover">${run.cover ? photo(run.cover) : icon("images")}</span>
      <span class="run-text flex flex-col flex-1">
        <b title="${esc(run.name)}">${esc(runLabel(run.name))}</b>
        <span>${run.keepers} of ${run.photos} kept${best}</span>
        <span class="run-action">Review ${icon("chevron-right")}${reviewed}</span>
      </span>`;
    return button("review", content, "run", index);
  }).join("") || '<p class="empty">Completed runs will appear here.</p>';
  $("runs").querySelectorAll(".run").forEach((el, index) => { el.dataset.run = done[index].name; });
}

export { dateSpan, openReview, renderRuns, renderStrip, runLabel };
