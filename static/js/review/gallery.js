import { $, esc } from "../shared/dom.js";
import { button, icon, imageTag } from "../shared/ui.js";
import { data, photos } from "./state.js";
import { differs, isBest, refText } from "./decisions.js";

const kept = p => p.status === "keep";
const filters = {
  bursts: { label: "AI choices", matches: () => true, empty: "No photos to review." },
  keepers: { label: "All keepers", matches: kept, empty: "No keepers yet." },
  best: { label: "Best", matches: isBest, empty: "No Best photos yet." },
  rejects: { label: "Unusable", matches: p => p.status === "reject", empty: "No unusable photos." },
  diff: { label: "Differences", matches: differs, empty: "No differences from your reviewed picks." },
};

export function visibleGroups(view) {
  const scenes = [];
  for (const group of data.groups) {
    // Standalone photos share a judging batch, but each has its own note and scene.
    const sources = group.kind === "standalone" ? group.photos.map(p => [p]) : [group.photos];
    for (const source of sources) {
      const matches = source.filter(filters[view].matches);
      if (!matches.length) continue;
      const first = source[0];
      scenes.push({
        key: first.noteKey,
        title: group.kind === "standalone" ? "Standalone" : group.id,
        time: first.time,
        kept: source.filter(kept).length,
        total: source.length,
        // Show alternatives alongside a disagreement so the user can resolve it.
        items: view === "diff" ? source : matches,
      });
    }
  }
  return scenes.sort((a, b) => a.time.localeCompare(b.time));
}

function filterButtons(view) {
  return Object.entries(filters).map(([id, filter]) => {
    if (id === "best" && !data.best_ready) return "";
    if (id === "diff" && !photos.some(p => p.ref)) return "";
    const count = photos.filter(filter.matches).length;
    return button("filter", `${filter.label}<span>${count}</span>`, "kind", id, "",
      `aria-pressed="${view === id}" data-v="${id}"`);
  }).join("");
}

const clock = time => time.slice(11, 16);
const countLabel = scene => `${scene.kept} of ${scene.total} kept`;

function sceneButton(scene, selected) {
  const { items, key, time, title } = scene;
  const cover = items.find(isBest) || items.find(kept) || items[0];
  const info = `<span class="group-info"><time>${esc(clock(time))}</time><small>${esc(title)}</small></span>
    <span class="denominator">${scene.kept}/${scene.total}</span>`;
  return button("chooseGroup", imageTag(cover) + info, selected ? "selected" : "", key,
    `${title}, ${time}, ${countLabel(scene)}`, `aria-pressed="${selected}"`);
}

function photoFooter(p) {
  const saved = kept(p);
  const state = saved ? "yes" : p.status === "reject" ? "bad" : "no";
  const letter = p.file === p.noteKey ? clock(p.time) : p.label;
  const [, prefix, number, extension] = p.file.match(/^(.*?)(\d*)(\.[^.]+)?$/);
  const name = `<span class="file-readout" title="${esc(p.file)}"><span class="letter">${esc(letter)}</span>
    <span class="filename"><span class="${number ? "prefix" : ""}">${esc(prefix)}</span>${number}<span class="extension">${esc(extension || "")}</span></span></span>`;
  const indicator = saved ? '<span class="kept-text">Kept</span>' : "";
  const star = saved && data.best_ready ? button("star", icon("star"), isBest(p) ? "rate awarded" : "rate", p.file,
    `${isBest(p) ? "Remove from" : "Add to"} Best, ${p.file}`, `aria-pressed="${isBest(p)}"`) : "";
  const decision = button("keep", icon(saved ? "check" : p.tech ? "circle-slash" : "plus"),
    "decide " + state, p.file, `${saved ? "Drop" : "Keep"} ${p.file}`, `aria-pressed="${saved}"`);
  return `<figcaption>${name}${indicator}<div class="choices">${star}${decision}</div></figcaption>`;
}

function frameTile(p, view) {
  const text = kept(p) ? "Kept" : p.status === "reject" ? "Unusable" : "Not kept";
  const hover = `<span class="over-label">${icon("maximize-2")} <span class="truncate">${esc(p.file)}</span></span>`;
  const open = button("detail", imageTag(p) + hover, "open-shot", p.file, "",
    `aria-label="Enlarge ${esc(p.file)}, ${text}${isBest(p) ? ", Best" : ""}"`);
  const ref = view === "diff" && differs(p) ? `<span class="reference">${esc(refText(p))}</span>` : "";
  return `<figure class="frame${kept(p) ? " yes" : ""}"><div class="negative">${open}${ref}</div>${photoFooter(p)}</figure>`;
}

export function modelComment(p) {
  return (p.status === "reject" && p.reason) || (isBest(p) && p.best_why) || p.note;
}

function sceneMarkup(scene, view) {
  if (!scene) {
    const back = view === "bursts" ? "" : button("filter", filters.bursts.label, "strong", "bursts");
    return `<div class="no-photo"><div class="blank">${icon("images")}${filters[view].empty}${back}</div></div>`;
  }
  const p = scene.items[0];
  const note = data.comments[scene.key];
  const action = button("note", icon("sticky-note") + (note ? "Your note" : "Add a note"), "write-note", p.file);
  const comment = scene.total > 1 && p.note ? p.note : modelComment(p);
  const messages = [
    comment && `<p class="model-comment"><strong>Model comment</strong><span>${esc(comment)}</span></p>`,
    note && `<p class="personal-note"><strong>Your note</strong><span>${esc(note)}</span></p>`,
  ].filter(Boolean).join("");
  const hint = view === "diff" ? '<p class="diff-hint">Amber labels show your previous decisions. Keep or drop a photo to resolve a difference.</p>' : "";
  return `<div class="scene-title">
      <div class="series-title"><h1>${esc(scene.title)}</h1>
        <div class="scene-details"><span>${esc(clock(scene.time))}</span><span>${countLabel(scene)}</span></div>
      </div>${action}
    </div>
    ${messages ? `<div class="scene-notes">${messages}</div>` : ""}${hint}
    <div class="negatives count-${scene.items.length}">${scene.items.map(item => frameTile(item, view)).join("")}</div>`;
}

export function renderGallery(view, key) {
  const scenes = visibleGroups(view);
  const selected = scenes.find(scene => scene.key === key) || scenes[0];
  const rail = $("scenes");
  const { scrollLeft, scrollTop } = rail;
  const active = document.activeElement;
  const { cmd, value } = active.dataset;
  $("scene-count").textContent = scenes.length;
  rail.innerHTML = scenes.map(scene => sceneButton(scene, scene === selected)).join("");
  $("tabs").innerHTML = filterButtons(view);
  $("scene").innerHTML = sceneMarkup(selected, view);
  rail.scrollTo(scrollLeft, scrollTop);
  const current = rail.querySelector(".selected");
  if (current) {
    const box = rail.getBoundingClientRect();
    const item = current.getBoundingClientRect();
    if (item.top < box.top || item.bottom > box.bottom) rail.scrollTop += item.top - box.top - (box.height - item.height) / 2;
    if (item.left < box.left || item.right > box.right) rail.scrollLeft += item.left - box.left - (box.width - item.width) / 2;
  }
  if (cmd && !active.isConnected) {
    const target = Array.from($("review").querySelectorAll("[data-cmd]"))
      .find(el => el.dataset.cmd === cmd && el.dataset.value === value);
    (target || current)?.focus({ preventScroll: true });
  }
  return { key: selected?.key, visible: scenes.flatMap(scene => scene.items) };
}
