#!/usr/bin/env python3
"""Smooth, colour-free frame templates for the CanonMod module's *TINT* overlay.

A tinted overlay (tools/chdk/raw_merge.c, "*TINT*") is an OVL file whose palette
entries are not colours but MIXES (a, b, c) of three colours the camera passes at
shot time: paper (the FRAME COLOUR), bite (the contrasting colour) and ink. So one
file serves every frame colour, and the module paints it in C in one go - smoother
and much faster than the Lua rectangle version in CMFRAME.LUA (which stays as the
fallback for the stock module).

  ROUNDED.OVL thin paper border, rounded picture corners (same size as the Lua version)
  STAMP.OVL  postage stamp: paper border, round perforation bites along every edge,
             "1ST" in a bold sans in the picture's top-right (same geometry as the
             Lua stamp: border 6% of the height, bite radius 38% of it, pitch 3 radii)

  python3 tools/frame_overlays.py [--out DIR] [--preview PHOTO]   -> sdcard/CHDK/DATA/FRM/STAMP.OVL
"""
import argparse
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sdcard" / "CHDK" / "DATA" / "FRM"
W, H = 3264, 2448                    # A590 JPEG area (the module paints from jl/jt)
SS = 4                               # supersampling per 2x2 block (smooth edges)
LEVELS = 8                           # paper <-> bite steps on the bite edges
F_BOLD = "/System/Library/Fonts/HelveticaNeue.ttc"


def even(n):
    n = int(n)
    return n - n % 2


def coverage(draw_fn):
    """draw at block resolution x SS, return coverage 0..1 per 2x2 block"""
    bw, bh = W // 2, H // 2
    im = Image.new("L", (bw * SS, bh * SS), 0)
    draw_fn(ImageDraw.Draw(im), SS / 2)          # scale: JPEG px -> canvas px
    a = np.asarray(im, np.float32) / 255
    return a.reshape(bh, SS, bw, SS).mean((1, 3))


def stamp():
    """weights per block: (paper, bite, ink) x1000, or None = leave the photo"""
    t = even(H * 6 / 100)                         # == CMFRAME stamp branch
    rr = even(t * 38 / 100)
    pitch = even(rr * 3)
    nx, ny = W // pitch, H // pitch
    ox, oy = (W - (nx - 1) * pitch) // 2, (H - (ny - 1) * pitch) // 2
    centres = [(ox + i * pitch, y) for i in range(nx) for y in (0, H)] + \
              [(x, oy + i * pitch) for i in range(ny) for x in (0, W)]

    def border(d, s):
        d.rectangle([0, 0, W * s, H * s], fill=255)
        d.rectangle([t * s, t * s, (W - t) * s - 1, (H - t) * s - 1], fill=0)

    def bites(d, s):
        for cx, cy in centres:
            d.ellipse([(cx - rr) * s, (cy - rr) * s, (cx + rr) * s, (cy + rr) * s], fill=255)

    p = max(4, even(t / 9))                       # Lua: "1ST" in 5x7 cells of 2p, at (W-2t-w, 2t)
    cap = 7 * 2 * p                               # same height as the Lua text
    f = ImageFont.truetype(F_BOLD, int(cap / 0.72), index=1)   # Helvetica Neue Bold, cap height ~0.72 em

    def ink(d, s):
        fs = ImageFont.truetype(F_BOLD, max(1, int(cap / 0.72 * s)), index=1)
        l, tp, r, b = d.textbbox((0, 0), "1ST", font=fs)
        x = (W - 2 * t) * s - (r - l)
        d.text((x - l, 2 * t * s - tp), "1ST", font=fs, fill=255)

    cb, cc, ci = coverage(border), coverage(bites), coverage(ink)
    return cb, cc, ci


def rounded():
    """thin paper border, the picture's corners rounded (== CMFRAME rounded branch)"""
    t = even(H * 25 / 1000)
    R = even(H * 7 / 100)

    def paper(d, s):
        d.rectangle([0, 0, W * s, H * s], fill=255)
        d.rounded_rectangle([t * s, t * s, (W - t) * s - 1, (H - t) * s - 1], radius=R * s, fill=0)

    none = lambda d, s: None
    return coverage(paper), coverage(none), coverage(none)


def encode(cb, cc, ci):
    """-> palette (weights) + index map (255 = photo)"""
    pal = [(1000 - 1000 * k // LEVELS, 1000 * k // LEVELS, 0) for k in range(LEVELS + 1)] + [(0, 0, 1000)]
    ink_i = LEVELS + 1
    idx = np.full(cb.shape, 255, np.uint8)
    frame = cb >= 0.5
    idx[frame] = np.rint(np.clip(cc[frame], 0, 1) * LEVELS).astype(np.uint8)
    idx[ci >= 0.5] = ink_i                        # "1ST": over the photo, hard edge (no photo to blend with)
    return pal, idx


def rle(flat):
    runs, i, n = [], 0, len(flat)
    while i < n:
        j = i
        while j < n and flat[j] == flat[i] and j - i < 65535:
            j += 1
        runs.append((j - i, int(flat[i])))
        i = j
    return runs


def write_ovl(path, pal, idx):
    b = bytearray(b"OVL1") + struct.pack("<H", len(pal))
    for c in pal:
        b += struct.pack("<3H", *c)
    b += struct.pack("<H", 1)
    runs = rle(idx.ravel())
    b += struct.pack("<4HI", 0, 0, idx.shape[1], idx.shape[0], len(runs))
    for cnt, col in runs:
        b += struct.pack("<HB", cnt, col)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(b))
    return len(b), len(runs)


def preview(pal, idx, photo, dest, paper=(255, 255, 255), bite=(0, 0, 0), ink=(255, 255, 255)):
    base = np.asarray(Image.open(photo).convert("RGB").resize((W, H)), np.float32) if photo \
        else np.full((H, W, 3), 140, np.float32)
    cols = np.array([[(a * pc + b * bc + c * ic) / 1000 for pc, bc, ic in zip(paper, bite, ink)] for a, b, c in pal],
                    np.float32)
    big = np.repeat(np.repeat(idx, 2, 0), 2, 1)
    m = big != 255
    base[m] = cols[big[m]]
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(base.astype(np.uint8)).save(dest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--preview", type=Path)
    a = ap.parse_args()
    for name, shape in (("STAMP", stamp), ("ROUNDED", rounded)):
        pal, idx = encode(*shape())
        size, runs = write_ovl(a.out / f"{name}.OVL", pal, idx)
        print(f"{name}.OVL {size // 1024} KB, {runs} runs, {len(pal)} mixes")
        if a.preview:
            preview(pal, idx, a.preview, ROOT / "previews" / "frames" / f"{name.lower()}.png")


if __name__ == "__main__":
    main()
