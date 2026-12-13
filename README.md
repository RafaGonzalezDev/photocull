# PhotoCull

Put the SD card in, double-click, get a folder with the usable photos.

## Every time

Open **PhotoCull** (the shortcut with the photo icon on the PC, the Dock icon on the Mac). A start page opens in
your browser: it shows the card, how much of your plan the run will use, a **Start culling** button, the
progress, and your plan limits. When it is done, click **Review the picks**. If the plan limit is reached it
pauses; click **Continue** after the reset.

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

1. Unzip `PhotoCull.zip` and move the `PhotoCull` folder to your **Pictures** folder.
2. Put the SD card in (card reader) and double-click **Cull photos.command**.
3. The first time, macOS says it can't check the file. Click **Done**, open **System Settings → Privacy & Security**,
   scroll down and click **Open Anyway** next to "Cull photos.command". Then double-click it again.
   (Do the same once for Review photos and Redo AI picks if you use them.)
4. First time only: it may ask to install Apple's command line tools (for Python): click Install. If it asks for
   Node.js, install the LTS version from nodejs.org and double-click again. Then sign in with your ChatGPT account.

After that it works like on the PC. Your picking profile (`taste.md` and the `examples` folder) is included.

## Keeping PC and Mac the same (GitHub)

This folder is the GitHub repository `kos277/photocull` (private). Your photos (`Library`) never go to GitHub.

- **Get the newest version:** open GitHub Desktop, choose `photocull`, click **Fetch origin**, then **Pull origin**.
- **After a review that taught the profile something** (new rules in `taste.md` or new examples): GitHub Desktop
  shows the changed files. Write a short summary, click **Commit**, then **Push origin**. Or ask Claude to do it.
