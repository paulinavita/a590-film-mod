#!/usr/bin/env python3
"""Two wedding frames for the A590, rendered smooth at full JPEG resolution and
painted by the CanonMod raw module ("*OVERLAY*", like the CineStill strip):

  RECEIPT     a cream till receipt on black with TWO photo slots stacked (shot A
              fills slot 1, shot B slot 2; the camera joins them), a late-night
              reception bill: TAX INVOICE, "billed to: <names> (too late now)",
              DATE / TILL, a typewriter item list between dotted rules (the 1 / 2 / 4
              gag), rounded photo slots, KEEP RECEIPT FOR ALIBI and a barcode with
              its caption. The date is printed per shot from small digit patches.
  STRIP       an off-white photo-booth strip, two photos stacked like RECEIPT, black
              and white only (the camera shoots it in B/W): film-edge marks, the
              names in small print on the side, "The Wedding" in a flourished script (Zapfino).
  VIEWFINDER  one photo in a dark phone-style viewfinder: thin thirds grid, small
              edge print, FILM FRAME 400 down the sides, a mode bar with WEDDING
              picked and a thin shutter ring.

Files (personal, not in git), in sdcard/CHDK/DATA/FRM/:
  RECEIPT.OVL, VIEWFIND.OVL   smooth art, one colour per 2x2 sensor block
  RD/RDpd.OVL                 receipt date: digit d at position p (dd.mm.yy -> p 0..5)
  RECEIPT.STK, VIEWFIND.STK   pixel fallbacks for the stock module; they also carry the
                              geometry CMFRAME reads: "S n x1 y1 x2 y2" in 16-px cells
                              (0 = window, 1/2 = receipt slots, 3 = fallback date line)

  python3 tools/wedding_frames.py --names "ANA & JO" [--tagline TEXT] [--photo IMG.JPG] [--out DIR]
  previews: previews/frames/receipt.png, viewfinder.png (smooth, over --photo)
"""
import argparse
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import colors as C  # noqa: E402

W, H, CELL = 3264, 2448, 16                     # A590 JPEG area; art cells of 16 px
GW, GH = W // CELL, H // CELL
OUT = ROOT / "sdcard" / "CHDK" / "DATA" / "FRM"
PREV = ROOT / "previews" / "frames"

SUP = "/System/Library/Fonts/Supplemental/"
F_TYPE = SUP + "Courier New.ttf"
F_TYPE_B = SUP + "Courier New Bold.ttf"
F_HEAD = SUP + "Arial Black.ttf"
F_UI = "/System/Library/Fonts/HelveticaNeue.ttc"


def font(path, size, index=0):
    return ImageFont.truetype(path, size, index=index)


# ---------------------------------------------------------------- geometry (px, multiples of 16)
R_STRIP = (1056, 32, 2208, 2416)
R_SLOT1 = (1120, 576, 2144, 1344)                # 1024 x 768 = 4:3
R_SLOT2 = (1120, 1392, 2144, 2160)
V_WIN = (96, 128, 3168, 2016)
S_STRIP = (976, 0, 2288, 2448)                   # photo-booth strip, full height
S_SLOT1 = (1088, 64, 2176, 992)                  # 1088 x 928, near-square like the booth prints
S_SLOT2 = (1088, 1040, 2176, 1968)
F_SCRIPT = SUP + "Zapfino.ttf"                  # flourished script (sweeping T, swash g)

PAPER, INK = (246, 240, 228), (24, 22, 20)


# ---------------------------------------------------------------- smooth renders (RGBA, alpha = paint)
# the receipt's words ("Late-Night Reception Breakdown", keeping the 1 / 2 / 4 gag)
ITEMS = [("1", "SENSIBLE BEDTIME", "0.00", "0", "0.00"),
         ("2", "ANOTHER ROUND", "0.00", "6", "0.00"),
         ("4", "HOURS PAST CURFEW", "0.00", "1", "INCL.")]


