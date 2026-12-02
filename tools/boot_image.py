#!/usr/bin/env python3
"""The boot picture (frame/bootscreen/final.jpeg) in the camera's own screen
colours: 360x240, every pixel one of the palette entries read by
tools/chdk/palette_probe.py (tools/chdk/a590_palette.json).

  python3 tools/boot_image.py   -> previews/boot/image_final.png (3x, how it would look)
                                   sdcard/CHDK/DATA/BOOT.BIN (360*240 palette indices, row by row; = image_final)
Flat colours only: the A590 LCD (115k dots) is coarser than the 360x240 overlay,
so any 1-pixel dot pattern turns into stripes on the real screen.
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import colors as C  # noqa: E402
SRC = ROOT / "frame" / "bootscreen" / "final.jpeg"
PAL = ROOT / "tools" / "chdk" / "a590_palette.json"          # read in playback
PAL_REC = ROOT / "tools" / "chdk" / "a590_palette_rec.json"  # read in shooting mode
PREV = ROOT / "previews" / "boot"
BIN = ROOT / "sdcard" / "CHDK" / "DATA" / "BOOT.BIN"           # drawn when the camera starts in playback
BIN_REC = ROOT / "sdcard" / "CHDK" / "DATA" / "BOOTR.BIN"      # ... in shooting mode
W, H = 360, 240
MODE_SAFE_WHITE, MODE_SAFE_BLACK = 0x11, 0xFF   # same colour in playback and shooting mode


CLUSTERS = 48     # colour areas the cartoon is reduced to before mapping
L_WEIGHT = 0.45   # brightness counts less than hue/saturation: green stays green, skin stays warm


def lab(c):
    return C.to_lab(tuple(int(v) for v in c))


SAT_BOOST = 1.8  # the screen's colours are loud: match a louder version of each soft colour


DARK_L = 40       # darker than this (hair, beards, outlines): grey/black by brightness only


def nearest_by_hue(c, labs):
    l0, a0, b0 = lab(c)
    if l0 < DARK_L and b0 >= 0:     # dark warm (brown hair) must not turn orange; dark blue stays blue
        greys = [k for k in range(len(labs)) if abs(labs[k][1]) < 4 and abs(labs[k][2]) < 4]
        return min(greys, key=lambda k: abs(labs[k][0] - l0 * 0.85))
    a0, b0 = a0 * SAT_BOOST, b0 * SAT_BOOST
    return min(range(len(labs)), key=lambda k: (L_WEIGHT * (labs[k][0] - l0)) ** 2
               + (labs[k][1] - a0) ** 2 + (labs[k][2] - b0) ** 2)


def build(pal_path, bin_path, preview):
    """the picture in one mode's palette: only entries that are solid in that mode"""
    pal = {int(i): v for i, v in json.loads(pal_path.read_text()).items()}
    # usable: real palette entries (0..255) that are fully opaque; dedupe identical colours
    idx, seen = [], set()
    for i in range(1, 256):
        r, g, b, a = pal[i]
        if a > 240 and (r, g, b) not in seen:
            seen.add((r, g, b))
            idx.append(i)
    flat = [c for i in idx for c in pal[i][:3]]
    pimg = Image.new("P", (1, 1))
    pimg.putpalette(flat + flat[:3] * (256 - len(idx)))
    src = Image.open(SRC).convert("RGB").resize((W, H), Image.LANCZOS)
    PREV.mkdir(parents=True, exist_ok=True)
    src = src.filter(ImageFilter.MedianFilter(3))
    rgb = [tuple(pal[i][:3]) for i in idx]
    labs = [lab(c) for c in rgb]
    white = min(range(len(idx)), key=lambda k: sum((255 - c) ** 2 for c in rgb[k]))
    # 1. the cartoon's own flat colour areas (no dithering anywhere)
    areas = src.quantize(colors=CLUSTERS, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    centres = areas.getpalette()[:CLUSTERS * 3]
    # 2. each area -> one screen colour (paper -> clean white)
    to_screen = []
    for k in range(CLUSTERS):
        c = centres[k * 3:k * 3 + 3]
        paper = min(c) > 205 and max(c) - min(c) < 30
        to_screen.append(white if paper else nearest_by_hue(c, labs))
        if "-v" in sys.argv:
            print(f"  area {tuple(c)} -> {rgb[to_screen[-1]]}")
    flat = Image.new("P", (W, H)); flat.putpalette(pimg.getpalette())
    flat.putdata([to_screen[a] for a in areas.getdata()])
    # 3. drop lone pixels / thin speckle (they shimmer on the small LCD)
    flat = flat.convert("RGB").filter(ImageFilter.ModeFilter(3)).filter(ImageFilter.ModeFilter(3))
    flat = flat.quantize(palette=pimg, dither=Image.Dither.NONE)
    data = list(flat.getdata())
    flat.convert("RGB").resize((W * 3, H * 3), Image.NEAREST).save(PREV / preview)
    # white and black: the palette entries CHDK itself uses in BOTH playback and
    # shooting mode (platform/a590/platform_palette.c), so the paper stays white
    # and outlines black whatever mode the camera starts in
    out = [idx[min(p, len(idx) - 1)] for p in data]
    out = [MODE_SAFE_WHITE if p == white or min(rgb[p]) > 240 else MODE_SAFE_BLACK if max(rgb[p]) < 8 else o
           for p, o in zip(data, out)]
    bin_path.write_bytes(bytes(out))
    print(f"white {100 * out.count(MODE_SAFE_WHITE) / len(out):.0f}% of the screen -> entry 0x{MODE_SAFE_WHITE:02X}, "
          f"black {100 * out.count(MODE_SAFE_BLACK) / len(out):.0f}% -> 0x{MODE_SAFE_BLACK:02X}")
    runs = sum(1 for n in range(len(data)) if n % W == 0 or data[n] != data[n - 1])
    print(f"{runs} colour runs to draw")
    print(f"{len(idx)} usable screen colours -> {PREV.relative_to(ROOT)}/{preview}, {bin_path.relative_to(ROOT)}")


def main():
    build(PAL, BIN, "image_final.png")                 # playback palette
    if PAL_REC.exists():                               # shooting mode: Canon swaps palette entries
        build(PAL_REC, BIN_REC, "image_rec.png")
    else:
        print("no shooting-mode palette yet (tools/chdk/palette_probe.py --rec): the camera shows the rings there")


if __name__ == "__main__":
    main()
