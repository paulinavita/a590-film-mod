#!/usr/bin/env python3
"""Boot screen ideas for the wedding: Portuguese azulejo + Indian marigold/mandala.

Drawn ONLY with filled rectangles in CHDK's screen colours (360x240), so the
chosen design can be ported 1:1 to CANONMOD.LUA fill() calls.

  python3 tools/boot_designs_wedding.py   -> previews/boot/wedding/*.png
"""
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "previews" / "boot" / "wedding"
W, H, S = 360, 240, 3

C = dict(BLACK=(0, 0, 0), WHITE=(255, 255, 255), RED=(230, 40, 40), RED_DK=(130, 20, 20),
         RED_LT=(255, 120, 120), GREEN=(40, 200, 60), GREEN_DK=(20, 110, 30),
         BLUE=(40, 70, 230), BLUE_DK=(20, 30, 120), BLUE_LT=(140, 200, 255),
         GREY=(140, 140, 140), GREY_DK=(60, 60, 60), GREY_LT=(200, 200, 200),
         YELLOW=(255, 225, 40), YELLOW_DK=(170, 140, 20), YELLOW_LT=(255, 245, 160))


class Screen:
    def __init__(self, bg="BLACK"):
        self.im = Image.new("RGB", (W * S, H * S), C[bg])
        self.d = ImageDraw.Draw(self.im)
        self.fills = 1

    def rect(self, x1, y1, x2, y2, c):
        x1, x2 = sorted((int(x1), int(x2))); y1, y2 = sorted((int(y1), int(y2)))
        x1, y1 = max(0, x1), max(0, y1); x2, y2 = min(W - 1, x2), min(H - 1, y2)
        if x2 < x1 or y2 < y1:
            return
        self.d.rectangle([x1 * S, y1 * S, x2 * S + S - 1, y2 * S + S - 1], fill=C[c])
        self.fills += 1

    def disc(self, cx, cy, r, c):
        for dy in range(-r, r + 1):
            dx = int(math.sqrt(max(0, r * r - dy * dy)) + 0.3)
            self.rect(cx - dx, cy + dy, cx + dx, cy + dy, c)

    def ring(self, cx, cy, r1, r2, c, skip=None):
        """annulus r1..r2 as row spans; skip(x, y) -> True leaves a pixel out (for interlocking)"""
        for dy in range(-r2, r2 + 1):
            xo = math.sqrt(max(0, r2 * r2 - dy * dy))
            xi = math.sqrt(r1 * r1 - dy * dy) if abs(dy) < r1 else -1
            for sgn in (-1, 1):
                a, b = (cx + sgn * xi, cx + sgn * xo) if xi >= 0 else (cx - xo, cx + xo)
                if xi < 0 and sgn == 1:
                    break
                xs = [x for x in range(int(round(min(a, b))), int(round(max(a, b))) + 1)
                      if not (skip and skip(x, cy + dy))]
                start = None
                for i, x in enumerate(xs + [None]):
                    if start is None:
                        start = x
                    elif x is None or x != xs[i - 1] + 1:
                        self.rect(start, cy + dy, xs[i - 1], cy + dy, c)
                        start = x

    def text(self, y, s, c, scale=1, x=None, spacing=0):
        f = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 13 * scale * S)
        s2 = (" " * spacing).join(s) if spacing else s
        tw = self.d.textlength(s2, font=f)
        xx = (W * S - tw) / 2 if x is None else x * S
        self.d.text((xx, y * S), s2, fill=C[c], font=f)

    def save(self, name):
        OUT.mkdir(parents=True, exist_ok=True)
        self.im.save(OUT / f"{name}.png")
        return self.fills


