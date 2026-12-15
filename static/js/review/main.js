import { getReview, postReview } from "../api/reviews.js";
import { $ } from "../shared/dom.js";
import { brand, icon } from "../shared/ui.js";
import { byFile, data, photos, setReview } from "./state.js";
import { decisions } from "./decisions.js";
import { renderGallery } from "./gallery.js";
import { createViewer } from "./viewer.js";
import { bindPanels, editNote, showError, showFolders, showSummary } from "./panels.js";
import { createSaveQueue } from "./saves.js";

const canGoHome = location.pathname === "/review";
const review = $("review");
const saves = createSaveQueue(status => { $("saved").textContent = status; }, showError);
const viewer = createViewer({ onKeep: toggle, onBest: toggleBest, onNote: editNote, onClose: returnToScene });
let view = "bursts", scene = {}, busy = false;

function dateRange() {
  if (!photos.length) return "";
  const first = photos[0].time.slice(0, 10), last = photos.at(-1).time.slice(0, 10);
  const format = day => new Date(day + "T12:00:00").toLocaleDateString("en-US", { dateStyle: "medium" });
  return first === last ? format(first) : `${format(first)} – ${format(last)}`;
}

function render(key = scene.key) {
  if ($("viewer").open) {
    viewer.refresh();
    return;
  }
  scene = renderGallery(view, key);
  $("doneBtn").innerHTML = data.review_done ? icon("check") + "Review done" : "Done reviewing";
}

function returnToScene(photo) {
  render(photo.noteKey);
  const button = Array.from($("scene").querySelectorAll(".open-shot")).find(el => el.dataset.value === photo.file);
  const target = button || $("scenes").querySelector(".selected") || $("tabs").querySelector('[aria-pressed="true"]');
  target?.focus({ preventScroll: true });
  target?.scrollIntoView({ block: "nearest", inline: "nearest" });
}

function toggle(photo) {
  photo.status = photo.status === "keep" ? (photo.tech ? "reject" : "maybe") : "keep";
  saves.save("/api/save", { decisions: decisions() });
  render();
}

function toggleBest(photo) {
  if (!data.best_ready || photo.status !== "keep") return;
  photo.best = !photo.best;
  saves.save("/api/best", { file: photo.file, best: photo.best });
  render();
}

function saveNote(file, text) {
  const key = byFile.get(file).noteKey;
  if (text) data.comments[key] = text;
  else delete data.comments[key];
  saves.save("/api/comment", { key, text });
  render();
}

// Never leave the review, open the output or finalize a run ahead of pending writes.
async function afterSaving(action) {
  if (busy) return;
  busy = true;
  review.inert = true;
  $("popup").inert = true;
  try {
    if (await saves.flush()) await action();
  } finally {
    review.inert = false;
    $("popup").inert = false;
    busy = false;
  }
}

async function goHome() {
  if (canGoHome && !busy && await saves.flush()) location.assign("/");
}

function openFolder(path) {
  afterSaving(async () => {
    try {
      await postReview(path);
    } catch {
      showError(() => openFolder(path), "Folder unavailable", "PhotoCull couldn’t open this folder.");
    }
  });
}

function finish() {
  afterSaving(async () => {
    $("saved").textContent = "Saving…";
    let result;
    try {
      result = await postReview("/api/done", { decisions: decisions() });
    } catch {
      $("saved").textContent = "Not saved";
      showError(finish);
      return;
    }
    $("saved").textContent = "Saved";
    data.review_done = true;
    render();
    showSummary(result, canGoHome);
  });
}

bindPanels({
  onHome: goHome, onSave: saveNote, onOpen: openFolder,
  onInspect: (file, files) => viewer.open(byFile.get(file), files.map(name => byFile.get(name))),
});

review.addEventListener("click", event => {
  const control = event.target.closest("button");
  if (!control || busy) return;
  const { cmd, value } = control.dataset;
  switch (cmd) {
    case "filter":
      view = value;
      render();
      $("workpane").scrollTop = 0;
      break;
    case "chooseGroup":
      render(value);
      $("workpane").scrollTop = 0;
      break;
    case "detail": viewer.open(byFile.get(value), scene.visible); break;
    case "keep": toggle(byFile.get(value)); break;
    case "star": toggleBest(byFile.get(value)); break;
    case "note": editNote(byFile.get(value)); break;
    case "folders": showFolders(); break;
    case "home": goHome(); break;
    case "done": finish(); break;
  }
});

window.addEventListener("beforeunload", event => {
  if (saves.isPending() || busy) {
    event.preventDefault();
    event.returnValue = true;
  }
});

async function load() {
  try {
    setReview(await getReview());
  } catch {
    $("scene").textContent = "Couldn’t load the review.";
    showError(load, "Review unavailable", "Check that PhotoCull is still running, then try again.");
    return;
  }
  document.title = `PhotoCull · ${data.run}`;
  $("title").textContent = data.run;
  $("title").title = data.run;
  $("date").textContent = dateRange();
  $("folders").disabled = false;
  $("doneBtn").disabled = !photos.length;
  render();
}

$("brand").innerHTML = brand();
$("homeLink").innerHTML = icon("arrow-left") + "<span>Start page</span>";
$("homeLink").hidden = !canGoHome;
$("folders").innerHTML = icon("folder-open") + "<span>Folders</span>";
load();
