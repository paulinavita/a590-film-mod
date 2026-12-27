#!/usr/bin/env python3
"""Calibrate the CineStill overlay colours from REAL camera shots.

The overlay (tools/cinestill_strip.py, *.OVL) paints raw values into the sensor
data; Canon's colour processing + the CineStill curve then decide what the JPEG
shows. The colour model used at first was a guess (the strip came out lime and
green-mottled). This measures it instead: decode the overlay that was on the
card, find for every palette colour the photo pixels it painted (stable areas
only, away from edges), and fit

    curve^-1(photo) in linear light  ~=  A @ raw_fractions + b      (3x3 + offset)

Saved to recipes/calib/cinestill_ovl.json; cinestill_strip.py --camera uses it.

  python3 tools/cinestill_calib.py --ovl OLD/CS.OVL IMG_0106.JPG IMG_0107.JPG ...
  python3 tools/cinestill_calib.py --chart IMG_nnnn.JPG     (a shot of the --chart overlay)
"""
import argparse
import json
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import colors as C  # noqa: E402
from build_curves import DEFAULT, look  # noqa: E402

OUT = ROOT / "recipes" / "calib" / "cinestill_ovl.json"
CHART = ROOT / "recipes" / "calib" / "cinestill_chart.json"
CHART_OUT = ROOT / "recipes" / "calib" / "cinestill_chart_measured.json"
BW, BH = 1632, 1224                          # 2x2 blocks of the 3264x2448 JPEG


def cinestill_film():
    r = next(x for x in json.loads((ROOT / "recipes" / "recipes.json").read_text())["recipes"] if x["id"] == "cinestill")
    return {**DEFAULT, **r["film"]}


def inv_curve(v, ch, f):
    """JPEG value after the CineStill curve -> value before it (0..255)"""
    lo, hi = 0.0, 1.0
    for _ in range(30):
        m = (lo + hi) / 2
        if look(m, ch, f) * 255 < v: lo = m
        else: hi = m
    return lo * 255


def to_lin_precurve(rgb, f):
    return [C.srgb_to_lin(inv_curve(v, ch, f)) for v, ch in zip(rgb, "RGB")]


def from_lin_precurve(lin, f):
    return [look(min(1.0, C.lin_to_srgb(v) / 255), ch, f) * 255 for v, ch in zip(lin, "RGB")]


def read_ovl(path):
    """-> palette fractions (n x 3, 0..1), index map (BH x BW, 255 = none)"""
    b = Path(path).read_bytes()
    assert b[:4] == b"OVL1"
    o = 4
    ncol, = struct.unpack_from("<H", b, o); o += 2
    pal = np.array([struct.unpack_from("<3H", b, o + 6 * k) for k in range(ncol)], np.float64) / 1000
    o += 6 * ncol
    nch, = struct.unpack_from("<H", b, o); o += 2
    idx = np.full((BH, BW), 255, np.int32)
    for _ in range(nch):
        bx, by, bw, bh, nr = struct.unpack_from("<4HI", b, o); o += 12
        flat = np.full(bw * bh, 255, np.int32); n = 0
        for _ in range(nr):
            cnt, col = struct.unpack_from("<HB", b, o); o += 3
            flat[n:n + cnt] = col; n += cnt
        sub = flat.reshape(bh, bw)
        m = sub != 255
        idx[by:by + bh, bx:bx + bw][m] = sub[m]
    return pal, idx


def stable(idx, r=2):
    """blocks whose (2r+1)^2 neighbourhood all has the same index (no edges, no blur)"""
    ok = idx != 255
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            ok &= np.roll(np.roll(idx, dy, 0), dx, 1) == idx
    ok[:r] = ok[-r:] = False
    ok[:, :r] = ok[:, -r:] = False
    return ok


def measure_chart(photo):
    """photo of the calibration chart (cinestill_strip.py --chart) -> measured patch colours"""
    chart = json.loads(CHART.read_text())["patches"]
    im = np.asarray(Image.open(photo).convert("RGB"), np.float64)
    blk = im.reshape(BH, 2, BW, 2, 3).mean((1, 3))
    rows = []
    for p in chart:
        bx, by, w, h = p["box"]
        m = w // 5                                          # middle of the patch only
        px = blk[by + m:by + h - m, bx + m:bx + w - m].reshape(-1, 3)
        rows.append({"raw": p["raw"], "photo": [round(float(v), 1) for v in np.median(px, 0)],
                     "spread": round(float(np.percentile(px, 90, 0).max() - np.percentile(px, 10, 0).min()), 1)})
    CHART_OUT.write_text(json.dumps({"photo": Path(photo).name, "patches": rows}, indent=1))
    for r in rows:
        print(f"raw {r['raw']} -> photo {r['photo']}")
    print(f"{len(rows)} patches -> {CHART_OUT.relative_to(ROOT)}")


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--chart":
        measure_chart(sys.argv[2]); return
    ap = argparse.ArgumentParser()
    ap.add_argument("--ovl", required=True, type=Path, help="the CS.OVL that was on the card for these shots")
    ap.add_argument("--skip", default="1192,18,131,76;514,1127,248,97;1184,1120,247,104",
                    help="block boxes painted by other files (frame-number patches) to leave out")
    ap.add_argument("photos", nargs="+", type=Path)
    a = ap.parse_args()
    f = cinestill_film()
    pal, idx = read_ovl(a.ovl)
    for box in filter(None, a.skip.split(";")):
        x, y, w, h = map(int, box.split(","))
        idx[max(0, y - 3):y + h + 3, max(0, x - 3):x + w + 3] = 255
    good = stable(idx)
    samples = {}
    for p in a.photos:
        im = np.asarray(Image.open(p).convert("RGB"), np.float64)
        blk = im.reshape(BH, 2, BW, 2, 3).mean((1, 3))
        for k in np.unique(idx[good]):
            samples.setdefault(int(k), []).append(blk[good & (idx == k)])
    rows = []
    for k, parts in sorted(samples.items()):
        px = np.concatenate(parts)
        if len(px) < 60:
            continue
        rows.append((k, len(px), np.median(px, 0)))
    F = np.array([pal[k] for k, _, _ in rows])
    Y = np.array([to_lin_precurve(m, f) for _, _, m in rows])
    w = np.sqrt([n for _, n, _ in rows])[:, None]
    X = np.hstack([F, np.ones((len(F), 1))])
    coef = np.linalg.lstsq(X * w, Y * w, rcond=None)[0]          # 4 x 3
    A, b = coef[:3].T, coef[3]
    pred = [from_lin_precurve(A @ fr + b, f) for fr in F]
    err = [float(np.abs(np.array(p) - m).max()) for p, (_, _, m) in zip(pred, rows)]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "note": "CineStill overlay: curve^-1(JPEG) linear ~= A @ raw fractions + b, measured on real shots",
        "photos": [p.name for p in a.photos], "colours_used": len(rows),
        "A": A.round(6).tolist(), "b": b.round(6).tolist(),
        "fit_max_error_8bit": round(float(np.median(err)), 1),
        "samples": [{"raw": [round(v, 3) for v in pal[k]], "photo": [round(v, 1) for v in m], "n": n} for k, n, m in rows],
    }, indent=1))
    print(f"{len(rows)} colours from {len(a.photos)} photos; fit error (8-bit, worst channel) median {np.median(err):.1f}, "
          f"90% {np.percentile(err, 90):.1f} -> {OUT.relative_to(ROOT)}")
    print("A =", np.round(A, 3).tolist(), " b =", np.round(b, 4).tolist())


if __name__ == "__main__":
    main()
