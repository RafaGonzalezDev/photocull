#!/usr/bin/env python3
"""PhotoCull: first-pass culling for Fujifilm X100V photos.

Commands (run from the PhotoCull folder):
  python cull.py go [card] [--from YYYY-MM-DD] [--to YYYY-MM-DD]
      The whole flow: copy the photos off the card, drop bad frames, group
      bursts, let the AI pick the best of each burst, and write the folders
      Keepers / Not kept / Unusable. Without a path it finds the SD card itself.
  python cull.py review [<run>]
      Optional: browse the result and swap picks; saving re-sorts the folders.
  python cull.py prepare | judge | merge | status   (the individual steps)

<run> is the run folder name or "latest". Nothing on the card is ever changed.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import http.server
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import webbrowser
from collections import Counter
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, unquote

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
LIBRARY = (ROOT / CONFIG.get("library_dir", "Library")).resolve()
PHOTO_EXT = {".jpg", ".jpeg"}
SIDECAR_EXT = {".raf"}
LABELS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
HOME_PORT = 8770


# ---------------------------------------------------------------- helpers
def W(run):
    """Working files of a run live in a _work subfolder, out of the way."""
    return Path(run) / "_work"


def log(msg):
    print(msg, flush=True)


PROGRESS = ROOT / "_progress.json"   # the start page reads this to show what the flow is doing


def progress(steps=None, **kw):
    """Record what the flow is doing, for the start page. Cheap; never fails the run."""
    try:
        d = load_json(PROGRESS, {})
        if steps:
            d.setdefault("steps", {}).update(steps)
        d.update(kw, updated=dt.datetime.now().isoformat(timespec="seconds"))
        save_json(PROGRESS, d)
    except Exception:
        pass


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def capture_time(path):
    """EXIF DateTimeOriginal, falling back to file modification time."""
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)
        if raw:
            return dt.datetime.strptime(raw.strip(), "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass
    return dt.datetime.fromtimestamp(Path(path).stat().st_mtime)


def quick_id(path, when):
    """Identity that survives file-number rollover: time + size + head hash."""
    h = hashlib.sha1()
    with open(path, "rb") as f:
        h.update(f.read(1 << 20))
    return f"{when:%Y%m%d%H%M%S}-{Path(path).stat().st_size}-{h.hexdigest()[:16]}"


def copy_verified(src, dst):
    """Copy src to dst and confirm both hashes match. Returns sha256."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    hs = hashlib.sha256()
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        for chunk in iter(lambda: fi.read(1 << 22), b""):
            hs.update(chunk)
            fo.write(chunk)
    shutil.copystat(src, dst)
    hd = hashlib.sha256()
    with open(dst, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            hd.update(chunk)
    if hs.hexdigest() != hd.hexdigest():
        raise IOError(f"Copy verification failed for {src}")
    return hs.hexdigest()


def migrate_layout(run):
    """Runs made by an older version kept working files next to Keepers: tuck them away."""
    for old, new in (("Maybe", "Not kept"), ("Rejects", "Unusable")):
        if (Path(run) / old).exists() and not (Path(run) / new).exists():
            (Path(run) / old).replace(Path(run) / new)
    if (Path(run) / "state.json").exists() and not (W(run) / "state.json").exists():
        W(run).mkdir(exist_ok=True)
        for w in ("state.json", "originals", "previews", "sheets", "batches", "picks",
                  "results.csv", "review_draft.json"):
            if (Path(run) / w).exists():
                (Path(run) / w).replace(W(run) / w)


def resolve_run(name):
    for old in LIBRARY.glob("*/state.json"):
        migrate_layout(old.parent)
    if name in (None, "latest"):
        runs = sorted((p for p in LIBRARY.glob("*") if (p / "_work" / "state.json").exists()),
                      key=lambda p: p.stat().st_mtime)
        if not runs:
            sys.exit("No runs yet. Start with: python cull.py prepare <card>")
        return runs[-1]
    p = Path(name)
    run = p if p.is_absolute() else LIBRARY / name
    migrate_layout(run)
    if not (W(run) / "state.json").exists():
        sys.exit(f"Run not found: {run}")
    return run


# ---------------------------------------------------------- image analysis
def analyse(args):
    """Make a preview and compute sharpness / exposure / similarity hash."""
    src, preview_path = args
    with Image.open(src) as im:
        im.draft("RGB", (1500, 1000))           # fast JPEG downscale on decode
        im = ImageOps.exif_transpose(im.convert("RGB"))
        im.thumbnail((1600, 1600))
        im.save(preview_path, "JPEG", quality=85)
        gray = np.asarray(im.convert("L"), dtype=np.float32)

    # Sharpness: variance of the Laplacian per tile; the sharpest tile is the
    # subject (works with a blurred background), the median says how much of
    # the frame is sharp.
    lap = (gray[1:-1, 2:] + gray[1:-1, :-2] + gray[2:, 1:-1] + gray[:-2, 1:-1]
           - 4 * gray[1:-1, 1:-1])
    h, w = lap.shape
    rows, cols = 4, 6
    tiles = [lap[r * h // rows:(r + 1) * h // rows, c * w // cols:(c + 1) * w // cols].var()
             for r in range(rows) for c in range(cols)]
    sharp_peak = float(np.percentile(tiles, 95))
    sharp_median = float(np.median(tiles))

    mean = float(gray.mean())
    dark = float((gray < 8).mean())
    bright = float((gray > 250).mean())

    # 16x16 difference hash for "same scene" detection.
    small = np.asarray(Image.fromarray(gray.astype(np.uint8)).resize((17, 16), Image.BILINEAR),
                       dtype=np.int16)
    dhash = (small[:, 1:] > small[:, :-1]).flatten()
    return {
        "sharp_peak": round(sharp_peak, 1),
        "sharp_median": round(sharp_median, 1),
        "mean": round(mean, 1),
        "dark": round(dark, 3),
        "bright": round(bright, 3),
        "dhash": "".join("1" if b else "0" for b in dhash),
    }


def hamming(a, b):
    return sum(x != y for x, y in zip(a, b))


def technical_verdict(p, group_best_peak):
    """Pass 1. Returns (status, reason). status: ok | reject | check."""
    t = CONFIG["thresholds"]
    if p["dark"] > t["black_frame"] or p["mean"] < t["too_dark_mean"]:
        return "reject", "Almost black (lens cap, pocket or accidental shot)"
    if p["bright"] > t["blown_frame"]:
        return "reject", "Almost completely blown out"
    if p["sharp_peak"] < t["blur_reject"]:
        return "reject", "Out of focus or motion blur everywhere in the frame"
    if group_best_peak and p["sharp_peak"] < t["blur_vs_best"] * group_best_peak:
        return "check", "Much softer than the sharpest frame of the same scene"
    if p["sharp_peak"] < t["blur_check"]:
        return "check", "Possibly soft; needs a look"
    return "ok", ""


# ------------------------------------------------------------- grouping
def split_large(group, limit):
    """Split an over-long chain at its biggest time gaps."""
    if len(group) <= limit:
        return [group]
    times = [dt.datetime.fromisoformat(p["time"]) for p in group]
    gaps = [(times[k + 1] - times[k]).total_seconds() for k in range(len(group) - 1)]
    cut = max(range(len(gaps)), key=lambda k: gaps[k]) + 1
    return split_large(group[:cut], limit) + split_large(group[cut:], limit)


def build_groups(recs):
    """Photos taken within max_gap_seconds of each other are compared together (bursts).
    A photo with no other photo that close is a standalone shot, checked on its own."""
    g = CONFIG["grouping"]
    recs = sorted(recs, key=lambda r: r["time"])
    chains, cur = [], []
    for r in recs:
        if cur and (dt.datetime.fromisoformat(r["time"]) -
                    dt.datetime.fromisoformat(cur[-1]["time"])).total_seconds() > g["max_gap_seconds"]:
            chains.append(cur)
            cur = []
        cur.append(r)
    if cur:
        chains.append(cur)
    groups = [part for c in chains for part in split_large(c, g["max_group_size"])]

    state_groups, standalone = [], []
    for members in groups:
        if len(members) == 1:
            standalone.append(members[0])
            continue
        gid = f"G{len(state_groups) + 1:03d}"
        best = max(m["sharp_peak"] for m in members)
        for li, m in enumerate(members):
            m["group"], m["label"] = gid, LABELS[li] if li < len(LABELS) else f"Z{li}"
            m["pass1"], m["pass1_reason"] = technical_verdict(m, best)
            m.pop("dhash", None)
            m.pop("final", None)
        state_groups.append({"id": gid, "kind": "burst", "photos": members,
                             "decision": None, "sheet": f"sheets/{gid}.jpg"})

    # Standalone shots (no other photo within the time window) are not compared with
    # anything; the AI only checks each one is not a failed or accidental shot.
    per = g.get("standalone_per_sheet", 12)
    for k in range(0, len(standalone), per):
        sid = f"S{k // per + 1:03d}"
        members = standalone[k:k + per]
        for li, m in enumerate(members):
            m["group"], m["label"] = sid, LABELS[li]
            m["pass1"], m["pass1_reason"] = technical_verdict(m, None)
            m.pop("dhash", None)
            m.pop("final", None)
        state_groups.append({"id": sid, "kind": "standalone", "photos": members,
                             "decision": None, "sheet": f"sheets/{sid}.jpg"})
    return state_groups


# ----------------------------------------------------------- contact sheet
def _sheet_job(args):
    contact_sheet(*args)


SHEET_TITLES = {"burst": "Group {id}: pick the best photo(s)",
                "standalone": "Group {id}: standalone photos, not related to each other"}


def hd_sheet(sg):
    return sg["sheet"].replace("sheets/", "sheets_hd/")


def make_sheets(run, groups, size="small"):
    """Draw the contact sheets for the AI in parallel."""
    (W(run) / ("sheets_hd" if size == "hd" else "sheets")).mkdir(exist_ok=True)
    jobs = [(sg["id"], [dict(p, preview_abs=W(run) / p["preview"]) for p in sg["photos"]],
             W(run) / (hd_sheet(sg) if size == "hd" else sg["sheet"]),
             SHEET_TITLES[sg.get("kind", "burst")].format(id=sg["id"]), size)
            for sg in groups if sg["sheet"]]
    with cf.ProcessPoolExecutor(max_workers=CONFIG.get("workers") or None) as ex:
        list(ex.map(_sheet_job, jobs, chunksize=4))
    return len(jobs)


SHEET_TILES = {  # (columns, tile px) by number of photos; no scores that bias the choice
    "small": [(2, 2, 600), (4, 2, 520), (9, 3, 420), (99, 4, 360)],   # fast model
    "hd":    [(2, 2, 900), (4, 2, 760), (9, 3, 620), (99, 4, 520)],   # strong model, close calls
}


def contact_sheet(group, photos, out_path, title=None, size="small"):
    n = len(photos)
    cols, tile = next((c, t) for upto, c, t in SHEET_TILES[size] if n <= upto)
    pad = 14
    rows = (n + cols - 1) // cols
    th = tile
    W = cols * (tile + pad) + pad
    H = rows * (th + 60 + pad) + pad + 50
    sheet = Image.new("RGB", (W, H), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("arial.ttf", 26)
        small = ImageFont.truetype("arial.ttf", 18)
    except OSError:
        font, small = ImageFont.load_default(size=26), ImageFont.load_default(size=18)
    d.text((pad, 12), title or f"Group {group}: pick the best photo(s)", fill=(235, 235, 235), font=font)
    for i, p in enumerate(photos):
        r, c = divmod(i, cols)
        x = pad + c * (tile + pad)
        y = 50 + pad + r * (th + 60 + pad)
        with Image.open(p["preview_abs"]) as im:
            im = ImageOps.contain(im, (tile, th))
            sheet.paste(im, (x + (tile - im.width) // 2, y + (th - im.height) // 2))
        d.text((x, y + th + 6), p["label"], fill=(255, 210, 80), font=font)
        d.text((x + 40, y + th + 10), p["time"][11:19], fill=(200, 200, 200), font=small)
    sheet.save(out_path, "JPEG", quality=82)


# ---------------------------------------------------------------- examples
# Søren's own reviewed picks, shown to the AI with every request. Kept outside Library,
# so they survive deleting a run and come along to the MacBook with the PhotoCull folder.
EXAMPLES = ROOT / "examples"
EXAMPLES_PER_IMAGE = 4


def _fonts(big, small):
    try:
        return ImageFont.truetype("arial.ttf", big), ImageFont.truetype("arial.ttf", small)
    except OSError:
        return ImageFont.load_default(size=big), ImageFont.load_default(size=small)


def example_sheet(title, photos, kept, tile=200, cols=6, either=()):
    """One example: every frame of a burst, his kept frames framed green, dropped ones red,
    close calls (either one is fine) yellow."""
    pad, lab = 10, 34
    rows = (len(photos) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tile + pad) + pad, 48 + rows * (tile + lab + pad) + pad), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    font, small = _fonts(24, 20)
    d.text((pad, 12), title, fill=(235, 235, 235), font=font)
    for i, (label, path) in enumerate(photos):
        r, c = divmod(i, cols)
        x, y = pad + c * (tile + pad), 48 + r * (tile + lab + pad)
        with Image.open(path) as im:
            im = ImageOps.contain(im.convert("RGB"), (tile - 8, tile - 8))
        keep = label in kept                      # no dimming: the photo itself stays as shot
        tag, colour, text = (("either", (230, 190, 40), (240, 210, 90)) if label in either else
                             ("KEPT", (40, 200, 90), (90, 230, 120)) if keep else
                             ("dropped", (200, 60, 60), (230, 110, 110)))
        ox, oy = x + (tile - im.width) // 2, y + (tile - im.height) // 2
        d.rectangle((ox - 5, oy - 5, ox + im.width + 4, oy + im.height + 4), fill=colour)
        sheet.paste(im, (ox, oy))
        d.text((x, y + tile + 4), label, fill=(255, 210, 80), font=font)
        d.text((x + 30, y + tile + 7), tag, fill=text, font=small)
    return sheet


def build_example_images():
    """Stack the example sheets into a few images (fewer attachments per AI request)."""
    data = load_json(EXAMPLES / "examples.json", {"examples": []})
    sheets = [EXAMPLES / e["sheet"] for e in data["examples"] if (EXAMPLES / e["sheet"]).exists()]
    out = []
    for k in range(0, len(sheets), EXAMPLES_PER_IMAGE):
        ims = [Image.open(s) for s in sheets[k:k + EXAMPLES_PER_IMAGE]]
        w, h = max(i.width for i in ims), sum(i.height for i in ims) + 20 * (len(ims) - 1)
        comb = Image.new("RGB", (w, h), (60, 60, 60))
        y = 0
        for i in ims:
            comb.paste(i, (0, y))
            y += i.height + 20
            i.close()
        path = EXAMPLES / f"_combined_{k // EXAMPLES_PER_IMAGE + 1}.jpg"
        comb.save(path, "JPEG", quality=80)
        out.append(path)
    for old in set(EXAMPLES.glob("_combined_*.jpg")) - set(out):
        old.unlink()                              # leftovers from a longer list; our own files only
    return out


def load_examples(attached=True):
    """(images, text) to add to every AI request; empty when there are no examples.
    attached=False: the agent gets no images with the request (Claude), so the text lists their paths."""
    data = load_json(EXAMPLES / "examples.json", {"examples": []})
    if not data["examples"]:
        return [], ""
    images = sorted(EXAMPLES.glob("_combined_*.jpg")) or build_example_images()
    lines = []
    for e in data["examples"]:
        line = f"- Example {e['run']} {e['group']}: kept {', '.join(e['kept']) or 'none'} of {len(e['files'])}"
        for labels, n in e.get("either", []):
            line += (f", plus {n} of {'/'.join(labels)} (a close call: these are the same shot, "
                     f"either is fine, but keep only {n})")
        if e.get("note"):
            line += f". His reason: {e['note']}"
        lines.append(line)
    where = (f"the first {len(images)} attached image(s)" if attached else
             "open these images first: " + ", ".join(str(p) for p in images))
    text = (f"## Examples of Søren's own picks ({where})\n\n"
            "These are bursts Søren reviewed himself. Green frame and KEPT = he kept it; red frame and "
            "'dropped' = he dropped it; yellow frame and 'either' = a close call where he keeps only one. They are NOT part of your task: do not answer for them.\n"
            "Use them to calibrate: how many frames of a burst he keeps, when a small change of view "
            "counts as a new photo for him, and which frame he prefers. When the rules and the "
            "examples disagree, follow the examples.\n\n" + "\n".join(lines) + "\n\n")
    return [str(p) for p in images], text


def example_files(run_name):
    """Photos used as examples (left out when measuring agreement). Matched by file name over all
    examples, not only this run's: a run can cover days an example came from under another run name."""
    data = load_json(EXAMPLES / "examples.json", {"examples": []})
    return {f for e in data["examples"] for f in e["files"]}


def cmd_learn(a):
    """Turn bursts from your reviewed picks (the answer key) into examples for the AI."""
    run = resolve_run(a.run)
    ref = load_json(W(run) / "reference.json", {}).get("picks") or {}
    if not ref:
        sys.exit("This run has no reviewed picks yet. Review it and click 'Done reviewing' first.")
    st = load_json(W(run) / "state.json", {})
    notes = load_json(W(run) / "review_comments.json", {})
    groups = {g["id"]: g for g in st["groups"]}
    sets = answer_sets(load_json(W(run) / "reference.json", {}))
    EXAMPLES.mkdir(exist_ok=True)
    data = load_json(EXAMPLES / "examples.json", {"examples": []})
    wanted = [g.upper() for g in a.groups]
    data["examples"] = [e for e in data["examples"] if not (e["run"] == run.name and e["group"] in wanted)]
    for gid in wanted:
        g = groups.get(gid)
        if not g or len(g["photos"]) < 2:
            log(f"  {gid}: not a burst in {run.name}, skipped.")
            continue
        if any(p["file"] not in ref for p in g["photos"]):
            log(f"  {gid}: the photos differ from your reviewed picks, skipped.")
            continue
        kept = [p["label"] for p in g["photos"] if ref[p["file"]] == "keep" and p["file"] not in sets]
        either = {}
        for p in g["photos"]:
            if p["file"] in sets:
                k, n = sets[p["file"]]
                either.setdefault(k, ([], n))[0].append(p["label"])
        either = list(either.values())
        title = f"Example {run.name} {gid}: Soren kept {', '.join(kept) or 'none'}" + "".join(
            f" + {n} of {'/'.join(ls)}" for ls, n in either)
        img = f"{run.name}_{gid}.jpg"
        example_sheet(title, [(p["label"], W(run) / p["preview"]) for p in g["photos"]],
                      kept, either={l for ls, _ in either for l in ls}).save(EXAMPLES / img, "JPEG", quality=82)
        data["examples"].append({"run": run.name, "group": gid, "title": title, "sheet": img,
                                 "kept": kept, "either": either, "files": [p["file"] for p in g["photos"]],
                                 "note": notes.get(gid, "")})
        log(f"  {gid}: kept {', '.join(kept) or 'none'} of {len(g['photos'])}")
    save_json(EXAMPLES / "examples.json", data)
    n = len(build_example_images())
    log(f"{len(data['examples'])} examples ready, sent to the AI as {n} extra image(s) per request.")


# ----------------------------------------------------------------- prepare
def card_folders():
    """Mounted camera cards (drives with a DCIM folder)."""
    if os.name == "nt":
        import string
        roots = [Path(f"{d}:/") for d in string.ascii_uppercase if d not in "AC"]
    else:
        roots = [p for base in ("/Volumes", "/media", "/mnt") if Path(base).exists()
                 for p in Path(base).iterdir()]
    return [r / "DCIM" for r in roots if (r / "DCIM").is_dir()]


def find_card():
    """Find a mounted camera card (a drive with a DCIM folder)."""
    cards = card_folders()
    if not cards:
        sys.exit("No camera card found. Insert the SD card, or give the path: python cull.py go D:\\DCIM")
    if len(cards) > 1:
        sys.exit("Several cards found: " + ", ".join(map(str, cards)) + ". Give the path explicitly.")
    return cards[0]


def find_photos(source):
    source = Path(source)
    out = []
    for p in source.rglob("*"):
        if p.is_file() and not p.name.startswith("._") and p.suffix.lower() in PHOTO_EXT:
            out.append(p)
    return out


def cmd_prepare(a):
    t0 = dt.datetime.now()
    if a.source in (None, "auto"):
        a.source = find_card()
    photos = find_photos(a.source)
    log(f"Found {len(photos)} photos on {a.source}")

    items = []
    for p in photos:
        when = capture_time(p)
        if a.date_from and when.date() < a.date_from:
            continue
        if a.date_to and when.date() > a.date_to:
            continue
        items.append({"src": p, "when": when, "id": quick_id(p, when)})
    if not items:
        log("No photos found for that selection.")
        return None
    items.sort(key=lambda x: x["when"])
    first, last = items[0]["when"].date(), items[-1]["when"].date()
    run_name = f"{first}" if first == last else f"{first}_to_{last}"
    run = LIBRARY / run_name
    n = 2
    while run.exists() and (W(run) / "state.json").exists():   # finished earlier: new folder
        run = LIBRARY / f"{run_name}_{n}"
        n += 1
    if run.exists():
        log("Continuing an interrupted copy (photos already copied are skipped).")
    for sub in ("originals", "previews", "sheets", "batches", "picks"):
        (W(run) / sub).mkdir(parents=True, exist_ok=True)
    log(f"{len(items)} new photos ({first} to {last}) -> {run}")
    progress(run=run.name, status="running", step="copy",
             steps={"copy": [0, len(items)], "previews": [0, len(items)]})

    # 1. Verified copy off the card.
    for i, it in enumerate(items, 1):
        dst = W(run) / "originals" / it["src"].name
        alt = W(run) / "originals" / f'{it["when"]:%Y%m%d_%H%M%S}_{it["src"].name}'
        st = it["src"].stat()
        done = next((d for d in (dst, alt) if d.exists() and d.stat().st_size == st.st_size
                     and int(d.stat().st_mtime) == int(st.st_mtime)), None)
        if done:                                   # copied by an interrupted earlier run
            it["sha256"], it["original"] = None, done
            continue
        if dst.exists():
            dst = alt
        it["sha256"] = copy_verified(it["src"], dst)
        it["original"] = dst
        for side in SIDECAR_EXT:
            raf = it["src"].with_suffix(side.upper())
            if raf.exists():
                copy_verified(raf, dst.with_suffix(side.upper()))
        if i % 50 == 0 or i == len(items):
            log(f"  copied and verified {i}/{len(items)}")
        if i % 5 == 0 or i == len(items):
            progress(steps={"copy": [i, len(items)]})

    # 2. Previews and scores, in parallel.
    jobs = [(str(it["original"]), str(W(run) / "previews" / it["original"].name)) for it in items]
    with cf.ProcessPoolExecutor(max_workers=CONFIG.get("workers") or None) as ex:
        results = list(ex.map(analyse, jobs, chunksize=4))
    log("  previews and scores done")
    progress(step="groups", steps={"copy": [len(items), len(items)], "previews": [len(items), len(items)]})

    recs = []
    for it, res in zip(items, results):
        recs.append({
            "id": it["id"], "file": it["original"].name,
            "time": it["when"].isoformat(), "sha256": it["sha256"],
            "preview": f'previews/{it["original"].name}', **res,
        })

    # 3+4. Group by time and run the technical check.
    state_groups = build_groups(recs)

    # 5. Contact sheets for the groups the agent must judge (parallel).
    make_sheets(run, state_groups)

    # 6. Batches for the AI step.
    nb = make_batches(run, state_groups, a.batches)

    state = {"run": run.name, "source": str(a.source), "created": t0.isoformat(),
             "groups": state_groups, "finished": False}
    save_json(W(run) / "state.json", state)

    n_rej = sum(p["pass1"] == "reject" for sg in state_groups for p in sg["photos"])
    todo = [sg for sg in state_groups if sg["decision"] is None]
    secs = (dt.datetime.now() - t0).total_seconds()
    log("")
    log(f"Prepared run {run.name} in {secs:.0f}s")
    log(f"  {len(recs)} photos")
    log(f"  {n_rej} look unusable (the AI double-checks them)")
    nbur = sum(1 for g in state_groups if g.get("kind") == "burst")
    nsta = sum(len(g["photos"]) for g in state_groups if g.get("kind") == "standalone")
    log(f"  {nbur} bursts to compare, {nsta} standalone shots to check, in {nb} batches")
    progress(step="ai", bursts=nbur, standalone=nsta)
    return run


def make_batches(run, state_groups, n=None):
    """Split the undecided groups into small batches (whole groups, balanced by photos)."""
    for old in list((W(run) / "batches").glob("batch_*")) + list((W(run) / "batches").glob("esc_*")):
        old.unlink()                              # our own working files only
    todo = [sg for sg in state_groups if sg["decision"] is None]
    if not todo:
        return 0
    per = CONFIG["judge"].get("max_groups_per_batch", 10)
    nb = n or max(CONFIG["judge"]["parallel"], -(-len(todo) // per))
    nb = min(nb, len(todo))
    bins = [{"photos": 0, "groups": []} for _ in range(nb)]
    for sg in sorted(todo, key=lambda s: -len(s["photos"])):
        b = min((b for b in bins if len(b["groups"]) < per) or bins, key=lambda b: b["photos"])
        b["groups"].append(sg)
        b["photos"] += len(sg["photos"])
    for bi, b in enumerate(bins, 1):
        save_json(W(run) / "batches" / f"batch_{bi}.json", {
            "batch": bi,
            "output": f"picks/batch_{bi}.json",
            "groups": [{
                "group": sg["id"],
                "kind": sg.get("kind", "burst"),
                "sheet": sg["sheet"],
                "photos": [{"label": p["label"], "file": p["file"]} for p in sg["photos"]],
            } for sg in sorted(b["groups"], key=lambda g: g["id"])],
        })
    return nb


# ------------------------------------------------------------------- judge
JUDGE_TASK = """# Photo culling task

You are doing a first-pass cull of travel photos. Follow these rules:

{rules}

{examples}## Your groups

Each group is one contact sheet image ({where}).
The tiles on a sheet are labelled with letters. For every group, decide which letters to keep.
Groups marked STANDALONE are not bursts: their photos are unrelated, so do not compare them with each other.
Judge each photo on its own and keep it unless it is clearly a failed or accidental shot (lens cap, the ground,
a pocket shot, badly out of focus by mistake, hopelessly wrong exposure). Intentional darkness, blur or odd
framing is fine. When in doubt, keep. For bursts, an empty keep list is allowed only if every frame is a failure.

{groups}

## Answer

Reply with ONLY a JSON object, no other text, one entry per group, for example:
{{"G001": {{"keep": ["A"], "sure": true, "note": "B is soft"}}, "G002": {{"keep": ["A", "C"], "sure": false, "note": "A and C are close; A has the better gesture, C the cleaner background"}}}}
Set "sure" to false only when two or more frames are genuinely competing for the best moment (for example a moving
subject where one frame has the better timing and another the better sharpness or composition) and you cannot
tell which is better. Frames that merely look alike, where one is clearly better or both are kept, are "sure": true.
Include all {n} groups. Do not create or change any files.
"""


def agent_text(raw):
    """Claude Code writes a JSON event stream (--output-format stream-json): return its result text
    plus any plain lines. Other agents' plain output is returned unchanged."""
    out, found = [], False
    for line in raw.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            out.append(line)
            continue
        if isinstance(d, dict) and d.get("type") == "result":
            found = True
            out.append(str(d.get("result", "")))
    return "\n".join(out) if found else raw


def stream_stats(raw):
    """(cost_usd, last rate_limit_info) from a Claude Code event stream; (0, None) otherwise."""
    cost, info = 0.0, None
    for line in raw.splitlines():
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "result":
            cost += float(d.get("total_cost_usd") or 0)
        elif d.get("type") == "rate_limit_event":
            info = dict(d.get("rate_limit_info") or {}, written_at=d.get("written_at"))
    return cost, info


def log_tokens(raw):
    """Tokens an agent call used, from its log: Codex prints "tokens used <n>", Claude Code's result
    event has a usage block. 0 when the log has neither."""
    n = sum(int(m.replace(",", "")) for m in re.findall(r"tokens used\s*\n\s*([\d,]+)", raw))
    for line in raw.splitlines():
        if line.startswith("{") and '"result"' in line:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") == "result":
                u = d.get("usage") or {}
                n += sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens",
                                                      "cache_creation_input_tokens", "output_tokens"))
    return n


CLAUDE_PLAN = ROOT / "_claude_plan.json"   # last plan usage Claude Code reported (start page)
USAGE_STATS = ROOT / "_usage_stats.json"   # what each finished AI pass used on this machine (start page estimates)


def record_usage(run, step, model, photos, used, tokens):
    """One row per finished AI pass: the model, how many photos, exact tokens and the plan readings."""
    if not photos or not tokens:
        return
    rows = load_json(USAGE_STATS, [])
    rows.append({"when": dt.datetime.now().isoformat(timespec="minutes"), "run": run.name, "step": step,
                 "agent": model.get("agent", "codex"), "model": model["model"], "effort": model.get("effort", ""),
                 "photos": photos, "tokens": tokens, **{k: used.get(k) for k in ("five_hour", "weekly", "cost_usd")}})
    save_json(USAGE_STATS, rows[-300:])


def usage_estimates():
    """Plan use per photo for every model and level that has run on this machine.
    Tokens are exact; a plan reading lags and moves in whole percents, so the plan % per token is pooled
    over all runs of that model that have a reading (else over all runs of that program), and multiplied by
    the model's own tokens per photo. A run = the cull plus, when it ran, the Best step (per photo of the run).
    {(agent, model, effort): {"cull_per_photo_5h", "best_per_photo_5h", ..._week, "cost_per_photo", "runs"}}"""
    rows = [r for r in load_json(USAGE_STATS, []) if r.get("tokens") and r.get("photos")]

    def ratio(rs, k):
        rs = [r for r in rs if r.get(k) is not None]
        t = sum(r["tokens"] for r in rs)
        return sum(max(0.0, r[k]) for r in rs) / t if t and rs else None

    out = {}
    for key in {(r["agent"], r["model"], r["effort"]) for r in rows}:
        mine = [r for r in rows if (r["agent"], r["model"], r["effort"]) == key]
        same_model = [r for r in rows if (r["agent"], r["model"]) == key[:2]]
        same_agent = [r for r in rows if r["agent"] == key[0]]
        tpp, cost = {}, 0.0
        for step in ("cull", "best"):
            rs = [r for r in mine if r["step"] == step]
            if rs:
                tpp[step] = sum(r["tokens"] / r["photos"] for r in rs) / len(rs)
                costs = [r["cost_usd"] / r["photos"] for r in rs if r.get("cost_usd") is not None]
                cost += sum(costs) / len(costs) if costs else 0
        est = {"runs": sum(r["step"] == "cull" for r in mine), "tokens_per_photo": round(sum(tpp.values()))}
        for k, name in (("five_hour", "per_photo_5h"), ("weekly", "per_photo_week")):
            rt = ratio(same_model, k)
            rt = rt if rt is not None else ratio(same_agent, k)
            for step in ("cull", "best"):           # the start page adds the Best part to a measured cull figure
                est[f"{step}_{name}"] = round(tpp[step] * rt, 4) if rt is not None and step in tpp else None
        if key[0] == "claude":
            est["cost_per_photo"] = round(cost, 4)
        out[key] = est
    return out


def claude_probe():
    """One tiny Claude call (Haiku, ~5k tokens) to read the plan usage after a run: during a run every
    batch reports the usage from before it started. Returns claude_plan() or None."""
    exe = shutil.which("claude", path=agent_path())
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "-p", "Reply with just OK", "--model", "claude-haiku-5-5", "--effort", "low",
                            "--tools", "Read", "--strict-mcp-config", "--disable-slash-commands",
                            "--no-session-persistence", "--output-format", "stream-json", "--verbose"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                           cwd=str(Path.home()), stdin=subprocess.DEVNULL,
                           **({"creationflags": 0x08000000} if os.name == "nt" else {}))
    except Exception:
        return None
    info = stream_stats(r.stdout)[1]
    if info and info.get("unifiedWindows"):
        save_json(CLAUDE_PLAN, info)
        return claude_plan()
    return None


def claude_plan():
    """{'five_hour', 'weekly' (percent), '..._resets' (epoch s), 'as_of'} or None."""
    info = load_json(CLAUDE_PLAN, None)
    if not info or not info.get("unifiedWindows"):
        return None
    w = info["unifiedWindows"]
    pct = lambda k: round(100 * float((w.get(k) or {}).get("utilization") or 0), 1)
    return {"five_hour": pct("five_hour"), "weekly": pct("seven_day"),
            "five_hour_resets": (w.get("five_hour") or {}).get("resetsAt"),
            "weekly_resets": (w.get("seven_day") or {}).get("resetsAt"), "as_of": info.get("written_at")}


def extract_json(text):
    """Find the last JSON object in an agent's output."""
    end = text.rfind("}")
    while end != -1:
        start = text.rfind("{", 0, end)
        depth = 0
        for k in range(end, -1, -1):
            ch = text[k]
            if ch == "}":
                depth += 1
            elif ch == "{":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(text[k:end + 1])
                        if isinstance(obj, dict) and any(str(x)[:1] in ("G", "S", "B") for x in obj):   # groups, Best sheets
                            return obj
                    except json.JSONDecodeError:
                        pass
                    break
        end = text.rfind("}", 0, end)
    return None


def run_jobs(run, jobs, a, on_done=None, kind="cull", tiers=None, extra=None):
    """Run headless agents, a.parallel at a time. jobs: list of (batch_path, data, tier).
    on_done(path, data, tier) may return more jobs, which start right away.
    kind "best": the Best step (best.md, BEST_TASK, no cull examples); tiers/extra come from cmd_best."""
    agent = a.agent or CONFIG["judge"]["agent"]
    template = CONFIG["judge"]["commands"][agent]
    rules = (ROOT / ("best.md" if kind == "best" else "taste.md")).read_text(encoding="utf-8")
    attached = "{images}" in template                 # Codex: images attached; Claude: it reads them itself
    ex_images, ex_text = ([], "") if kind == "best" else load_examples(attached)
    run_tiers = tiers or judge_tiers(agent, load_json(W(run) / "state.json", {}))
    step = "best" if kind == "best" else "ai"

    def launch(bpath, data, tier, attempt=1):
        model = run_tiers[tier]
        task = W(run) / "batches" / f"{bpath.stem}.task.md"
        sheets = ex_images + [str(W(run) / g["sheet"]) for g in data["groups"]]
        where = "attached, and also on disk at the path shown" if attached else "open it from the path shown"
        if kind == "best":
            lines = [f"- Image {k}: sheet {g['group']}, letters {g['photos'][0]['label']} to "
                     f"{g['photos'][-1]['label']} (file: {W(run) / g['sheet']})"
                     for k, g in enumerate(data["groups"], 1)]
            text = BEST_TASK.format(rules=rules, groups="\n".join(lines), where=where,
                                    n=len(data["groups"]), **(extra or {}))
        else:
            lines = [f"- Image {k}: group {g['group']}"
                     f"{' (STANDALONE: judge each photo on its own)' if g.get('kind') == 'standalone' else ''}"
                     f", letters {', '.join(p['label'] for p in g['photos'])} (file: {W(run) / g['sheet']})"
                     for k, g in enumerate(data["groups"], len(ex_images) + 1)]
            text = JUDGE_TASK.format(rules=rules, examples=ex_text, groups="\n".join(lines), where=where,
                                     n=len(data["groups"]))
        task.write_text(text, encoding="utf-8-sig")
        # One line, no quotes: survives Windows command-line parsing.
        prompt = f"Read {task} and do exactly what it says."
        # On the Mac the task goes in directly (stdin), so the agent needs no file tools to read it:
        # fewer steps, fewer tokens, nothing to break.
        piped = sys.platform == "darwin" and agent == "codex"
        if piped:
            prompt = "-"
        answer = W(run) / "batches" / f"{bpath.stem}.answer.txt"
        if answer.exists():
            answer.unlink()                       # our own working file
        parts = list(template)
        if (attempt > 1 or state["no_sandbox"]) and "--sandbox" in parts:  # retry without it
            k = parts.index("--sandbox")
            del parts[k:k + 2]
        cmd = []
        for part in parts:
            if part == "{images}":
                cmd.append(",".join(sheets))
            else:
                cmd.append(part.replace("{prompt}", prompt).replace("{answer}", str(answer))
                           .replace("{model}", model["model"]).replace("{examples_dir}", str(EXAMPLES))
                           .replace("{effort}", model.get("effort", "")))
            if part == "{effort}" and not cmd[-1] and cmd[-2:-1] and cmd[-2].startswith("--"):
                del cmd[-2:]                      # no level chosen: leave the flag out
        exe = shutil.which(cmd[0], path=agent_path())  # also where installers put it, off PATH
        if not exe:
            sys.exit(f"\nThe '{cmd[0]}' command is not installed, so the AI step can't run.\n"
                     f"Start the flow with 'Cull photos' (it installs what is missing) "
                     f"and it continues where it stopped.")
        cmd[0] = exe
        logf = open(W(run) / "batches" / f"{bpath.stem}.log", "w", encoding="utf-8")
        quiet = {"creationflags": 0x08000000} if os.name == "nt" else {}   # no console windows popping up
        if not piped:
            return subprocess.Popen(cmd, cwd=run, stdout=logf, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, **quiet)
        proc = subprocess.Popen(cmd, cwd=run, stdout=logf, stderr=subprocess.STDOUT,
                                stdin=subprocess.PIPE)
        proc.stdin.write(task.read_text(encoding="utf-8-sig").encode("utf-8"))
        proc.stdin.close()
        return proc

    def collect(bpath, data):
        for f in (W(run) / "batches" / f"{bpath.stem}.answer.txt",
                  W(run) / "batches" / f"{bpath.stem}.log"):
            if f.exists():
                obj = extract_json(agent_text(f.read_text(encoding="utf-8", errors="replace")))
                ids = {g["group"] for g in data["groups"]}
                obj = {k: v for k, v in (obj or {}).items() if k in ids}   # never answers for examples
                if obj:
                    save_json(W(run) / data["output"], obj)
                    return True
        return False

    queue = [(b, d, t, 1) for b, d, t in jobs]
    running, failed = [], []
    total = {"n": len(queue), "done": 0}
    progress(step=step, status="running", steps={step: [0, total["n"]]})
    state = {"no_sandbox": False, "limit": None, "usage": None, "tick": 0, "ok": 0}
    usage = {"cost": 0.0, "claude": [], "tokens": 0}
    while running or (queue and not state["limit"]):      # paused or stopped: let running ones finish
        state["tick"] += 1
        if state["tick"] % 30 == 0:
            u = plan_usage()
            if u and u != state["usage"]:
                state["usage"] = u
                log(f"  plan: {usage_line(u)}")
                progress(plan=u)
        while queue and len(running) < a.parallel and not state["limit"]:
            b, d, t, attempt = queue.pop(0)
            running.append((b, d, t, attempt, launch(b, d, t, attempt)))
        for item in list(running):
            b, d, t, attempt, proc = item
            if proc.poll() is None:
                continue
            running.remove(item)
            raw = (W(run) / "batches" / f"{b.stem}.log").read_text(encoding="utf-8", errors="replace")
            cost, info = stream_stats(raw)
            usage["cost"] += cost
            usage["tokens"] += log_tokens(raw)
            if info and info.get("unifiedWindows"):
                if str(info.get("written_at")) >= str(load_json(CLAUDE_PLAN, {}).get("written_at")):
                    save_json(CLAUDE_PLAN, info)
                w = info["unifiedWindows"]
                usage["claude"].append({k: round(100 * float((w.get(n) or {}).get("utilization") or 0), 1)
                                        for k, n in (("five_hour", "five_hour"), ("weekly", "seven_day"))} |
                                       {"five_hour_resets": (w.get("five_hour") or {}).get("resetsAt"),
                                        "weekly_resets": (w.get("seven_day") or {}).get("resetsAt")})
            if collect(b, d):
                state["ok"] += 1
                total["done"] += 1
                log(f"  {b.stem}: done")
                if on_done:
                    left = sum(1 for q in queue if q[2] == "first") + \
                           sum(1 for r in running if r[2] == "first")
                    new = on_done(b, d, t, left)
                    total["n"] += len(new)
                    queue.extend((nb, nd, nt, 1) for nb, nd, nt in new)
                progress(steps={step: [total["done"], total["n"]]})
                continue
            logtxt = agent_text(raw)
            if re.search(r"not logged in|please run /login|not signed in", logtxt, re.I):
                if not state["limit"]:                   # no point retrying: stop until signed in
                    state["limit"] = "after signing in"
                    log("  The AI program is not signed in. Stopping; nothing is lost.")
                continue
            if re.search(r"usage limit|rate limit|limit reached|hit your [^\n]*limit", logtxt, re.I):
                if not state["limit"]:                   # plan limit: pause, redo later
                    m = re.search(r"try again (at [^\n]+?|in [^\n]+?)\.?\s*$", logtxt, re.I | re.M)
                    m2 = re.search(r"resets? (?:at )?([^\n|]+?)\.?\s*$", logtxt, re.I | re.M)
                    state["limit"] = m.group(1) if m else f"at {m2.group(1)}" if m2 else "later"
                    log("  Plan usage limit reached. Pausing; nothing is lost.")
                continue
            if attempt < 2:
                if "sandbox" in logtxt.lower():
                    state["no_sandbox"] = True              # not supported here: stop using it
                log(f"  {b.stem}: failed, retrying")
                queue.append((b, d, t, attempt + 1))
            else:
                log(f"  {b.stem}: FAILED, see {b.stem}.log")
                failed.append((b, t))
                if len(failed) >= 2 and not state["ok"] and not state["limit"]:
                    # Nothing has worked yet: something is broken. Stop instead of spending the plan.
                    state["limit"] = "after the problem is fixed"
                    log("  Stopping: every batch so far failed in the same way, so the rest are not started.")
                    log(f"  Nothing is lost. Ask Claude or Codex to look at {b.stem}.log in _work/batches.")
        threading.Event().wait(1)
    if state["limit"]:
        return {"limit": state["limit"], "failed": failed, "usage": usage}
    esc_failed = [b for b, t in failed if t == "escalate"]
    if esc_failed:
        log(f"Note: the strong model failed on {len(esc_failed)} batches; the fast model's "
            f"choice is used there. See the .log files in _work\\batches.")
    return {"limit": None, "failed": failed, "usage": usage}


def plan_usage():
    """Latest plan limits as reported to Codex (5-hour and weekly), from its session files.
    Searches newest first, skipping sessions without usage data (e.g. ones that failed on the
    limit). Returns None when nothing is found."""
    root = Path.home() / ".codex" / "sessions"
    if not root.exists():
        return None
    try:
        files = sorted(root.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:600]
    except OSError:
        return None
    for f in files:
        last = None
        try:
            with f.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"rate_limits"' in line and "used_percent" in line:
                        last = line
        except OSError:
            continue
        if not last:
            continue
        try:
            stack = [json.loads(last)]
        except json.JSONDecodeError:
            continue
        while stack:
            x = stack.pop()
            if isinstance(x, dict):
                rl = x.get("rate_limits")
                if isinstance(rl, dict) and rl.get("primary"):
                    sec = rl.get("secondary") or {}
                    return {"five_hour": rl["primary"].get("used_percent"),
                            "weekly": sec.get("used_percent"),
                            "five_hour_resets": rl["primary"].get("resets_at"),
                            "weekly_resets": sec.get("resets_at")}
                stack.extend(v for v in x.values() if isinstance(v, (dict, list)))
            elif isinstance(x, list):
                stack.extend(x)
    return None


def usage_line(u):
    return (f"5-hour {u['five_hour']:.0f}% used · weekly {u['weekly']:.0f}% used"
            if u and u.get("five_hour") is not None else "plan usage not available")


def judge_tiers(agent, st=None):
    """The models for a run: config.json, with the run's own choice (the start page's model picker,
    saved in state.json) as the strong model, the one that judges every group in strong mode."""
    tiers = {k: dict(v) for k, v in CONFIG["judge"]["tiers"][agent].items()}
    pick = (st or {}).get("judge_model")
    if pick and pick.get("agent", "codex") == agent:
        tiers["escalate"] = {"model": pick["model"], "effort": pick.get("effort", "")}
    return tiers


def model_name(m, label=False):
    """'gpt-6.3-astra (high)'; with label=True the picker's name, e.g. 'GPT-6.3 Astra · high'."""
    for c in CONFIG["judge"].get("choices", []) if label else []:
        if c["model"] == m["model"]:
            return c["label"] + (f" · {m['effort']}" if m.get("effort") else "")
    return m["model"] + (f" ({m['effort']})" if m.get("effort") else "")


def batch_files(run, prefix):
    return sorted((W(run) / "batches").glob(f"{prefix}_*.json"),
                  key=lambda p: int(p.stem.split("_")[1]))


def check_model_args(a):
    """Refuse a reasoning level the chosen model does not offer, before anything is changed.
    A model from the list without --agent brings its own program (Codex or Claude)."""
    model, effort = getattr(a, "model", None), getattr(a, "effort", None)
    choices = [c for c in CONFIG["judge"].get("choices", []) if c["model"] == model]
    if choices and not getattr(a, "agent", None):
        a.agent = choices[0].get("agent", "codex")
    if model and effort and choices and not any(effort in c.get("efforts", [effort]) for c in choices):
        sys.exit(f"{model} has no reasoning level '{effort}'. See judge.choices in config.json.")


def measure_usage(agent, before, c_before, result, t0):
    """What one AI pass used: minutes, plan % (Codex: its session files before and after; Claude: the
    readings in its event stream plus one closing reading) and, for Claude, the API-price cost. Logs it."""
    used = {"minutes": round((dt.datetime.now() - t0).total_seconds() / 60, 1)}
    if agent == "claude":
        seen = result["usage"]["claude"]
        used["cost_usd"] = round(result["usage"]["cost"], 3)
        after_run = claude_probe() if seen else None
        if after_run:
            seen = seen + [after_run]
        if seen:
            now = {}
            for k in ("five_hour", "weekly"):   # highest reading = latest; a reset in between counts from 0
                top = max(seen, key=lambda u: (u.get(k + "_resets") or 0, u[k]))
                base = c_before if c_before and c_before.get(k + "_resets") == top.get(k + "_resets") else \
                    min((u for u in seen if u.get(k + "_resets") == top.get(k + "_resets")), key=lambda u: u[k])
                now[k] = top[k]
                used[k] = round(top[k] - base[k], 1)
            log(f"Claude plan now: 5-hour {now['five_hour']:.0f}% used, weekly {now['weekly']:.0f}% used "
                f"(this run: 5-hour +{used['five_hour']:.0f}%, weekly +{used['weekly']:.0f}%, "
                f"about ${used['cost_usd']:.2f} at API prices)")
    else:
        after = plan_usage()
        if before and after and after.get("five_hour") is not None:
            used["five_hour"] = after["five_hour"] - before["five_hour"]
            used["weekly"] = after["weekly"] - before["weekly"]
            log(f"Plan after:  {usage_line(after)}  "
                f"(this run: 5-hour +{used['five_hour']:.0f}%, weekly +{used['weekly']:.0f}%)")
    return used


def cmd_judge(a):
    """Two tiers: a fast model judges every group and says if it is sure; the strong model
    re-judges the close calls. Close calls start as soon as their first batch is done."""
    check_model_args(a)
    run = resolve_run(a.run)
    st = load_json(W(run) / "state.json", {})
    per = CONFIG["judge"].get("max_groups_per_batch", 5)
    existing = [load_json(b, {}) for b in batch_files(run, "batch")]
    if not any((W(run) / "picks").glob("*.json")) and any(len(b.get("groups", [])) > per for b in existing):
        make_batches(run, st["groups"])           # runs prepared by an older version
    by_id = {g["id"]: g for g in st["groups"]}
    fast = CONFIG["judge"].get("fast_burst_seconds", 3)
    mode = getattr(a, "mode", None) or st.get("mode") or CONFIG["judge"].get("mode", "tiered")
    if st.get("mode") != mode:
        st["mode"] = mode
        save_json(W(run) / "state.json", st)
    # The model is chosen when the AI step starts and saved with the run, so a run that pauses
    # and continues later keeps the same model (and "decided by" stays right).
    saved = st.get("judge_model")                     # set when this run's AI step first started
    asked = getattr(a, "model", None)
    if saved and not a.redo:                          # continuing: same agent and model as before
        agent = saved.get("agent", "codex")
        if (asked or a.agent) and (asked, a.agent or agent) != (saved["model"], agent):
            log(f"This run started with {model_name(saved)}; continuing with it.")
    else:
        agent = a.agent or CONFIG["judge"]["agent"]
        default = CONFIG["judge"]["tiers"][agent]["escalate"]
        effort = getattr(a, "effort", None) or (asked and next(
            (c.get("effort") for c in CONFIG["judge"].get("choices", [])
             if c["model"] == asked and c.get("agent", "codex") == agent), None))

        want = {"agent": agent, "model": asked or default["model"],
                "effort": effort or default.get("effort", "")}
        if saved != want:
            st["judge_model"] = want
            save_json(W(run) / "state.json", st)
    a.agent = agent                                   # run_jobs uses it
    tiers = judge_tiers(agent, st)
    progress(model=model_name(tiers["escalate"], label=True) if mode == "strong" else
             f"{model_name(tiers['first'], label=True)} + {model_name(tiers['escalate'], label=True)}")
    queued_esc = set()
    for f in batch_files(run, "esc"):
        queued_esc.update(g["group"] for g in load_json(f, {}).get("groups", []))
    counter = {"esc": len(batch_files(run, "esc"))}

    def fast_burst(g):
        t = sorted(dt.datetime.fromisoformat(p["time"]) for p in g["photos"])
        return any((t[k + 1] - t[k]).total_seconds() <= fast for k in range(len(t) - 1))

    def close_calls(answers):
        """Burst: the fast model was not sure, or it kept one frame of a fast burst.
        Standalone: the fast model wants to drop a photo (the strong model must agree)."""
        out = []
        for gid, v in answers.items():
            if not isinstance(v, dict) or gid not in by_id or gid in queued_esc:
                continue
            g = by_id[gid]
            if g.get("kind") == "standalone":
                if len(set(v.get("keep", []))) < len(g["photos"]):
                    out.append(gid)
            elif v.get("sure") is False or (len(v.get("keep", [])) == 1 and fast_burst(g)):
                out.append(gid)
        return out

    def esc_job(gids):
        counter["esc"] += 1
        n = counter["esc"]
        queued_esc.update(gids)
        make_sheets(run, [by_id[gid] for gid in gids], size="hd")
        data = {"batch": n, "output": f"picks/esc_{n}.json",
                "groups": [{"group": gid, "kind": by_id[gid].get("kind", "burst"),
                            "sheet": hd_sheet(by_id[gid]),
                            "photos": [{"label": p["label"], "file": p["file"]}
                                       for p in by_id[gid]["photos"]]} for gid in gids]}
        path = W(run) / "batches" / f"esc_{n}.json"
        save_json(path, data)
        return (path, data, "escalate")

    pool = []

    def on_done(path, data, tier, first_left=0):
        """Collect close calls; send them to the strong model in full batches."""
        if mode == "strong":
            return []
        if tier == "first":
            pool.extend(close_calls(load_json(W(run) / data["output"], {})))
        out = []
        while len(pool) >= per or (pool and first_left == 0):
            gids, pool[:] = pool[:per], pool[per:]
            out.append(esc_job(gids))
        return out

    jobs = []
    # Unfinished close-call batches from an interrupted run.
    for f in batch_files(run, "esc"):
        d = load_json(f, {})
        if not (W(run) / d["output"]).exists():
            jobs.append((f, d, "escalate"))
    # Step 1 batches still to do; finished ones may still owe close calls.
    if mode == "strong":                          # quality reference: strong model, large images
        todo = [by_id[g["group"]] for f in batch_files(run, "batch")
                for g in load_json(f, {}).get("groups", []) if g["group"] in by_id]
        if any(not (W(run) / hd_sheet(g)).exists() for g in todo):
            make_sheets(run, todo, size="hd")
    for f in batch_files(run, "batch"):
        d = load_json(f, {})
        if mode == "strong":
            for g in d["groups"]:
                g["sheet"] = hd_sheet(by_id[g["group"]])
        if a.redo or not (W(run) / d["output"]).exists():
            jobs.append((f, d, "escalate" if mode == "strong" else "first"))
        else:
            jobs.extend(on_done(f, d, "first", first_left=1))
    first_pending = sum(1 for j in jobs if j[2] == "first")
    jobs.extend(on_done(None, None, "none", first_left=first_pending))
    before = plan_usage()
    if jobs:
        log(f"Plan before: {usage_line(before)}")
        if mode == "strong":
            log(f"AI (quality reference): {model_name(tiers['escalate'])} judges every group, "
                f"{a.parallel} at a time.")
        else:
            log(f"AI: {model_name(tiers['first'])} judges every group; close calls go to "
                f"{model_name(tiers['escalate'])} as soon as they are found. {a.parallel} at a time.")
        t0 = dt.datetime.now()
        c_before = claude_plan() if agent == "claude" else None
        result = run_jobs(run, jobs, a, on_done)
        if not result["limit"] and pool:
            more = run_jobs(run, on_done(None, None, "none", first_left=0), a, on_done)
            more["usage"]["cost"] += result["usage"]["cost"]
            more["usage"]["claude"] = result["usage"]["claude"] + more["usage"]["claude"]
            more["usage"]["tokens"] += result["usage"]["tokens"]
            result = more
        used = measure_usage(agent, before, c_before, result, t0)
        if result["limit"] is None and mode == "strong":
            record_usage(run, "cull", tiers["escalate"], sum(len(g["photos"]) for _, d, _ in jobs
                                                              for g in d["groups"]), used, result["usage"]["tokens"])
        if result["limit"] == "after the problem is fixed":
            progress(status="failed", message="Every AI batch failed, so the run stopped early. "
                     "Nothing is lost. Ask Claude to look at the logs in _work/batches.")
            log("")
            log("The AI step stopped early because every batch failed. Double-click the same shortcut")
            log("again once the problem is fixed. It continues where it stopped.")
            return "paused"
        who = "Claude" if agent == "claude" else "Codex"
        if result["limit"] == "after signing in":
            progress(status="failed", message=f"{who} is not signed in on this computer yet. "
                     f"Sign in once, then click Continue. Nothing is lost.")
            log("")
            log(f"{who} is not signed in on this computer yet. Sign in once, then continue.")
            return "paused"
        if result["limit"]:
            progress(status="paused", until=result["limit"],
                     message=f"Your plan's 5-hour limit is reached. {who} says: try again {result['limit']}.")
            log("")
            log(f"Your plan's usage limit is reached. {who} says: try again {result['limit']}.")
            log("Then double-click the same shortcut again. It continues where it stopped.")
            return "paused"
    else:
        used = None
    cmp = merge_picks(run)
    if used is not None and isinstance(cmp, dict):   # a redo on a reviewed run: keep the comparison
        tests = load_json(W(run) / "model_tests.json", [])
        tests.append(dict(model=model_name(tiers["escalate"] if mode == "strong" else tiers["first"]),
                          mode=mode, when=dt.datetime.now().isoformat(timespec="minutes"), **cmp, **used))
        save_json(W(run) / "model_tests.json", tests)


def merge_picks(run):
    """Combine the answers: the strong model's answer wins for close calls."""
    state = load_json(W(run) / "state.json", {})
    picks = {}
    tiers = judge_tiers((state.get("judge_model") or {}).get("agent") or CONFIG["judge"]["agent"], state)
    strong_only = state.get("mode") == "strong"
    for prefix, tag in (("batch", ""), ("esc", "Checked by the strong model. ")):
        by = model_name(tiers["escalate"] if (prefix == "esc" or strong_only) else tiers["first"])
        for f in sorted((W(run) / "picks").glob(f"{prefix}_*.json")):
            try:
                for gid, v in load_json(f, {}).items():
                    if isinstance(v, dict):
                        picks[gid] = dict(v, note=tag + str(v.get("note", "")), decided_by=by)
            except json.JSONDecodeError:
                log(f"  could not read {f.name}")
    missing = []
    for sg in state["groups"]:
        if sg["sheet"]:
            if sg["id"] in picks:
                sg["decision"] = picks[sg["id"]]
            elif sg["decision"] is None:
                missing.append(sg["id"])
    save_json(W(run) / "state.json", state)
    if missing:
        log(f"Still undecided: {', '.join(missing)}. Double-click again to continue.")
        return False
    r = sort_run(run)
    c = r["counts"]
    log(f"Done: {c['keep']} keepers, {c['maybe']} not kept, {c['reject']} unusable.")
    progress(status="done", step="review", run=run.name, keepers=c["keep"], not_kept=c["maybe"],
             unusable=c["reject"])
    log(f"Keepers: {r['folder']}")
    cmp = compare_with_reference(run)            # reads the state as just sorted
    if (W(run) / "feedback.json").exists():
        (W(run) / "feedback.json").unlink()      # new picks: the old review no longer applies
    write_feedback(run)
    return cmp or True


def answer_sets(ref):
    """Close calls in the answer key: {file: (set index, how many of the set to keep)}."""
    return {f: (k, e.get("keep", 1)) for k, e in enumerate(ref.get("one_of", [])) for f in e["files"]}


def compare_with_reference(run, state=None):
    """How close are the AI's picks to your reviewed picks (the answer key)?
    A close call ("either of these is fine") counts as agreed when the AI keeps the right number of them."""
    ref = load_json(W(run) / "reference.json", {})
    state = state or load_json(W(run) / "state.json", {})
    if not ref.get("picks"):
        return None
    shown = example_files(run.name) & set(ref["picks"])   # the AI saw your picks of these: not a fair test
    sets = answer_sets(ref)
    key = {f: ("keep" if v == "keep" else "drop") for f, v in ref["picks"].items() if f not in shown}
    lost = extra = same = 0
    set_kept, set_size = {}, {}
    for sg in state["groups"]:
        for p in sg["photos"]:
            f = p["file"]
            if f not in key:
                continue
            now = "keep" if p.get("final") == "keep" else "drop"
            if f in sets:
                k, want = sets[f]
                set_kept[k] = set_kept.get(k, 0) + (now == "keep")
                set_size[k] = (set_size.get(k, (0, want))[0] + 1, want)
            elif now == key[f]:
                same += 1
            elif key[f] == "keep":
                lost += 1
            else:
                extra += 1
    # Right number per burst: kept as many frames as you did, whichever frames. Fair even when the answer
    # key came from reviewing another model's picks (a different frame of the same shot is often a coin flip).
    groups_n = groups_ok = count_off = 0
    for sg in state["groups"]:
        fs = [p for p in sg["photos"] if p["file"] in key and p["file"] not in sets]
        if not fs or sg.get("kind") == "standalone":
            continue
        groups_n += 1
        diff = abs(sum(p.get("final") == "keep" for p in fs) - sum(key[p["file"]] == "keep" for p in fs))
        groups_ok += diff == 0
        count_off += diff
    for k, (n, want) in set_size.items():
        got = set_kept.get(k, 0)
        lost += max(0, want - got)
        extra += max(0, got - want)
        same += n - abs(want - got)
    total = same + lost + extra
    if total:
        log("")
        extra_txt = f" (the {len(shown)} photos used as examples are left out)" if shown else ""
        log(f"Compared with your reviewed picks: agrees on {same / total:.0%} of {total} photos{extra_txt}.")
        if set_size:
            log(f"  {len(set_size)} close calls count as agreed when the AI keeps one of the frames.")
        log(f"  {lost} photos you kept were dropped (lost), {extra} you dropped were kept (extra).")
        if groups_n:
            log(f"  Right number per burst: {groups_ok} of {groups_n} bursts ({count_off} frames too many or too few in total).")
        log("  The review page shows them under 'Differences'.")
    return {"same": same, "lost": lost, "extra": extra, "agreement": round(same / total, 3) if total else None,
            "bursts_right_number": f"{groups_ok}/{groups_n}", "frames_off": count_off,
            "kept": sum(p.get("final") == "keep" for sg in state["groups"] for p in sg["photos"])}


# ------------------------------------------------------------------ review
def build_review_data(run):
    state = load_json(W(run) / "state.json", {})
    refdata = load_json(W(run) / "reference.json", {})
    ref, sets = refdata.get("picks", {}), answer_sets(refdata)
    draft = load_json(W(run) / "review_draft.json", {})
    best_ai = load_json(W(run) / "best.json", {}).get("picks", {})
    stars = best_marked(run) or set()
    groups = []
    for sg in state["groups"]:
        dec = sg["decision"] or {"keep": [], "note": "Not judged yet"}
        photos = []
        for p in sg["photos"]:
            if p["label"] in dec.get("keep", []):
                status = "keep"
            elif p["pass1"] == "reject":
                status = "reject"
            else:
                status = "maybe"
            selected = draft.get(p["file"], p.get("final", status))
            starred = p["file"] in stars
            photos.append({"file": p["file"], "label": p["label"], "preview": p["preview"],
                           "time": p["time"],
                           "status": selected,
                           "ai": status, "tech": p["pass1"] == "reject",
                           "ref": "either" if p["file"] in sets else ref.get(p["file"]),
                           "refset": sets.get(p["file"], (None, 0))[0],
                           "refkeep": sets.get(p["file"], (None, 0))[1],
                           "reason": p["pass1_reason"],
                           "best": starred and selected == "keep", "best_marked": starred,
                           "best_ai": p["file"] in best_ai,
                           "best_why": best_ai.get(p["file"], "")})
        groups.append({"id": sg["id"], "kind": sg.get("kind", "burst"), "note": dec.get("note", ""),
                       "judged": sg["decision"] is not None, "photos": photos})
    fb = load_json(W(run) / "feedback.json", {})
    return {"run": state["run"], "folder": run.name, "finished": state.get("finished", False),
            "review_done": fb.get("review_done", False), "groups": groups,
            "best_ready": (W(run) / "best.json").exists(),
            "comments": load_json(W(run) / "review_comments.json", {})}


def write_feedback(run, done=False):
    """Søren's review compared with the AI, in one file the assistant (or Codex) can read."""
    st = load_json(W(run) / "state.json", {})
    comments = load_json(W(run) / "review_comments.json", {})
    fb_path = W(run) / "feedback.json"
    old = load_json(fb_path, {})
    changes, n_photos, by_model = [], 0, {}
    for g in st["groups"]:
        dec = g.get("decision") or {}
        model = dec.get("decided_by", "none (kept without AI)")
        stats = by_model.setdefault(model, {"groups": 0, "groups_changed": 0, "photos_changed": 0})
        stats["groups"] += 1
        changed_here = []
        for p in g["photos"]:
            n_photos += 1
            ai = ("keep" if p["label"] in dec.get("keep", [])
                  else "reject" if p["pass1"] == "reject" else "maybe")
            final = p.get("final", ai)
            if (final == "keep") != (ai == "keep"):
                changed_here.append({"file": p["file"], "label": p["label"], "time": p["time"],
                                     "ai": "kept" if ai == "keep" else "dropped",
                                     "you": "kept" if final == "keep" else "dropped"})
        notes = ([comments[g["id"]]] if g["id"] in comments else []) + \
                [f'{p["file"]}: {comments[p["file"]]}' for p in g["photos"] if p["file"] in comments]
        if changed_here or notes:
            stats["groups_changed"] += 1 if changed_here else 0
            stats["photos_changed"] += len(changed_here)
            changes.append({"group": g["id"], "kind": g.get("kind", "burst"),
                            "photos_in_group": len(g["photos"]), "decided_by": model,
                            "ai_sure": dec.get("sure"), "ai_note": dec.get("note", ""),
                            "ai_kept": dec.get("keep", []), "sheet": g.get("sheet"),
                            "your_notes": notes, "changes": changed_here})
    n_changed = sum(len(c["changes"]) for c in changes)
    fb = {"run": st.get("run"), "mode": st.get("mode"),
          "review_done": done or old.get("review_done", False),
          "review_done_at": dt.datetime.now().isoformat() if done else old.get("review_done_at"),
          "photos": n_photos, "photos_you_changed": n_changed,
          "agreement": round(1 - n_changed / n_photos, 3) if n_photos else None,
          "by_model": by_model, "changes": changes}
    best = load_json(W(run) / "best.json", {})
    if best:
        kept = {p["file"] for g in st["groups"] for p in g["photos"] if p.get("final") == "keep"}
        ai = set(best.get("picks", {})) & kept
        now = best_final(run, st) or set()
        fb["best"] = {"model": best.get("model"), "ai_picked": len(ai), "best_now": len(now),
                      "you_added": sorted(now - ai), "you_removed": sorted(ai - now),
                      "ai_reasons": {f: best["picks"][f] for f in sorted(ai | now) if f in best["picks"]}}
    save_json(fb_path, fb)
    return fb


def sort_run(run, decisions=None):
    """Write the Keepers / Not kept / Unusable folders (links, no extra disk space)."""
    decisions = decisions or {}
    state = load_json(W(run) / "state.json", {})
    folders = {"keep": "Keepers", "maybe": "Not kept", "reject": "Unusable"}
    for name in folders.values():
        (run / name).mkdir(exist_ok=True)
    counts = {"keep": 0, "maybe": 0, "reject": 0}
    lines = ["file,result,ai_choice,reason"]
    for sg in state["groups"]:
        for p in sg["photos"]:
            ai = ("keep" if sg["decision"] and p["label"] in sg["decision"].get("keep", [])
                  else "reject" if p["pass1"] == "reject" else "maybe")
            final = decisions.get(p["file"], p.get("final", ai))
            p["final"] = final
            counts[final] += 1
            for k, folder in folders.items():          # move if the pick changed
                old = run / folder / p["file"]
                if k != final and old.exists():
                    old.replace(run / folders[final] / p["file"])
            dst = run / folders[final] / p["file"]
            if not dst.exists():
                try:
                    os.link(W(run) / "originals" / p["file"], dst)
                except OSError:
                    shutil.copy2(W(run) / "originals" / p["file"], dst)
            lines.append(f'{p["file"]},{final},{ai},"{p["pass1_reason"]}"')
    (W(run) / "results.csv").write_text("\n".join(lines), encoding="utf-8")
    state["finished"] = True
    save_json(W(run) / "state.json", state)
    best = sync_best(run, state)
    return {"counts": counts, "folder": str(run / "Keepers"), "best": None if best is None else len(best)}


def open_folder(path):
    try:
        if hasattr(os, "startfile"):
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
    except Exception:
        pass


WEB_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
             ".woff2": "font/woff2", ".html": "text/html; charset=utf-8", ".txt": "text/plain; charset=utf-8"}


def _file_name(name):
    """Only allow one path component, including on Windows."""
    return bool(name) and not name.endswith((" ", ".")) and not any(c in name for c in "/\\:\0")


def _regular_file(path):
    """Reject symlinks, junctions and missing files anywhere along the path."""
    try:
        return path.resolve(strict=True) == path and path.is_file()
    except (OSError, ValueError, RuntimeError):
        return False


def _library_run(name):
    if not _file_name(name):
        return None
    run = LIBRARY / name
    return run if _regular_file(W(run) / "state.json") else None


class ReviewHandler(http.server.BaseHTTPRequestHandler):
    run = None

    def log_message(self, *args):
        pass

    def _send(self, body, content_type, cache="no-store"):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, content_type):
        if not _regular_file(path):
            return self.send_error(404)
        try:
            body = path.read_bytes()
        except OSError:
            return self.send_error(404)
        self._send(body, content_type)

    def _asset(self, name):
        parts = name.split("/")
        if not all(_file_name(part) for part in parts):
            return self.send_error(404)
        suffix = Path(name).suffix
        folders = {"css": ".css", "js": ".js", "fonts": ".woff2"}
        pages = ("home.html", "review.html", "THIRD-PARTY-NOTICES.txt")
        if name not in pages and folders.get(parts[0]) != suffix:
            return self.send_error(404)
        self._file(ROOT / "static" / name, WEB_TYPES[suffix])

    def _review_target(self, name, page):
        # The standalone review server is bound to the run selected on the command line.
        run = self.run
        return run if run and name in (None, run.name) else None

    def _review_run(self, path):
        try:
            params = parse_qs(self.path.partition("?")[2], keep_blank_values=True, errors="strict")
        except ValueError:
            return None
        names = params.get("run", [None])
        return self._review_target(names[0], path == "/review") if len(names) == 1 else None

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path.startswith("/static/"):
            return self._asset(unquote(path[len("/static/"):]))
        run = self._review_run(path)
        if not run:
            return self.send_error(404)
        if path in ("/", "/index.html", "/review"):
            self._asset("review.html")
        elif path == "/api/data":
            self._json(build_review_data(run))
        elif path.startswith("/previews/"):
            name = unquote(path[len("/previews/"):])
            if not _file_name(name) or Path(name).suffix.lower() not in PHOTO_EXT:
                return self.send_error(404)
            self._file(W(run) / "previews" / name, "image/jpeg")
        else:
            self.send_error(404)

    def do_POST(self):
        route = self.path.partition("?")[0]
        run = self._review_run(route)
        if not run:
            return self.send_error(404)
        # Sorting and opening folders must remain inside this run, even for existing links.
        outputs = ("Keepers", "Not kept", "Unusable", "Best", "_work/originals")
        try:
            if any((run / name).resolve() != run / name for name in outputs):
                return self.send_error(404)
        except (OSError, RuntimeError):
            return self.send_error(404)
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        if route == "/api/save":                   # every change is applied at once
            save_json(W(run) / "review_draft.json", payload.get("decisions", {}))
            r = sort_run(run, payload.get("decisions", {}))
            write_feedback(run)
            self._json(r)
        elif route == "/api/comment":              # Søren's reason, per burst or standalone shot
            path = W(run) / "review_comments.json"
            comments = load_json(path, {})
            text = str(payload.get("text", "")).strip()
            if text:
                comments[str(payload.get("key"))] = text
            else:
                comments.pop(str(payload.get("key")), None)
            save_json(path, comments)
            write_feedback(run)
            self._json({"ok": True})
        elif route == "/api/done":                 # untouched now means "agreed"
            save_json(W(run) / "review_draft.json", payload.get("decisions", {}))
            sort_run(run, payload.get("decisions", {}))
            fb = write_feedback(run, done=True)
            self._json({"photos": fb["photos"], "changed": fb["photos_you_changed"],
                        "agreement": fb["agreement"]})
        elif route == "/api/best":                 # star or unstar one photo for Best
            path = W(run) / "best_review.json"
            marks = load_json(path, {})
            marks[str(payload.get("file"))] = bool(payload.get("best"))
            save_json(path, marks)
            n = sync_best(run)
            write_feedback(run)
            self._json({"best": None if n is None else len(n)})
        elif route == "/api/open-best":
            open_folder(run / "Best")
            self._json({"ok": True})
        elif route == "/api/open":
            open_folder(run / "Keepers")
            self._json({"ok": True})
        elif route == "/api/finish":
            save_json(W(run) / "review_draft.json", payload.get("decisions", {}))
            self._json(sort_run(run, payload.get("decisions", {})))
        else:
            self.send_error(404)

    def _json(self, data):
        self._send(json.dumps(data).encode("utf-8"), "application/json")


def cmd_review(a):
    run = resolve_run(a.run)
    ReviewHandler.run = run
    server = None
    for port in range(a.port, a.port + 20):              # an older review window may hold a port
        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", port), ReviewHandler)
            break
        except OSError:
            continue
    if server is None:
        sys.exit("Could not start the review page: no free port.")
    url = f"http://127.0.0.1:{port}/"
    log("")
    log(f"The review page is open in your browser: {url}")
    log("Close this window when you are done.")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


# ---------------------------------------------------------------- start page
# A small local web page to run everything from: card status, start, progress, plan usage,
# and the review. The flow itself runs as "cull.py go --no-review" in the background.
JOB = {"proc": None, "args": None, "log": ROOT / "_job.log"}
LAST_SEEN = {"t": dt.datetime.now()}
_CACHE = {}


def _cached(key, seconds, fn):
    hit = _CACHE.get(key)
    if hit and (dt.datetime.now() - hit[0]).total_seconds() < seconds:
        return hit[1]
    val = fn()
    _CACHE[key] = (dt.datetime.now(), val)
    return val


PREVIEW_LIMIT = 6
THUMBNAIL_PREFIX = "/api/thumbnail/"


def card_summary():
    cards = card_folders()
    if not cards:
        return {"found": False}
    if len(cards) > 1:
        return {"found": False, "message": "Several cards are inserted. Remove all but one."}
    photos = find_photos(cards[0])
    per_day, samples = {}, {}
    for p in photos:
        try:
            timestamp = p.stat().st_mtime_ns
        except OSError:
            continue  # The card may have been removed during the scan.
        day = str(dt.datetime.fromtimestamp(timestamp / 1e9).date())
        per_day[day] = per_day.get(day, 0) + 1
        samples.setdefault(day, []).append((timestamp, p))
    days = sorted(per_day)
    summary = {"found": True, "path": str(cards[0]), "photos": sum(per_day.values()),
               "first": days[0] if days else None, "last": days[-1] if days else None,
               "days": len(days), "per_day": per_day}
    summary["samples"] = []
    for day in days:
        # Spread the sample over the day, even when it starts with one long burst.
        files = sorted(samples[day])
        count = min(PREVIEW_LIMIT, len(files))
        for i in range(count):
            timestamp, path = files[i * (len(files) - 1) // max(count - 1, 1)]
            summary["samples"].append((day, str(path), timestamp))
    return summary


def _preview_files(groups, best, limit):
    """Prefer a Best cover and one representative from each scene before filling gaps."""
    def rank(photo):
        return photo["file"] not in best, photo.get("final") != "keep"

    covers, others = [], []
    for group in groups:
        photos = group["photos"]
        if not photos:
            continue
        lead = min(photos, key=rank)
        covers.append(lead)
        if len(others) < limit:
            others.extend(p for p in photos[:limit] if p is not lead)
    covers.sort(key=rank)
    return [p["file"] for p in (covers + others)[:limit]]


def runs_summary():
    runs = sorted((p for p in LIBRARY.glob("*") if _regular_file(W(p) / "state.json")),
                  key=lambda p: p.stat().st_mtime)
    out = []
    for r in runs:
        st = load_json(W(r) / "state.json", {})
        groups = st.get("groups", [])
        counts = Counter(p.get("final") for group in groups for p in group["photos"])
        finished = st.get("finished", False) and not is_paused(r) and not best_pending(r)
        best = best_final(r, st) if finished else None
        summary = {
            "name": r.name, "photos": sum(counts.values()), "finished": finished,
            "best": None if best is None else len(best),
            "keepers": counts["keep"] if finished else None,
            "not_kept": counts["maybe"] if finished else None,
            "unusable": counts["reject"] if finished else None,
            "reviewed": load_json(W(r) / "feedback.json", {}).get("review_done", False),
        }
        summary["preview_files"] = _preview_files(groups, best or set(), PREVIEW_LIMIT)
        out.append(summary)
    return out


def home_media(server, card):
    """Publish only the previews selected for this server's card and library."""
    sources = {}

    def register(root, path, version=""):
        key = hashlib.sha256(os.fsencode(path) + str(version).encode()).hexdigest()
        url = THUMBNAIL_PREFIX + key
        sources[url] = (root, path.relative_to(root))
        return url

    card = card.copy()  # The card scan is cached across requests.
    card["previews"] = [
        {"day": day, "url": register(Path(card["path"]), Path(path), timestamp)}
        for day, path, timestamp in card.pop("samples", [])
    ]
    runs = runs_summary()
    for run in runs:
        folder = W(LIBRARY / run["name"]) / "previews"
        previews = [register(LIBRARY, folder / name) for name in run.pop("preview_files", [])
                    if _file_name(name) and Path(name).suffix.lower() in PHOTO_EXT]
        run["cover"] = previews[0] if previews else None
        run["previews"] = previews
    server.thumbnail_sources = sources
    return {"card": card, "runs": runs}


@lru_cache(maxsize=96)
def _thumbnail(path, mtime_ns, size):
    """Cache encoded bytes only. File metadata invalidates a reused filename."""
    output = io.BytesIO()
    with Image.open(path, formats=("JPEG",)) as image:
        image.draft("RGB", (480, 480))
        image.thumbnail((480, 480))
        ImageOps.exif_transpose(image.convert("RGB")).save(output, "JPEG", quality=83)
    return output.getvalue()


def send_thumbnail(handler, url):
    source = getattr(handler.server, "thumbnail_sources", {}).get(url)
    if source is None:
        handler.send_error(404)
        return
    root, relative = source
    try:
        path = root / relative
        if not _regular_file(path):
            handler.send_error(404)
            return
        stat = path.stat()
        content = _thumbnail(path, stat.st_mtime_ns, stat.st_size)
    except (OSError, ValueError, RuntimeError, Image.DecompressionBombError):
        # A removable card or a run may disappear between listing and loading.
        handler.send_error(404)
        return
    handler._send(content, "image/jpeg", "private, max-age=60")


def agent_path():
    """PATH with the usual install places of Codex and Claude Code (a shortcut starts with a bare PATH)."""
    extra = [str(Path.home() / ".local" / "bin"), "/opt/homebrew/bin", "/usr/local/bin",
             str(Path.home() / ".npm-global" / "bin")]
    if os.name == "nt":
        extra = [os.path.expandvars(r"%APPDATA%\npm"), os.path.expandvars(r"%ProgramFiles%\nodejs"),
                 str(Path.home() / ".local" / "bin")]
    return os.pathsep.join([os.environ.get("PATH", "")] + extra)   # PATH first: what this shell finds wins


def model_choices():
    """The start page's model picker: judge.choices in config.json (read fresh), first = default.
    'installed' says whether that agent's command (codex / claude) is on this computer."""
    judge = load_json(ROOT / "config.json", CONFIG)["judge"]
    path = agent_path()
    est = usage_estimates()                         # learned on this machine from finished runs
    out = []
    for c in judge.get("choices", []):
        agent = c.get("agent", "codex")
        exe = judge["commands"][agent][0]
        found = _cached("which " + exe, 30, lambda: shutil.which(exe, path=path))
        signed_in = bool(found) and (agent != "claude" or _cached("claude signed in", 30,
                                                                    lambda: claude_signed_in(found)))
        learned = {e: est[(agent, c["model"], e)] for e in c.get("efforts", [c.get("effort", "")])
                   if (agent, c["model"], e) in est}
        out.append(dict(c, agent=agent, installed=bool(found), signed_in=signed_in, learned=learned))
    return out


def claude_signed_in(exe):
    """'claude auth status' says loggedIn (JSON). Unknown answers count as signed in."""
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=15,
                           **({"creationflags": 0x08000000} if os.name == "nt" else {}))
        return '"loggedIn": false' not in r.stdout.replace('":false', '": false')
    except Exception:
        return True


def job_running():
    p = JOB["proc"]
    return p is not None and p.poll() is None


def start_job(args):
    if job_running():
        return False
    save_json(PROGRESS, {"status": "starting", "steps": {},
                         "started": dt.datetime.now().isoformat(timespec="seconds")})
    env = dict(os.environ, PATH=agent_path())
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000                 # no console window
    else:
        kw["start_new_session"] = True                   # so Stop can end the agents too
    logf = open(JOB["log"], "w", encoding="utf-8")
    JOB["proc"] = subprocess.Popen([sys.executable, str(ROOT / "cull.py"), "go", "--no-review", *args],
                                   cwd=ROOT, env=env, stdout=logf, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, **kw)
    JOB["args"] = args
    return True


def stop_job():
    p = JOB["proc"]
    if not job_running():
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            import signal
            os.killpg(p.pid, signal.SIGTERM)
    except Exception:
        p.terminate()
    progress(status="stopped", message="Stopped. Start again to continue where it stopped.")


def job_status():
    d = load_json(PROGRESS, {})
    p = JOB["proc"]
    if p is not None and p.poll() is not None and d.get("status") in ("starting", "running"):
        tail = ""
        try:
            tail = JOB["log"].read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1]
        except Exception:
            pass
        d["status"] = "failed"
        d["message"] = tail or "The flow stopped unexpectedly."
    d["running"] = job_running()
    return d


