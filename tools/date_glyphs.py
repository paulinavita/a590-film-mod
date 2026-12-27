#!/usr/bin/env python3
"""Subtle film-camera date stamp: thin orange LED digits with a soft glow, added as
LIGHT onto the photo by the CanonMod raw module ("*OVERADD*", tools/chdk/raw_merge.c),
like a film camera's date back exposing the film.

  python3 tools/date_glyphs.py      -> sdcard/CHDK/DATA/DATE/D0.OVL .. D9.OVL + DATE.TXT
  python3 tools/date_glyphs.py --preview PHOTO.JPG -> previews/date_preview.jpg (approximate)

Each Dn.OVL is one chunk at block (0,0); the Lua passes each digit's position as
the overlay origin. Palette = raw light to ADD (fractions x1000 of the sensor range).
DATE.TXT: "<digit box width px> <height px> <advance px> <glow padding px>".
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from edgefont import ADV, GW, draw_text  # noqa: E402
from cinestill_strip import blocks, rle, write_ovl  # noqa: E402

OUT = ROOT / "sdcard" / "CHDK" / "DATA" / "DATE"
H_PIC = 2448
CAP = int(H_PIC * 0.022)              # digit height ~54 px (user: smaller than the first 78 px try)
STROKE = 0.14                         # thin, like an LED date back
GLOW = 5                              # px blur of the glow
LEVELS = 24                           # light levels in the palette
# raw light added at full strength. Through Canon's white balance (R x2, B x1.55) and
# colour this reads as LED orange (~255,140,40) on a dark background; on bright areas
# it nearly vanishes into the picture, like a real date back.
ORANGE_RAW = np.array([0.45, 0.22, 0.02])


def glyph(ch):
    pad = int(CAP * 0.45)
    w = int(CAP * GW) + 2 * pad
    h = CAP + 2 * pad
    w += w % 2; h += h % 2
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw_text(im, pad, h / 2, ch, CAP, (255, 255, 255), stroke=STROKE)
    a = np.asarray(im, np.float32)[..., 3] / 255
    core = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8)), np.float32) / 255
    glow = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(GLOW)), np.float32) / 255
    return np.clip(core * 0.85 + glow * 0.45, 0, 1)            # light intensity 0..1


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--preview":
        return preview(Path(sys.argv[2]))
    OUT.mkdir(parents=True, exist_ok=True)
    pal = [tuple(int(round(v * 1000)) for v in ORANGE_RAW * (k + 1) / LEVELS) for k in range(LEVELS)]
    for d in "0123456789":
        g = glyph(d)
        gh, gw = g.shape
        b = g.reshape(gh // 2, 2, gw // 2, 2).mean((1, 3))
        q = np.round(b * LEVELS).astype(int)                     # 0 = no light
        idx = np.where(q > 0, np.clip(q - 1, 0, LEVELS - 1), 255).astype(np.uint8)
        write_ovl(OUT / f"D{d}.OVL", pal, [((0, 0, gw // 2, gh // 2), idx)])
    g = glyph("0")
    pad = (g.shape[0] - CAP) // 2
    (OUT / "DATE.TXT").write_text(f"{g.shape[1]} {g.shape[0]} {int(CAP * ADV)} {pad}\n")
    print(f"10 digits -> {OUT.relative_to(ROOT)} (box {g.shape[1]}x{g.shape[0]} px, advance {int(CAP * ADV)} px)")


def preview(photo):
    """approximate look on the Mac: add the light in linear sRGB as LED orange"""
    im = np.asarray(Image.open(photo).convert("RGB").resize((3264, 2448)), np.float32) / 255
    lin = np.where(im <= 0.04045, im / 12.92, ((im + 0.055) / 1.055) ** 2.4)
    led = np.array([1.0, 0.26, 0.02])
    txt = "24 11 04"
    x = 3264 - int(CAP * 1.2) - len(txt) * int(CAP * ADV)
    y = 2448 - int(CAP * 1.0) - CAP
    for ch in txt:
        if ch != " ":
            g = glyph(ch)
            gh, gw = g.shape
            y0, x0 = y - int(CAP * 0.45), x - int(CAP * 0.45)
            lin[y0:y0 + gh, x0:x0 + gw] += g[..., None] * led
        x += int(CAP * ADV)
    lin = np.clip(lin, 0, 1)
    srgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)
    out = ROOT / "previews" / "date_preview.jpg"
    Image.fromarray((srgb * 255).round().astype(np.uint8)).save(out, quality=92)
    print(out)


if __name__ == "__main__":
    main()