def receipt_art(names, title="TAX INVOICE", tagline=None, till="TILL: 01", items=ITEMS,
                signoff="*** KEEP RECEIPT FOR ALIBI ***", caption=""):
    tagline = tagline or f"billed to: {names.lower()} (too late now)"
    im = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    d = ImageDraw.Draw(im)
    x1, y1, x2, y2 = R_STRIP
    d.rectangle([x1, y1, x2 - 1, y2 - 1], fill=PAPER + (255,))
    for x in range(x1, x2, 24):                  # torn paper edges
        d.polygon([(x, y1), (x + 12, y1 - 10), (x + 24, y1)], fill=PAPER + (255,))
        d.polygon([(x, y2), (x + 12, y2 + 10), (x + 24, y2)], fill=PAPER + (255,))
    cx = (x1 + x2) // 2
    L, R = x1 + 64, x2 - 64

    def ctext(y, s, f, fill=INK):
        w = d.textlength(s, font=f)
        d.text((cx - w / 2, y), s, font=f, fill=fill + (255,))

    def dots(y):
        for x in range(L, R, 14):
            d.ellipse([x, y, x + 5, y + 5], fill=INK + (255,))

    size = 132                                  # title: as big as fits the paper
    while d.textlength(title, font=font(F_HEAD, size)) > R - L - 40:
        size -= 2
    ctext(62 + (132 - size) // 2, title, font(F_HEAD, size))
    ctext(214, tagline, font(F_TYPE_B, 34))
    ft = font(F_TYPE, 34)
    d.text((L, 268), "DATE:", font=ft, fill=INK + (255,))
    w = d.textlength(till, font=ft)
    d.text((R - w, 268), till, font=ft, fill=INK + (255,))
    date_x = L + d.textlength("DATE: ", font=ft)            # dd.mm.yy, digits from RD patches
    adv = d.textlength("0", font=ft)
    for k, ch in enumerate("  .  .  "):
        if ch == ".":
            d.text((date_x + k * adv, 268), ".", font=ft, fill=INK + (255,))
    dots(326)
    fb = font(F_TYPE_B, 31)
    cols = (0, 70, 450, 700, 860)                # No. / Item / Unit price / Qty. / Price (px from L)
    for s, dx in zip(("No.", "Item", "Unit price", "Qty.", "Price"), cols):
        d.text((L + dx, 342), s, font=fb, fill=INK + (255,))
    dots(392)
    fi = font(F_TYPE, 32)
    for k, row in enumerate(items):
        for s, dx in zip(row, cols):
            d.text((L + dx + (12 if dx == 0 else 0), 414 + k * 44), s, font=fi, fill=INK + (255,))
    for (a, b, c, e) in (R_SLOT1, R_SLOT2):     # rounded slots: transparent inside, ink rim
        d.rounded_rectangle([a - 6, b - 6, c + 5, e + 5], radius=34, fill=INK + (255,))
        d.rounded_rectangle([a, b, c - 1, e - 1], radius=28, fill=(0, 0, 0, 0))
    ctext(2190, signoff, font(F_TYPE_B, 34))
    bx0, bx1, by0, by1 = cx - 320, cx + 320, 2256, 2348   # barcode
    rng = np.random.default_rng(7)
    x = bx0
    while x < bx1:
        bw = int(rng.choice([3, 3, 5, 7, 9]))
        d.rectangle([x, by0, min(x + bw, bx1) - 1, by1], fill=INK + (255,))
        x += bw + int(rng.choice([4, 5, 7, 9]))
    # barcode caption "<ddmmyy>-<initials>-01": the six date numbers are the SHOT's date,
    # painted per shot from the RC patches; only the suffix is part of the art
    fc = font(F_TYPE, 28)
    cadv = d.textlength("0", font=fc)
    cap_x = cx - d.textlength("000000" + caption, font=fc) / 2
    d.text((cap_x + 6 * cadv, 2356), caption, font=fc, fill=INK + (255,))
    date = dict(x=date_x, y=268, adv=adv, font=ft, h=44, slots=[0, 1, 3, 4, 6, 7])
    cap = dict(x=cap_x, y=2356, adv=cadv, font=fc, h=38, slots=[0, 1, 2, 3, 4, 5])
    return im, date, cap


def date_patch(date, pos, digit):
    """RGBA patch for one date digit (cream box + digit) and its top-left in JPEG px (even)"""
    k = date["slots"][pos]
    x0 = int(date["x"] + k * date["adv"]) - 2
    x0 -= x0 % 2
    y0 = date["y"] - 2
    w = int(date["adv"] + 6)
    w += w % 2
    im = Image.new("RGBA", (w, date["h"]), PAPER + (255,))
    ImageDraw.Draw(im).text((date["x"] + k * date["adv"] - x0, date["y"] - y0), str(digit), font=date["font"], fill=INK + (255,))
    return im, (x0, y0)


def strip_art(names, title=("The", "Wedding")):
    """off-white photo-booth strip, two photos stacked, film-edge marks, script title.
    Black and white only (the camera shoots this frame in B/W)."""
    im = Image.new("RGBA", (W, H), (255, 255, 255, 255))      # outside the strip: white, like a scanned strip
    d = ImageDraw.Draw(im)
    x1, y1, x2, y2 = S_STRIP
    paper, ink, faint = (244, 243, 240, 255), (28, 28, 28, 255), (70, 70, 70, 255)
    d.rectangle([x1, y1, x2 - 1, y2 - 1], fill=paper)
    d.rectangle([x1, y1, x1 + 1, y2 - 1], fill=(205, 205, 202, 255))   # a hairline edge, like a cut strip
    d.rectangle([x2 - 2, y1, x2 - 1, y2 - 1], fill=(205, 205, 202, 255))
    for box in (S_SLOT1, S_SLOT2):
        a, b, c, e = box
        d.rectangle([a, b, c - 1, e - 1], fill=(0, 0, 0, 0))

    def side(text, x, y, f, fill, rot):
        """text turned along the edge; (x, y) = top-left of the turned label"""
        tw = int(d.textlength(text, font=f)) + 6
        lab = Image.new("RGBA", (tw, f.size + 12), (0, 0, 0, 0))
        ImageDraw.Draw(lab).text((3, 2), text, font=f, fill=fill)
        im.alpha_composite(lab.rotate(rot, expand=True), (int(x), int(y)))
        return tw

    mark = font(SUP + "Arial Unicode.ttf", 30)                 # left: arrows + frame numbers (has the arrow)
    lx = x1 + 34
    for k, (a, b, c, e) in enumerate((S_SLOT1, S_SLOT2)):
        n = 13 + k
        side(f"→   {n}", lx, b + 30, mark, faint, -90)
        side(f"→   {n} A", lx, (b + e) // 2 + 60, mark, faint, -90)
    side("→   15", lx, 2060, mark, faint, -90)
    neg = font(F_UI, 26, 1)                                    # right: FILM NEGATIVE
    rx = x2 - 34 - 38
    for (a, b, c, e) in (S_SLOT1, S_SLOT2):
        tw = int(d.textlength("FILM NEGATIVE", font=neg)) + 6
        side("FILM NEGATIVE", rx, b + 30, neg, ink, 90)
        side("FILM NEGATIVE", rx, e - 30 - tw, neg, ink, 90)
    small = font(F_UI, 26, 10)                                 # the names, small print on the side
    nm = " ".join(names)
    tw = int(d.textlength(nm, font=small)) + 6
    side(nm, rx, 2448 - 70 - tw, small, ink, 90)
    # script title, two lines, placed by their real ink (Zapfino's flourishes reach far
    # above and below the letters): "The" up and left, "Wedding" down and right
    cx = (x1 + x2) // 2
    zone_top, zone_bot = S_SLOT2[3] + 24, y2 - 24
    lines = []
    for line, size in zip(title, (96, 112)):
        f = font(F_SCRIPT, size, 0)
        lab = Image.new("RGBA", (1600, 900), (0, 0, 0, 0))
        ImageDraw.Draw(lab).text((200, 250), line, font=f, fill=(34, 34, 34, 255))
        lines.append(lab.crop(lab.getbbox()))
    t, wd = lines
    gap = -int(t.height * 0.28)                                 # tuck "Wedding" under the T's swash
    total = t.height + gap + wd.height
    scale = min(1.0, (zone_bot - zone_top) / total)
    if scale < 1.0:
        t = t.resize((int(t.width * scale), int(t.height * scale)), Image.LANCZOS)
        wd = wd.resize((int(wd.width * scale), int(wd.height * scale)), Image.LANCZOS)
        gap = int(gap * scale)
        total = t.height + gap + wd.height
    y = zone_top + (zone_bot - zone_top - total) // 2
    im.alpha_composite(t, (int(cx - t.width / 2 - 150), int(y)))
    im.alpha_composite(wd, (int(cx - wd.width / 2 + 60), int(y + t.height + gap)))
    return im


def viewfinder_art(names):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    d = ImageDraw.Draw(im)
    x1, y1, x2, y2 = V_WIN
    d.rectangle([x1, y1, x2 - 1, y2 - 1], fill=(0, 0, 0, 0))
    g = (178, 178, 178, 255)                    # thirds grid, thin
    for k in (1, 2):
        gx = x1 + (x2 - x1) * k // 3
        gy = y1 + (y2 - y1) * k // 3
        d.rectangle([gx - 2, y1, gx + 1, y2 - 1], fill=g)
        d.rectangle([x1, gy - 2, x2 - 1, gy + 1], fill=g)
    edge = font(F_TYPE_B, 38)                   # film edge print along the top
    white = (232, 232, 228, 255)
    d.text((x1 + 360, 48), "> 12A", font=edge, fill=white)
    w = d.textlength(names, font=edge)
    d.text(((W - w) / 2, 48), names, font=edge, fill=white)
    d.text((x2 - 360 - d.textlength("400 >", font=edge), 48), "400 >", font=edge, fill=white)
    orange = (200, 128, 44, 255)                # FILM FRAME 400 down the sides
    side = font(F_UI, 40, 10)
    txt = "F I L M   F R A M E   4 0 0"
    tw = int(d.textlength(txt, font=side)) + 8
    lab = Image.new("RGBA", (tw, 52), (0, 0, 0, 0))
    ImageDraw.Draw(lab).text((4, 2), txt, font=side, fill=orange)
    im.alpha_composite(lab.rotate(90, expand=True), (22, y1 + 260))
    im.alpha_composite(lab.rotate(-90, expand=True), (W - 22 - 52, y2 - 260 - tw))
    ui = font(F_UI, 46, 10)                     # mode bar
    modes = [("SLOW-MO", (96, 96, 96)), ("VIDEO", (170, 170, 168)), ("WEDDING", (226, 178, 52)),
             ("PHOTO", (170, 170, 168)), ("PORTRAIT", (96, 96, 96))]

    def sp(s):                                  # letter-spaced, iPhone style
        return " ".join(s)
    gap = 70
    total = sum(d.textlength(sp(m), font=ui) for m, _ in modes) + gap * (len(modes) - 1)
    x = (W - total) / 2
    for m, col in modes:
        d.text((x, 2068), sp(m), font=ui, fill=col + (255,))
        x += d.textlength(sp(m), font=ui) + gap
    cx, cy, r = W // 2, 2296, 88                # thin shutter ring
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(196, 150, 92, 255), width=6)
    return im


# ---------------------------------------------------------------- OVL (2x2 blocks, palette, RLE)
def blocks(im):
    a = np.asarray(im, np.float32)
    h, w = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2
    a = a[:h, :w].reshape(h // 2, 2, w // 2, 2, 4).mean((1, 3))
    return a[..., :3], a[..., 3] >= 128


def make_palette(rgb, opaque, n=48):
    px = rgb[opaque].astype(np.uint8)
    q = Image.fromarray(px.reshape(1, -1, 3)).quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    return np.array(q.getpalette()[: 3 * n], np.float32).reshape(-1, 3)


def index(rgb, opaque, pal):
    idx = np.zeros(rgb.shape[:2], np.uint8)
    for y0 in range(0, rgb.shape[0], 64):        # row bands: keeps memory small
        band = rgb[y0:y0 + 64]
        idx[y0:y0 + 64] = ((band[..., None, :] - pal[None, None]) ** 2).sum(-1).argmin(-1)
    idx[~opaque] = 255
    return idx


_solved = {}


def raw_fractions(pal):
    """screen colours -> raw fractions x1000 (estimated camera model, like the STK colours)"""
    cam = C.ModelCamera()
    out = []
    for c in pal:
        c = tuple(int(round(v)) for v in c)
        if c not in _solved:
            if max(c) < 10:
                _solved[c] = (0, 0, 0)
            elif min(c) > 248:
                _solved[c] = (1000, 1000, 1000)
            else:
                f, _ = C.solve(cam, c)
                _solved[c] = tuple(int(round(min(1, max(0, v)) * 1000)) for v in f)
        out.append(_solved[c])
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


def write_ovl(path, pal_raw, chunks):
    b = bytearray(b"OVL1") + struct.pack("<H", len(pal_raw))
    for c in pal_raw:
        b += struct.pack("<3H", *c)
    b += struct.pack("<H", len(chunks))
    for (bx, by), idx in chunks:
        runs = rle(idx)
        b += struct.pack("<4HI", bx, by, idx.shape[1], idx.shape[0], len(runs))
        for cnt, col in runs:
            b += struct.pack("<HB", cnt, col)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(b))
    return len(b)


# ---------------------------------------------------------------- pixel fallbacks (STK, 16-px cells)
FONT5 = {   # 5x7, enough for the fallback texts
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"], "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."], "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"], "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".####"], "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."], "J": ["..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"], "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"], "N": ["#...#", "#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."], "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"], "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."], "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."], "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "#.#.#", ".#.#."], "X": ["#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."], "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
    "&": [".##..", "#..#.", "#.#..", ".#...", "#.#.#", "#..#.", ".##.#"], " ": ["....."] * 7,
}


