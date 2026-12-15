import { $, esc } from "../shared/dom.js";
import { icon } from "../shared/ui.js";
import { renderStrip, runLabel } from "./runs.js";
import { selection } from "./selection.js";

function stepAmount(key, counts, job, finished) {
  if (key === "review" && finished && job.keepers != null) return `${job.keepers} keepers`;
  if (key === "best" && finished && job.best != null) return `${job.best} best`;
  if (!counts) return "";
  const [done, total] = counts;
  const units = key === "ai" ? (total === 1 ? " batch" : " batches") :
    key === "best" ? (total === 1 ? " sheet" : " sheets") : "";
  return `${done} / ${total}${units}`;
}

function renderSteps(job, complete) {
  const rows = [
    ["copy", "Copy and verify the photos"],
    ["previews", "Previews and grouping"],
    ["ai", "AI picks"],
    ["best", "Best photos"],
    ["review", "Ready to review"],
  ];
  const step = job.step === "groups" ? "previews" : job.step;
  const active = complete ? rows.length : Math.max(0, rows.findIndex(([key]) => key === step));
  const [done, total] = job.steps?.[step] || [0, 0];
  // Estimate total progress from completed stages and the current stage's counters.
  const fraction = total ? Math.min(1, done / total) : 0;
  const progress = complete ? 100 : Math.round(100 * (active + fraction) / rows.length);
  $("progressBar").value = progress;
  $("percent").textContent = `${progress}%`;
  $("steps").innerHTML = rows.map(([key, label], index) => {
    const finished = index < active, current = index === active;
    const symbol = finished ? "circle-check" : current ? "clock" : "circle";
    const amount = stepAmount(key, job.steps?.[key], job, finished);
    return `<li class="${finished ? "finished" : current ? "current" : ""}"${current ? ' aria-current="step"' : ""}>
      ${icon(symbol)}<span>${label}</span><span>${esc(amount)}</span></li>`;
  }).join("");
}

function renderJob(state) {
  const { job, runs, card } = state;
  const status = job.running ? "running" : job.status;
  const complete = status === "done";
  const run = runs.find(r => r.name === job.run);
  const title = { done: "Ready to review", paused: "Paused", failed: "Culling failed", stopped: "Stopped" };
  $("jobTitle").textContent = title[status] || "Culling";
  const count = run?.photos || job.steps?.copy?.[1];
  $("jobRun").innerHTML = [runLabel(job.run), count && `${count} photos`, job.model]
    .filter(Boolean).map(esc).join(" <i></i> ");
  renderStrip("jobPhotos", run?.previews?.length ? run.previews : selection(card).urls);
  // The reviewer may have changed the selection since the job completed.
  const result = complete && run?.finished ? run : job;
  renderSteps({ ...job, keepers: result.keepers, best: result.best }, complete);

  const message = $("jobMsg");
  const detail = complete
    ? `${result.keepers ?? 0} keepers${result.best != null ? `, including ${result.best} best` : ""}. ` +
      (result.not_kept != null ? `${result.not_kept} not kept and ${result.unusable} unusable.` : "")
    : job.message || "";
  const tone = complete ? "" : status === "failed" ? "error" : "warn";
  const symbol = complete ? "circle-check" : status === "failed" ? "circle-x" : "clock";
  message.className = `notice ${tone}`;
  message.hidden = job.running || !detail;
  message.innerHTML = `${icon(symbol)}<span>${esc(detail)}</span>`;
  $("stopBtn").hidden = !job.running;
  $("jobActions").hidden = !!job.running;
  $("reviewBtn").hidden = !complete;
  $("againBtn").hidden = complete;
}

export { renderJob };
