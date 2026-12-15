# PhotoCull: instructions for the agent

Søren's first-pass cull for his Fujifilm X100V photos: copy the photos off the SD card, drop the useless frames, keep the best frame of each burst, and put the result in a folder. His own artistic selection and the Google Photos upload happen afterwards, by him.

His routine: put the card in, start the flow, take the Keepers folder, upload, format the card in the camera. So every run is a fresh batch.

**Read `NOTES.md` first:** Søren's working preferences, the decisions made so far and why, results, and open items.

The workflow is `cull.py`. Run it with the project's Python: `.venv\Scripts\python.exe cull.py ...` (Windows) or `.venv/bin/python cull.py ...` (macOS). If `.venv` does not exist, run the setup first.

## What Søren will say, and what to do

| He says | You run |
|---|---|
| "cull" / "cull the new photos" | `python cull.py go` (finds the SD card by itself; continues an unfinished run) |
| "cull D:" or a path | `python cull.py go <path>` |
| "cull only 2026-04-03" | `python cull.py go --from 2026-04-03 --to 2026-04-03` |
| "let me look through it" / "review" | start the review page (see below) |
| "redo the picks" (after a rule change) | `python cull.py rejudge latest` (no copying; then opens the review page) |
| "pick the best again" (after a change to `best.md`) | `python cull.py best latest --redo` |

`go` copies the photos into `Library/<dates>/_work/`, sets aside unusable frames, groups bursts, has the AI pick per burst, and writes `Keepers/`, `Not kept/` (good shots that lost to a better one) and `Unusable/` (black, blown out, blurry) in the run folder. Then the **Best step** picks the standouts from the keepers into `Best/` (links; `Keepers/` is unchanged), and it opens the review page, where every change updates the folders at once.

When it is done, reply in 2 or 3 short lines: how many photos, how many keepers, where the Keepers folder is.

**Review page:** the review server keeps running until closed, so never run it in the foreground from an agent. On Windows: `start "PhotoCull review" .venv\Scripts\python.exe cull.py review latest`. On macOS run it in the background. Søren can also double-click `Review photos`.

## Rules

- Never write to, rename or delete anything on the SD card.
- Never delete anything in `Library/`.
- This folder is a git repo (see Repository). Never commit `Library/` or any photos; commit code and profile changes only.
- Keep replies short. Søren wants the result, not a running commentary.

## Judging (the AI step)

Current setting: `judge.mode` is `"strong"` in `config.json`: GPT-6.3 Astra (high) judges every group, with HD sheets
and the examples attached. The cheaper two-tier mode below is kept for later cost tuning (`"tiered"`).

1. **Step 1:** a fast model (`tiers.codex.first` in `config.json`, now GPT-6.2 Sol) judges every group and marks each answer `"sure": true/false`.
   Standalone shots (no other photo within 60 s) are checked in sheets of 12: keep each unless it is clearly a failed or accidental shot.
2. **Step 2:** close calls are re-judged by the strong model: bursts marked not sure, fast bursts (≤ 3 s) where step 1 kept one frame, and every standalone shot step 1 wants to drop (`tiers.codex.escalate`, now GPT-6.3 Astra, high effort). Its answer wins. If step 2 fails, the step 1 answer stands.

Agents run headless (`codex exec`, read-only), 6 at a time (`judge.parallel`), 5 groups per batch, with the contact sheets attached and a task file (`_work/batches/*.task.md`) that includes `taste.md`. Answers go to `_work/picks/batch_N.json` and `esc_N.json`; logs to `_work/batches/*.log`.

- If a batch fails, read its log. If a model name or Codex flag changed, fix `config.json`. As a last resort, judge it yourself and write the JSON answer to the picks file, then run `python cull.py merge latest`.
- To judge with Claude Code instead, pick a Claude model on the start page, or `go --agent claude --model claude-opus-5-5`. It runs `claude -p` lean (only the Read tool, no MCP connectors or skills, `--add-dir examples`, JSON event output for cost and plan usage) on Søren's Claude plan; it gets no attached images, so the task file lists the example and sheet paths for it to open. Needs the Claude Code command installed and signed in (the start page marks the models "not installed" otherwise). The Codex task text is unchanged by this.