class HomeHandler(ReviewHandler):
    """Serve the start page and independent review tabs, retaining the legacy default run."""
    run = None

    def __init__(self, *args, **kw):
        LAST_SEEN["t"] = dt.datetime.now()
        super().__init__(*args, **kw)

    def _review_target(self, name, page):
        if name is not None:
            return _library_run(name)
        if page and HomeHandler.run is None:
            runs = [r for r in runs_summary() if r["finished"]]
            if runs:
                HomeHandler.run = LIBRARY / runs[-1]["name"]
        current = self.run
        return _library_run(current.name) if current else None

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path in ("/", "/index.html"):
            self._asset("home.html")
        elif path == "/api/home":
            self._json({**home_media(self.server, _cached("card", 4, card_summary)),
                        "plan": _cached("plan", 20, plan_usage),
                        "claude_plan": claude_plan(),
                        "job": job_status(),
                        "models": model_choices(),
                        "reviewing": HomeHandler.run.name if HomeHandler.run else None})
        elif path.startswith(THUMBNAIL_PREFIX):
            send_thumbnail(self, path)
        elif path in ("/api/icon", "/favicon.ico"):
            self._file(ROOT / "icon.png", "image/png")
        elif path == "/api/ping":
            self._json({"ok": True, "app": "photocull", "v": 2})
        else:
            super().do_GET()

    def do_POST(self):
        path = self.path.split("?")[0]
        if path in ("/api/start", "/api/stop", "/api/select"):
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length) or b"{}")
            if path == "/api/start":
                args = []
                if payload.get("from"):
                    args += ["--from", str(payload["from"])]
                if payload.get("to"):
                    args += ["--to", str(payload["to"])]
                pick = payload.get("model") or {}
                c = next((c for c in model_choices() if c["model"] == pick.get("model")
                          and c["agent"] == pick.get("agent", "codex")), None)
                level = pick.get("effort") or (c or {}).get("effort", "")
                if c and (not level or level in c.get("efforts", [level])):   # only what config.json lists
                    args += ["--agent", c["agent"], "--model", c["model"]] + (["--effort", level] if level else [])
                _CACHE.pop("plan", None)
                self._json({"ok": start_job(args)})
            elif path == "/api/stop":
                stop_job()
                self._json({"ok": True})
            else:
                run = _library_run(str(payload.get("run", "")))
                if run:
                    HomeHandler.run = run
                self._json({"ok": run is not None})
            return
        super().do_POST()


