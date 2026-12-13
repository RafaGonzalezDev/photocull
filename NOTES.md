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
| GitHub repo kos277/photocull; the agent does all syncing | He doesn't want to run git or GitHub Desktop |

## Results so far (strong mode)

| Set | Photos | Agreement with his review |
|---|---|---|
| 2 April 2026 (tuning day) | 163 | 91% after tuning (examples from this day left out of the score) |
| 12 March 2026 (unseen) | 146 | 91% |
| 30 March – 3 April 2026 (unseen) | 382 | 95% (≈97% counting only changes with a note) |
| 27 March 2026, on the Mac | 51 | 96% |

## Open items

- Mac not yet linked to GitHub. Its folder (~/Pictures/PhotoCull) has one example GitHub lacks (2026-03-28 G001, "B has better facial expression and focus"); push it, then link the Mac with a `.git` folder (core.filemode true) and bring it up to date.
- Review page: lazy-loaded images render as thin green lines until scrolled into view.
- Keep examples at about 15–20; replace rather than add.
- The SD card still holds last year's trip (1,728 photos, all uploaded). He keeps it until the Mac is fully tested, then formats it.
