# PhotoCull

Put the SD card in, double-click, get a folder with the usable photos.

## Every time

Open **PhotoCull** (the shortcut with the photo icon on the PC, the Dock icon on the Mac). A start page opens in
your browser: it shows the card, how much of your plan the run will use, a **Start culling** button, the
progress, and your plan limits. When it is done, click **Review the picks**. If the plan limit is reached it
pauses; click **Continue** after the reset.

**Best:** after the keepers, the AI also picks the standouts of the day (about one in five) into a **Best** folder,
with a short reason for each. Your Keepers folder stays complete. On the review page, the **★ Best** tab shows them:
click a star to take one out, or star any keeper to add it (or press **B** when a photo is open large).

**AI model and Reasoning:** under the Start button you choose which model picks the photos, and how hard it thinks.
Each model starts on its usual level. Only GPT-6.3 Astra on high is fully tested against your reviews. The Claude models use your
Claude plan instead of ChatGPT (handy when ChatGPT's limit is reached). A paused run always continues
with the model it started with.

## By hand (the older launchers, still work)

1. Put the SD card in.
2. Double-click **Cull photos** (`Cull photos.bat` on the PC, `Cull photos.command` on the Mac).
3. When it is done, the review page opens in your browser:
   - **AI choices**: every burst where the AI picked. Big with a green outline = kept, small and faded = not kept. Click a circle to change it.
   - **All keepers**: everything that will be uploaded.
   - **Open Keepers folder**: the folder to upload to Google Photos.
4. Upload the Keepers folder, delete the run folder in `Library`, format the card in the camera.

Each run is one folder in `Library` with **Keepers**, **Not kept** (good shots that lost to a better one) and **Unusable** (black, blown out or blurry). Working files are tucked away in `_work`.

To look at the last run again: double-click **Review photos**.
To redo the AI picks of the last run after a rule change (no copying): double-click **Redo AI picks**.

The first time on a computer it installs what it needs and asks you to sign in with your ChatGPT account once. If it is interrupted, double-click again and it continues where it stopped.

## Changing how it picks

Open this folder in Codex (in the ChatGPT app) and say it in plain words, e.g. "it dropped a good one" or "it keeps too many near-duplicates". It saves the correction, so the next run is better.

## On the MacBook

The Mac gets PhotoCull from GitHub (Claude keeps it up to date, see below). Open **PhotoCull** from the Dock.
The first time it sets itself up: Python, Codex and Claude Code install by themselves, without Apple's developer
tools or Node.js, and it asks you to sign in with your ChatGPT account once. Claude can sign you in to Claude too.
If macOS says it can't check the app, open **System Settings → Privacy & Security** and click **Open Anyway**.

After that it works like on the PC. Your picking profile (`taste.md` and the `examples` folder) is included.

## Keeping PC and Mac the same (GitHub)

This folder is the private GitHub repository `kos277/photocull`. Your photos (`Library`) never go to GitHub.
Claude keeps the machines in sync: say "sync PhotoCull" on the machine you are using, and Claude brings it up to
date from GitHub, and pushes anything new from that machine (such as profile changes after a review).