def ensure_claude_code():
    """Install Claude Code once if it is missing, with Anthropic's official installer. It needs no
    developer tools on the Mac (only bash and curl). Tried once per machine; failures are only logged."""
    marker = ROOT / ".claude_install_tried"
    if shutil.which("claude", path=agent_path()) or marker.exists():
        return
    marker.write_text(dt.datetime.now().isoformat(), encoding="utf-8")
    if os.name == "nt":
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
               "irm https://claude.ai/install.ps1 | iex"]
    else:
        cmd = ["/bin/bash", "-c", "curl -fsSL https://claude.ai/install.sh | bash"]
    log("Installing Claude Code (first time only, for the Claude models)...")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900,
                           **({"creationflags": 0x08000000} if os.name == "nt" else {}))
        log("Claude Code installed." if r.returncode == 0 else f"Claude Code install failed:\n{r.stdout[-800:]}{r.stderr[-800:]}")
    except Exception as e:
        log(f"Claude Code install failed: {e}")


def cmd_home(a):
    """Start page: python cull.py home. Used by the PhotoCull app icon."""
    url = f"http://127.0.0.1:{HOME_PORT}/"
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", HOME_PORT), HomeHandler)
    except OSError:                                      # already running: just open it
        if not a.no_browser:
            webbrowser.open(url)
        return

    d = load_json(PROGRESS, {})
    if d.get("status") not in (None, "idle"):           # an old result: start fresh on the start page
        save_json(PROGRESS, {"status": "idle"})

    me = Path(__file__).resolve()
    loaded = me.stat().st_mtime

    def housekeeping():
        while True:
            threading.Event().wait(5)
            if job_running():
                continue
            if me.stat().st_mtime != loaded:             # PhotoCull was updated: restart in place
                server.server_close()
                os.execv(sys.executable, [sys.executable, str(me), "home", "--no-browser"])
            if (dt.datetime.now() - LAST_SEEN["t"]).total_seconds() > 45 * 60:
                os._exit(0)                              # unused for a while: quit
    threading.Thread(target=housekeeping, daemon=True).start()
    threading.Thread(target=ensure_claude_code, daemon=True).start()
    log(f"PhotoCull start page: {url}")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


