#!/usr/bin/env python3
"""Film curves for the camera: one CHDK custom RGB curve file per recipe.

CHDK (modules/curves.c) applies a custom RGB curve to the raw sensor data of
every shot, in C, right after the script's raw hook (our frame painting) and
after the RAW file is saved. This is how EXCCD-style film tone gets into the
JPEG without slow Lua code.

File format (curve_load_data, CURVE_CUSTOM): 4 x 1024 little-endian uint16,
  output_raw = curve[n][input_raw]  (10-bit raw, black level included)
Curve n goes to Bayer position (x%2, y%2): 0=(0,0) 1=(1,0) 2=(0,1) 3=(1,1).
A590 CFA 0x01000201 = G B / R G  ->  curves are written as  G, B, R, G.

Each curve mirrors the phone app's film look (app/js/film.js) in a display-like
domain: raw -> linear -> white-balance-ish gain -> gamma 1/2.2 -> look -> back.
Canon's own colour settings already cover part of warmth/contrast, so those
are applied at half strength; fade and split toning (which Canon can't do)
at full strength. Saturation is left to Canon (My Colors).

Kept fixed so painted frames stay clean:
  raw <= 32 (painted black is the black level, 31)  and  raw 1023 (painted white)

  python3 tools/build_curves.py            -> sdcard/CHDK/CURVES/CMnn.CVF
  python3 tools/build_curves.py --preview photo.jpg [--recipe golden] -> previews/curves/
"""
import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "recipes" / "recipes.json"
OUT = ROOT / "sdcard" / "CHDK" / "CURVES"

BLACK, WHITE = 31, 1023              # A590: rawop black/white level (bar test)
KEEP_BLACK = 32                      # raw <= this stays as is
WB = {"R": 1.6, "G": 1.0, "B": 1.6}  # raw -> roughly neutral (DNG AsShotNeutral was 1.37 / 1.96 indoors)
ORDER = ["G", "B", "R", "G"]         # curve0..3 for the A590 Bayer layout
TONE_K = 0.5                         # warmth / contrast strength (Canon already does part)

DEFAULT = {"fade": 0, "contrast": 0, "warmth": 0, "tint": 0, "split": 0, "gain": [1, 1, 1],
           "shadowTint": [0, 0, 0], "highlightTint": [255, 255, 255]}


def curve_file_name(index: int) -> str:
    return f"CM{index + 1:02d}.CVF"           # 8.3 name for the camera


def look(p: float, ch: str, f: dict) -> float:
    """display-domain 0..1 -> 0..1 for one channel (same steps as film.js buildLuts + split)"""
    c = "RGB".index(ch)
    gain = [1 + f["warmth"] * 0.22 * TONE_K, 1 - f["tint"] * 0.12 * TONE_K, 1 - f["warmth"] * 0.22 * TONE_K][c]
    x = p * gain * f["gain"][c]                # gain: optional per-channel colour balance [r, g, b]
    x = 0.5 + (x - 0.5) * (1 + f["contrast"] * TONE_K)
    x = min(1.0, max(0.0, x))
    x = f["fade"] + x * (1 - f["fade"] * 1.35)
    if f["split"] > 0:                         # own channel as the brightness proxy
        ws, wh = (1 - p) ** 2 * f["split"], p ** 2 * f["split"]
        x += ws * (f["shadowTint"][c] / 255 - x) + wh * (f["highlightTint"][c] / 255 - x)
    return min(1.0, max(0.0, x))


def raw_curve(ch: str, f: dict) -> list:
    g = WB[ch]
    span = WHITE - BLACK
    out = []
    v1 = BLACK + span / g                      # raw level that maps to "neutral white"
    top = BLACK + (look(1.0, ch, f) ** 2.2) / g * span
    for v in range(1024):
        if v <= KEEP_BLACK or v >= WHITE:
            out.append(v)
            continue
        if v <= v1:
            q = look(((v - BLACK) / span * g) ** (1 / 2.2), ch, f)
            nv = BLACK + (q ** 2.2) / g * span
        else:                                   # brighter than neutral white (R/B only): ramp on to white
            nv = top + (v - v1) / (WHITE - v1) * (WHITE - top)
        out.append(int(round(min(WHITE - 1, max(KEEP_BLACK + 1, nv)))))
    for v in range(KEEP_BLACK + 2, WHITE):     # never let a brighter input come out darker
        out[v] = max(out[v], out[v - 1])
    return out


def curves_for(recipe: dict) -> dict:
    f = {**DEFAULT, **recipe.get("film", {})}
    return {ch: raw_curve(ch, f) for ch in "RGB"}


def write_cvf(path: Path, curves: dict) -> None:
    data = b"".join(struct.pack("<1024H", *curves[ch]) for ch in ORDER)
    assert len(data) == 8192
    path.write_bytes(data)


def preview(photo: Path, recipes: list, only: str | None) -> None:
    from PIL import Image
    out = ROOT / "previews" / "curves"
    out.mkdir(parents=True, exist_ok=True)
    base = Image.open(photo).convert("RGB")
    base.thumbnail((640, 640))
    tiles = [("as shot", base)]
    for r in recipes:
        if only and r["id"] != only:
            continue
        f = {**DEFAULT, **r.get("film", {})}
        luts = []
        for ch in "RGB":                        # JPEG is already white-balanced + gamma: apply the look directly
            luts += [int(round(look(v / 255, ch, f) * 255)) for v in range(256)]
        tiles.append((r["name"], base.point(luts)))
    from PIL import ImageDraw
    w, h = base.size
    cols = 4 if len(tiles) > 4 else len(tiles)
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (w + 6), rows * (h + 24)), "white")
    d = ImageDraw.Draw(sheet)
    for k, (name, im) in enumerate(tiles):
        x, y = (k % cols) * (w + 6), (k // cols) * (h + 24)
        sheet.paste(im, (x, y + 20))
        d.text((x + 4, y + 4), name, fill="black")
    dest = out / (f"{only or 'all'}_{photo.stem}.jpg")
    sheet.save(dest, quality=90)
    print(dest)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", type=Path)
    ap.add_argument("--recipe")
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT / "tools"))
    from looks import load_recipes               # "base" resolved: a look's curve is its own recipe's
    recipes = load_recipes(SRC)
    if a.preview:
        preview(a.preview, recipes, a.recipe)
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for i, r in enumerate(recipes):
        write_cvf(OUT / curve_file_name(i), curves_for(r))
    print(f"{len(recipes)} film curves -> {OUT.relative_to(ROOT)}")
    grades = {k: g for k, g in json.loads(SRC.read_text()).get("grades", {}).items() if not k.startswith("_")}
    for key, g in grades.items():                # e.g. doubleExposure -> CMXP.CVF (cross process)
        write_cvf(OUT / g["curve"], curves_for(g))
        print(f"grade {key} ({g['name']}) -> {g['curve']}")


if __name__ == "__main__":
    sys.exit(main())
