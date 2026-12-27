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
# screen colours of the strip (previews on the Mac)
PAL_SCREEN = dict(base=BASE, ink=INK, rim=RIM, hole=(20, 13, 9), shine=(120, 80, 50), halo=(150, 28, 10),
                  fog=(46, 26, 14), dust=(150, 140, 125))
# RAW paint for the camera files, as fractions of the sensor range x RAW_SCALE. Measured
# with the calibration chart (IMG_0138, recipes/calib/cinestill_chart_measured.json):
# the CineStill curve + Canon colour push painted colours to saturated red and kill green
# in dark tones, so the yellow print sits between the chart's orange (0.30,0.34,0.10) and
# lime (0.30,0.42,0.10), and every dark tone keeps green >= red. Blending (glow, soft
# edges, the side fade) then happens in linear sensor light, like the film itself.
RAW_SCALE = 600
PAL_RAW = {k: tuple(round(v * RAW_SCALE) for v in c) for k, c in dict(
    base=(0.006, 0.006, 0.004), ink=(0.27, 0.37, 0.145), rim=(0.057, 0.058, 0.03), hole=(0.016, 0.014, 0.009),
    shine=(0.05, 0.045, 0.03), halo=(0.06, 0.015, 0.008), fog=(0.042, 0.038, 0.02), dust=(0.08, 0.085, 0.07)).items()}