# ----------------------------------------------------------- rejudge
# -------------------------------------------------------------------- best
# Step 2: from the day's keepers, the standouts go to Best/ (links; Keepers is unchanged).
BEST_TASK = """# Best photos task

Every photo below already passed the first cull: each one is a usable keeper. Your job now is different:
pick the standouts. Follow these rules:

{rules}

## Your sheets

Each sheet is one contact sheet image ({where}). The tiles are labelled with letters, in the order the
photos were taken. Compare the photos on a sheet with each other and with what you know makes a strong photo.

{groups}

This day has {total} keepers in all. Aim for about {share} of them overall: usually 1 to 3 per sheet of
{per_sheet}, none when nothing on a sheet stands out, more only when a sheet is exceptional.

## Answer

Reply with ONLY a JSON object, no other text, one entry per sheet, for example:
{{"B01": {{"best": ["C", "H"], "why": {{"C": "backlit figure in the doorway, layered and full of atmosphere", "H": "the whole lit pagoda with its reflection"}}}}, "B02": {{"best": [], "why": {{}}}}}}
Give a short reason for every pick. Include all {n} sheets. Do not create or change any files.
"""


def best_marked(run):
    """Keep star choices independent of whether the photo is currently kept."""
    best = load_json(W(run) / "best.json", None)
    if not best:
        return None
    marks = load_json(W(run) / "best_review.json", {})
    return {f for f in best.get("picks", {}) if marks.get(f, True)} | {f for f, v in marks.items() if v}


