import { $, esc } from "../shared/dom.js";
import { icon } from "../shared/ui.js";
import { estimate } from "./plans.js";
import { dateSpan, renderStrip } from "./runs.js";

function selectedDates() {
  return $("dates").hidden ? {} : { from: $("dFrom").value, to: $("dTo").value || $("dFrom").value };
}

function selection(card) {
  const { from, to } = selectedDates();
  const includes = day => (!from || day >= from) && (!to || day <= to);
  const urls = (card.previews || []).filter(p => includes(p.day)).map(p => p.url);
  if ($("dates").hidden) return { ...card, urls };
  const days = Object.keys(card.per_day || {}).filter(includes).sort();
  const photos = days.reduce((total, day) => total + card.per_day[day], 0);
  return { photos, days: days.length, first: days[0], last: days.at(-1), urls };
}

// Avoid rebuilding focused selects on each poll, including when usage data changes.
function setOptions(select, choices, preferred) {
  const key = JSON.stringify(choices);
  if (select.dataset.options === key) return;
  select.dataset.options = key;
  select.replaceChildren(...choices.map(({ label, value, disabled }) => {
    const option = new Option(label, value);
    option.disabled = !!disabled;
    return option;
  }));
  const active = choices.find(c => !c.disabled && c.value === preferred) || choices.find(c => !c.disabled);
  if (active) select.value = active.value;
}

function renderModels(models) {
  const modelSel = $("modelSel"), effortSel = $("effortSel");
  const options = models.map(m => {
    const reason = !m.installed ? "not installed" : !m.signed_in ? "not signed in" : "";
    return { label: reason ? `${m.label} (${reason})` : m.label, value: m.model, disabled: !!reason };
  });
  setOptions(modelSel, options, modelSel.value);
  const model = models.find(m => m.model === modelSel.value);
  if (effortSel.dataset.model !== modelSel.value) {
    delete effortSel.dataset.options;
    effortSel.dataset.model = modelSel.value;
  }
  const efforts = (model?.efforts || []).map(value => ({
    value, label: value[0].toUpperCase() + value.slice(1) + (value === model.effort ? " (default)" : ""),
  }));
  setOptions(effortSel, efforts, model?.effort);
  $("modelRow").hidden = !models.length;
  $("effortRow").hidden = !efforts.length;
  return model;
}

function jobRequest(state) {
  const body = selectedDates();
  const m = state.models?.find(model => model.model === $("modelSel").value);
  if (m) body.model = { agent: m.agent || "codex", model: m.model, effort: $("effortSel").value || m.effort || "" };
  return body;
}

function renderSelection(state) {
  const { card } = state;
  const models = state.models || [];
  const model = renderModels(models);
  const unavailable = models.length > 0 && (!model?.installed || !model?.signed_in);
  const subset = selection(card);
  const { photos, days } = subset;
  const range = !$("dates").hidden;
  $("sourceTitle").textContent = range ? "Selected days" : "Photos on the card";
  $("someDays").textContent = range ? "Whole card" : "Only some days";
  $("someDays").setAttribute("aria-expanded", String(range));
  $("sourceSummary").innerHTML = photos
    ? [`${photos} photo${photos === 1 ? "" : "s"}`, `${days} day${days === 1 ? "" : "s"}`, esc(dateSpan(subset))].filter(Boolean).join(" <i></i> ")
    : range ? "No photos in these days" : "No photos found";
  $("noDates").hidden = !!photos;
  $("dateHint").textContent = card.photos ? `Choose dates within ${dateSpan(card)}.` : "Insert a card with photos.";
  renderStrip("cardPhotos", subset.urls);
  const { usage, notes, over } = estimate(state, model, $("effortSel").value, photos);
  $("modelNote").textContent = unavailable ? "Install and sign in to a model provider to start culling." : notes;
  $("modelNote").hidden = !$("modelNote").textContent;
  $("limitWarn").hidden = !over;
  $("startBtn").disabled = !photos || unavailable;
  $("startLabel").textContent = range && photos ? `Start culling ${photos} photo${photos === 1 ? "" : "s"}` : "Start culling";
  $("startNote").innerHTML = photos ? `${icon("clock")} About ${Math.max(2, Math.round(photos / 40))} minutes <i></i> ${esc(usage)}` : "";
}

export { selection, renderSelection, jobRequest };
