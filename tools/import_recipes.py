#!/usr/bin/env python3
"""Convert Fuji X Weekly X-Trans III recipes into CanonMod recipes.

  python3 tools/import_recipes.py      # rewrites recipes/recipes.json, then run build_recipes.py

Fuji cameras have film simulations, highlight/shadow tone, colour, WB shift and
grain. The A590 has My Colors "Custom Color" (contrast, saturation, sharpness,
red, green, blue, skin tone: -2..+2), white balance presets and EV. The phone app
has a full film engine. Each Fuji setting is mapped to the closest A590 setting
(camera layer) and to the film engine (app layer). It's an approximation, named
with our own names; the original is credited in "inspired_by".

Hand-made recipes in recipes/recipes.json (no "inspired_by") are kept as they are.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "recipes" / "sources" / "fujixweekly_xtrans3.json"
OUT = ROOT / "recipes" / "recipes.json"

GROUPS = ["Warm", "Vivid", "Muted", "Cool", "Black & White"]
HANDMADE_GROUP = {"golden": "Warm", "party": "Vivid", "moody": "Cool", "bw": "Black & White", "expired": "Warm"}
FRAME_FOR_GROUP = {"Warm": "polaroid", "Vivid": "thin-white", "Muted": "rounded", "Cool": "cinema", "Black & White": "black-film"}

# film simulation -> (camera contrast, camera saturation, app film params)
SIM = {
    "Velvia":         (1, 2, dict(saturation=1.25, contrast=0.12, fade=0.02, warmth=0.02)),
    "Classic Chrome": (1, -1, dict(saturation=0.85, contrast=0.06, fade=0.07, warmth=0.04, split=0.16,
                                   shadowTint=[30, 60, 60], highlightTint=[250, 235, 210])),
    "PRO Neg. Std":   (-1, 0, dict(saturation=0.95, contrast=-0.06, fade=0.08)),
    "PRO Neg. Hi":    (0, 0, dict(saturation=1.0, contrast=0.05, fade=0.04)),
    "Astia":          (0, 1, dict(saturation=1.08, contrast=0.0, fade=0.04)),
    "Provia/STD":     (0, 0, dict(saturation=1.05, contrast=0.04, fade=0.03)),
    "Acros":          (1, 0, dict(saturation=0.0, contrast=0.2, fade=0.04, bw=True)),
}
WB_MAP = {"Auto": "Auto", "3200K": "Tungsten", "6700K": "Cloudy", "Custom": "Cloudy",
          "Fluorescent 2": "Fluorescent", "Fluorescent 3": "Fluorescent"}
GRAIN = {"Strong": 0.45, "Weak": 0.28, "Off": 0.10}


def c2(x):
    return max(-2, min(2, int(round(x))))


def convert(r):
    sim = r["film_simulation"]
    cam_con, cam_sat, film = SIM[sim]
    film = dict(film)
    tone = (r["highlight"] + r["shadow"]) / 2          # Fuji tone curve, roughly
    red, blue = r["wb_shift_red"] or 0, r["wb_shift_blue"] or 0
    bw = r["black_and_white"]

    custom = {
        "contrast": c2(cam_con + tone / 2),
        "saturation": 0 if bw else c2(cam_sat + r["color"] / 2),
        "sharpness": c2(r["sharpness"] / 2 - 1),        # softer: film, not digital
        "red": 0 if bw else c2(red / 2),
        "green": 0,
        "blue": 0 if bw else c2(blue / 3),
        "skin": 0,
    }
    camera = {
        "ev": round(float(r["exposure_compensation"] or 0) * 3) / 3,
        "flash": "on" if r["id"] == "partygrit" else "auto",
        "mycolors": "B/W" if bw else "Custom",
        "custom": custom,
        "wb": WB_MAP.get(r["white_balance"], "Auto"),
        "iso": "Auto",
    }
    warm = (red - blue) * 0.03
    film.setdefault("split", 0.12)
    film.setdefault("shadowTint", [30, 55, 60] if warm <= 0.05 else [50, 45, 40])
    film.setdefault("highlightTint", [255, 225, 190] if warm > 0 else [235, 240, 250])
    film.update({
        "warmth": round(film.get("warmth", 0) + max(-0.3, min(0.3, warm)), 3),
        "tint": round(-0.04 if sim == "PRO Neg. Std" and red < 0 else 0.0, 3),
        "contrast": round(film.get("contrast", 0) + tone * 0.04, 3),
        "fade": round(film.get("fade", 0) + (0.05 if r["dynamic_range"] == "DR400" else 0.02), 3),
        "saturation": round(0 if bw else film.get("saturation", 1) * (1 + (r["color"] or 0) * 0.05), 3),
        "grain": round(GRAIN.get(r["grain_effect"], 0.25) + (0.05 if (r["noise_reduction"] or 0) <= -4 else 0), 3),
        "halation": 0.7 if r["id"] == "nighttram" else 0.2,
        "vignette": 0.3,
        "leak": "none",
        "bw": bool(bw),
    })
    if bw:
        film["shadowTint"], film["highlightTint"], film["split"] = [0, 0, 0], [255, 255, 255], 0.0
    return {
        "id": r["id"],
        "name": r["our_name"],
        "group": r["group"],
        "camera": camera,
        "film": film,
        "frame": FRAME_FOR_GROUP[r["group"]],
        "date": True,
        "inspired_by": {"name": r["name"], "by": "Fuji X Weekly", "url": r["url"]},
    }


def normalise_handmade(r):
    cam = r["camera"]
    if "custom" not in cam:
        cam["custom"] = {k: cam.pop(k, 0) for k in ("contrast", "saturation", "sharpness")}
        cam["custom"].update({"red": 0, "green": 0, "blue": 0, "skin": 0})
    r.setdefault("group", HANDMADE_GROUP.get(r["id"], "Warm"))
    return r


def main():
    current = json.loads(OUT.read_text())
    handmade = [normalise_handmade(r) for r in current["recipes"] if "inspired_by" not in r]
    imported = [convert(r) for r in json.loads(SRC.read_text())["recipes"]]
    ids = [r["id"] for r in handmade + imported]
    assert len(ids) == len(set(ids)), "duplicate ids"
    allr = handmade + imported
    allr.sort(key=lambda r: (GROUPS.index(r["group"]), r["name"]))
    current["recipes"] = allr
    current["_readme"] = ("Single source of truth for CanonMod recipes. 'camera' = A590 settings "
                          "(set automatically), 'film' = look the phone app adds, 'group' = how the "
                          "camera menu groups them. Recipes with 'inspired_by' are generated by "
                          "tools/import_recipes.py from recipes/sources/ - edit the source, not here. "
                          "Run tools/build_recipes.py after any change.")
    OUT.write_text(json.dumps(current, indent=2) + "\n")
    for g in GROUPS:
        names = [r["name"] for r in allr if r["group"] == g]
        print(f"{g:14} {len(names):2}  {', '.join(names)}")
    print(f"{len(allr)} recipes -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