def best_final(run, state=None):
    """Only keepers appear in Best. None when the Best step has not run."""
    picked = best_marked(run)
    if picked is None:
        return None
    state = state or load_json(W(run) / "state.json", {})
    kept = {p["file"] for g in state["groups"] for p in g["photos"] if p.get("final") == "keep"}
    return picked & kept


def sync_best(run, state=None):
    """Make Best/ hold exactly the Best set (links to the originals, so no extra disk space).
    A photo leaves Best/ only when its original is safely in _work/originals."""
    final = best_final(run, state)
    if final is None:
        return None
    folder = run / "Best"
    folder.mkdir(exist_ok=True)
    for f in final:
        dst = folder / f
        if not dst.exists():
            try:
                os.link(W(run) / "originals" / f, dst)
            except OSError:
                shutil.copy2(W(run) / "originals" / f, dst)
    for old in folder.iterdir():
        if old.is_file() and old.name not in final and (W(run) / "originals" / old.name).exists():
            old.unlink()                              # only our own link; the photo stays in Keepers
    return final


def best_pending(run):
    """The Best step started but some sheets have no answer yet (plan limit or closed window)."""
    for f in (W(run) / "batches").glob("best_*.json"):
        if not f.name.endswith(".task.md"):
            d = load_json(f, {})
            if d.get("output") and not (W(run) / d["output"]).exists():
                return True
    return False


