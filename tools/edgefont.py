"""Stroke font for film edge print (CineStill / Kodak style): wide, even stroke,
rounded-square letters, monospaced. Measured on the CineStill reference scans
(recipes/aim_cinestill): glyph width ~0.73 x height, stroke ~0.15 x height.

  draw_text(img, x, y_center, "CINESTILL 800T", height, colour, stroke=0.15, anchor="l")
"""
import math

from PIL import Image, ImageDraw

SS = 4                               # supersampling for smooth edges


def arc(cx, cy, r, a0, a1, n=10):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * k / n)),
             cy + r * math.sin(math.radians(a0 + (a1 - a0) * k / n))) for k in range(n + 1)]


def rrect(x0, y0, x1, y1, r):        # closed rounded rectangle, clockwise from the top-left arc
    return (arc(x0 + r, y0 + r, r, 180, 270) + arc(x1 - r, y0 + r, r, 270, 360) +
            arc(x1 - r, y1 - r, r, 0, 90) + arc(x0 + r, y1 - r, r, 90, 180) + [(x0, y0 + r)])


R = 0.3                              # corner radius of the square-rounded letters
GLYPHS = {
    "O": [rrect(0, 0, 1, 1, R)],
    "0": [rrect(0, 0, 1, 1, R)],
    "C": [arc(1 - R, R, R, 320, 270) + arc(R, R, R, 270, 180) + arc(R, 1 - R, R, 180, 90) + arc(1 - R, 1 - R, R, 90, 40)],
    "S": [arc(0.75, 0.25, 0.25, 330, 270) + arc(0.25, 0.25, 0.25, 270, 90) + arc(0.75, 0.75, 0.25, 270, 450) + arc(0.25, 0.75, 0.25, 90, 150)],
    "8": [rrect(0.06, 0, 0.94, 0.48, 0.22), rrect(0, 0.48, 1, 1, 0.25)],
    "E": [[(1, 0), (0, 0), (0, 1), (1, 1)], [(0, 0.5), (0.8, 0.5)]],
    "T": [[(0, 0), (1, 0)], [(0.5, 0), (0.5, 1)]],
    "L": [[(0, 0), (0, 1), (1, 1)]],
    "I": [[(0.2, 0), (0.8, 0)], [(0.5, 0), (0.5, 1)], [(0.2, 1), (0.8, 1)]],
    "N": [[(0, 1), (0, 0), (1, 1), (1, 0)]],
    "A": [[(0, 1), (0, R)] + arc(R, R, R, 180, 270) + arc(1 - R, R, R, 270, 360) + [(1, 1)], [(0, 0.56), (1, 0.56)]],
    "1": [[(0.22, 0.22), (0.55, 0), (0.55, 1)], [(0.2, 1), (0.9, 1)]],
    "2": [arc(R, R, R, 200, 270) + arc(1 - R, R, R, 270, 360) + [(1, 0.42), (0, 1), (1, 1)]],
    "3": [[(0, 0), (1, 0), (0.42, 0.42), (0.72, 0.42)] + arc(0.72, 0.71, 0.29, 270, 450) + [(0.28, 1)] + arc(0.28, 0.72, 0.28, 90, 150)],
    "4": [[(0.72, 1), (0.72, 0), (0, 0.66), (1, 0.66)]],
    "5": [[(1, 0), (0, 0), (0, 0.42), (0.72, 0.42)] + arc(0.72, 0.71, 0.29, 270, 450) + [(0.28, 1)] + arc(0.28, 0.72, 0.28, 90, 150)],
    "6": [arc(0.72, 0.28, 0.28, 330, 270) + [(0.28, 0)] + arc(0.28, 0.28, 0.28, 270, 180) + [(0, 0.73)], rrect(0, 0.44, 1, 1, 0.28)],
    "7": [[(0, 0), (1, 0), (0.35, 1)]],
    "-": [[(0.12, 0.5), (0.88, 0.5)]],
    " ": [],
}
GLYPHS["9"] = [[(1 - x, 1 - y) for x, y in p] for p in GLYPHS["6"]]
GLYPHS["D"] = [[(0, 0), (1 - R, 0)] + arc(1 - R, R, R, 270, 360) + arc(1 - R, 1 - R, R, 0, 90) + [(0, 1), (0, 0)]]

GW, ADV = 0.73, 0.93                 # glyph width and advance, x height


def text_width(s, h, adv=ADV):
    return len(s) * adv * h - (adv - GW) * h


def draw_text(img, x, yc, s, h, colour, stroke=0.15, anchor="l", adv=ADV):
    """stroke text on an RGBA image; x is the left edge (anchor l) or right edge (r)"""
    w = text_width(s, h, adv)
    if anchor == "r":
        x -= w
    pad = int(h * 0.4)
    bw, bh = int(w + 2 * pad), int(h + 2 * pad)
    big = Image.new("L", (bw * SS, bh * SS), 0)
    d = ImageDraw.Draw(big)
    sw = max(1, round(stroke * h * SS))
    for i, ch in enumerate(s.upper()):
        if ch == ">":                   # film arrow: solid triangle with a short stem
            gx = pad + i * adv * h
            pts = [(gx, pad + h * 0.12), (gx, pad + h * 0.88), (gx + GW * h * 0.85, pad + h * 0.5)]
            d.polygon([(px * SS, py * SS) for px, py in pts], fill=255)
            d.line([((gx + GW * h * 0.6) * SS, (pad + h * 0.5) * SS), ((gx + adv * h) * SS, (pad + h * 0.5) * SS)], fill=255, width=sw)
            continue
        for path in GLYPHS.get(ch, []):
            pts = [((pad + i * adv * h + px * GW * h) * SS, (pad + py * h) * SS) for px, py in path]
            if len(pts) > 1:
                d.line(pts, fill=255, width=sw, joint="curve")
            for p in (pts[0], pts[-1]):
                d.ellipse((p[0] - sw / 2, p[1] - sw / 2, p[0] + sw / 2, p[1] + sw / 2), fill=255)
    mask = big.resize((bw, bh), Image.LANCZOS)
    layer = Image.new("RGBA", (bw, bh), colour + (0,))
    layer.putalpha(mask)
    dx, dy = int(round(x - pad)), int(round(yc - h / 2 - pad))
    # clip to the image: text may run off either edge (film edge print gets cut)
    cx0, cy0 = max(0, -dx), max(0, -dy)
    cx1, cy1 = min(bw, img.width - dx), min(bh, img.height - dy)
    if cx1 > cx0 and cy1 > cy0:
        img.alpha_composite(layer.crop((cx0, cy0, cx1, cy1)), (dx + cx0, dy + cy0))
    return w
