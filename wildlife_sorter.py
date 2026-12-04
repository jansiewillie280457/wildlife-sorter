#!/usr/bin/env python3
"""
Wildlife Sorter - sorts wildlife photos into species folders and adds species keywords.

It uses BioCLIP 2, a free AI model trained on hundreds of thousands of species,
and only lets it choose from the animals in species.csv (edit that file to add more).
Everything runs on this Mac; no photos are uploaded anywhere.

Your original photos are never moved or changed (unless you choose --tag-originals,
which only adds keywords to them). Sorted COPIES go into the output folder:

    Output/Mammals/Leopard/...
    Output/Birds/Lilac-breasted Roller/...
    Output/_Check me/<best guess>/...     (the AI was not sure)
    Output/_No animal/...                 (landscapes, cars, people, ...)

You can stop at any time (Ctrl+C or close the window) and run again: it carries on
where it stopped, using the log file _sorting_log.csv in the output folder.
"""
import argparse
import csv
import hashlib
import io
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".heif"}
RAW_EXTS = {".cr2", ".cr3", ".nef", ".arw", ".orf", ".raf", ".rw2", ".dng", ".pef", ".srw"}
# Formats exiftool can write keywords into directly; RAW files get a .xmp sidecar instead
# (Lightroom and Bridge read .xmp sidecars).
EMBED_KEYWORD_EXTS = {".jpg", ".jpeg", ".tif", ".tiff", ".png", ".heic", ".heif", ".dng"}

NO_ANIMAL_PROMPTS = {
    "Landscape": "a photo of a landscape with no animals",
    "Sky or sunset": "a photo of the sky or a sunset",
    "Vehicle": "a photo of a car or safari vehicle",
    "People": "a photo of people",
    "Trees and plants": "a photo of trees and plants",
    "Flowers": "a photo of flowers",
    "Buildings or camp": "a photo of a building, tent or campsite",
    "Road": "a photo of a dirt road",
    "Water": "a photo of a river or waterhole with no animals",
}

MODELS = {
    "bioclip-2": "hf-hub:imageomics/bioclip-2",   # most accurate (ViT-L/14)
    "bioclip": "hf-hub:imageomics/bioclip",       # about 3x faster, a bit less accurate
}

LOG_NAME = "_sorting_log.csv"
LOG_FIELDS = ["source", "copy", "group", "species", "scientific_name", "confidence",
              "status", "second_guess", "second_confidence", "third_guess", "third_confidence"]


# ----------------------------------------------------------------------------- labels
class Label:
    def __init__(self, group, common, scientific):
        self.group, self.common, self.scientific = group, common, scientific

    @property
    def is_animal(self):
        return self.group != "_No animal"

    def keywords(self):
        if not self.is_animal:
            return []
        kws = [self.common.upper()]
        group_kw = {"Mammals": "MAMMAL", "Birds": "BIRD", "Reptiles": "REPTILE",
                    "Frogs": "FROG", "Insects and Spiders": "INSECT"}.get(self.group, self.group.upper())
        kws.append(group_kw)
        if " " in self.scientific:  # only real binomial names, not "Chiroptera"
            kws.append(self.scientific)
        return kws