def cmd_best(a):
    """Pick the standouts among the keepers into Best/. Continues where it stopped; --redo starts over
    (a reviewed run's stars become the answer key and the new picks are compared with them)."""
    check_model_args(a)
    run = resolve_run(a.run)
    st = load_json(W(run) / "state.json", {})
    cfg = CONFIG.get("best", {})
    if not st.get("finished"):
        sys.exit("The first cull of this run is not finished yet, so there are no keepers to choose from.")
    redo = getattr(a, "redo", False)
    best_path = W(run) / "best.json"
    if best_path.exists() and not redo and not best_pending(run):
        log(f"Best: already done ({len(best_final(run, st) or [])} photos). Use --redo to pick again.")
        return "done"
    if redo:
        fb = load_json(W(run) / "feedback.json", {})
        if best_path.exists() and fb.get("review_done"):
            save_json(W(run) / "best_reference.json", {"saved": dt.datetime.now().isoformat(),
                                                       "best": sorted(best_final(run, st) or [])})
            log("Saved your reviewed Best photos as the answer key.")
        for old in list((W(run) / "batches").glob("best_*")) + list((W(run) / "best").glob("*.json")):
            old.unlink()                              # our own working files only
    keepers = sorted((p for g in st["groups"] for p in g["photos"] if p.get("final") == "keep"),
                     key=lambda p: p["time"])
    if not keepers:
        log("Best: no keepers in this run.")
        return "done"
    # The model: asked for now, else the one the Best step started with, else the run's own model.
    saved = load_json(W(run) / "best_model.json", None)
    asked = getattr(a, "model", None)
    if saved and not redo and best_pending(run):
        model = saved
    else:
        jm = st.get("judge_model") or {"agent": CONFIG["judge"]["agent"],
                                       **CONFIG["judge"]["tiers"][CONFIG["judge"]["agent"]]["escalate"]}
        agent = getattr(a, "agent", None) or jm.get("agent", "codex")
        default = jm if jm.get("agent", "codex") == agent else \
            dict(CONFIG["judge"]["tiers"][agent]["escalate"], agent=agent)
        effort = getattr(a, "effort", None) or (asked and next(
            (c.get("effort") for c in CONFIG["judge"].get("choices", [])
             if c["model"] == asked and c.get("agent", "codex") == agent), None))
        model = {"agent": agent, "model": asked or default["model"],
                 "effort": effort or ("" if asked else default.get("effort", ""))}
        save_json(W(run) / "best_model.json", model)
    a.agent = model["agent"]
    a.parallel = getattr(a, "parallel", None) or CONFIG["judge"]["parallel"]
    per_sheet = cfg.get("per_sheet", 12)
    per_batch = cfg.get("sheets_per_batch", 2)
    sheets = [keepers[i:i + per_sheet] for i in range(0, len(keepers), per_sheet)]
    (W(run) / "best_sheets").mkdir(exist_ok=True)
    (W(run) / "best").mkdir(exist_ok=True)
    groups = []
    for k, photos in enumerate(sheets, 1):
        sid = f"B{k:02d}"
        labelled = [dict(p, label=LABELS[i]) for i, p in enumerate(photos)]
        groups.append({"group": sid, "kind": "best", "sheet": f"best_sheets/{sid}.jpg",
                       "photos": [{"label": q["label"], "file": q["file"]} for q in labelled],
                       "_draw": labelled})
    todo_draw = [g for g in groups if not (W(run) / g["sheet"]).exists()]
    if todo_draw:
        with cf.ProcessPoolExecutor(max_workers=CONFIG.get("workers") or None) as ex:
            list(ex.map(_sheet_job, [(g["group"], [dict(q, preview_abs=W(run) / q["preview"]) for q in g["_draw"]],
                                      W(run) / g["sheet"],
                                      f"Sheet {g['group']}: keepers, in the order they were taken", "hd")
                                     for g in todo_draw]))
    jobs = []
    for b in range(0, len(groups), per_batch):
        n = b // per_batch + 1
        path = W(run) / "batches" / f"best_{n}.json"
        data = {"batch": n, "output": f"best/best_{n}.json",
                "groups": [{k: v for k, v in g.items() if k != "_draw"} for g in groups[b:b + per_batch]]}
        save_json(path, data)
        if not (W(run) / data["output"]).exists():
            jobs.append((path, data, "best"))
    progress(step="best", status="running", run=run.name, steps={"best": [len(groups) - len(jobs), len(groups)]},
             model=model_name(model, label=True))
    log(f"Best: {model_name(model)} picks the standouts from {len(keepers)} keepers "
        f"({len(groups)} sheets).")
    t0 = dt.datetime.now()
    before = plan_usage() if model["agent"] == "codex" else None
    c_before = claude_plan() if model["agent"] == "claude" else None
    result = run_jobs(run, jobs, a, kind="best", tiers={"best": model},
                      extra={"total": len(keepers), "share": cfg.get("share", "15 to 25%"), "per_sheet": per_sheet})
    if jobs:
        used = measure_usage(model["agent"], before, c_before, result, t0)
        if result["limit"] is None:                # per photo of the whole run, so it adds to the cull's figure
            record_usage(run, "best", model, round(sum(len(g["photos"]) for g in st["groups"])
                                                   * sum(len(gg["photos"]) for _, d, _ in jobs for gg in d["groups"])
                                                   / len(keepers)), used, result["usage"]["tokens"])
    who = "Claude" if model["agent"] == "claude" else "Codex"
    if result["limit"]:
        msg = (f"{who} is not signed in on this computer yet. Sign in once, then click Continue."
               if result["limit"] == "after signing in" else
               "Every AI batch failed. Ask Claude to look at the logs in _work/batches."
               if result["limit"] == "after the problem is fixed" else
               f"Your plan's 5-hour limit is reached. {who} says: try again {result['limit']}.")
        progress(status="paused", message="The keepers are ready; only the Best step waits. " + msg + " Nothing is lost.")
        log("Best: paused. " + msg + " The Keepers folder is complete; Best continues next time.")
        return "paused"
    # Merge: the AI's picks with its reasons, by file name.
    picks = {}
    for g in groups:
        out = load_json(W(run) / "best" / f"best_{(groups.index(g)) // per_batch + 1}.json", {})
        v = out.get(g["group"]) or {}
        labels = {q["label"]: q["file"] for q in g["photos"]}
        why = v.get("why") or {}
        for lab in v.get("best", []) or []:
            if lab in labels:
                picks[labels[lab]] = str(why.get(lab, ""))
    missing = [g["group"] for g in groups
               if not (W(run) / "best" / f"best_{groups.index(g) // per_batch + 1}.json").exists()]
    save_json(best_path, {"model": model_name(model), "when": dt.datetime.now().isoformat(timespec="minutes"),
                          "keepers": len(keepers), "picks": picks, "missing": missing})
    if redo and (W(run) / "best_review.json").exists():
        (W(run) / "best_review.json").unlink()        # new picks: the old stars no longer apply
    final = sync_best(run) or set()
    write_feedback(run)
    if missing:
        log(f"Best: no answer yet for sheet {', '.join(missing)} (see _work/batches/best_*.log). "
            f"Start the flow again to finish them; the rest is kept.")
    log(f"Best: {len(final)} of {len(keepers)} keepers ({len(final) / len(keepers):.0%}). Folder: {run / 'Best'}")
    ref = load_json(W(run) / "best_reference.json", {}).get("best")
    if redo and ref is not None:
        ref = set(ref)
        hit = len(final & ref)
        log(f"Compared with your reviewed Best: {hit} of your {len(ref)} Best photos picked, "
            f"{len(final - ref)} extra.")
        tests = load_json(W(run) / "model_tests.json", [])
        tests.append({"step": "best", "model": model_name(model), "when": dt.datetime.now().isoformat(timespec="minutes"),
                      "your_best": len(ref), "picked": len(final), "hit": hit, "extra": len(final - ref),
                      "minutes": round((dt.datetime.now() - t0).total_seconds() / 60, 1),
                      "cost_usd": round(result["usage"]["cost"], 3) if model["agent"] == "claude" else None})
        save_json(W(run) / "model_tests.json", tests)
    progress(status="done", step="review", run=run.name, best=len(final))
    return "done"


