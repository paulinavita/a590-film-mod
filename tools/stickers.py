#!/usr/bin/env python3
"""Turn SVG/PNG art into stickers the camera can burn into photos.

  python3 tools/stickers.py              # stickers/*.svg|*.png -> sdcard/CHDK/DATA/STK/
  python3 tools/stickers.py --sheet out.png   # also make a preview sheet

How it works
  1. SVG is rendered by headless Chrome (transparent background); PNG used as is.
  2. Scaled to HEIGHT pixels tall (the camera draws each pixel as a 4x4 block).
  3. Every pixel snaps to the nearest frame colour in recipes/colors.json
     (WHITE/BLACK exact; others use the CMCOLOR estimates/calibration).
     Mostly transparent pixels are dropped.
  4. Stored as run-length rows in a small text file NAME.STK:
        STK1 <w> <h> <ncolours>
        C <i> <colour name>            one per colour used
        <y>:<x>,<len>,<i>;<x>,<len>,<i>;...   one line per non-empty row

Design tips: bold shapes, black outlines, few colours from colors.json, no thin lines.
"""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "stickers"
OUT = ROOT / "sdcard" / "CHDK" / "DATA" / "STK"
COLORS = ROOT / "recipes" / "colors.json"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
HEIGHT = 64          # sticker pixels tall; x4 on the photo = 256 px (~10% of the height)
MAX_W = 256


def render_svg(svg: Path, px_h: int) -> Image.Image:
    """Render an SVG with headless Chrome at a known size, keeping transparency."""
    import re
    text = svg.read_text()
    m = re.search(r'viewBox="([\d.\s-]+)"', text)
    if not m:
        raise SystemExit(f"{svg.name}: needs a viewBox")
    _, _, vw, vh = (float(v) for v in m.group(1).split())
    scale = 4                                   # render big, downscale = smooth edges
    h = px_h * scale
    w = round(h * vw / vh)
    with tempfile.TemporaryDirectory() as d:
        html = Path(d) / "s.html"
        html.write_text(f'<html><body style="margin:0;background:transparent">'
                        f'<img src="file://{svg.resolve()}" style="width:{w}px;height:{h}px;display:block"></body></html>')
        png = Path(d) / "s.png"
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--default-background-color=00000000", f"--window-size={w},{h}",
                        f"--screenshot={png}", f"file://{html}"],
                       check=True, capture_output=True, timeout=60)
        im = Image.open(png).convert("RGBA")
        im.load()
    return im.resize((round(w / scale), px_h), Image.LANCZOS)


def load_art(path: Path) -> Image.Image:
    if path.suffix.lower() == ".svg":
        return render_svg(path, HEIGHT)
    im = Image.open(path).convert("RGBA")
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    return im.resize((max(1, round(im.width * HEIGHT / im.height)), HEIGHT), Image.LANCZOS)


def palette():
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import colors as C
    pal = []
    for c in json.loads(COLORS.read_text())["colors"]:
        rgb = C.hex_rgb(c["rgb"])
        pal.append((c["name"], rgb, C.to_lab(rgb)))
    return pal


def nearest(rgb, pal, cache):
    if rgb in cache:
        return cache[rgb]
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import colors as C
    lab = C.to_lab(rgb)
    best = min(pal, key=lambda p: sum((a - b) ** 2 for a, b in zip(lab, p[2])))
    cache[rgb] = best[0]
    return best[0]


def main_colours(im: Image.Image, pal, min_share=0.03):
    """Palette colours that make up at least min_share of the opaque pixels.
    Edge pixels (anti-aliasing blends) then snap to one of these, not to random others."""
    counts, cache, total = {}, {}, 0
    for r, g, b, a in im.getdata():
        if a >= 200:
            n = nearest((r, g, b), pal, cache)
            counts[n] = counts.get(n, 0) + 1
            total += 1
    keep = [n for n, c in counts.items() if c >= total * min_share] or list(counts)
    return [p for p in pal if p[0] in keep]


def svg_colours(path: Path, pal):
    """The palette colours an SVG actually uses (its fill/stroke hex values)."""
    import re
    cache = {}
    names = {nearest(tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)), pal, cache)
             for h in re.findall(r"#[0-9A-Fa-f]{6}\b", path.read_text())}
    return [p for p in pal if p[0] in names]


def encode(im: Image.Image, pal, only=None):
    if im.width > MAX_W:
        raise SystemExit(f"sticker too wide ({im.width}px > {MAX_W}); make the art less wide")
    pal = only or main_colours(im, pal, min_share=0.08)
    cache, names, rows = {}, [], []
    px = im.load()
    for y in range(im.height):
        runs, x = [], 0
        while x < im.width:
            r, g, b, a = px[x, y]
            if a < 128:
                x += 1
                continue
            name = nearest((r, g, b), pal, cache)
            if name not in names:
                names.append(name)
            start = x
            while x < im.width:
                r2, g2, b2, a2 = px[x, y]
                if a2 < 128 or nearest((r2, g2, b2), pal, cache) != name:
                    break
                x += 1
            runs.append((start, x - start, names.index(name) + 1))
        if runs:
            rows.append(f"{y}:" + ";".join(f"{a},{b},{c}" for a, b, c in runs))
    head = [f"STK1 {im.width} {im.height} {len(names)}"] + [f"C {i + 1} {n}" for i, n in enumerate(names)]
    return "\n".join(head + rows) + "\n", names, sum(r.count(";") + 1 for r in rows)


def decode_preview(text: str, pal) -> Image.Image:
    lines = text.strip().split("\n")
    _, w, h, _ = lines[0].split()
    cols = {}
    rgb = {n: c for n, c, _ in pal}
    im = Image.new("RGBA", (int(w), int(h)), (0, 0, 0, 0))
    for ln in lines[1:]:
        if ln.startswith("C "):
            _, i, n = ln.split(" ", 2)
            cols[int(i)] = rgb[n]
            continue
        y, runs = ln.split(":")
        for run in runs.split(";"):
            x, n, i = (int(v) for v in run.split(","))
            for xx in range(x, x + n):
                im.putpixel((xx, int(y)), cols[i] + (255,))
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", default=None, help="write a preview sheet PNG")
    a = ap.parse_args()
    pal = palette()
    OUT.mkdir(parents=True, exist_ok=True)
    arts = sorted(p for p in SRC.iterdir() if p.suffix.lower() in (".svg", ".png"))
    index, previews = [], []
    for p in arts:
        name = p.stem.upper().replace("-", "").replace("_", "")[:8]
        only = svg_colours(p, pal) if p.suffix.lower() == ".svg" else None
        text, used, nruns = encode(load_art(p), pal, only)
        (OUT / f"{name}.STK").write_text(text, newline="\r\n")
        index.append(name)
        previews.append((name, decode_preview(text, pal)))
        print(f"{p.name:20} -> {name}.STK  {nruns:4} runs  colours: {', '.join(used)}")
    (OUT / "INDEX.TXT").write_text("\n".join(index) + "\n", newline="\r\n")
    print(f"{len(index)} stickers -> {OUT.relative_to(ROOT)}")
    if a.sheet:
        cell = 4
        W = sum(im.width * cell + 24 for _, im in previews) + 24
        sheet = Image.new("RGB", (W, HEIGHT * cell + 48), (120, 120, 120))
        x = 24
        for _, im in previews:
            big = im.resize((im.width * cell, im.height * cell), Image.NEAREST)
            sheet.paste(big, (x, 24), big)
            x += big.width + 24
        sheet.save(a.sheet)
        print(f"sheet -> {a.sheet}")


if __name__ == "__main__":
    main()
