# PhotoCull: project notes (handover)

What was decided while building PhotoCull (December 2026), and why. Read this before changing anything.
AGENTS.md says how to run things; this file says why they are the way they are.

## How Søren wants to work

- Recommend the single best way and do it. No option lists, no step lists for him to choose from.
- Never ask him to do something you can do yourself (files, git, syncing, shortcuts).
- Short replies. Overviews as small tables, not paragraphs.
- Speed matters: run things in parallel when quality stays the same.
- Quality matters more than tokens, within reason. Losing a good photo is worse than keeping an extra one.
- When you build or change a page, check its usability yourself before handing it over.

## His routine

SD card in → PhotoCull (start page) → Start culling → review (fix picks, write a note where the AI was wrong)
→ upload Keepers to Google Photos → delete the run folder → format the card in the camera.
Every run is a fresh card, so the whole card is processed (no tracking of already-processed photos).
He shoots JPEGs with his own colour recipe on a Fujifilm X100V. Next big use: Japan, March 2027, on the MacBook Air.

## Decisions and why

| Decision | Why |
|---|---|
| Codex CLI on his ChatGPT Plus plan, not the API | He has the subscription; no API costs |
| Strong mode: GPT-6.3 Astra (high) judges every group | The cheaper two-tier setup lost good photos; strong mode costs ~11–13% of the 5-hour limit per 150 photos, ~1% weekly. Affordable, so cost tuning was dropped |
| Grouping by time only (≤60 s gaps, max 12 per group) | Fingerprint grouping missed near-duplicates |
| No scores on contact sheets | Sharpness numbers biased the AI |
| Examples (his reviewed bursts as images) plus general rules in taste.md | Rules alone see-sawed between too strict and too generous. Examples moved agreement from 70% to 79%; with rules, 91% on unseen days, 95–97% on the last test (30 Mar–3 Apr) |
| Never name group ids or photos in taste.md | It leaked the answers for that day and made the score meaningless |
| Close calls ("either frame is fine") count as agreement | Two near-equal frames are a coin flip; he accepts either |
| Changes without a note are his personal final choice | He uses the review page for a last personal pass; only noted changes are lessons |
| Mac: Python via uv, Codex as OpenAI's full package in ~/.local | `/usr/bin/python3` and `git` trigger Apple's developer tools install (needs ~19 GB, he has ~18 GB free) |
| Mac: the task goes to Codex through stdin | The bare Codex binary without helper tools could not read the task file and wasted a whole 5-hour window |
| A run stops by itself after 2 batches fail with nothing succeeding | That failure above burned ~45% of the limit before anyone noticed |
| Start page (`cull.py home`) instead of Terminal windows | He asked for a sleeker launch. It stays on the start page when a run finishes (auto-opening the review was disorienting) |
| Windows shortcut made by Windows itself (PowerShell WScript.Shell) | A hand-built .lnk file was silently ignored by Windows |
| Model picker on the start page (`judge.choices`), default GPT-6.3 Astra high, plus Claude Opus/Sonnet 5.5 via Claude Code; the choice is saved per run | He wanted to be able to choose a model per run, and to use his Claude plan when Codex is at its limit. Saving it per run keeps a paused run on one model and keeps "decided by" in the review right |
| Claude runs `claude -p` lean: `--tools Read --strict-mcp-config --disable-slash-commands` | Without them every batch carried ~50k tokens of Claude Code's own instructions and his connectors' tools; with them ~5k (90% less). `--bare` would cut more but cannot use his subscription sign-in |
| Best step after the keepers: standouts into `Best/`, own rules (`best.md`), compared across ~12 keepers per sheet; stars on the review page | His manual routine: keep the usable ones, then a selective "best" collection, then a few for social media. Picking relative to the day beats a 1-5 score that drifts; Keepers stays untouched so the cull's tuning is unaffected |
| Start-page cost estimate learned per machine from exact tokens (`_usage_stats.json`), plan % per token pooled over runs | His ask: the most consistent insight into each model's cost. One plan reading lags and moves in whole percents (the Sol +11% in the model tests was Astra usage arriving late); tokens are exact |
| Reasoning picker beside the model picker (levels per model in `judge.choices`) | He wants to tune cost against quality; a separate picker stays short as models are added |
| Don't offer to commit/push until he says he tested | He tests every change himself first |
| GitHub repo kos277/photocull; the agent does all syncing | He doesn't want to run git or GitHub Desktop |

