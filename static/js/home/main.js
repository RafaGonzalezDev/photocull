import { getHome, startJob, stopJob } from "../api/jobs.js";
import { $ } from "../shared/dom.js";
import { brand, icon } from "../shared/ui.js";
import { renderPlans } from "./plans.js";
import { renderJob } from "./progress.js";
import { openReview, renderRuns, renderStrip, runLabel } from "./runs.js";
import { jobRequest, renderSelection } from "./selection.js";

let state, dismissed = false, pending = false;
let timer, requestId = 0;
$("brand").outerHTML = brand();
for (const placeholder of document.querySelectorAll("[data-icon]")) {
  placeholder.outerHTML = icon(placeholder.dataset.icon);
}

function render() {
  const { job, card, runs } = state;
  const unfinished = runs.filter(run => !run.finished).at(-1);
  const active = job.running || (!dismissed && ["paused", "failed", "done", "stopped"].includes(job.status));
  const panel = active ? "jobCard" : unfinished ? "contCard" : card.found ? "startCard" : "noCard";
  for (const name of ["jobCard", "contCard", "startCard", "noCard"]) $(name).hidden = name !== panel;
  $("cardPill").innerHTML = icon("camera") + (card.found ? "SD card connected" : "No SD card");
  if (active) {
    renderJob(state);
  } else if (unfinished) {
    $("contName").textContent = `${runLabel(unfinished.name)} · ${unfinished.photos} photos`;
    renderStrip("contPhotos", unfinished.previews || []);
  } else if (card.found) {
    renderSelection(state);
  } else {
    $("noCardMsg").textContent = card.message || "PhotoCull will detect your card automatically. You can also review a previous run in the library.";
  }
  renderPlans(state);
  renderRuns(runs);
}

async function refresh() {
  clearTimeout(timer);
  const id = ++requestId;
  try {
    const next = await getHome();
    if (id !== requestId) return;
    $("connectionError").hidden = true;
    if (next.job.running) dismissed = false;
    if (state && next.card.path !== state.card.path) $("dates").hidden = true;
    state = next;
    render();
  } catch (error) {
    if (id === requestId) $("connectionError").hidden = false;
  } finally {
    if (id === requestId) timer = setTimeout(refresh, 2000);
  }
}

async function command(action, errorText) {
  if (pending) return;
  pending = true;
  clearTimeout(timer);
  requestId++; // Ignore a poll that started before the command.
  $("actionError").hidden = true;
  try {
    const result = await action();
    if (result?.ok === false) throw new Error("Command declined");
    dismissed = false;
  } catch {
    $("actionError").textContent = errorText;
    $("actionError").hidden = false;
  } finally {
    pending = false;
    refresh();
  }
}

function review(name) {
  command(() => openReview(name), "Could not open this run. Check the library and try again.");
}

const start = request => command(() => startJob(request), "Could not start culling. Check the source and try again.");
$("startBtn").onclick = () => start(jobRequest(state));
$("contBtn").onclick = $("againBtn").onclick = () => start({});
$("stopBtn").onclick = () => command(stopJob, "Could not stop culling. Try again.");
$("reviewBtn").onclick = () => review(state.job.run);
$("runs").onclick = event => {
  const row = event.target.closest("[data-run]");
  if (row) review(row.dataset.run);
};
$("closeJob").onclick = () => { dismissed = true; render(); };
$("someDays").onclick = () => {
  const dates = $("dates");
  dates.hidden = !dates.hidden;
  if (!dates.hidden) $("dFrom").value = $("dTo").value = state.card.last || "";
  renderSelection(state);
};
$("dFrom").onchange = () => {
  if (!$("dTo").value || $("dTo").value < $("dFrom").value) $("dTo").value = $("dFrom").value;
  renderSelection(state);
};
$("dTo").onchange = $("modelSel").onchange = $("effortSel").onchange = () => renderSelection(state);

refresh();