def is_paused(run):
    """A run whose AI step stopped part-way (plan limit or closed window)."""
    for f in (W(run) / "batches").glob("*.json"):
        if f.stem.split("_")[0] in ("batch", "esc"):
            d = load_json(f, {})
            if d.get("output") and not (W(run) / d["output"]).exists():
                return True
    return False


def cmd_rejudge(a):
    """Redo the AI picks of a run with the current rules, model and sheet style.
    If the last redo was paused (plan limit), continue it instead of starting over."""
    check_model_args(a)
    run = resolve_run(a.run)
    if is_paused(run):
        log(f"Continuing the paused AI step for {run.name}.")
        a.run, a.redo = run.name, False
        if cmd_judge(a) != "paused" and not getattr(a, "no_review", False):
            a.port, a.no_browser = 8765, False
            cmd_review(a)
        return
    st = load_json(W(run) / "state.json", {})
    # Your reviewed picks from a quality (strong) run become the answer key for cheaper setups.
    ref_path = W(run) / "reference.json"
    finals = {p["file"]: p["final"] for sg in st["groups"] for p in sg["photos"] if "final" in p}
    reviewed = load_json(W(run) / "feedback.json", {}).get("review_done")
    if finals and st.get("finished") and reviewed:   # only a finished review becomes the answer key
        save_json(ref_path, {"mode": st.get("mode"), "saved": dt.datetime.now().isoformat(),
                             "picks": finals,
                             "one_of": load_json(ref_path, {}).get("one_of", [])})
        log(f"Saved your reviewed picks ({len(finals)} photos) as the answer key.")
    photos = [p for sg in st["groups"] for p in sg["photos"]]
    st["groups"] = build_groups(photos)                 # regroup with the current rules
    for old in (W(run) / "sheets").glob("*.jpg"):
        old.unlink()                                    # our own working files only
    n = make_sheets(run, st["groups"])
    draft = {}
    st["finished"] = False
    st["mode"] = getattr(a, "mode", None) or CONFIG["judge"].get("mode", "tiered")
    st.pop("judge_model", None)                         # a redo uses the model asked for now
    save_json(W(run) / "state.json", st)
    save_json(W(run) / "review_draft.json", draft)
    for old in (W(run) / "picks").glob("*.json"):
        old.unlink()                              # our own working files only
    make_batches(run, st["groups"])
    nb = sum(1 for g in st["groups"] if g.get("kind") == "burst")
    ns = sum(len(g["photos"]) for g in st["groups"] if g.get("kind") == "standalone")
    log(f"Regrouped {len(photos)} photos: {nb} bursts to compare, {ns} standalone shots to check.")
    a.run, a.redo = run.name, False
    if cmd_judge(a) != "paused" and not getattr(a, "no_review", False):
        a.port, a.no_browser = 8765, False
        cmd_review(a)


