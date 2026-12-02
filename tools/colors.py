#!/usr/bin/env python3
"""Frame colours for the in-camera frames.

The camera script paints RAW sensor values; Canon then applies white balance,
a colour matrix and a tone curve. So to get a "blush pink" frame in the JPEG we
must paint whatever raw values come out as blush pink. This tool finds them.

  python3 tools/colors.py build                 # write CHDK/LUALIB/CMCOLOR.LUA
  python3 tools/colors.py calibrate PHOTO.JPG [--wb 1]
        # measure a CALTEST.LUA photo, save recipes/calib/wb<N>.json, then build
  python3 tools/colors.py fake-caltest OUT.JPG  # synthetic test photo (for tests)
  python3 tools/colors.py swatches OUT.PNG      # target vs predicted swatch sheet

Without calibration a generic Canon-like model is used (colours approximate).
With a calibration file for a white balance mode, that WB gets measured colours.
"""
import argparse
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLORS = ROOT / "recipes" / "colors.json"
CALIB_DIR = ROOT / "recipes" / "calib"
LUA_OUT = ROOT / "sdcard" / "CHDK" / "LUALIB" / "CMCOLOR.LUA"

# ---- CALTEST layout: MUST match sdcard/CHDK/SCRIPTS/CALTEST.LUA
LEVELS = [0, 80, 200, 350, 550, 1000]      # raw fraction x1000 per channel (6^3 = 216 patches)
COLS, ROWS = 18, 13                         # 234 cells: 216 patches + white + black refs
JPEG_W, JPEG_H = 3264, 2448
INSET = 20                                  # px gap around each painted patch

WB_NAMES = {0: "Auto", 1: "Daylight", 2: "Cloudy", 3: "Tungsten", 4: "Fluorescent", 6: "Flash"}


# ---------------------------------------------------------------- colour maths
def srgb_to_lin(c):
    c = c / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_to_srgb(c):
    c = min(1.0, max(0.0, c))
    v = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
    return v * 255


