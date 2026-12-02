#!/usr/bin/env python3
"""Turn a full-frame artwork (frame/*.jpeg) into an in-camera photo frame.

The art is a picture with a white "window" in the middle where the photo shows.
It becomes a run-length file in the sticker format (STK1, see tools/stickers.py),
covering the whole JPEG area at CELL raw pixels per art pixel:

  - inside the window: near-white = transparent (the photo shows); art on top stays
  - outside the window: everything is painted (white paper included)
  - colours snap to the paintable frame colours in recipes/colors.json

The art is 16:9, photos are 4:3: --fit stretch (scale height) or --fit repeat
(repeat the plainest band of rows so round shapes keep their shape).

  python3 tools/frame_art.py                     -> sdcard/CHDK/DATA/FRM/WEDDING.STK
  python3 tools/frame_art.py --preview PHOTO.JPG -> previews/frame_art/
  python3 tools/frame_art.py --app               -> app/frames/*.png (full quality, for the phone app)
"""
import argparse
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import colors as C  # noqa: E402

SRC = ROOT / "frame" / "frame_2_lua_simplified.jpeg"
OUT = ROOT / "sdcard" / "CHDK" / "DATA" / "FRM"
JW, JH = 3264, 2448            # A590 JPEG area (raw pixels)
CELL = 16                      # raw pixels per art cell -> 204 x 153 cells
WINDOW = (122, 138, 1252, 668) # photo window in the source art (x1, y1, x2, y2), measured on the black lines
REPEAT_ROW = 370               # plainest row of the side borders (fewest colour changes)
USE = ["WHITE", "BLACK", "RED", "GREEN", "BLUE", "GOLD", "BURGUNDY", "NAVY", "FOREST", "MUSTARD", "CORAL"]


def palette():
    pal = []
    for c in json.loads((ROOT / "recipes" / "colors.json").read_text())["colors"]:
        if c["name"] in USE:
            rgb = C.hex_rgb(c["rgb"])
            pal.append((c["name"], rgb, C.to_lab(rgb)))
    return pal


def fit(art: Image.Image, mode: str):
    """-> (RGB image at grid size, window in grid cells)"""
    gw, gh = JW // CELL, JH // CELL
    w, h = art.size
    x1, y1, x2, y2 = WINDOW
    if mode == "stretch":
        im = art.resize((gw, gh), Image.LANCZOS)
        sx, sy = gw / w, gh / h
        return im, (x1 * sx, y1 * sy, x2 * sx, y2 * sy)
    # repeat: scale to grid width, then insert copies of REPEAT_ROW to reach the grid height
    s = gw / w
    sh = round(h * s)
    small = art.resize((gw, sh), Image.LANCZOS)
    extra = gh - sh
    r = round(REPEAT_ROW * s)
    im = Image.new("RGB", (gw, gh))
    im.paste(small.crop((0, 0, gw, r)), (0, 0))
    band = small.crop((0, r, gw, r + 1))
    for k in range(extra):
        im.paste(band, (0, r + k))
    im.paste(small.crop((0, r, gw, sh)), (0, r + extra))
    def ymap(y):
        ys = y * s
        return ys if ys < r else ys + extra
    return im, (x1 * s, ymap(y1), x2 * s, ymap(y2))


