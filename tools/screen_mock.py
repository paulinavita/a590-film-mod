#!/usr/bin/env python3
"""Draw the camera's CanonMod screens as PNGs (2x size) so the UI can be judged
on the Mac.   python3 tools/screen_mock.py [out_dir]   (default: previews/screens)
"""
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
# CHDK script colours 256+ (approximate RGB of the CHDK palette)
COL = {256: None, 257: (0, 0, 0), 258: (255, 255, 255), 259: (230, 40, 40), 260: (130, 20, 20),
       261: (255, 120, 120), 262: (40, 200, 60), 263: (20, 110, 30), 264: (140, 240, 150),
       265: (40, 70, 230), 266: (20, 30, 120), 267: (140, 200, 255), 268: (140, 140, 140),
       269: (60, 60, 60), 270: (200, 200, 200), 271: (255, 225, 40), 272: (170, 140, 20),
       273: (255, 245, 160), 274: (60, 60, 60), 275: (210, 60, 200)}
S = 2  # output scale
_PAL = ROOT / "tools" / "chdk" / "a590_palette.json"     # the camera's real palette, if read
if _PAL.exists():
    for _i, _v in json.loads(_PAL.read_text()).items():
        if _v[3] > 200 and (int(_i) < 256 or int(_i) in COL):
            COL[int(_i)] = tuple(_v[:3])


def font(scale):
    for name in ("/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Monaco.ttf"):
        try:
            return ImageFont.truetype(name, 13 * scale * S)
        except OSError:
            pass
    return ImageFont.load_default()


def render(ops):
    im = Image.new("RGB", (360 * S, 240 * S), (30, 34, 30))   # dark "live view" behind
    d = ImageDraw.Draw(im)
    for op in ops:
        kind = op[0]
        if kind == "rectf":
            _, x1, y1, x2, y2, c = op
            if COL.get(c):
                d.rectangle([x1 * S, y1 * S, x2 * S + S - 1, y2 * S + S - 1], fill=COL[c])
        elif kind == "rect":
            _, x1, y1, x2, y2, c = op
            if COL.get(c):
                d.rectangle([x1 * S, y1 * S, x2 * S, y2 * S], outline=COL[c], width=S)
        elif kind == "ellipsef":
            _, cx, cy, a, b, c = op
            if COL.get(c):
                d.ellipse([(cx - a) * S, (cy - b) * S, (cx + a) * S + S - 1, (cy + b) * S + S - 1], fill=COL[c])
        elif kind == "line":
            _, x1, y1, x2, y2, c = op
            if COL.get(c):
                d.line([x1 * S, y1 * S, x2 * S, y2 * S], fill=COL[c], width=S)
        elif kind == "pixel":
            _, x, y, c = op
            if COL.get(c):
                d.rectangle([x * S, y * S, x * S + S - 1, y * S + S - 1], fill=COL[c])
        elif kind == "text":
            _, x, y, t, fg, bg, sc = op
            sc = int(sc or 1)
            w, h = len(t) * 8 * sc, 16 * sc
            if COL.get(bg):
                d.rectangle([x * S, y * S, (x + w) * S - 1, (y + h) * S - 1], fill=COL[bg])
            if COL.get(fg):
                d.text((x * S, y * S), t, fill=COL[fg], font=font(sc))
    return im


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "previews" / "screens"
    out.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(["node", str(ROOT / "tools" / "screen_mock.mjs")], capture_output=True, text=True, check=True)
    shots = json.loads(res.stdout)
    ims = []
    for name, ops in shots.items():
        im = render(ops)
        im.save(out / f"{name}.png")
        ims.append((name, im))
    W = 360 * S
    sheet = Image.new("RGB", (2 * W + 48, ((len(ims) + 1) // 2) * (240 * S + 40) + 16), (20, 20, 20))
    sd = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(ims):
        x, y = 16 + (i % 2) * (W + 16), 16 + (i // 2) * (240 * S + 40)
        sheet.paste(im, (x, y))
        sd.text((x, y + 240 * S + 6), name, fill=(220, 220, 220), font=font(1))
    sheet.save(out / "all_screens.png")
    print(f"{len(ims)} screens -> {out}")


if __name__ == "__main__":
    main()