def to_lab(rgb):
    r, g, b = (srgb_to_lin(v) for v in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(x), f(y), f(z)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def delta_e(a, b):
    la, lb = to_lab(a), to_lab(b)
    return math.dist(la, lb)


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- camera models
class ModelCamera:
    """Generic Canon-ish pipeline: WB gains -> mild saturation boost -> sRGB curve."""

    def __init__(self, gains=(2.0, 1.0, 1.55), sat=1.15):
        self.gains, self.sat = gains, sat

    def predict(self, f):                       # f = raw fractions (0..1) r,g,b
        lin = [min(1.0, f[i] * self.gains[i]) for i in range(3)]
        L = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
        lin = [min(1.0, max(0.0, L + (c - L) * self.sat)) for c in lin]
        return tuple(lin_to_srgb(c) for c in lin)


class CalibratedCamera:
    """Fitted to the measured CALTEST patches.

    Camera pipeline in linear light is ~ out = clip(A @ raw): white balance +
    colour matrix folded into one 3x3 matrix A. We fit A by least squares on the
    patches that aren't clipped, then predict with clipping + the sRGB curve.
    """

    def __init__(self, lattice):
        import numpy as np
        n = len(LEVELS)
        X, Y = [], []
        for ri in range(n):
            for gi in range(n):
                for bi in range(n):
                    c = lattice[ri][gi][bi]
                    if max(c) < 245 and min(c) > 3:            # skip clipped / crushed
                        X.append([LEVELS[ri] / 1000, LEVELS[gi] / 1000, LEVELS[bi] / 1000])
                        Y.append([srgb_to_lin(v) for v in c])
        if len(X) < 12:
            raise SystemExit("too few usable patches - photo over/under-exposed?")
        X, Y = np.array(X), np.array(Y)
        self.A = np.linalg.lstsq(X, Y, rcond=None)[0].T          # out = A @ f
        pred = np.clip(X @ self.A.T, 0, 1)
        self.fit_error = max(delta_e(tuple(lin_to_srgb(v) for v in p), tuple(lin_to_srgb(v) for v in y))
                             for p, y in zip(pred, Y))

    def predict(self, f):
        A = self.A
        lin = [A[k][0] * f[0] + A[k][1] * f[1] + A[k][2] * f[2] for k in range(3)]
        return tuple(lin_to_srgb(v) for v in lin)


def solve(cam, target):
    """Raw fractions whose predicted JPEG colour is closest to target (coarse grid + refine)."""
    best, best_e = None, 1e9
    steps = [i / 16 for i in range(17)]
    for r in steps:
        for g in steps:
            for b in steps:
                e = delta_e(cam.predict((r, g, b)), target)
                if e < best_e:
                    best, best_e = [r, g, b], e
    step = 1 / 32
    while step > 0.001:                          # coordinate descent refine
        improved = False
        for k in range(3):
            for d in (-step, step):
                cand = best[:]
                cand[k] = min(1.0, max(0.0, cand[k] + d))
                e = delta_e(cam.predict(cand), target)
                if e < best_e:
                    best, best_e, improved = cand, e, True
        if not improved:
            step /= 2
    return best, best_e


# ---------------------------------------------------------------- calibration
def patch_box(i):
    cw, ch = JPEG_W // COLS, JPEG_H // ROWS
    c, r = i % COLS, i // COLS
    return (c * cw + INSET, r * ch + INSET, (c + 1) * cw - INSET, (r + 1) * ch - INSET)


def lattice_index(ri, gi, bi):
    n = len(LEVELS)
    return (ri * n + gi) * n + bi


def measure(photo):
    from PIL import Image
    im = Image.open(photo).convert("RGB")
    if im.size != (JPEG_W, JPEG_H):
        raise SystemExit(f"expected a {JPEG_W}x{JPEG_H} A590 photo, got {im.size}")
    n = len(LEVELS)
    lat = [[[None] * n for _ in range(n)] for _ in range(n)]
    for ri in range(n):
        for gi in range(n):
            for bi in range(n):
                x0, y0, x1, y1 = patch_box(lattice_index(ri, gi, bi))
                # centre half of the patch, averaged (ignores JPEG edge ringing)
                q = ((x1 - x0) // 4, (y1 - y0) // 4)
                px = list(im.crop((x0 + q[0], y0 + q[1], x1 - q[0], y1 - q[1])).resize((8, 8)).getdata())
                lat[ri][gi][bi] = tuple(sum(p[k] for p in px) / len(px) for k in range(3))
    # sanity: the white reference patch (index 125) must be ~white
    x0, y0, x1, y1 = patch_box(n ** 3)
    w = list(im.crop((x0, y0, x1, y1)).resize((4, 4)).getdata())
    wavg = [sum(p[k] for p in w) / len(w) for k in range(3)]
    if min(wavg) < 200:
        raise SystemExit(f"white reference patch is {wavg} - is this really a CALTEST photo?")
    return lat


def fake_caltest(out):
    """Synthetic CALTEST photo from a slightly different camera (tests the pipeline)."""
    from PIL import Image, ImageDraw
    cam = ModelCamera(gains=(1.85, 1.0, 1.7), sat=1.25)
    im = Image.new("RGB", (JPEG_W, JPEG_H), (90, 110, 80))
    d = ImageDraw.Draw(im)
    n = len(LEVELS)
    for ri in range(n):
        for gi in range(n):
            for bi in range(n):
                f = (LEVELS[ri] / 1000, LEVELS[gi] / 1000, LEVELS[bi] / 1000)
                c = tuple(round(v) for v in cam.predict(f))
                d.rectangle(patch_box(lattice_index(ri, gi, bi)), fill=c)
    d.rectangle(patch_box(n ** 3), fill=(255, 255, 255))
    d.rectangle(patch_box(n ** 3 + 1), fill=(0, 0, 0))
    im.save(out, quality=95)
    return cam


# ---------------------------------------------------------------- build
def load_cameras():
    cams = {}
    for f in sorted(CALIB_DIR.glob("wb*.json")) if CALIB_DIR.exists() else []:
        data = json.loads(f.read_text())
        cams[int(data["wb"])] = CalibratedCamera(data["lattice"])
    return cams


def build():
    colors = json.loads(COLORS.read_text())["colors"]
    colors = [c for c in colors if not c.get("hidden")] + [c for c in colors if c.get("hidden")]   # hidden (frame-only) last
    hidden = {c["name"] for c in colors if c.get("hidden")}
    cams = load_cameras()
    tables = {}
    report = []
    sources = {"model": ModelCamera()}
    sources.update({f"wb{k}": v for k, v in cams.items()})
    for key, cam in sources.items():
        rows = []
        for c in colors:
            target = hex_rgb(c["rgb"])
            if c["rgb"].upper() == "#FFFFFF":
                rows.append((c["name"], "W", False, 0.0)); continue
            if c["rgb"].upper() == "#000000":
                rows.append((c["name"], "K", True, 0.0)); continue
            f, err = solve(cam, target)
            dark = to_lab(target)[0] < 50
            rows.append((c["name"], tuple(round(v * 1000) for v in f), dark, err))
        tables[key] = rows
        worst = max(r[3] for r in rows)
        report.append(f"{key}: worst colour error dE={worst:.1f}" + ("  (estimate - run CALTEST to measure)" if key == "model" else ""))

    out = ["-- GENERATED by tools/colors.py from recipes/colors.json. Do not edit.",
           "-- by_wb[n] = measured with CALTEST at white balance n; model = estimate.",
           "return {"]
    def table_lua(rows):
        parts = []
        for name, f, dark, err in rows:
            hid = ", hidden = true" if name in hidden else ""     # frame-only: not offered as a paper colour
            if f in ("W", "K"):
                parts.append(f'    {{ name = "{name}", c = "{f}", dark = {str(dark).lower()}{hid} }},')
            else:
                parts.append(f'    {{ name = "{name}", c = {{ r = {f[0]}, g = {f[1]}, b = {f[2]} }}, dark = {str(dark).lower()}{hid} }}, -- dE {err:.1f}')
        return "\n".join(parts)
    out.append("  model = {")
    out.append(table_lua(tables["model"]))
    out.append("  },")
    out.append("  by_wb = {")
    for k in sorted(cams):
        out.append(f"   [{k}] = {{ -- {WB_NAMES.get(k, k)} (measured)")
        out.append(table_lua(tables[f"wb{k}"]))
        out.append("   },")
    out.append("  },")
    out.append("}")
    LUA_OUT.parent.mkdir(parents=True, exist_ok=True)
    LUA_OUT.write_text("\n".join(out) + "\n", newline="\r\n")
    print("\n".join(report))
    print(f"{len(colors)} colours -> {LUA_OUT.relative_to(ROOT)}")
    return tables


def swatches(out):
    from PIL import Image, ImageDraw
    colors = json.loads(COLORS.read_text())["colors"]
    cam = ModelCamera()
    im = Image.new("RGB", (len(colors) * 120, 260), (40, 40, 40))
    d = ImageDraw.Draw(im)
    for i, c in enumerate(colors):
        t = hex_rgb(c["rgb"])
        f, _ = solve(cam, t)
        p = tuple(round(v) for v in cam.predict(f))
        d.rectangle([i * 120 + 6, 6, i * 120 + 114, 110], fill=t)
        d.rectangle([i * 120 + 6, 116, i * 120 + 114, 220], fill=p)
        d.text((i * 120 + 8, 230), c["name"], fill=(255, 255, 255))
    im.save(out)
    print(f"swatches -> {out} (top = wanted, bottom = predicted)")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    c = sub.add_parser("calibrate"); c.add_argument("photo"); c.add_argument("--wb", type=int, default=1)
    f = sub.add_parser("fake-caltest"); f.add_argument("out")
    s = sub.add_parser("swatches"); s.add_argument("out")
    a = ap.parse_args()
    if a.cmd == "build":
        build()
    elif a.cmd == "calibrate":
        lat = measure(a.photo)
        CALIB_DIR.mkdir(parents=True, exist_ok=True)
        dest = CALIB_DIR / f"wb{a.wb}.json"
        dest.write_text(json.dumps({"wb": a.wb, "levels": LEVELS, "photo": Path(a.photo).name, "lattice": lat}))
        print(f"measured {len(LEVELS) ** 3} patches -> {dest.relative_to(ROOT)}")
        print(f"colour model fit: worst patch error dE={CalibratedCamera(lat).fit_error:.1f} (under ~5 is good)")
        build()
    elif a.cmd == "fake-caltest":
        fake_caltest(a.out)
        print(f"fake CALTEST photo -> {a.out}")
    elif a.cmd == "swatches":
        swatches(a.out)


if __name__ == "__main__":
    main()
