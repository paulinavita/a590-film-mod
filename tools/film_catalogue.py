#!/usr/bin/env python3
"""Render every film of the proposed shelf (recipes/proposal_films.json) on sample
photos, for the film catalogue page. Uses the camera's own tone-curve maths
(build_curves.look) + an approximation of Canon's saturation setting.

  python3 tools/film_catalogue.py OUTDIR PHOTO1.JPG [PHOTO2.JPG]
      -> OUTDIR/<id>_<n>.jpg + OUTDIR/films.json
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from build_curves import DEFAULT, look  # noqa: E402


def params(f, current):
    """film + Canon custom settings for a proposed or kept film"""
    if f.get("keep"):
        r = current[f["id"]]
        return {**DEFAULT, **r["film"]}, r["camera"].get("custom", {}), r["camera"].get("mycolors") == "B/W", r
    fp = {**DEFAULT, **f["film_params"]}
    cam = f["camera_params"]
    return fp, cam.get("custom", {}), fp.get("bw") or cam.get("mycolors") == "B/W", None


def render(img, fp, custom, bw):
    a = np.asarray(img, np.float32) / 255
    luts = [np.array([look(v / 255, ch, fp) for v in range(256)], np.float32) for ch in "RGB"]
    idx = np.clip((a * 255).round().astype(int), 0, 255)
    out = np.stack([luts[c][idx[..., c]] for c in range(3)], -1)
    sat = fp.get("saturation", 1.0) * (1 + 0.1 * custom.get("saturation", 0))
    L = (out * [0.299, 0.587, 0.114]).sum(-1, keepdims=True)
    out = L if bw else L + (out - L) * sat
    if bw:
        out = np.repeat(out, 3, -1)
    con = custom.get("contrast", 0) * 0.06                      # Canon contrast slider, roughly
    out = 0.5 + (out - 0.5) * (1 + con)
    return Image.fromarray((np.clip(out, 0, 1) * 255).round().astype(np.uint8))


def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    photos = []
    for p in sys.argv[2:]:
        im = Image.open(p).convert("RGB"); w, h = im.size
        im = im.crop((0, int(h * 0.09), w, int(h * 0.91)))         # drop the white frame bars
        im.thumbnail((720, 720))
        photos.append(im)
    current = {r["id"]: r for r in json.loads((ROOT / "recipes" / "recipes.json").read_text())["recipes"]}
    pdata = json.loads((ROOT / "recipes" / "proposal_films.json").read_text())
    prop, sources = pdata["films"], pdata.get("sources", {})
    rows = []
    for f in prop:
        fp, custom, bw, cur = params(f, current)
        for n, ph in enumerate(photos, 1):
            render(ph, fp, custom, bw).save(out / f"{f['id']}_{n}.jpg", quality=84)
        cam = (cur or {}).get("camera") or f.get("camera_params", {})
        rows.append({
            "id": f["id"], "camera": f["camera"], "film": f["film"], "short": f["short"], "group": f["group"],
            "look": f["look"], "keep": bool(f.get("keep")), "source": sources.get(f["id"]),
            "replaces": current[f["replaces"]]["name"] if f.get("replaces") in current else None,
            "warmth": fp["warmth"], "contrast": fp["contrast"], "fade": fp["fade"],
            "saturation": round(fp.get("saturation", 1.0) * (1 + 0.1 * custom.get("saturation", 0)), 2),
            "bw": bool(bw), "flash": cam.get("flash", "auto"), "ev": round(float(cam.get("ev", 0)), 2),
            "iso": str(cam.get("iso", "Auto")), "frame": f.get("frame") or (cur or {}).get("frame") or "film",
        })
    # names of the films that left the shelf: from the shelf before it went live, if saved
    oldp = out / ".." / "old_recipes.json"
    old = {r["id"]: r for r in json.loads(oldp.read_text())["recipes"]} if oldp.exists() else current
    for row, f in zip(rows, prop):
        if f.get("replaces") in old:
            row["replaces"] = old[f["replaces"]]["name"]
    leaving = [r["name"] for i, r in old.items() if i not in {f["id"] for f in prop}
               and i not in {f.get("replaces") for f in prop}]
    replaced = [old[f["replaces"]]["name"] for f in prop if f.get("replaces") in old]
    (out / "films.json").write_text(json.dumps({"films": rows, "replaced": replaced, "leaving": leaving,
                                                "photos": len(photos)}, indent=1))
    print(f"{len(rows)} films x {len(photos)} photos -> {out}; replaced {len(replaced)}, also leaving {len(leaving)}")


if __name__ == "__main__":
    main()