def load_labels(species_csv):
    labels = []
    with open(species_csv, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            common = (row.get("common_name") or "").strip()
            if not common or common.startswith("#"):
                continue
            labels.append(Label((row.get("group") or "Other").strip(), common,
                                (row.get("scientific_name") or "").strip()))
    if not labels:
        sys.exit(f"No species found in {species_csv}")
    for name in NO_ANIMAL_PROMPTS:
        labels.append(Label("_No animal", name, ""))
    return labels


def prompts_for(label):
    if not label.is_animal:
        return [NO_ANIMAL_PROMPTS[label.common]]
    p = [f"a photo of {label.common}."]
    if label.scientific:
        p.append(f"a photo of {label.scientific}.")
        p.append(f"a photo of {label.scientific}, also known as {label.common}.")
    return p


def safe_name(s):
    return "".join(c for c in s if c not in '/\\:*?"<>|').strip() or "Unknown"


# ----------------------------------------------------------------------------- model
class Classifier:
    def __init__(self, model_key, labels, cache_dir):
        import torch
        import open_clip
        self.torch = torch
        if torch.backends.mps.is_available():
            self.device = "mps"        # Apple Silicon graphics chip
        elif torch.cuda.is_available():
            self.device = "cuda"
        else:
            self.device = "cpu"
        name = MODELS[model_key]
        print(f"Loading AI model {model_key} on {self.device} (first time downloads ~1-2 GB)...")
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(name)
        self.model = self.model.to(self.device).eval()
        self.labels = labels
        self.text_features = self._text_features(open_clip.get_tokenizer(name), model_key, cache_dir)

    def _text_features(self, tokenizer, model_key, cache_dir):
        torch = self.torch
        key = hashlib.sha1(("v2|" + model_key + "|" + "|".join(
            f"{l.group}/{l.common}/{l.scientific}" for l in self.labels)).encode()).hexdigest()[:16]
        cache = Path(cache_dir) / f"text_{key}.pt"
        if cache.exists():
            return torch.load(cache, map_location=self.device)
        print(f"Preparing {len(self.labels)} species names (only needed once)...")
        feats = []
        with torch.no_grad():
            for lab in self.labels:
                tokens = tokenizer(prompts_for(lab)).to(self.device)
                f = self.model.encode_text(tokens)
                f = f / f.norm(dim=-1, keepdim=True)
                f = f.mean(dim=0)
                feats.append(f / f.norm())
        feats = torch.stack(feats)
        cache.parent.mkdir(parents=True, exist_ok=True)
        torch.save(feats.cpu(), cache)
        return feats

    def classify(self, images):
        """images: list of PIL images -> list of [(label_index, probability), ...] top 3"""
        torch = self.torch
        # Look twice: the whole photo, and zoomed in on the middle (where the
        # photographer usually puts the animal). Small birds get far more detail.
        views = []
        for im in images:
            w, h = im.size
            cw, ch = int(w * 0.55), int(h * 0.55)
            left, top = (w - cw) // 2, (h - ch) // 2
            views.append(self.preprocess(im))
            views.append(self.preprocess(im.crop((left, top, left + cw, top + ch))))
        batch = torch.stack(views).to(self.device)
        with torch.no_grad():
            f = self.model.encode_image(batch)
            f = f / f.norm(dim=-1, keepdim=True)
            logits = 100.0 * f @ self.text_features.T
            p = logits.softmax(dim=-1).cpu().view(len(images), 2, -1)
            # use whichever view the AI is more certain about, blended with the other
            sure = p.max(dim=-1).values                      # [n, 2]
            wts = torch.softmax(sure * 4, dim=1).unsqueeze(-1)
            probs = (p * wts).sum(dim=1)
        out = []
        for p in probs:
            vals, idx = p.topk(3)
            out.append([(int(i), float(v)) for i, v in zip(idx, vals)])
        return out


# ----------------------------------------------------------------------------- images
def load_image(path):
    from PIL import Image, ImageOps
    ext = path.suffix.lower()
    if ext in RAW_EXTS:
        import rawpy
        with rawpy.imread(str(path)) as raw:
            thumb = raw.extract_thumb()
        if thumb.format == rawpy.ThumbFormat.JPEG:
            img = Image.open(io.BytesIO(thumb.data))
        else:
            img = Image.fromarray(thumb.data)
    else:
        img = Image.open(path)
    img.draft("RGB", (900, 900))  # decode big JPEGs at reduced size: much faster
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    img.thumbnail((900, 900))
    return img


def find_photos(sources, exclude):
    exclude = exclude.resolve()
    for src in sources:
        for root, dirs, files in os.walk(src):
            rootp = Path(root).resolve()
            if rootp == exclude or exclude in rootp.parents:
                dirs[:] = []
                continue
            dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                             and " - Sorted" not in d          # our own output folders
                             and not d.endswith((".photoslibrary", ".lrlibrary", ".lrdata")))
            for fn in sorted(files):
                if fn.startswith("."):
                    continue
                p = Path(root) / fn
                if p.suffix.lower() in PHOTO_EXTS | RAW_EXTS:
                    yield p


# ----------------------------------------------------------------------------- keywords
def find_exiftool():
    local = HERE / "exiftool" / "exiftool"
    if local.exists():
        return ["perl", str(local)]
    found = shutil.which("exiftool")
    return [found] if found else None