def layer():
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def strip(frame_no: int = 8, seed: int = 1, grain: bool = True, text: bool = True, pal=None) -> Image.Image:
    P = pal or PAL_SCREEN
    rng = np.random.default_rng(seed)
    # ---- film base: warm near-black, slow density drift + fine grain
    drift = Image.fromarray((rng.random((H // 64, W // 64)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
    drift = (np.asarray(drift, np.float32) / 255 - 0.5) * 6
    base = np.zeros((H, W, 4), np.float32)
    base[..., :3] = np.array(P["base"], np.float32) * (1 + drift[..., None] / 9)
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
    hl = np.zeros((H, W, 4), np.float32); hl[..., :3] = P["halo"]; hl[..., 3] = halo * 255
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
            di.rounded_rectangle(box, radius=rr, fill=tuple(P["hole"]) + (255,))
            dsh.rounded_rectangle(box, radius=rr, outline=(0, 0, 0, 170), width=22)        # inner shadow
            dr.rounded_rectangle(box, radius=rr, outline=tuple(P["rim"]) + (200,), width=6)
            ds.arc((x + 4, y + 4, x + hw - 4, y + hh * 0.9), 200, 340, fill=tuple(P["shine"]) + (60,), width=5)  # light on the top edge
    im.alpha_composite(inside.filter(ImageFilter.GaussianBlur(1.5)))
    im.alpha_composite(shade.filter(ImageFilter.GaussianBlur(9)))
    im.alpha_composite(rim.filter(ImageFilter.GaussianBlur(2.4)))
    im.alpha_composite(shine.filter(ImageFilter.GaussianBlur(4)))

    # ---- edge print (stroke font measured on the scans), soft with a glow.
    # On a real roll the print runs along the film independently of the frames,
    # so every frame catches it at a different point and words get cut at the
    # edges. Position = a fixed pseudo-random phase per frame number.
    if text:
        txt = layer()
        ytop = holes[0] / 2
        ybot = holes[1] + hh + (H - holes[1] - hh) / 2
        cap = B * 0.30
        n = str(frame_no)
        ph = np.random.default_rng(1000 + frame_no)
        period = W * 1.25                          # top tape: CINESTILL 800T ... 8100-n, repeating
        x0 = -ph.uniform(0, period)
        while x0 < W:
            draw_text(txt, x0, ytop, "CINESTILL 800T", cap, P["ink"], stroke=0.17)
            x = x0 + W * 0.56
            w = draw_text(txt, x, ytop + cap * 0.07, "8100", cap * 0.78, P["ink"], stroke=0.23, adv=0.98)
            draw_text(txt, x + w + cap * 0.12, ytop + cap * 0.2, f"-{n}", cap * 0.55, P["ink"], stroke=0.21)
            x0 += period
        half = W * 0.5                             # bottom: n ... >nA every half frame
        x1 = -ph.uniform(0, 2 * half)
        k = 0
        while x1 < W:
            if k % 2 == 0:
                draw_text(txt, x1, ybot - cap * 0.05, n, cap * 1.3, P["ink"], stroke=0.22, adv=0.98)
            else:
                draw_text(txt, x1, ybot, f">{n}A", cap * 0.95, P["ink"], stroke=0.2)
            x1 += half; k += 1
        glow = np.asarray(txt.filter(ImageFilter.GaussianBlur(10)), np.float32); glow[..., 3] *= 0.4
        im.alpha_composite(Image.fromarray(glow.astype(np.uint8), "RGBA"))
        im.alpha_composite(txt.filter(ImageFilter.GaussianBlur(1.3)))

    # ---- a few faint dust specks on the base
    dust = layer(); dd = ImageDraw.Draw(dust)
    for _ in range(14):
        y = rng.choice([rng.uniform(0, B), rng.uniform(H - B, H)])
        x = rng.uniform(0, W); r = rng.uniform(1.5, 4)
        dd.ellipse((x - r, y - r, x + r, y + r), fill=tuple(P["dust"]) + (int(rng.uniform(25, 60)),))
    im.alpha_composite(dust.filter(ImageFilter.GaussianBlur(1)))

    # ---- faded, softer sides, like a scan: towards the left/right edge the film goes
    # a little out of focus and picks up a faint warm haze (edge fog); text that runs
    # off the edge fades out instead of being cut sharply
    xs = np.arange(W, dtype=np.float32)
    e = np.clip(1 - np.minimum(xs, W - 1 - xs) / (W * 0.12), 0, 1) ** 1.4     # 0 inside .. 1 at the edge
    wobble = np.asarray(Image.fromarray((rng.random((H // 96, 1)) * 255).astype(np.uint8)).resize((1, H), Image.BICUBIC), np.float32)[:, 0] / 255
    e2 = np.clip(e[None, :] * (0.75 + 0.5 * wobble[:, None]), 0, 1)           # uneven along the strip
    a = np.asarray(im, np.float32)
    soft = np.asarray(im.filter(ImageFilter.GaussianBlur(7)), np.float32)
    a = a * (1 - 0.8 * e2[..., None]) + soft * (0.8 * e2[..., None])
    fog = np.array(P["fog"], np.float32)
    k = (0.5 * e2 * (a[..., 3] / 255))[..., None]                            # only on the film base
    a[..., :3] = a[..., :3] * (1 - k) + fog * k
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")


# ---------------------------------------------------------------- camera files (*.OVL)
# Painted into the raw data by the CanonMod _rawop.flt ("*OVERLAY*", tools/chdk/raw_merge.c)
# one colour per 2x2 sensor block. CS.OVL = the strip without text; CSNnnn.OVL = the
# two edge-print rows of frame nnn, text at that frame's own random position
# (cut from the same render, so the base matches).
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


def text_rows():
    """block boxes (bx, by, bw, bh) of the two edge-print rows (above / below the holes, full width)"""
    hh = B * 0.50
    top_end = int(B - B * 0.05 - hh) - 8                  # stop just above the top holes
    bot_start = int(H - B + B * 0.05 + hh) + 8           # start just below the bottom holes
    return [(0, 0, W // 2, top_end // 2), (0, bot_start // 2 + 1, W // 2, H // 2 - (bot_start // 2 + 1))]


CALIB = ROOT / "recipes" / "calib" / "cinestill_ovl.json"
BLACK_BELOW = 14                 # design colours darker than this are painted pure black (film base)


def solve_palette(cols):
    """final colours wanted in the JPEG -> raw fractions x1000.
    With recipes/calib/cinestill_ovl.json (tools/cinestill_calib.py, measured on real
    shots): solve  A @ f + b = curve^-1(want) in linear light, f within 0..1.
    Without it: the old estimated colour model (came out lime / green on the camera)."""
    import json
    if CALIB.exists():
        from scipy.optimize import lsq_linear
        import cinestill_calib as K
        cal = json.loads(CALIB.read_text())
        A, bb = np.array(cal["A"]), np.array(cal["b"])
        f = K.cinestill_film()
        out = []
        for c in cols:
            if max(c) < BLACK_BELOW:
                out.append((0, 0, 0)); continue
            want = np.array(K.to_lin_precurve(c, f))
            res = lsq_linear(A, want - bb, bounds=(0, 1))
            out.append(tuple(int(round(v * 1000)) for v in res.x))
        return out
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
    rgb0, op0 = blocks(strip(8, grain=False, text=False, pal=PAL_RAW))   # CS.OVL: base, holes, halation - no text
    boxes = text_rows()                                         # CSNnnn.OVL: both edge-print rows of frame n
    # one palette for everything: quantise the opaque block colours of a few renders
    sample = [rgb0[op0]] + [blocks(strip(n, grain=False, pal=PAL_RAW))[0][op0] for n in (1, 23, 100)]
    pix = np.concatenate(sample).clip(0, 255).astype(np.uint8)
    q = Image.fromarray(pix.reshape(1, -1, 3), "RGB").quantize(NCOL, method=Image.Quantize.MEDIANCUT)
    cols = np.array(q.getpalette()[:NCOL * 3], np.float32).reshape(-1, 3)
    # rendered in raw paint units (PAL_RAW): a colour IS its raw fraction x RAW_SCALE
    raw_all = [tuple(int(round(min(1.0, float(v) / RAW_SCALE) * 1000)) for v in c) for c in cols]
    # colours that paint the same raw values (e.g. every near-black -> pure black) share
    # one entry: longer runs, smaller files, less work for the camera
    uniq, remap = [], np.zeros(len(raw_all) + 1, np.uint8)
    for k, rv in enumerate(raw_all):
        if rv not in uniq:
            uniq.append(rv)
        remap[k] = uniq.index(rv)
    remap[-1] = 255
    raw = uniq

    def index(rgb, opaque):
        d = ((rgb[..., None, :] - cols[None, None, :, :]) ** 2).sum(-1)
        idx = remap[d.argmin(-1)]
        idx[~opaque] = 255
        return idx
    full = index(rgb0, op0)
    size = write_ovl(OUT_DIR / "CS.OVL", raw, [((0, 0, W // 2, H // 2), full)])
    total = size
    for n in range(1, max_n + 1):
        rgb, op = blocks(strip(n, grain=False, pal=PAL_RAW))
        chunks = []
        for bx, by, bw, bh in boxes:
            chunks.append(((bx, by, bw, bh), index(rgb[by:by + bh, bx:bx + bw], op[by:by + bh, bx:bx + bw])))
        total += write_ovl(OUT_DIR / f"CSN{n:03d}.OVL", raw, chunks)
    print(f"{OUT_DIR.relative_to(ROOT)}: CS.OVL {size // 1024} KB + {max_n} number files, {total // 1024} KB total; boxes {boxes}")


# ---------------------------------------------------------------- calibration chart
# One-off CS.OVL with 40 colour patches over the two hole rows, to MEASURE how the
# camera renders painted colours in the bright/clipping zone (the edge-print yellow
# came out lime, then white). Take one CineStill shot, then
#   python3 tools/cinestill_calib.py --chart IMG_nnnn.JPG
CHART = ROOT / "recipes" / "calib" / "cinestill_chart.json"


def chart_candidates():
    c = []
    for r in (0.30, 0.38, 0.46, 0.54):                 # edge-print yellows: lime ... white region
        for g in (0.26, 0.34, 0.42):
            for b in (0.10, 0.20):
                c.append((r, g, b))
    for r in (0.10, 0.16, 0.22):                       # sprocket rims: dark rust
        for g in (0.03, 0.06):
            for b in (0.015, 0.04):
                c.append((r, g, b))
    c += [(0.06, 0.04, 0.03), (0.10, 0.07, 0.05), (0.03, 0.02, 0.015), (0.045, 0.03, 0.02)]   # fog / hole inside
    return c


def chart_file():
    import json
    rgb0, op0 = blocks(strip(8, grain=False, text=False))
    cols = np.array([[0, 0, 0]], np.float32)
    idx = np.where(op0, 0, 255).astype(np.uint8)                 # whole strip = black base (palette 0)
    pal = [(0, 0, 0)]
    cands = chart_candidates()
    hh = B * 0.50
    rows = [int(B - B * 0.05 - hh) // 2 + 4, int(H - B + B * 0.05) // 2 + 4]
    size, per = 64, 20
    pitch = (W // 2) // per
    boxes = []
    for k, c in enumerate(cands):
        band, i = divmod(k, per)
        bx, by = i * pitch + (pitch - size) // 2, rows[band]
        pal.append(tuple(int(round(v * 1000)) for v in c))
        idx[by:by + size, bx:bx + size] = len(pal) - 1
        boxes.append({"raw": list(c), "box": [bx, by, size, size]})
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    n = write_ovl(OUT_DIR / "CS.OVL", pal, [((0, 0, W // 2, H // 2), idx)])
    CHART.parent.mkdir(parents=True, exist_ok=True)
    CHART.write_text(json.dumps({"note": "patch boxes in 2x2 blocks of the 3264x2448 JPEG", "patches": boxes}, indent=1))
    print(f"chart CS.OVL ({n // 1024} KB, {len(cands)} patches) -> {OUT_DIR.relative_to(ROOT)}; layout {CHART.relative_to(ROOT)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", type=Path)
    ap.add_argument("--png", type=Path)
    ap.add_argument("--frame", type=int, default=8)
    ap.add_argument("--camera", action="store_true", help="write sdcard/CHDK/DATA/CS/*.OVL")
    ap.add_argument("--chart", action="store_true", help="write a calibration-chart CS.OVL (one test shot)")
    a = ap.parse_args()
    if a.camera:
        camera_files(); return
    if a.chart:
        chart_file(); return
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
