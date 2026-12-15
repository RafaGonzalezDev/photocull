import { $, esc } from "../shared/dom.js";
import { button, icon, imageTag } from "../shared/ui.js";
import { differs, isBest, refText } from "./decisions.js";
import { modelComment } from "./gallery.js";
import { data } from "./state.js";

function status(photo) {
  if (photo.status === "keep") return { name: "Kept", icon: "check", className: "yes" };
  if (photo.status === "reject") return { name: "Unusable", icon: "circle-slash", className: "bad" };
  return { name: "Not kept", icon: "minus", className: "no" };
}

function description(photo) {
  return `${photo.file}, ${status(photo).name}${isBest(photo) ? ", Best" : ""}`;
}

function modelDetails(photo) {
  const comment = modelComment(photo);
  const text = comment ? `<p class="model-comment"><strong>Model comment</strong><span>${esc(comment)}</span></p>` : "";
  const previous = differs(photo) ? `<span class="reference">${esc(refText(photo))}</span>` : "";
  return text + previous;
}

function photoDetails(photo, note) {
  const group = data.groups.find(g => g.id === photo.noteKey);
  const scene = group?.photos || [photo];
  const count = scene.filter(p => p.status === "keep").length;
  const reason = note ? `Your note · ${note}` : `${count} of ${scene.length} kept`;
  return `<span>${esc(photo.time.slice(11, 19))}</span><span>${esc(reason)}</span>`;
}

function preview(photo) {
  const state = status(photo);
  const best = isBest(photo) ? `<b>${icon("star")}Best</b>` : "";
  return `${imageTag(photo, "", "eager")}
    <span class="peek-file"><span>${esc(photo.file)}</span>${best}</span>
    <span class="peek-state">${icon(state.icon)}${state.name}</span>`;
}

function filmFrame(photo, index, photos) {
  const cut = index > 0 && photos[index - 1].noteKey !== photo.noteKey;
  const image = imageTag(photo) + (isBest(photo) ? icon("star") : "");
  return button("jump", image, `film-frame ${status(photo).className}${cut ? " cut" : ""}`,
    index, "", `aria-label="${esc(description(photo))}"`);
}

function arrow(step) {
  const next = step > 0;
  return button("move", icon(next ? "chevron-right" : "chevron-left"),
    `preview-arrow ${next ? "next" : "prev"}`, step, next ? "Next photo" : "Previous photo");
}

function layout() {
  return `<header class="view-head">
      <div class="view-name"><span></span><span></span></div>
      <h2 id="view-file" aria-live="polite"></h2>
      <div class="view-actions"><span></span>${button("exit", icon("x"), "dismiss", "", "Close", "autofocus")}</div>
    </header>
    <div class="viewer-info"></div>
    <div class="theater">
      ${arrow(-1)}
      <figure class="image-box"></figure>
      ${arrow(1)}
      <aside class="peek" aria-hidden="true" hidden></aside>
    </div>
    <div class="view-tools">
      <div class="why"></div>
      <div class="controls">
        ${button("note", "", "viewer-note")}
        ${button("star", "", "best-control")}
        ${button("keep", "", "toggle-status")}
      </div>
    </div>
    <nav class="print-strip" aria-label="Photo sequence"></nav>`;
}