## Tuning cost against quality

1. Quality run (`--mode strong`, the current default): the strong model judges everything. Søren reviews it carefully.
2. "Redo AI picks" (default `tiered` mode) saves his reviewed picks as the answer key (`_work/reference.json`), reruns with the cheaper setup, and prints how often it agrees ("agrees on 96% … N lost, M extra"). The review page shows the differences under "Differences".
3. Change one thing at a time (sheet size, what counts as a close call, model, reasoning level) and compare again. "Lost" photos matter most.
4. Model tests: `rejudge <run> --no-review --agent … --model … --effort …` on a reviewed run. Each redo appends a row to `_work/model_tests.json`: agreement, lost, extra, kept, minutes, plan usage (5-hour/weekly) and, for Claude, the API-equivalent cost. Photos used in any example are left out of the score.

## Best (step 2)

After the keepers are done, `go` runs `cull.py best` (when `best.enabled` in `config.json`): the day's keepers, in the order
taken, go on HD sheets of 12 (`_work/best_sheets/B01.jpg`…), 2 sheets per AI request, judged with `best.md` (not `taste.md`,
no cull examples) by the run's own model unless `best --model/--agent/--effort` says otherwise. It aims for about 15-25% of
the keepers. Answers: `_work/best/best_N.json`; merged picks with the AI's reason per photo: `_work/best.json`.
- Søren stars or unstars photos on the review page (★ Best tab, star buttons, `B` key); his marks are in
  `_work/best_review.json`. The Best set = AI picks + his stars − his unstars, and only keepers; `Best/` is kept in step
  (a link leaves `Best/` only when the original is in `_work/originals`).
- A plan limit pauses only the Best step: the Keepers folder is complete, and the next `go` finishes Best without redoing the cull.
- `feedback.json` → `best`: what he added and removed, with the AI's reasons. Learn from it in `best.md` under
  "Learned from Søren's Best picks" (general rules only, never photos or sheets).
- `best <run> --redo` on a reviewed run saves his Best set as `_work/best_reference.json`, picks again and appends a row
  (`"step": "best"`: hit, extra) to `_work/model_tests.json`.
- Step 3 (a "Post" shortlist chosen from Best, for social media) is planned, not built.

## "Check my review"

