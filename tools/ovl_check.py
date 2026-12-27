#!/usr/bin/env python3
"""Decode CineStill overlay files (*.OVL) exactly like the camera module does
(tools/chdk/raw_merge.c "*OVERLAY*") and show the expected result on a photo.

  python3 tools/ovl_check.py PHOTO.JPG [--frame 21] [--out preview.jpg]

Checks the file format (every chunk fully covered, no trailing bytes) and
renders: raw fractions -> measured camera response (or the estimated model) -> CineStill curve.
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

DIR = ROOT / "sdcard" / "CHDK" / "DATA" / "CS"


CALIB = ROOT / "recipes" / "calib" / "cinestill_ovl.json"
_CAL = json.loads(CALIB.read_text()) if CALIB.exists() else None


def final_colour(cam, f, p):
    if _CAL:                                  # measured on real shots (tools/cinestill_calib.py)
        import cinestill_calib as K
        if max(p) == 0:
            return (0, 0, 0)                  # raw black stays black
        lin = np.array(_CAL["A"]) @ (np.array(p) / 1000) + np.array(_CAL["b"])
        return tuple(int(round(min(255, max(0, v)))) for v in K.from_lin_precurve(lin, f))
    c = cam.predict(tuple(v / 1000 for v in p))
    if max(c) <= 1.0:
        c = [v * 255 for v in c]
    return tuple(int(round(look(min(1.0, v / 255), ch, f) * 255)) for v, ch in zip(c, "RGB"))


def decode(path, img, cam, f):
    b = path.read_bytes()
    assert b[:4] == b"OVL1", "bad magic"
    o = 4
    ncol, = struct.unpack_from("<H", b, o); o += 2
    pal = np.array([final_colour(cam, f, struct.unpack_from("<3H", b, o + 6 * k)) for k in range(ncol)], np.uint8)
    o += 6 * ncol
    nch, = struct.unpack_from("<H", b, o); o += 2
    painted = 0
    for _ in range(nch):
        bx, by, bw, bh, nr = struct.unpack_from("<4HI", b, o); o += 12
        flat = np.full(bw * bh, 255, np.int32)
        n = 0
        for _ in range(nr):
            cnt, col = struct.unpack_from("<HB", b, o); o += 3
            assert col == 255 or col < ncol, "colour out of range"
            flat[n:n + cnt] = col
            n += cnt
        assert n == bw * bh, f"chunk not fully covered ({n} of {bw * bh})"
        idx = flat.reshape(bh, bw)
        m = idx != 255
        img[by:by + bh, bx:bx + bw][m] = pal[idx[m]]
        painted += int(m.sum())
    assert o == len(b), "trailing bytes"
    return painted


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("photo", type=Path)
    ap.add_argument("--frame", type=int, default=21)
    ap.add_argument("--out", type=Path, default=ROOT / "previews" / "cinestill" / "ovl_check.jpg")
    a = ap.parse_args()
    r = next(x for x in json.loads((ROOT / "recipes" / "recipes.json").read_text())["recipes"] if x["id"] == "cinestill")
    f = {**DEFAULT, **r["film"]}
    cam = C.ModelCamera()
    img = np.asarray(Image.open(a.photo).convert("RGB").resize((1632, 1224))).copy()
    p1 = decode(DIR / "CS.OVL", img, cam, f)
    p2 = decode(DIR / f"CSN{a.frame:03d}.OVL", img, cam, f)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img).save(a.out, quality=90)
    print(f"ok: strip {p1} blocks, number patch {p2} blocks -> {a.out}")


if __name__ == "__main__":
    main()