export function createViewer({ onKeep, onBest, onNote, onClose }) {
  const viewer = $("viewer");
  viewer.innerHTML = layout();
  const find = selector => viewer.querySelector(selector);
  const rail = find(".print-strip"), peek = find(".peek");
  const controls = { keep: find(".toggle-status"), best: find(".best-control"), note: find(".viewer-note") };
  let sequence = [], position = 0, previewIndex = -1;

  function targetIndex(target) {
    const item = target.closest("button");
    if (item?.dataset.cmd === "jump") return Number(item.dataset.value);
    if (item?.dataset.cmd === "move") return neighbor(Number(item.dataset.value));
    return -1;
  }

  function neighbor(delta) {
    return (position + delta + sequence.length) % sequence.length;
  }

  function peekAt(target) {
    const index = target ? targetIndex(target) : -1;
    if (index === previewIndex) return;
    previewIndex = index;
    peek.hidden = !sequence[index] || index === position;
    if (!peek.hidden) peek.innerHTML = preview(sequence[index]);
  }

  function refresh() {
    if (!viewer.open) return;
    const photo = sequence[position], state = status(photo);
    const kept = photo.status === "keep", best = isBest(photo);
    const note = data.comments?.[photo.noteKey];
    const label = photo.noteKey === photo.file ? photo.time.slice(11, 16) : photo.label;
    find(".view-name span:last-child").textContent = photo.where;
    find("#view-file").textContent = photo.file;
    find(".view-actions span").textContent = `${position + 1} / ${sequence.length}`;
    find(".viewer-info").innerHTML = modelDetails(photo);
    find(".image-box").innerHTML = `${imageTag(photo, "hero-photo", "eager")}
      <div class="photo-flags">
        <span class="selected-corner ${state.className}">${icon(state.icon)}${state.name}</span>
        ${best ? `<strong class="best-corner">${icon("star")}Best</strong>` : ""}
      </div>
      <figcaption class="name-corner">${esc(label)}<span>${esc(photo.file)}</span></figcaption>`;
    find(".why").innerHTML = photoDetails(photo, note);
    controls.note.innerHTML = icon("sticky-note") + (note ? "Your note" : "Add a note");
    controls.best.hidden = !data.best_ready || !kept;
    controls.best.classList.toggle("awarded", best);
    controls.best.setAttribute("aria-pressed", String(best));
    controls.best.setAttribute("aria-label", best ? "Remove from Best" : "Mark as Best");
    controls.best.innerHTML = icon("star") + (best ? "Best" : "Mark as Best");
    controls.keep.dataset.kept = String(kept);
    controls.keep.innerHTML = icon(kept ? "minus" : "check") + (kept ? "Drop" : "Keep");

    const frame = rail.children[position];
    frame.classList.remove("yes", "no", "bad");
    frame.classList.add("current", state.className);
    frame.setAttribute("aria-current", "true");
    frame.setAttribute("aria-label", description(photo));
    const star = frame.querySelector("svg");
    if (best && !star) frame.insertAdjacentHTML("beforeend", icon("star"));
    if (!best) star?.remove();
    peekAt(null);
    peekAt(find(".film-frame:hover, .preview-arrow:hover") || find("button:focus-visible"));
  }

  function move(index) {
    const previous = rail.children[position];
    previous.classList.remove("current");
    previous.removeAttribute("aria-current");
    position = index;
    const current = rail.children[index];
    if (rail.contains(document.activeElement)) current.focus({ preventScroll: true });
    rail.scrollLeft = current.offsetLeft + (current.offsetWidth - rail.clientWidth) / 2;
    refresh();
  }

  function open(photo, photos) {
    // Keep navigation stable while editing a filtered selection.
    sequence = photos.slice();
    position = sequence.indexOf(photo);
    if (position < 0) {
      sequence = [photo];
      position = 0;
    }
    find(".view-name span:first-child").textContent = data.run;
    for (const control of viewer.querySelectorAll(".preview-arrow")) control.hidden = sequence.length < 2;
    // Build the lazy-loaded strip only on open, not on every keystroke.
    rail.innerHTML = sequence.map(filmFrame).join("");
    viewer.showModal();
    move(position);
  }

  viewer.addEventListener("pointerover", event => {
    if (event.pointerType !== "touch") peekAt(event.target);
  });
  viewer.addEventListener("pointerleave", () => peekAt(null));
  viewer.addEventListener("focusin", event => {
    if (event.target.matches(":focus-visible")) peekAt(event.target);
  });
  viewer.addEventListener("focusout", () => peekAt(null));
  viewer.addEventListener("click", event => {
    const control = event.target.closest("button");
    if (!control) return;
    event.stopPropagation();
    const photo = sequence[position];
    switch (control.dataset.cmd) {
      case "exit": viewer.close(); break;
      case "jump":
      case "move": move(targetIndex(control)); break;
      case "keep": onKeep(photo); break;
      case "star": onBest(photo); break;
      case "note": onNote(photo); break;
    }
  });
  viewer.addEventListener("keydown", event => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.target.closest("textarea, input, select, [contenteditable]")) return;
    const key = event.key.toLowerCase(), photo = sequence[position];
    if (key === "arrowleft" || key === "arrowright") {
      event.preventDefault();
      move(neighbor(key === "arrowleft" ? -1 : 1));
    } else if (key === "k" || key === " " || key === "b") {
      event.preventDefault();
      if (event.repeat) return;
      if (key !== "b") onKeep(photo);
      else if (photo.status === "keep" && data.best_ready) onBest(photo);
    }
  });
  viewer.addEventListener("close", () => {
    const photo = sequence[position];
    peekAt(null);
    rail.replaceChildren();
    find(".image-box").replaceChildren();
    sequence = [];
    onClose(photo);
  });
  return { open, refresh };
}