def rings(sc, cx, cy, r=26, t=5, gap=30):
    """two interlocked gold rings + a small diamond: the left ring passes over the right at the top"""
    lx, rx = cx - gap // 2, cx + gap // 2
    def under_right(x, y):    # where the left ring crosses OVER the right one (top crossing)
        return (x - lx) ** 2 + (y - cy) ** 2 <= r * r and (x - lx) ** 2 + (y - cy) ** 2 >= (r - t) ** 2 and y < cy
    sc.ring(rx, cy, r - t, r, "YELLOW", skip=under_right)
    def under_left(x, y):     # bottom crossing: right ring on top
        return (x - rx) ** 2 + (y - cy) ** 2 <= r * r and (x - rx) ** 2 + (y - cy) ** 2 >= (r - t) ** 2 and y >= cy
    sc.ring(lx, cy, r - t, r, "YELLOW", skip=under_left)
    sc.ring(lx, cy, r - 2, r - 1, "YELLOW_LT", skip=under_left)        # a shine line
    # diamond on the right ring
    top = cy - r - 1
    for i, w in enumerate([1, 3, 5, 3, 1]):
        sc.rect(rx - w // 2, top - 9 + i, rx + w // 2, top - 9 + i, "WHITE")
    sc.rect(rx - 1, top - 4, rx + 1, top, "YELLOW")


def azulejo(sc, x, y, s=20):
    """one blue-and-white tile: corner quarter-flowers + centre star"""
    sc.rect(x, y, x + s - 1, y + s - 1, "WHITE")
    h = s // 2
    for cx, cy in ((x, y), (x + s - 1, y), (x, y + s - 1), (x + s - 1, y + s - 1)):
        for dy in range(-5, 6):
            dx = int(math.sqrt(25 - dy * dy))
            yy = cy + dy
            if y <= yy < y + s:
                sc.rect(max(x, cx - dx), yy, min(x + s - 1, cx + dx), yy, "BLUE")
    # centre: diamond with a dot
    for i in range(5):
        sc.rect(x + h - i, y + h - 4 + i, x + h + i, y + h - 4 + i, "BLUE_DK")
        sc.rect(x + h - i, y + h + 4 - i, x + h + i, y + h + 4 - i, "BLUE_DK")
    sc.rect(x + h - 1, y + h - 1, x + h + 1, y + h + 1, "BLUE_LT")


def azulejo_band(sc, y, s=20):
    n = W // s + 1
    off = (W - n * s) // 2
    for i in range(n):
        azulejo(sc, off + i * s, y, s)


def toran(sc, y0=0, swags=4, depth=16):
    """marigold garland: swags of flowers with mango leaves at the joints"""
    span = W / swags
    for k in range(swags):
        x0 = k * span
        for j in range(0, int(span) + 1, 7):
            t = j / span
            x = x0 + j
            y = y0 + 4 + depth * math.sin(math.pi * t)
            col = "YELLOW" if (j // 7) % 2 == 0 else "YELLOW_DK"
            sc.disc(int(x), int(y), 3, col)
        # leaf hanging at the joint
        jx = int(x0)
        for i, w in enumerate([1, 2, 3, 3, 2, 1]):
            sc.rect(jx - w // 2, y0 + 8 + i, jx + w // 2, y0 + 8 + i, "GREEN_DK")
    sc.disc(W - 1, y0 + 4, 3, "YELLOW")


def mandala(sc, cx, cy, r, col="YELLOW_DK", dots=16):
    for k in range(dots):
        a = 2 * math.pi * k / dots
        sc.disc(int(cx + r * math.cos(a)), int(cy + r * math.sin(a)), 1, col)
    for k in range(dots // 2):
        a = 2 * math.pi * (k + .5) / (dots // 2)
        sc.disc(int(cx + (r + 7) * math.cos(a)), int(cy + (r + 7) * math.sin(a)), 2, col)


def loading_bar(sc, y=226, frac=0.6, x1=120, x2=240, col="YELLOW"):
    sc.rect(x1, y, x2, y + 2, "GREY_DK")
    sc.rect(x1, y, x1 + (x2 - x1) * frac, y + 2, col)


TAG = "rings on. hamstrings warmed up."


def option_a():
    """Toran & Azulejo: marigold garland on top, a row of azulejo tiles at the bottom"""
    sc = Screen("BLACK")
    toran(sc)
    rings(sc, 180, 82, r=26)
    sc.text(122, "CANONMOD", "WHITE", 2, spacing=1)
    sc.rect(170, 157, 190, 158, "YELLOW")
    sc.text(162, "Parabéns · Shubh Vivah", "YELLOW_LT")
    sc.text(180, TAG, "GREY_LT")
    loading_bar(sc, y=204, x1=130, x2=230)
    azulejo_band(sc, 220)
    return sc


def option_b():
    """Two halves meet: azulejo blue on the left, deep red with gold mandala on the right"""
    sc = Screen("BLACK")
    sc.rect(0, 0, 179, 150, "BLUE_DK")
    for yy in range(4, 130, 24):
        for xx in range(4 + (12 if (yy // 24) % 2 else 0), 176, 24):
            sc.rect(xx + 9, yy + 4, xx + 11, yy + 16, "BLUE_LT")
            sc.rect(xx + 4, yy + 9, xx + 16, yy + 11, "BLUE_LT")
            sc.rect(xx + 9, yy + 9, xx + 11, yy + 11, "WHITE")
    sc.rect(180, 0, 359, 150, "RED_DK")
    mandala(sc, 270, 75, 46, "YELLOW_DK", dots=20)
    mandala(sc, 270, 75, 30, "YELLOW_DK", dots=14)
    sc.rect(0, 151, 359, 152, "YELLOW")
    sc.disc(180, 75, 40, "BLACK")
    rings(sc, 180, 77, r=22, t=4, gap=24)
    sc.text(164, "CANONMOD", "WHITE", 2, spacing=1)
    sc.text(198, TAG, "GREY_LT")
    loading_bar(sc, y=224)
    return sc


def option_c():
    """Minimal: black, gold rings inside a thin mandala, one azulejo tile at each corner"""
    sc = Screen("BLACK")
    for x, y in ((6, 6), (334, 6), (6, 214), (334, 214)):
        azulejo(sc, x, y, 20)
    sc.rect(32, 15, 327, 15, "YELLOW_DK")
    sc.rect(32, 224, 327, 224, "YELLOW_DK")
    mandala(sc, 180, 80, 52, "YELLOW_DK", dots=28)
    rings(sc, 180, 80, r=26)
    sc.text(144, "CANONMOD", "WHITE", 2, spacing=1)
    sc.text(178, "Parabéns · Shubh Vivah", "YELLOW_LT")
    sc.text(196, TAG, "GREY_LT")
    loading_bar(sc, y=214, x1=140, x2=220)
    return sc


def main():
    out = []
    for name, fn in (("A_toran_azulejo", option_a), ("B_two_halves", option_b), ("C_minimal_corners", option_c)):
        sc = fn()
        n = sc.save(name)
        out.append((name, sc.im))
        print(f"{name}: {n} fills")
    w, h = out[0][1].size
    sheet = Image.new("RGB", (w * 3 + 40, h + 60), (245, 245, 240))
    dd = ImageDraw.Draw(sheet)
    f = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 28)
    for i, (name, im) in enumerate(out):
        sheet.paste(im, (10 + i * (w + 10), 50))
        dd.text((10 + i * (w + 10), 10), name.replace("_", " "), fill=(0, 0, 0), font=f)
    sheet.save(OUT / "options.png")
    print(OUT / "options.png")


if __name__ == "__main__":
    main()
