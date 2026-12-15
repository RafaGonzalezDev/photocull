# PhotoCull web interface

The start page and review share a dark workspace, IBM Plex Sans, Lucide icons and the same button dimensions. Green marks photos that will go to Keepers. A star marks the Best subset. The model's reason appears above the group so you can read it before comparing frames.

## How to review a run

1. Open a finished run from the library. Use the scene list to compare similar frames. Standalone photos get their own entries.
2. Click a photo to enlarge it. Hover over the filmstrip or a navigation arrow to preview a different frame without losing the selection.
3. Use the left and right arrows to move, K or Space to toggle Keep, B to toggle Best on a keeper, and Escape to close the viewer. Removing a keeper hides its star until you keep it again.
4. Add a note to a scene or standalone photo. Wait for **Saved** or retry a failed write before leaving. **Done reviewing** shows the final counts and agreement.

## Screenshots

These screenshots use synthetic frames and sample data.

![A stopped run with matching Back and Continue actions](images/progress.png)

![A six-frame scene with the model's reason and the starred keeper](images/review.png)

![A kept favorite with a hover preview of another frame](images/viewer.jpg)

## Implementation

- `static/home.html` and `review.html` load ES modules from `js/home` and `js/review`. Shared controls live in `js/shared`. The HTML has no embedded scripts or styles.
- `css/tokens.css`, `base.css` and `components.css` define the shared appearance. Page styles handle the library, scene grid and full-screen viewer. Paired actions share their width and height, including on narrow screens.
- `js/api/reviews.js` pins preview and edit requests to the run folder. The home handler checks the folder against the library. Old links without a run parameter use the default selection. The review queue serializes decisions, stars and notes before finalizing a run.
- `cull.py` serves only registered preview URLs. The start page shows up to six images for the selected dates and uses existing previews for library covers. Thumbnails are generated in memory.

## Local development

Run `python -m unittest discover -s tests -p test_web.py` in the project environment to exercise the web handlers with temporary runs and generated images. The tests do not require a card or model account.

The compiled Tailwind stylesheet, font and icon paths ship with the application so the browser needs no network access. See `static/THIRD-PARTY-NOTICES.txt` for licenses. After changing utility classes, regenerate only `css/tailwind.css` from the repository root in PowerShell.

```powershell
npm install --prefix $env:TEMP/photocull-css --no-save --no-package-lock tailwindcss@4.3.5 @tailwindcss/cli@4.3.5
$entry=(Resolve-Path "$env:TEMP/photocull-css/node_modules/tailwindcss/index.css").Path
& "$env:TEMP/photocull-css/node_modules/.bin/tailwindcss.cmd" --cwd static -i $entry -o css/tailwind.css --minify
```
