#!/usr/bin/env python3
"""Check CanonMod test photos: what frame each has, its colour, and the film look.

  python3 tools/check_photos.py backups/fieldtest-2026-11-26    (folder with IMG_*.JPG + ROLL.CSV)

Prints one line per photo and writes <folder>/contact_sheet.jpg and report.json.
Measurements (on the A590's 3264x2448 JPEG):
  frame   which edges are a flat colour (frame paint is perfectly flat; photos aren't),
          their thickness as % of the height, and that colour
  look    colourfulness (0 = black & white) and contrast of the picture area
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FLAT = 6.0          # std-dev below this = painted (flat) area


def flat_run(strips):
    """How far in from an edge the paint stays flat: strips is a list of pixel rows/cols (N x len x 3)."""
    n = 0
    for s in strips:
        if s.std(axis=0).mean() < FLAT:
            n += 1
        else:
            break
    return n


def edge_depth(a, side, step=4, max_frac=0.3):
    h, w, _ = a.shape
    lim = int((h if side in "tb" else w) * max_frac)
    rows = []
    for i in range(0, lim, step):
        if side == "t":
            s = a[i, w // 8: -w // 8]
        elif side == "b":
            s = a[h - 1 - i, w // 8: -w // 8]
        elif side == "l":
            s = a[h // 8: -h // 8, i]
        else:
            s = a[h // 8: -h // 8, w - 1 - i]
        rows.append(s)
    return flat_run(rows) * step


def frame_colour(a, side, depth):
    h, w, _ = a.shape
    d = max(4, depth // 2)
    if side == "t":
        reg = a[2:d, w // 8: -w // 8]
    elif side == "b":
        reg = a[h - d: h - 2, w // 8: -w // 8]
    elif side == "l":
        reg = a[h // 8: -h // 8, 2:d]
    else:
        reg = a[h // 8: -h // 8, w - d: w - 2]
    return tuple(int(v) for v in np.median(reg.reshape(-1, 3), axis=0))


def guess_frame(dep, h, w):
    t, b, l, r = (dep[k] / h * 100 if k in "tb" else dep[k] / h * 100 for k in "tblr")
    if max(t, b, l, r) < 0.5:
        return "none"
    if l > 15 and r > 15 and t < 2 and b < 2:
        return "half"
    if t > 8 and b > 8 and l < 3 and r < 3:
        return "cinema"
    if b > 12 and t > 4 and l > 2:
        return "instax"
    if t > 2 and b > 2 and l > 0.8 and r > 0.8:
        return "border/rounded/stamp"
    return "partial?"


def look(a, dep):
    h, w, _ = a.shape
    t, b, l, r = dep["t"], dep["b"], dep["l"], dep["r"]
    core = a[t + h // 10: h - b - h // 10, l + w // 10: w - r - w // 10].astype(np.float32)
    mx, mn = core.max(axis=2), core.min(axis=2)
    colourful = float((mx - mn).mean())            # 0 for perfect greys
    lum = core @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    contrast = float(np.percentile(lum, 95) - np.percentile(lum, 5))
    return round(colourful, 1), round(contrast, 1), [int(v) for v in core.reshape(-1, 3).mean(axis=0)]


def main():
    folder = Path(sys.argv[1])
    roll = {}
    if (folder / "ROLL.CSV").exists():
        for row in csv.reader((folder / "ROLL.CSV").read_text().splitlines()):
            if row and row[0].isdigit():
                roll[int(row[0])] = row
    report = []
    for p in sorted(folder.glob("IMG_*.JPG")):
        n = int(p.stem[4:])
        a = np.asarray(Image.open(p).convert("RGB"))
        h, w, _ = a.shape
        dep = {k: edge_depth(a, k) for k in "tblr"}
        kind = guess_frame(dep, h, w)
        cols = {k: frame_colour(a, k, dep[k]) for k in "tblr" if dep[k] > 0}
        colourful, contrast, mean = look(a, dep)
        rec = roll.get(n)
        report.append({
            "file": p.name, "recipe": rec[1] if rec else None, "half": (rec[4] if rec and len(rec) > 4 else None) or None,
            "frame_guess": kind, "edge_pct": {k: round(v / h * 100, 1) for k, v in dep.items()},
            "frame_rgb": cols, "colourful": colourful, "contrast": contrast, "mean_rgb": mean,
        })
        e = report[-1]["edge_pct"]
        print(f"{p.name}  {str(report[-1]['recipe']):12} frame={kind:22} edges t{e['t']:>4} b{e['b']:>4} l{e['l']:>4} r{e['r']:>4}%"
              f"  paint={list(cols.values())[:1]}  colourful={colourful:5}  contrast={contrast:5}")
    (folder / "report.json").write_text(json.dumps(report, indent=1))

    # contact sheet
    tw, th, pad = 400, 300, 10
    cols_n = 5
    rows_n = (len(report) + cols_n - 1) // cols_n
    sheet = Image.new("RGB", (cols_n * (tw + pad) + pad, rows_n * (th + 44) + pad), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 13)
    except OSError:
        font = ImageFont.load_default()
    for i, r in enumerate(report):
        im = Image.open(folder / r["file"]).convert("RGB").resize((tw, th))
        x, y = pad + (i % cols_n) * (tw + pad), pad + (i // cols_n) * (th + 44)
        sheet.paste(im, (x, y))
        d.text((x, y + th + 4), f"{r['file'][4:8]} {r['recipe'] or '-'} {r['half'] or ''}", fill=(240, 240, 240), font=font)
        d.text((x, y + th + 22), f"{r['frame_guess']}  col {r['colourful']}", fill=(170, 170, 170), font=font)
    sheet.save(folder / "contact_sheet.jpg", quality=88)
    print(f"-> {folder / 'contact_sheet.jpg'}, report.json")


if __name__ == "__main__":
    main()
