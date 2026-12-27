#!/usr/bin/env python3
"""Turn SVG/PNG art into stickers the camera can burn into photos.

  python3 tools/stickers.py              # stickers/*.svg|*.png -> sdcard/CHDK/DATA/STK/
  python3 tools/stickers.py --sheet out.png   # also make a preview sheet

How it works
  1. SVG is rendered by headless Chrome (transparent background). PNG is used as
     is; a PNG with no transparency (art on plain white) gets its white background
     cut out: only white that touches the image edge, so white inside the art stays.
  2. Scaled to HEIGHT pixels tall (the camera draws each pixel as an 8x8 block).
  3. Every pixel snaps to the nearest frame colour in recipes/colors.json
     (WHITE/BLACK exact; others use the CMCOLOR estimates/calibration).
     Mostly transparent pixels are dropped.
  4. Stored as run-length rows in a small text file NAME.STK:
        STK1 <w> <h> <ncolours>
        C <i> <colour name>            one per colour used
        <y>:<x>,<len>,<i>;<x>,<len>,<i>;...   one line per non-empty row

  5. Every sticker also gets NAME.OVL: the same art rendered smooth at full size
     (STICKER_PX tall, one colour per 2x2 sensor block). With the CanonMod module the
     camera paints that one in C; the .STK stays as the stock-module fallback and
     for the sticker's size and placement.
  6. stickers/sizes.json: per sticker, "size" (x the normal height: the art is rendered
     that much taller, and the camera draws every sticker pixel the same size, so it
     comes out bigger) and "lift" (raise it by that share of its height; STK line "L n").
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
HEIGHT = 64          # sticker pixels tall; the camera draws each as an 8x8 block
STICKER_PX = HEIGHT * 8   # 512 px on the photo (~21% of the height): CMFRAME STICKER_PERMILLE = 210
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


def cutout(im: Image.Image, near_white=250) -> Image.Image:
    """art on plain white (no transparency): the white that touches the image edge
    becomes transparent; white inside the art (highlights, a white fill) stays"""
    from PIL import ImageChops, ImageDraw
    if im.mode == "RGBA" and im.getextrema()[3][0] < 255:
        return im                                   # already has a transparent background
    rgb = im.convert("RGB")
    r, g, b = rgb.point(lambda v: 255 if v >= near_white else 0).split()
    mask = ImageChops.darker(ImageChops.darker(r, g), b)    # 255 only where all three are near white
    w, h = mask.size
    px = mask.load()
    edge = [(x, 0) for x in range(w)] + [(x, h - 1) for x in range(w)] + \
           [(0, y) for y in range(h)] + [(w - 1, y) for y in range(h)]
    for xy in edge:                                 # 255 = white, 128 = white reached from the edge
        if px[xy] == 255:
            ImageDraw.floodfill(mask, xy, 128)
    alpha = mask.point(lambda v: 0 if v == 128 else 255)
    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    return out


def art_image(path: Path, px_h: int) -> Image.Image:
    """the sticker art, cropped to what is drawn, px_h pixels tall"""
    if path.suffix.lower() == ".svg":
        return render_svg(path, px_h)
    im = cutout(Image.open(path))
    bbox = im.getchannel("A").getbbox()
    if bbox:
        im = im.crop(bbox)
    return im.resize((max(1, round(im.width * px_h / im.height)), px_h), Image.LANCZOS)


def load_art(path: Path) -> Image.Image:
    return art_image(path, HEIGHT)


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


def encode(im: Image.Image, pal, only=None, max_w=MAX_W):
    if im.width > max_w:
        raise SystemExit(f"sticker too wide ({im.width}px > {max_w}); make the art less wide")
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
        if ":" not in ln:                    # L (lift) and other header lines
            continue
        y, runs = ln.split(":")
        for run in runs.split(";"):
            x, n, i = (int(v) for v in run.split(","))
            for xx in range(x, x + n):
                im.putpixel((xx, int(y)), cols[i] + (255,))
    return im


def write_smooth(art: Path, dest: Path, size: float = 1.0) -> int:
    """the sticker at full photo size (STICKER_PX x size tall), as an OVL the module paints"""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import wedding_frames as WF                     # shared OVL helpers (blocks, palette, writer)
    big = art_image(art, round(STICKER_PX * size / 2) * 2)
    rgb, op = WF.blocks(big)
    pal = WF.make_palette(rgb, op, 24)
    return WF.write_ovl(dest, WF.raw_fractions(pal), [((0, 0), WF.index(rgb, op, pal))]) // 1024


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", default=None, help="write a preview sheet PNG")
    a = ap.parse_args()
    pal = palette()
    OUT.mkdir(parents=True, exist_ok=True)
    arts = sorted(p for p in SRC.iterdir() if p.suffix.lower() in (".svg", ".png"))
    sizes = json.loads((SRC / "sizes.json").read_text()) if (SRC / "sizes.json").exists() else {}
    index, previews = [], []
    for p in arts:
        name = p.stem.upper().replace("-", "").replace("_", "")[:8]
        only = svg_colours(p, pal) if p.suffix.lower() == ".svg" else None
        opt = sizes.get(p.stem, {})
        size = float(opt.get("size", 1.0))
        h = round(HEIGHT * size)
        text, used, nruns = encode(art_image(p, h), pal, only, max_w=round(MAX_W * size))
        lift = round(h * float(opt.get("lift", 0)))
        if lift:                                     # raise it on the photo (sticker pixels)
            head, rest = text.split("\n", 1)
            text = f"{head}\nL {lift}\n{rest}"
        (OUT / f"{name}.STK").write_text(text, newline="\r\n")
        kb = write_smooth(p, OUT / f"{name}.OVL", size)    # smooth version, painted by the module
        print(f"{'':20}    {name}.OVL  {kb} KB smooth")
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