# ---------------------------------------------------------------- go
def cmd_go(a):
    """The whole flow in one command. Continues an unfinished run instead of copying again."""
    check_model_args(a)
    runs = sorted((p for p in LIBRARY.glob("*") if (p / "_work" / "state.json").exists()),
                  key=lambda p: p.stat().st_mtime)
    # Any run that is not finished yet (not only the newest one) is continued first.
    open_runs = [r for r in runs if not load_json(r / "_work" / "state.json", {}).get("finished")
                 or is_paused(r) or best_pending(r)]
    if open_runs and a.source == "auto" and not (a.date_from or a.date_to):
        run = open_runs[-1]
        log(f"Continuing the unfinished run {run.name} (photos already copied).")
    else:
        run = cmd_prepare(a)
    if run is None:
        return
    st = load_json(W(run) / "state.json", {})
    a.run, a.redo = run.name, False
    if not st.get("finished") or is_paused(run):      # a run whose keepers are done skips straight to Best
        if cmd_judge(a) == "paused":
            return
    if CONFIG.get("best", {}).get("enabled") and load_json(W(run) / "state.json", {}).get("finished"):
        if cmd_best(a) == "paused":
            return
    if load_json(W(run) / "state.json", {}).get("finished") and not getattr(a, "no_review", False):
        a.run, a.port, a.no_browser = run.name, 8765, False
        cmd_review(a)


# ------------------------------------------------------------------ status
def cmd_status(a):
    if a.run:
        run = resolve_run(a.run)
        st = load_json(W(run) / "state.json", {})
        undecided = [g["id"] for g in st["groups"] if g["decision"] is None]
        n = sum(len(g["photos"]) for g in st["groups"])
        log(f"{run.name}: {n} photos, {len(st['groups'])} scenes, "
            f"{len(undecided)} undecided, finished={st.get('finished')}")
        return
    for p in sorted(LIBRARY.glob("*/_work/state.json")):
        st = load_json(p, {})
        log(f"{st['run']}: finished={st.get('finished')}")


def main():
    if sys.stdout is None:                               # started without a console (pythonw, the shortcut)
        sys.stdout = sys.stderr = open(ROOT / "_home.log", "a", encoding="utf-8", buffering=1)
    ap = argparse.ArgumentParser(description="PhotoCull")
    sub = ap.add_subparsers(dest="cmd", required=True)
    date = dt.date.fromisoformat
    p = sub.add_parser("go"); p.add_argument("source", nargs="?", default="auto")
    p.add_argument("--from", dest="date_from", type=date)
    p.add_argument("--to", dest="date_to", type=date)
    p.add_argument("--batches", type=int)
    p.add_argument("--agent", choices=["codex", "claude"])
    p.add_argument("--parallel", type=int, default=CONFIG["judge"]["parallel"])
    p.add_argument("--mode", choices=["tiered", "strong"])
    p.add_argument("--model", help="the model that judges every group, e.g. gpt-6.3-astra")
    p.add_argument("--effort", help="its reasoning level, e.g. high")
    p.add_argument("--no-review", action="store_true", help="used by the start page")
    p.set_defaults(fn=cmd_go)
    p = sub.add_parser("prepare"); p.add_argument("source", nargs="?", default="auto")
    p.add_argument("--from", dest="date_from", type=date)
    p.add_argument("--to", dest="date_to", type=date)
    p.add_argument("--batches", type=int)
    p.set_defaults(fn=cmd_prepare)
    p = sub.add_parser("judge"); p.add_argument("run", nargs="?", default="latest")
    p.add_argument("--agent", choices=["codex", "claude"])
    p.add_argument("--parallel", type=int, default=CONFIG["judge"]["parallel"])
    p.add_argument("--redo", action="store_true")
    p.add_argument("--mode", choices=["tiered", "strong"])
    p.add_argument("--model", help="the model that judges every group, e.g. gpt-6.3-astra")
    p.add_argument("--effort", help="its reasoning level, e.g. high")
    p.set_defaults(fn=cmd_judge)
    p = sub.add_parser("rejudge"); p.add_argument("run", nargs="?", default="latest")
    p.add_argument("--no-review", action="store_true", help="do not open the review page afterwards")
    p.add_argument("--agent", choices=["codex", "claude"])
    p.add_argument("--parallel", type=int, default=CONFIG["judge"]["parallel"])
    p.add_argument("--mode", choices=["tiered", "strong"])
    p.add_argument("--model", help="the model that judges every group, e.g. gpt-6.3-astra")
    p.add_argument("--effort", help="its reasoning level, e.g. high")
    p.set_defaults(fn=cmd_rejudge)
    p = sub.add_parser("best"); p.add_argument("run", nargs="?", default="latest")
    p.add_argument("--redo", action="store_true", help="pick again (a reviewed run's stars become the answer key)")
    p.add_argument("--agent", choices=["codex", "claude"])
    p.add_argument("--parallel", type=int, default=CONFIG["judge"]["parallel"])
    p.add_argument("--model", help="the model that picks, e.g. gpt-6.3-astra (default: the run's own model)")
    p.add_argument("--effort", help="its reasoning level, e.g. high")
    p.set_defaults(fn=cmd_best)
    p = sub.add_parser("merge"); p.add_argument("run", nargs="?", default="latest")
    p.set_defaults(fn=lambda a: merge_picks(resolve_run(a.run)))
    p = sub.add_parser("review"); p.add_argument("run", nargs="?", default="latest")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    p.set_defaults(fn=cmd_review)
    p = sub.add_parser("learn"); p.add_argument("run")
    p.add_argument("groups", nargs="+")
    p.set_defaults(fn=cmd_learn)
    p = sub.add_parser("home"); p.add_argument("--no-browser", action="store_true")
    p.set_defaults(fn=cmd_home)
    p = sub.add_parser("status"); p.add_argument("run", nargs="?")
    p.set_defaults(fn=cmd_status)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