Søren reviews a run and presses "Done reviewing". Read `Library/<run>/_work/feedback.json`:
- `review_done`: only when true does an untouched photo mean "agreed".
- `agreement`, `photos_you_changed`, and `by_model` (groups and changes per model: tells whether the fast or the strong model needs work).
- Changes WITHOUT a note are usually his personal final selection (photos he simply doesn't want to back up), not a mistake by the AI. Learn only from changes that have a note, unless he says otherwise.
- `changes`: every group he changed or wrote a note on (`your_notes`: his own reasons, the most valuable signal), with the AI's pick, note, whether it was sure, which model decided, and the contact sheet (`_work/<sheet>`, large version in `_work/sheets_hd/` when it exists). Look at those sheets and work out the pattern behind his changes.

Then report briefly (a short table), and make one change at a time in `taste.md` or `config.json`. Test it with "Redo AI picks", which compares the new picks with his reviewed ones.

## Learning from corrections

When Søren says a pick was wrong ("that one should have been kept", "it kept too many near-duplicates"):

1. Write it as one short general rule under "Learned from Søren's corrections" in `taste.md`, with the date. Never name group ids or photos there: the AI would see the answer for that day, and the score would be fake. Specific cases belong in `examples/` instead.
2. If it is technical (blur rejects too strict or loose, bursts split or merged wrongly), adjust `thresholds` or `grouping` in `config.json` instead, and say which value you changed.
3. Never write rules about colours or editing. His colour recipe is intentional.
4. Prefer examples over new rules. After a finished review, turn a few telling bursts into examples:
   `python cull.py learn <run> G015 G027 ...` (uses his reviewed picks, plus his note on that burst if any).
   Every AI request then carries them as 1-2 extra images. Agreement is measured only on the photos that
   are not examples, so it stays a fair test. Keep about 15-20 examples in total, varied, not all from one day; replace rather than add.

## Setup (first time on a machine)

Windows: nothing to do. `Cull photos.bat` sets up Python, installs Codex and signs in on first use.

macOS: Søren opens `PhotoCull.app` (or `Cull photos.command`); the first time it sets up Python with uv and installs OpenAI's Codex package into `~/.local`, with no Xcode or developer tools needed, then signs in. Never call `/usr/bin/python3` or `git` from the launchers on the Mac: both trigger Apple's 19 GB developer tools install.

## Files

- `cull.py`: the workflow. `config.json`: thresholds, grouping, judge command.
- `taste.md`: the picking rules. `best.md`: the rules for the Best step. `static/review.html`: the optional review page.
- `examples/`: Søren's reviewed bursts shown to the AI (`examples.json` plus sheets). Outside `Library` on purpose, so it survives deleting runs and moves to the Mac with the folder.
- `Library/<run>/`: `Keepers/`, `Best/`, `Not kept/`, `Unusable/`, and `_work/` with the working files (`originals/`, `previews/`, `sheets/`, `batches/`, `picks/`, `state.json`, `results.csv`). Søren deletes the whole run folder after uploading.

## Start page

- `PhotoCull.lnk` (Windows, runs `.venv\Scripts\pythonw.exe cull.py home`) and `PhotoCull.app` (Mac) open a start page at http://127.0.0.1:8770. It starts `cull.py go --no-review` in the background, shows progress from `_progress.json`, and serves the review at /review. Its **AI model** and **Reasoning** dropdowns list `judge.choices` in `config.json` (first = default model; per model: `efforts` it offers, `effort` = its default level, `measured.<level>` = `per_photo_5h`/`per_photo_week` for the plan estimate and `tested: true`, which hides the "not tested" note).
Without a `measured` figure, the estimate is learned on each machine: every finished AI pass (cull in strong mode, and Best)
appends a row to `_usage_stats.json` (gitignored: agent, model, level, photos, exact tokens from the batch logs, plan deltas,
Claude cost). Plan % per token is pooled over all runs of that model with a reading (else of that program), times the
model's own tokens per photo; the Best part is added on top. The page says "estimated from N runs". The pick is passed as `go --agent … --model … --effort …`, which also works on the command line (`go`, `judge`, `rejudge`). The model and agent (Codex or Claude) are saved per run (`judge_model` in `state.json`): a paused run continues with the model it started with; "Redo AI picks" uses the one asked for, or the default. Runs from before this have none and use `config.json`. It shows both plans: ChatGPT's from Codex's session files, Claude's from the last Claude run (`_claude_plan.json`, taken from Claude Code's `rate_limit_event`). On first start on a machine it installs Claude Code once if missing (official installer; marker `.claude_install_tried`). It restarts itself when `cull.py` changes and quits after 45 idle minutes. The job log is `_job.log`.

## Repository

This folder is the private GitHub repo `kos277/photocull`. The PC (`C:\Users\soren\Pictures\PhotoCull`) and the
Mac (`~/Pictures/PhotoCull`) each hold a working copy with a `.git` folder; Søren does not run git himself (no
GitHub Desktop). When he says "sync PhotoCull", the agent does it: push what changed on that machine (code,
`taste.md`, `examples/`), then bring the machine up to date with `main`. Never commit `Library/`, `.venv/`, logs,
`.signed_in` or `examples/_combined_*.jpg` (all ignored). On Windows keep `core.filemode=false`.
