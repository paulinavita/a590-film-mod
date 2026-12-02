#!/usr/bin/env python3
"""Realistic CineStill 800T film strip, pre-rendered, matched to the reference
scans in recipes/aim_cinestill. Subtle depth, like a scan, not flat graphics:
  - film base: very dark warm brown, uneven density + fine grain
  - sprocket holes: slightly lighter inside with an inner shadow, faint rust rim,
    a soft highlight where light catches the top edge
  - CineStill's red halation glow just outside the picture edge
  - edge print in the film's own stroke font (tools/edgefont.py), soft + glow
  - a few faint dust specks

  python3 tools/cinestill_strip.py --preview PHOTO.JPG [--frame 8]
        -> previews/cinestill/strip_<photo>.jpg
  python3 tools/cinestill_strip.py --png OUT.png [--frame 8]   -> RGBA overlay 3264x2448
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from edgefont import draw_text, text_width  # noqa: E402

W, H = 3264, 2448                      # A590 JPEG
B = int(H * 0.16)                      # band height (top and bottom)
SIDE = W // 100
INK = (234, 216, 82)                   # reference scans: ~(230, 223, 76)
RIM = (84, 42, 19)                     # reference: ~(75, 38, 18)
BASE = (9, 6, 4)


def layer():
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def strip(frame_no: int = 8, seed: int = 1, grain: bool = True) -> Image.Image:
    rng = np.random.default_rng(seed)
    # ---- film base: warm near-black, slow density drift + fine grain
    drift = Image.fromarray((rng.random((H // 64, W // 64)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
    drift = (np.asarray(drift, np.float32) / 255 - 0.5) * 6
    base = np.zeros((H, W, 4), np.float32)
    base[..., :3] = np.array(BASE, np.float32) + drift[..., None] * np.array([1.0, 0.7, 0.5])
    if grain:                                     # camera files: no fine grain (crushed by the curve, bloats files)
        base[..., :3] += rng.normal(0, 1.6, (H, W, 1))
    gate = Image.new("L", (W, H), 255)
    ImageDraw.Draw(gate).rounded_rectangle((SIDE, B, W - SIDE - 1, H - B - 1), radius=24, fill=0)
    gate = gate.filter(ImageFilter.GaussianBlur(2.0))           # soft gate edge
    base[..., 3] = np.asarray(gate, np.float32)
    im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGBA")

    # ---- red halation just outside the picture (inside the base area only)
    halo = Image.new("L", (W, H), 0)
    ImageDraw.Draw(halo).rounded_rectangle((SIDE, B, W - SIDE - 1, H - B - 1), radius=24, outline=255, width=10)
    halo = np.asarray(halo.filter(ImageFilter.GaussianBlur(18)), np.float32) / 255 * 0.22
    halo *= np.asarray(gate, np.float32) / 255                    # only on the film base
    hl = np.zeros((H, W, 4), np.float32); hl[..., :3] = (150, 28, 10); hl[..., 3] = halo * 255
    im.alpha_composite(Image.fromarray(hl.astype(np.uint8), "RGBA"))

    # ---- sprocket holes
    pitch = W / 8
    hw, hh = pitch * 0.50, B * 0.50
    rr = hw * 0.16
    holes = [B - B * 0.05 - hh, H - B + B * 0.05]
    inside, rim, shine, shade = layer(), layer(), layer(), layer()
    di, dr, ds, dsh = (ImageDraw.Draw(x) for x in (inside, rim, shine, shade))
    for i in range(8):
        x = pitch * i + (pitch - hw) / 2
        for y in holes:
            box = (x, y, x + hw, y + hh)
            di.rounded_rectangle(box, radius=rr, fill=(20, 13, 9, 255))
            dsh.rounded_rectangle(box, radius=rr, outline=(0, 0, 0, 170), width=22)        # inner shadow
            dr.rounded_rectangle(box, radius=rr, outline=RIM + (200,), width=6)
            ds.arc((x + 4, y + 4, x + hw - 4, y + hh * 0.9), 200, 340, fill=(120, 80, 50, 60), width=5)  # light on the top edge
    im.alpha_composite(inside.filter(ImageFilter.GaussianBlur(1.5)))
    im.alpha_composite(shade.filter(ImageFilter.GaussianBlur(9)))
    im.alpha_composite(rim.filter(ImageFilter.GaussianBlur(2.4)))
    im.alpha_composite(shine.filter(ImageFilter.GaussianBlur(4)))

    # ---- edge print (stroke font measured on the scans), soft with a glow
    txt = layer()
    ytop = holes[0] / 2
    ybot = holes[1] + hh + (H - holes[1] - hh) / 2
    cap = B * 0.30
    n = str(frame_no)
    draw_text(txt, W * 0.06, ytop, "CINESTILL 800T", cap, INK, stroke=0.17)
    x = W * 0.62
    w = draw_text(txt, x, ytop + cap * 0.07, "8100", cap * 0.78, INK, stroke=0.23, adv=0.98)
    draw_text(txt, x + w + cap * 0.12, ytop + cap * 0.2, f"-{n}", cap * 0.55, INK, stroke=0.21)
    draw_text(txt, W * 0.30, ybot, f">{n}A", cap * 0.95, INK, stroke=0.2)
    draw_text(txt, W * 0.86, ybot - cap * 0.05, n, cap * 1.3, INK, stroke=0.22, anchor="r", adv=0.98)
    glow = np.asarray(txt.filter(ImageFilter.GaussianBlur(10)), np.float32); glow[..., 3] *= 0.4
    im.alpha_composite(Image.fromarray(glow.astype(np.uint8), "RGBA"))
    im.alpha_composite(txt.filter(ImageFilter.GaussianBlur(1.3)))

    # ---- a few faint dust specks on the base
    dust = layer(); dd = ImageDraw.Draw(dust)
    for _ in range(14):
        y = rng.choice([rng.uniform(0, B), rng.uniform(H - B, H)])
        x = rng.uniform(0, W); r = rng.uniform(1.5, 4)
        dd.ellipse((x - r, y - r, x + r, y + r), fill=(150, 140, 125, int(rng.uniform(25, 60))))
    im.alpha_composite(dust.filter(ImageFilter.GaussianBlur(1)))
    return im


# ---------------------------------------------------------------- camera files (*.OVL)
# Painted into the raw data by the CanonMod _rawop.flt ("*OVERLAY*", tools/chdk/raw_merge.c)
# one colour per 2x2 sensor block. CS.OVL = the whole strip; CSNnnn.OVL = just the
# frame-number patches for frame nnn (cut from the same render, so the base matches).
OUT_DIR = ROOT / "sdcard" / "CHDK" / "DATA" / "CS"
NCOL = 96
# measured on the camera (CineStill shots IMG_0099-0105): after the curve + Canon's
# colour, painted red came out ~25% weaker; compensate before inverting the curve
CORR = (1.25, 1.0, 1.1)


def blocks(im):
    """RGBA 3264x2448 -> (rgb, opaque) at 2x2-block resolution"""
    a = np.asarray(im, np.float32)
    a = a.reshape(H // 2, 2, W // 2, 2, 4).mean((1, 3))
    return a[..., :3], a[..., 3] >= 128


def number_boxes():
    """block boxes (bx, by, bw, bh) that hold the frame-number text, for any n 1..100"""
    boxes = []
    for which in ("top", "bottom-left", "bottom-right"):
        boxes.append(None)
    layers = [text_layer(n) for n in (1, 8, 88, 100)]
    alpha = np.max([np.asarray(t, np.float32)[..., 3] for t in layers], axis=0) > 8
    out = []
    for x0, x1, y0, y1 in ((W * 0.60, W, 0, B * 0.45), (W * 0.2, W * 0.6, H - B * 0.45, H), (W * 0.6, W, H - B * 0.45, H)):
        sub = alpha[int(y0):int(y1), int(x0):int(x1)]
        ys, xs = np.nonzero(sub)
        if not len(xs):
            continue
        pad = int(B * 0.08)
        bx0 = (int(x0) + xs.min() - pad) // 2; bx1 = (int(x0) + xs.max() + pad) // 2 + 1
        by0 = (int(y0) + ys.min() - pad) // 2; by1 = (int(y0) + ys.max() + pad) // 2 + 1
        out.append((max(0, bx0), max(0, by0), min(W // 2, bx1) - max(0, bx0), min(H // 2, by1) - max(0, by0)))
    return out


def text_layer(n):
    """only the variable text of frame n (to find where numbers go)"""
    full = strip(n, grain=False)
    other = strip(n + 1 if n < 100 else n - 1, grain=False)
    d = np.abs(np.asarray(full, np.int16) - np.asarray(other, np.int16)).max(2)
    lay = np.zeros((H, W, 4), np.uint8); lay[..., 3] = np.where(d > 6, 255, 0)
    return Image.fromarray(lay, "RGBA")


def solve_palette(cols):
    """final colours wanted in the JPEG -> raw fractions x1000 (inverse CineStill curve + colour model)"""
    import json
    import colors as C
    from build_curves import DEFAULT, look
    r = next(x for x in json.loads((ROOT / "recipes" / "recipes.json").read_text())["recipes"] if x["id"] == "cinestill")
    f = {**DEFAULT, **r["film"]}
    cam = C.ModelCamera()

    def inv(v, ch):
        lo, hi = 0.0, 1.0
        for _ in range(30):
            m = (lo + hi) / 2
            if look(m, ch, f) * 255 < v: lo = m
            else: hi = m
        return lo * 255
    out = []
    for c in cols:
        want = tuple(int(round(min(255, inv(min(255, v * k), ch)))) for v, k, ch in zip(c, CORR, "RGB"))
        if max(want) < 3:
            out.append((0, 0, 0)); continue
        fr, _ = C.solve(cam, want)
        out.append(tuple(int(round(min(1, max(0, v)) * 1000)) for v in fr))
    return out


def rle(idx):
    flat = idx.ravel()
    runs, i, n = [], 0, len(flat)
    while i < n:
        j = i
        while j < n and flat[j] == flat[i] and j - i < 65535:
            j += 1
        runs.append((j - i, int(flat[i])))
        i = j
    return runs


def write_ovl(path, pal, chunks):
    import struct
    b = bytearray(b"OVL1") + struct.pack("<H", len(pal))
    for c in pal:
        b += struct.pack("<3H", *c)
    b += struct.pack("<H", len(chunks))
    for (bx, by, bw, bh), idx in chunks:
        runs = rle(idx)
        b += struct.pack("<4HI", bx, by, bw, bh, len(runs))
        for cnt, col in runs:
            b += struct.pack("<HB", cnt, col)
    path.write_bytes(bytes(b))
    return len(b)


def camera_files(max_n=100):
    sys.path.insert(0, str(ROOT / "tools"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rgb0, op0 = blocks(strip(8, grain=False))
    boxes = number_boxes()
    # one palette for everything: quantise the opaque block colours of a few renders
    sample = [rgb0[op0]] + [blocks(strip(n, grain=False))[0][op0] for n in (1, 23, 100)]
    pix = np.concatenate(sample).clip(0, 255).astype(np.uint8)
    q = Image.fromarray(pix.reshape(1, -1, 3), "RGB").quantize(NCOL, method=Image.Quantize.MEDIANCUT)
    cols = np.array(q.getpalette()[:NCOL * 3], np.float32).reshape(-1, 3)
    raw = solve_palette([tuple(c) for c in cols])

    def index(rgb, opaque):
        d = ((rgb[..., None, :] - cols[None, None, :, :]) ** 2).sum(-1)
        idx = d.argmin(-1).astype(np.uint8)
        idx[~opaque] = 255
        return idx
    full = index(rgb0, op0)
    size = write_ovl(OUT_DIR / "CS.OVL", raw, [((0, 0, W // 2, H // 2), full)])
    total = size
    for n in range(1, max_n + 1):
        rgb, op = blocks(strip(n, grain=False))
        chunks = []
        for bx, by, bw, bh in boxes:
            chunks.append(((bx, by, bw, bh), index(rgb[by:by + bh, bx:bx + bw], op[by:by + bh, bx:bx + bw])))
        total += write_ovl(OUT_DIR / f"CSN{n:03d}.OVL", raw, chunks)
    print(f"{OUT_DIR.relative_to(ROOT)}: CS.OVL {size // 1024} KB + {max_n} number files, {total // 1024} KB total; boxes {boxes}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", type=Path)
    ap.add_argument("--png", type=Path)
    ap.add_argument("--frame", type=int, default=8)
    ap.add_argument("--camera", action="store_true", help="write sdcard/CHDK/DATA/CS/*.OVL")
    a = ap.parse_args()
    if a.camera:
        camera_files(); return
    ov = strip(a.frame)
    if a.png:
        ov.save(a.png, optimize=True); print(a.png)
    if a.preview:
        ph = Image.open(a.preview).convert("RGBA").resize((W, H))
        ph.alpha_composite(ov)
        out = ROOT / "previews" / "cinestill"; out.mkdir(parents=True, exist_ok=True)
        dest = out / f"strip_{a.preview.stem}.jpg"
        ph.convert("RGB").save(dest, quality=92); print(dest)


if __name__ == "__main__":
    main()
