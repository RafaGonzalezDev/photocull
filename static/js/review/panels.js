import { $, esc } from "../shared/dom.js";
import { button, icon, imageTag } from "../shared/ui.js";
import { data, photos } from "./state.js";
import { isBest } from "./decisions.js";
import { modelComment } from "./gallery.js";

const popup = $("popup");
const error = $("error");
const keeper = p => p.status === "keep";
const folders = {
  keep: { title: "Keepers", matches: keeper, path: "/api/open" },
  best: { title: "Best", matches: isBest, path: "/api/open-best" },
};

function show(dialog, title, content) {
  const close = button("close", icon("x"), "close", "", "Close");
  dialog.innerHTML = `<div class="inside">
    <header><h2 id="${dialog.id}-title">${esc(title)}</h2>${close}</header>
    ${content}
  </div>`;
  if (!dialog.open) dialog.showModal();
  (dialog.querySelector("textarea") || dialog.querySelector(".close")).focus();
}

export function editNote(p) {
  const standalone = p.noteKey === p.file;
  const title = standalone ? "Your note for this photo" : "Your note for this burst";
  const label = standalone ? p.file : p.noteKey;
  show(popup, title, `<div class="note-preview">${imageTag(p)}
      <div><b>${esc(label)} · ${esc(p.time.slice(11, 16))}</b><p>${esc(modelComment(p) || "")}</p></div>
    </div>
    <textarea rows="4" placeholder="What made you keep or swap this photo?" aria-label="${title}">${esc(data.comments[p.noteKey] || "")}</textarea>
    <footer>${button("close", "Cancel", "go-back")}${button("save", "Save note", "confirm", p.file)}</footer>`);
}

export function showFolders() {
  const entries = Object.entries(folders).map(([id, folder]) => {
    if (id === "best" && !data.best_ready) return "";
    const list = photos.filter(folder.matches);
    const cover = list.length ? imageTag(list[0]) : icon("folder-open");
    const count = `${list.length} ${list.length === 1 ? "photo" : "photos"}`;
    return button("folder", `${cover}<span>${folder.title}<small>${count}</small></span>${icon("chevron-right")}`, "panel-button", id);
  });
  show(popup, "Folders", entries.join(""));
}

export function showFolder(id) {
  const { title, matches } = folders[id];
  const list = photos.filter(matches);
  const items = list.map(p => button("inspect", imageTag(p) + (isBest(p) ? icon("star") : "") +
    `<span>${esc(p.file)}</span>`, "", p.file, p.file)).join("");
  show(popup, title, `<p class="sub">${esc(data.run)} · ${list.length} ${list.length === 1 ? "photo" : "photos"}</p>
    ${items ? `<div class="popup-grid">${items}</div>` : "<p>This folder is empty.</p>"}
    <footer>${button("folders", icon("arrow-left") + "Folders", "go-back")}
      ${button("open", icon("folder-open") + "Open folder", "confirm", id, `Open ${title} folder`)}</footer>`);
}

export function showSummary(result, canGoHome) {
  const kept = photos.filter(keeper);
  const best = data.best_ready ? `, ${kept.filter(isBest).length} marked as Best` : "";
  const sample = kept.slice(0, 5).map(p => imageTag(p)).join("");
  const agreement = result.agreement == null ? "" :
    ` You agreed with ${Math.round(result.agreement * 100)}% of the AI picks.`;
  const start = canGoHome ? button("home", "Start page" + icon("arrow-right"), "confirm") : "";
  show(popup, "Review saved", `<p class="summary">${kept.length} of ${result.photos} photos kept${best}.</p>
    ${sample ? `<div class="sample-strip">${sample}</div>` : ""}
    <p class="result">You changed ${result.changed} of ${result.photos} photos.${agreement}</p>
    <p class="sub">Untouched photos count as agreed. Your folders reflect this selection.</p>
    <footer>${button("close", "Back to review", canGoHome ? "go-back" : "confirm")}${start}</footer>`);
}

let retry;
export function showError(action, title = "Not saved", message = "PhotoCull couldn’t save your changes. Check the connection and try again.") {
  retry = action;
  show(error, title, `<p class="result">${esc(message)}</p>
    <footer>${button("close", "Close", "go-back")}${button("retry", "Retry", "confirm")}</footer>`);
}

export function bindPanels({ onSave, onInspect, onHome, onOpen }) {
  popup.addEventListener("keydown", event => {
    if (event.target.matches("textarea") && event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      popup.querySelector('[data-cmd="save"]').click();
    }
  });
  popup.addEventListener("click", event => {
    const { cmd, value } = event.target.closest("button")?.dataset || {};
    if (event.target === popup || cmd === "close") popup.close();
    if (cmd === "home") onHome();
    if (cmd === "save") {
      popup.close();
      onSave(value, popup.querySelector("textarea").value.trim());
    }
    if (cmd === "folders") showFolders();
    if (cmd === "folder") showFolder(value);
    if (cmd === "open") onOpen(folders[value].path);
    if (cmd === "inspect") {
      const files = Array.from(popup.querySelectorAll('[data-cmd="inspect"]'), el => el.dataset.value);
      popup.close();
      onInspect(value, files);
    }
  });
  error.addEventListener("click", event => {
    const cmd = event.target.closest("button")?.dataset.cmd;
    if (event.target === error || cmd === "close" || cmd === "retry") error.close();
    if (cmd === "retry") retry();
  });
}