class Grid:
    def __init__(self, fill):
        self.c = [[fill] * GW for _ in range(GH)]
        self.slots = {}

    def rect(self, x1, y1, x2, y2, col):
        for y in range(max(0, y1), min(GH, y2)):
            for x in range(max(0, x1), min(GW, x2)):
                self.c[y][x] = col

    def text(self, x1, x2, y, s, col):
        s = "".join(ch for ch in s.upper() if ch in FONT5)
        w = len(s) * 6 - 1
        x0 = x1 + (x2 - x1 - w) // 2
        for i, ch in enumerate(s):
            for gy, row in enumerate(FONT5[ch]):
                for gx, v in enumerate(row):
                    if v == "#" and 0 <= x0 + i * 6 + gx < GW:
                        self.c[y + gy][x0 + i * 6 + gx] = col

    def window(self, n, box_px):
        x1, y1, x2, y2 = (v // CELL for v in box_px)
        self.rect(x1, y1, x2, y2, None)
        self.slots[n] = (x1, y1, x2, y2)


def receipt_stk(names):
    g = Grid("BLACK")
    x1, y1, x2, y2 = (v // CELL for v in R_STRIP)
    g.rect(x1, y1, x2, y2, "CREAM")
    g.text(x1, x2, 4, "TAX INVOICE", "BLACK")
    g.text(x1, x2, 13, names[:12], "BLACK")
    g.slots[3] = (x1, 22, x2, 29)
    for n, box in ((1, R_SLOT1), (2, R_SLOT2)):
        a, b, c, e = (v // CELL for v in box)
        g.rect(a - 1, b - 1, c + 1, e + 1, "BLACK")
        g.window(n, box)
    g.text(x1, x2, 138, "KEEP RECEIPT", "BLACK")
    for k, x in enumerate(range(x1 + 16, x2 - 16, 2)):
        g.rect(x, 146, x + 1 + (k % 3 == 0), 150, "BLACK")
    return g


def viewfinder_stk(names):
    g = Grid("BLACK")
    g.window(0, V_WIN)
    g.text(0, GW, 0, names[:20], "WHITE")
    g.text(0, GW, 130, "WEDDING", "MUSTARD")
    return g


def strip_stk(names):
    g = Grid("WHITE")                                 # outside the strip: white, like the smooth art
    sx1, sy1, sx2, sy2 = (v // CELL for v in S_STRIP)
    g.rect(sx1, sy1, sx2, sy2, "WHITE")
    for n, box in ((1, S_SLOT1), (2, S_SLOT2)):
        g.window(n, box)
    g.text(sx1, sx2, 130, "THE WEDDING", "BLACK")
    g.text(sx1, sx2, 141, names[:12], "BLACK")
    return g


def write_stk(g, path):
    names, rows = [], []
    for y, row in enumerate(g.c):
        runs, x = [], 0
        while x < GW:
            n = row[x]
            if n is None:
                x += 1
                continue
            s = x
            while x < GW and row[x] == n:
                x += 1
            if n not in names:
                names.append(n)
            runs.append(f"{s},{x - s},{names.index(n) + 1}")
        if runs:
            rows.append(f"{y}:" + ";".join(runs))
    head = [f"STK1 {GW} {GH} {len(names)}"] + [f"C {i + 1} {n}" for i, n in enumerate(names)]
    head += [f"S {k} {a} {b} {c} {e}" for k, (a, b, c, e) in sorted(g.slots.items())]
    path.write_text("\n".join(head + rows) + "\n", newline="\r\n")


def preview(art, photo, dest, extra=None):
    base = Image.open(photo).convert("RGB").resize((W, H)) if photo else Image.new("RGB", (W, H), (140, 140, 140))
    rgb, op = blocks(art)
    full = np.asarray(base, np.uint8).copy()
    big = np.repeat(np.repeat(op, 2, 0), 2, 1)
    col = np.repeat(np.repeat(rgb, 2, 0), 2, 1).astype(np.uint8)
    full[big] = col[big]
    out = Image.fromarray(full)
    for im, (x, y) in extra or []:
        out.paste(im.convert("RGB"), (x, y))
    dest.parent.mkdir(parents=True, exist_ok=True)
    out.resize((W // 3, H // 3), Image.LANCZOS).save(dest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--names", default="JUST MARRIED", help="couple's names (12 characters fit the fallback)")
    ap.add_argument("--photo", type=Path, help="photo for the previews")
    ap.add_argument("--out", type=Path, default=OUT, help="folder for the frame files (default: the card folder)")
    ap.add_argument("--tagline", help='line under the title (default: "billed to: <names> (too late now)")')
    ap.add_argument("--no-preview", action="store_true")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    names = a.names.upper()
    initials = "&".join(w[0] for w in names.replace("&", " ").split() if w[0].isalpha())
    suffix = f"-{initials}-01"                  # caption = <shot date ddmmyy> + suffix, e.g. 051226-R&M-01

    art, date, cap = receipt_art(names, tagline=a.tagline, caption=suffix)
    rgb, op = blocks(art)
    pal = make_palette(rgb, op)
    raw = raw_fractions(pal)
    size = write_ovl(a.out / "RECEIPT.OVL", raw, [((0, 0), index(rgb, op, pal))])
    dsize = 0
    for where, prefix in ((date, "RD"), (cap, "RC")):     # DATE line + barcode caption
        for p in range(6):
            for dgt in range(10):
                im, (x0, y0) = date_patch(where, p, dgt)
                prgb, pop = blocks(im)
                dsize += write_ovl(a.out / "RD" / f"{prefix}{p}{dgt}.OVL", raw, [((x0 // 2, y0 // 2), index(prgb, pop, pal))])
    write_stk(receipt_stk(names), a.out / "RECEIPT.STK")
    print(f"RECEIPT.OVL {size // 1024} KB ({len(pal)} colours), date patches {dsize // 1024} KB, RECEIPT.STK")

    sart = strip_art(names)
    srgb, sop = blocks(sart)
    spal = make_palette(srgb, sop, 32)
    ssize = write_ovl(a.out / "STRIP.OVL", raw_fractions(spal), [((0, 0), index(srgb, sop, spal))])
    write_stk(strip_stk(names), a.out / "STRIP.STK")
    print(f"STRIP.OVL {ssize // 1024} KB ({len(spal)} colours), STRIP.STK")

    vart = viewfinder_art(names)
    vrgb, vop = blocks(vart)
    vpal = make_palette(vrgb, vop, 32)
    vsize = write_ovl(a.out / "VIEWFIND.OVL", raw_fractions(vpal), [((0, 0), index(vrgb, vop, vpal))])
    write_stk(viewfinder_stk(names), a.out / "VIEWFIND.STK")
    print(f"VIEWFIND.OVL {vsize // 1024} KB ({len(vpal)} colours), VIEWFIND.STK")

    if not a.no_preview:
        demo = [date_patch(w, p, int(c)) for w in (date, cap) for p, c in enumerate("051226")]
        preview(art, a.photo, PREV / "receipt.png", demo)
        preview(vart, a.photo, PREV / "viewfinder.png")
        preview(sart, a.photo, PREV / "strip.png")


if __name__ == "__main__":
    main()
