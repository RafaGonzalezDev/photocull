import { $, esc } from "../shared/dom.js";

function toDate(value) {
  return new Date(typeof value === "number" ? value * 1000 : value);
}

function resetPassed(value) {
  return value && toDate(value) < new Date();
}

function meter(title, used, reset) {
  const past = resetPassed(reset);
  const percentage = used == null || past ? 0 : Math.round(used);
  const label = used == null ? "Not available yet" : `${percentage}% used`;
  let hint = "";
  if (reset && !isNaN(toDate(reset))) {
    const time = toDate(reset).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });
    hint = past ? "Reset since last reading" : `Resets ${time}`;
  }
  return `<div class="meter ${percentage >= 80 ? "warning" : ""}">
    <div><span>${title}</span><b>${label}</b></div>
    <meter min="0" max="100" value="${percentage}" aria-label="${title} used">${label}</meter>
    <small>${esc(hint)}</small>
  </div>`;
}

function planRows(plan) {
  return meter("5-hour limit", plan?.five_hour, plan?.five_hour_resets)
    + meter("Weekly limit", plan?.weekly, plan?.weekly_resets);
}

function renderPlans(state) {
  $("planCard").hidden = false;
  $("chatUsage").innerHTML = planRows(state.plan);
  const claude = state.claude_plan;
  $("claudePlan").hidden = !claude && !state.models?.some(m => m.agent === "claude" && m.signed_in);
  $("claudeUsage").innerHTML = planRows(claude);
  $("cAsOf").textContent = claude?.as_of
    ? `As of the last Claude run, ${toDate(claude.as_of).toLocaleString()}.`
    : "Shown after the first Claude run.";
}

function estimate(state, model, effort, count) {
  const claude = model?.agent === "claude";
  const provider = claude ? "Claude" : "ChatGPT";
  const measured = model?.measured?.[effort];
  const learned = model?.learned?.[effort];
  // Prefer a measured cull rate, adding the locally learned Best cost when known.
  const cull = measured?.per_photo_5h || learned?.cull_per_photo_5h || 0;
  const cost = count && cull ? Math.max(1, Math.round(count * (cull + (learned?.best_per_photo_5h || 0)))) : 0;
  const plan = claude ? state.claude_plan : state.plan;
  const notes = [];
  if (claude) notes.push("Uses your Claude plan.");
  if (model && !measured?.tested) notes.push("This setting hasn’t been tested against your reviews yet.");
  if (!measured?.per_photo_5h && learned?.cull_per_photo_5h) {
    notes.push(`Estimated from ${learned.runs} run${learned.runs === 1 ? "" : "s"} on this computer.`);
  }
  return {
    usage: cost ? `About ${cost}% of the ${provider} 5-hour limit` : `${provider} usage not measured yet`,
    notes: notes.join(" "),
    over: !!cost && plan?.five_hour != null && cost + (resetPassed(plan.five_hour_resets) ? 0 : plan.five_hour) > 100,
  };
}

export { renderPlans, estimate };