## Results so far (strong mode)

| Set | Photos | Agreement with his review |
|---|---|---|
| 2 April 2026 (tuning day) | 163 | 91% after tuning (examples from this day left out of the score) |
| 12 March 2026 (unseen) | 146 | 91% |
| 30 March – 3 April 2026 (unseen) | 382 | 95% (≈97% counting only changes with a note) |
| 27 March 2026, on the Mac | 51 | 96% |
| 3 April 2026, Claude Opus 5.5 high | 74 | 96% (he changed 3: kept a tilted frame and two "a few steps along" near-duplicates) |

### Model tests on 3 April 2026 (2026-12-14, against his review)

The answer key is Opus high's own run plus his 3 changes, so Claude Opus is favoured: most other differences
are which frame of a burst, usually a coin flip. "Right count" (kept as many frames per burst as he did) is fairer.
Claude's plan % here is unreliable: the agent session doing the tests used the same Claude account. Details per run: `_work/model_tests.json`.

| Model · level | Agreement | Lost / extra | Right count | Plan / cost |
|---|---|---|---|---|
| GPT-6.3 Astra · high | 77% | 9 / 7 | 16 of 18 | ChatGPT 5-hour +8% |
| GPT-6.3 Astra · medium | 77% | 9 / 7 | 16 of 18 | ChatGPT 5-hour +5% |
| GPT-6.2 Sol · medium | 74% | 10 / 8 | 16 of 18 | ChatGPT 5-hour +11% |
| Claude Opus 5.5 · high | 83% | 5 / 7 | 16 of 18 | $1.68 at API prices |
| Claude Opus 5.5 · medium | 86% | 4 / 6 | 16 of 18 | $1.52 |
| Claude Sonnet 5.5 · medium | 79% | 7 / 8 | 15 of 18 | $0.80 |
| Claude Sonnet 5.5 · high | 74% | 9 / 9 | 16 of 18 | $0.79 |
| Claude Haiku 5.5 · medium | 79% | 7 / 8 | 13 of 18 | $0.05 |

Tried: his 3 corrected bursts as examples (Opus medium). No gain (81% on the remaining photos) and one new
loss (it dropped a portrait frame he kept as "a few steps apart"), so reverted. Needs a second reviewed day to judge.

## Open items

- GPT-6.2 Sol high: he ran it on 3 April (`Library/2026-04-03_2`) and called the result perfect; ~0.081% of the 5-hour limit per photo, the same as Astra high. Review it to measure agreement before setting `tested`.
- Best step (built 2026-12-14): first real run on 3 April with Astra high picked 10 of 47 keepers (21%), one per scene, sensible reasons. Not yet reviewed by him: after his first starring, learn from `feedback.json` → `best` and measure with `best --redo`. Then step 3, a "Post" shortlist (a varied set of 3–10 from Best).

- Mac not yet linked to GitHub. Its folder (~/Pictures/PhotoCull) has one example GitHub lacks (2026-03-28 G001, "B has better facial expression and focus"); push it, then link the Mac with a `.git` folder (core.filemode true) and bring it up to date.
- Keep examples at about 15–20; replace rather than add.
- Model picker: only Astra high is fully measured. Astra medium matched Astra high on 3 April at ~60% of the 5-hour usage: confirm on a second reviewed day before making it the default. Claude plan % per photo still unmeasured (measure when no agent session is using the same Claude account); then fill `measured.<level>` in `judge.choices`.
- The SD card still holds last year's trip (1,728 photos, all uploaded). He keeps it until the Mac is fully tested, then formats it.