def encode(im: Image.Image, win, pal):
    cache, names, rows, runs_total = {}, [], [], 0
    def nearest(rgb):
        if rgb not in cache:
            lab = C.to_lab(rgb)
            cache[rgb] = min(pal, key=lambda p: sum((a - b) ** 2 for a, b in zip(lab, p[2])))[0]
        return cache[rgb]
    px = im.load()
    wx1, wy1, wx2, wy2 = win
    grid = []
    for y in range(im.height):
        row = []
        for x in range(im.width):
            r, g, b = px[x, y]
            inside = wx1 + 0.5 <= x <= wx2 - 0.5 and wy1 + 0.5 <= y <= wy2 - 0.5
            if inside and min(r, g, b) > 200:
                row.append(None)                     # transparent: the photo
            else:
                row.append(nearest((r, g, b)))
        grid.append(row)
    for y, row in enumerate(grid):
        runs, x = [], 0
        while x < len(row):
            n = row[x]
            if n is None:
                x += 1
                continue
            s = x
            while x < len(row) and row[x] == n:
                x += 1
            if n not in names:
                names.append(n)
            runs.append((s, x - s, names.index(n) + 1))
        if runs:
            rows.append(f"{y}:" + ";".join(f"{a},{b},{c}" for a, b, c in runs))
            runs_total += len(runs)
    head = [f"STK1 {im.width} {im.height} {len(names)}"] + [f"C {i + 1} {n}" for i, n in enumerate(names)]
    return "\n".join(head + rows) + "\n", grid, runs_total


def render(grid, pal, photo=None):
    rgb = {n: c for n, c, _ in pal}
    gw, gh = len(grid[0]), len(grid)
    base = Image.new("RGB", (gw, gh), (128, 128, 128))
    if photo:
        p = Image.open(photo).convert("RGB").resize((gw * 4, gh * 4))
        base = p.resize((gw * 4, gh * 4))
    out = base if photo else base.resize((gw * 4, gh * 4))
    over = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    for y, row in enumerate(grid):
        for x, n in enumerate(row):
            if n:
                over.putpixel((x, y), rgb[n] + (255,))
    over = over.resize((gw * 4, gh * 4), Image.NEAREST)
    out = out.convert("RGBA")
    out.alpha_composite(over)
    return out.convert("RGB")


APP_ART = {"wedding": ROOT / "frame" / "frame_2.jpeg",
           "wedding-simple": ROOT / "frame" / "frame_2_lua_simplified.jpeg"}
APP_W, APP_H = 2048, 1536        # 4:3 like the photos; the app scales it to each photo


def app_png(src: Path, dest: Path):
    """full-colour overlay: art stretched to 4:3, the photo window see-through with soft edges"""
    import numpy as np
    art = Image.open(src).convert("RGB")
    w, h = art.size
    im = np.asarray(art.resize((APP_W, APP_H), Image.LANCZOS)).astype(np.float32)
    x1, y1, x2, y2 = WINDOW
    sx, sy = APP_W / w, APP_H / h
    alpha = np.full((APP_H, APP_W), 255.0)
    wx1, wy1, wx2, wy2 = int(x1 * sx), int(y1 * sy), int(x2 * sx), int(y2 * sy)
    win = im[wy1:wy2, wx1:wx2]
    lo = win.min(axis=2)                           # whiteness: 255 = paper white
    alpha[wy1:wy2, wx1:wx2] = np.clip((245 - lo) * 255 / 50, 0, 255)
    out = np.dstack([im, alpha]).round().astype(np.uint8)
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGBA").save(dest, optimize=True)
    return (wx1 / APP_W, wy1 / APP_H, wx2 / APP_W, wy2 / APP_H)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fit", choices=["stretch", "repeat"], default="stretch")
    ap.add_argument("--preview", type=Path)
    ap.add_argument("--app", action="store_true")
    a = ap.parse_args()
    if a.app:
        for name, src in APP_ART.items():
            win = app_png(src, ROOT / "app" / "frames" / f"{name}.png")
            print(f"app/frames/{name}.png  window {tuple(round(v, 4) for v in win)}")
        return
    pal = palette()
    im, win = fit(Image.open(SRC).convert("RGB"), a.fit)
    text, grid, nruns = encode(im, win, pal)
    if a.preview:
        d = ROOT / "previews" / "frame_art"
        d.mkdir(parents=True, exist_ok=True)
        dest = d / f"wedding_{a.fit}.jpg"
        render(grid, pal, a.preview).save(dest, quality=88)
        print(f"{dest}  ({nruns} runs)")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "WEDDING.STK").write_text(text, newline="\r\n")
    print(f"WEDDING.STK: {len(grid[0])}x{len(grid)} cells of {CELL}px, {nruns} runs -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
