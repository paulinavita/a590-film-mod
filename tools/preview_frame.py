#!/usr/bin/env python3
"""Preview the in-camera frame on the Mac, using the real camera Lua code.

  python3 tools/preview_frame.py PHOTO.JPG [--style film|instax|cinema|stamp|rounded|border|none]
         [--colour BLUSH] [--caption TEXT]
  python3 tools/preview_frame.py PHOTO.JPG --sheet     (contact sheet of all frames)
         [--frame 12] [--label "CANONMOD GOLDEN"] [--date "26 11 25"] [--out preview.jpg]

Needs: Pillow (pip install pillow) and `npm install` once (for the Lua VM).
"""
import argparse
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent


def colour_for(col, cam):
    if col == "white":
        return (255, 255, 255)
    if col == "black":
        return (0, 0, 0)
    if col.startswith("raw:"):
        f = [int(v) / 1000 for v in col[4:].split(",")]
        return tuple(round(v) for v in cam.predict(f))
    return (255, 0, 255)


def palette_entry(name):
    """Look up a colour by name in the generated colour list (estimated model)."""
    import colors as C
    for c in json.loads(C.COLORS.read_text())["colors"]:
        if c["name"] == name.upper():
            if c["rgb"].upper() == "#FFFFFF":
                return "W", False
            if c["rgb"].upper() == "#000000":
                return "K", True
            f, _ = C.solve(C.ModelCamera(), C.hex_rgb(c["rgb"]))
            return {"r": round(f[0] * 1000), "g": round(f[1] * 1000), "b": round(f[2] * 1000)}, C.to_lab(C.hex_rgb(c["rgb"]))[0] < 50
    raise SystemExit(f"unknown colour {name}")


def render(photo, opts, out):
    import colors as C
    res = subprocess.run(
        ["node", str(ROOT / "tools" / "frame_rects.mjs"), json.dumps(opts)],
        capture_output=True, text=True, check=True,
    )
    if res.stderr:
        print(res.stderr.strip())
    data = json.loads(res.stdout)
    cam = C.ModelCamera()
    im = Image.open(photo).convert("RGB")
    if im.size != (data["jpeg"]["w"], data["jpeg"]["h"]):
        im = im.resize((data["jpeg"]["w"], data["jpeg"]["h"]))
    d = ImageDraw.Draw(im)
    for x, y, w, h, col in data["rects"]:
        d.rectangle([x, y, x + w - 1, y + h - 1], fill=colour_for(col, cam))
    if out:
        im.save(out, quality=90)
    return im, len(data["rects"])


def main() -> None:
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    ap = argparse.ArgumentParser()
    ap.add_argument("photo")
    ap.add_argument("--style", default="film", choices=["film", "instax", "cinema", "stamp", "rounded", "border", "half", "none", "wedding", "bars", "cinestill"])
    ap.add_argument("--colour", default=None, help="frame colour name from recipes/colors.json, e.g. BLUSH")
    ap.add_argument("--frame", type=int, default=12)
    ap.add_argument("--half", default="A", help="half frame letter A or B")
    ap.add_argument("--label", default="CANONMOD GOLDEN")
    ap.add_argument("--date", default=None, help='e.g. "26 11 25" (omit = no date)')
    ap.add_argument("--caption", default="", help="instax/cinema: caption text")
    ap.add_argument("--border", type=int, default=3, help="border style: border %%")
    ap.add_argument("--sticker", default=None, help="sticker name, e.g. DAISY (see sdcard/CHDK/DATA/STK)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--sheet", action="store_true", help="contact sheet of all frames + colours")
    a = ap.parse_args()

    if a.sheet:
        combos = [("film", None, "26 11 25"), ("instax", None, "25.11.26"), ("cinema", None, "25.11.26"),
                  ("stamp", None, None), ("rounded", None, "26 11 25"), ("border", None, None),
                  ("instax", "BLUSH", "25.11.26"), ("instax", "SAGE", None), ("stamp", "SKY", None),
                  ("rounded", "LAVENDER", None), ("film", "NAVY", None), ("border", "MUSTARD", None)]
        tw, th = 640, 480
        sheet = Image.new("RGB", (3 * tw + 4 * 16, 4 * (th + 40) + 16), (24, 22, 20))
        sd = ImageDraw.Draw(sheet)
        for i, (style, colour, date) in enumerate(combos):
            opts = {"style": style, "frame_no": 12, "label": "CANONMOD GOLDEN", "caption": "GOLDEN HOUR"}
            if date:
                opts["date"] = date
            if colour:
                opts["paper"], opts["dark"] = palette_entry(colour)
            im, _ = render(a.photo, opts, None)
            x, y = 16 + (i % 3) * (tw + 16), 16 + (i // 3) * (th + 40)
            sheet.paste(im.resize((tw, th)), (x, y))
            sd.text((x, y + th + 8), f"{style.upper()}  {colour or 'default colour'}", fill=(240, 235, 225))
        out = a.out or str(Path(a.photo).with_name("frames_sheet.jpg"))
        sheet.save(out, quality=90)
        print(f"contact sheet -> {out}")
        return

    opts = {"style": a.style, "frame_no": a.frame, "label": a.label, "border_pct": a.border, "half_letter": a.half}
    if a.caption:
        opts["caption"] = a.caption
    if a.date:
        opts["date"] = a.date
    if a.colour:
        opts["paper"], opts["dark"] = palette_entry(a.colour)
    if a.sticker:
        opts["sticker"] = a.sticker.upper()
    out = Path(a.out) if a.out else Path(a.photo).with_name(Path(a.photo).stem + f"_{a.style}.jpg")
    _, n = render(a.photo, opts, out)
    print(f"{n} rects -> {out}")


if __name__ == "__main__":
    main()