class ExifTool:
    """Keeps one exiftool running and feeds it files (fast for tens of thousands of files)."""

    def __init__(self, cmd):
        self.p = subprocess.Popen(cmd + ["-stay_open", "True", "-@", "-"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, encoding="utf-8")

    def run(self, args):
        self.p.stdin.write("\n".join(args) + "\n-execute\n")
        self.p.stdin.flush()
        out = []
        while True:
            line = self.p.stdout.readline()
            if not line or line.strip() == "{ready}":
                break
            out.append(line)
        return "".join(out)

    def add_keywords(self, path, keywords):
        if not keywords:
            return
        kw_args = []
        for k in keywords:
            # "-=" then "+=" adds the keyword without making duplicates
            kw_args += [f"-XMP-dc:Subject-={k}", f"-XMP-dc:Subject+={k}"]
        ext = path.suffix.lower()
        if ext in EMBED_KEYWORD_EXTS:
            if ext in {".jpg", ".jpeg", ".tif", ".tiff"}:
                for k in keywords:
                    kw_args += [f"-IPTC:Keywords-={k}", f"-IPTC:Keywords+={k}"]
                kw_args += ["-IPTC:CodedCharacterSet=UTF8"]
            self.run(["-overwrite_original", "-P"] + kw_args + [str(path)])
        else:  # RAW: write a Lightroom-style sidecar  IMG_1234.xmp
            sidecar = path.with_suffix(".xmp")
            if sidecar.exists():
                self.run(["-overwrite_original"] + kw_args + [str(sidecar)])
            else:
                self.run(["-o", str(sidecar)] + kw_args + [str(path)])

    def close(self):
        try:
            self.p.stdin.write("-stay_open\nFalse\n")
            self.p.stdin.flush()
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()


# ----------------------------------------------------------------------------- sorting
def unique_destination(folder, src):
    """Never overwrite: cameras reuse file names (IMG_0001 comes round again)."""
    dest = folder / src.name
    if not dest.exists():
        return dest
    parent_tag = safe_name(src.parent.name)
    dest = folder / f"{src.stem} ({parent_tag}){src.suffix}"
    n = 2
    while dest.exists():
        dest = folder / f"{src.stem} ({parent_tag} {n}){src.suffix}"
        n += 1
    return dest


def read_log(log_path):
    done = set()
    if log_path.exists():
        with open(log_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                done.add(row["source"])
    return done


def main():
    ap = argparse.ArgumentParser(description="Sort wildlife photos into species folders.")
    ap.add_argument("sources", nargs="*", help="Folder(s) with photos")
    ap.add_argument("output", nargs="?", help="Folder for the sorted copies")
    ap.add_argument("--threshold", type=float, default=0.50,
                    help="How sure the AI must be (0-1) before a photo goes straight into a "
                         "species folder. Lower = fewer 'Check me' photos but more mistakes.")
    ap.add_argument("--model", choices=MODELS, default="bioclip-2")
    ap.add_argument("--move", action="store_true",
                    help="MOVE photos instead of copying (saves disk space).")
    ap.add_argument("--no-copy", action="store_true",
                    help="Do not copy at all: only write keywords and the log.")
    ap.add_argument("--tag-originals", action="store_true",
                    help="Also add species keywords to your original files.")
    ap.add_argument("--species", default=str(HERE / "species.csv"))
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0, help="Only do this many photos (for a test).")
    ap.add_argument("--download-only", action="store_true", help="Just download the AI model.")
    ap.add_argument("--status-file", help="Write progress here (used by the Wildlife Sorter app).")
    args = ap.parse_args()

    def report(text):
        if not args.status_file:
            return
        try:
            tmp = args.status_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text + "\n")
            os.replace(tmp, args.status_file)
        except Exception:
            pass

    labels = load_labels(args.species)

    if args.download_only:
        Classifier(args.model, labels, HERE / "cache")
        print("Model ready.")
        return

    if len(args.sources) < 2 and not args.output:
        ap.error("give at least one source folder and an output folder")
    if args.output is None:
        args.output = args.sources.pop()
    sources = [Path(s).expanduser() for s in args.sources]
    out = Path(args.output).expanduser()
    for s in sources:
        if not s.is_dir():
            sys.exit(f"Folder not found: {s}")
    out.mkdir(parents=True, exist_ok=True)

    log_path = out / LOG_NAME
    done = read_log(log_path)
    print("Looking for photos...")
    report("FINDING")
    todo = [p for p in find_photos(sources, out) if str(p) not in done]
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(done)} photos already done earlier, {len(todo)} to do now.")
    if not todo:
        print("Nothing to do.")
        report("DONE\nNo new photos to sort - this folder was already done." if done
               else "DONE\nNo photos (JPG, HEIC, TIFF or RAW) were found in this folder.")
        return
    report(f"LOADING 0 {len(todo)}")

    exif_cmd = find_exiftool()
    exif = ExifTool(exif_cmd) if exif_cmd else None
    if not exif:
        print("WARNING: exiftool not found - photos will be sorted but keywords not added.")

    clf = Classifier(args.model, labels, HERE / "cache")

    new_log = not log_path.exists()
    log_f = open(log_path, "a", newline="", encoding="utf-8")
    log = csv.DictWriter(log_f, fieldnames=LOG_FIELDS)
    if new_log:
        log.writeheader()

    # Load images in background threads while the AI works on the previous batch.
    def safe_load(p):
        try:
            return p, load_image(p), None
        except Exception as e:
            return p, None, e

    pool = ThreadPoolExecutor(max_workers=max(2, (os.cpu_count() or 4) - 2))
    q = queue.Queue(maxsize=4)

    def producer():
        for i in range(0, len(todo), args.batch):
            q.put(list(pool.map(safe_load, todo[i:i + args.batch])))
        q.put(None)

    threading.Thread(target=producer, daemon=True).start()

    counts, n, start = {}, 0, time.time()
    try:
        while True:
            items = q.get()
            if items is None:
                break
            good = [(p, im) for p, im, err in items if im is not None]
            for p, im, err in items:
                if err is not None:
                    print(f"  could not read {p.name}: {err}")
                    log.writerow({"source": str(p), "status": "unreadable"})
            results = clf.classify([im for _, im in good]) if good else []
            for (src, _), top in zip(good, results):
                best_i, best_p = top[0]
                lab = labels[best_i]
                if not lab.is_animal:
                    status, folder = "no animal", out / "_No animal"
                elif best_p >= args.threshold:
                    status, folder = "sorted", out / safe_name(lab.group) / safe_name(lab.common)
                else:
                    status, folder = "check", out / "_Check me" / safe_name(lab.common)

                dest = ""
                if not args.no_copy:
                    folder.mkdir(parents=True, exist_ok=True)
                    d = unique_destination(folder, src)
                    if args.move:
                        shutil.move(str(src), d)
                    else:
                        shutil.copy2(src, d)
                    sidecar = src.with_suffix(".xmp")       # bring Lightroom edits along
                    if sidecar.exists() and src.suffix.lower() in RAW_EXTS:
                        (shutil.move if args.move else shutil.copy2)(str(sidecar), d.with_suffix(".xmp"))
                    dest = str(d)

                if exif:
                    kws = lab.keywords()
                    if status == "check":
                        kws = kws + ["CHECK ID"]
                    try:
                        if dest:
                            exif.add_keywords(Path(dest), kws)
                        if args.tag_originals and not args.move:
                            exif.add_keywords(src, kws)
                    except Exception as e:
                        print(f"  keywords failed for {src.name}: {e}")

                row = {"source": str(src), "copy": dest, "group": lab.group,
                       "species": lab.common, "scientific_name": lab.scientific,
                       "confidence": f"{best_p:.2f}", "status": status}
                for k, (i, pr) in zip(["second", "third"], top[1:]):
                    row[f"{k}_guess"], row[f"{k}_confidence"] = labels[i].common, f"{pr:.2f}"
                log.writerow(row)
                key = lab.common if status == "sorted" else f"[{status}]"
                counts[key] = counts.get(key, 0) + 1

            n += len(items)
            log_f.flush()
            rate = n / max(time.time() - start, 1e-6)
            left = (len(todo) - n) / rate if rate else 0
            eta = f"{int(left // 3600)}h {int(left % 3600 // 60)}m"
            print(f"\r{n}/{len(todo)} photos  |  {rate:.1f} per second  |  "
                  f"about {eta} left   ", end="", flush=True)
            report(f"RUN {n} {len(todo)} {eta}")
    except KeyboardInterrupt:
        print("\nStopped. Run again to carry on where you left off.")
    finally:
        log_f.close()
        if exif:
            exif.close()
        pool.shutdown(wait=False, cancel_futures=True)

    print("\n\nDone. Summary:")
    summary = sorted(counts.items(), key=lambda kv: -kv[1])
    for k, v in summary:
        print(f"  {v:6d}  {k}")
    lines = [f"{v}  {k.replace('[check]', 'Check me (not sure)').replace('[no animal]', 'No animal')}"
             for k, v in summary]
    extra = f"\n... and {len(lines) - 12} more species" if len(lines) > 12 else ""
    report(f"DONE\nSorted {n} photos.\n\n" + "\n".join(lines[:12]) + extra)
    print(f"\nSorted photos are in: {out}")
    print(f"Full list (with second and third guesses): {log_path}")


if __name__ == "__main__":
    main()
