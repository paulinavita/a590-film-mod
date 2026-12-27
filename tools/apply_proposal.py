#!/usr/bin/env python3
"""Make recipes/proposal_films.json the live shelf: write recipes/recipes.json.

New films are built from their proposal params; kept films ("keep": true) are
copied unchanged from the current recipes.json. Shelf order = group tabs order.
Run tools/build_recipes.py + tools/build_curves.py afterwards.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "recipes" / "recipes.json"
PROP = ROOT / "recipes" / "proposal_films.json"
ORDER = ["gold200", "ultramax400", "portra160", "expired",             # Warm
         "party", "e100vs", "provia400x",                               # Vivid
         "pro400h", "pro800z",                                          # Muted
         "superia200", "e100", "cinestill", "moody",                    # Cool
         "hp5"]                                                         # Black & White
# shelf extras for the new films: box speed, canister band colour, default frame, one-line description
SHELF = {
    "gold200":     dict(iso=200, can="yellow",    frame="polaroid",   tagline="Golden snapshots, warm reds"),
    "ultramax400": dict(iso=400, can="red",       frame="thin-white", tagline="Punchy, warm, everyday film"),
    "portra160":   dict(iso=160, can="yellow_lt", frame="white-bars", tagline="Soft, kind to skin"),
    "pro400h":     dict(iso=400, can="green_lt",  frame="rounded",    tagline="Airy pastels, cyan shadows"),
    "pro800z":     dict(iso=800, can="magenta",   frame="white-bars", tagline="Clean pro portrait colour"),
    "superia200":  dict(iso=200, can="green",     frame="thin-white", tagline="Crisp greens, cool shadows"),
    "e100":        dict(iso=100, can="blue_lt",   frame="black-film", tagline="Clean, cool slide film"),
    "e100vs":      dict(iso=100, can="blue",      frame="cinema",     tagline="Very saturated, panoramic"),
    "provia400x":  dict(iso=400, can="green_dk",  frame="black-film", tagline="Vivid, true slide colour"),
    "hp5":         dict(iso=400, can="black",     frame="black-film", tagline="Classic black and white"),
}


def main():
    current = {r["id"]: r for r in json.loads(SRC.read_text())["recipes"]}
    doc = json.loads(SRC.read_text())
    prop = {f["id"]: f for f in json.loads(PROP.read_text())["films"]}
    out = []
    for fid in ORDER:
        f = prop[fid]
        if f.get("keep"):
            out.append(current[fid])
            continue
        cp = dict(f["camera_params"])
        cam = {"ev": cp.get("ev", 0.0), "flash": cp.get("flash", "auto"),
               "mycolors": cp.get("mycolors", "Custom"), "wb": cp.get("wb", "Auto"),
               "iso": cp.get("iso", "Auto"), "custom": cp["custom"]}
        film = {"leak": "none", "bw": False, "halation": 0.2, **f["film_params"]}
        if film.get("bw"):
            film["halation"] = 0.0            # the app's halation glow is red: none on black and white
        sh = SHELF[fid]
        out.append({"id": fid, "name": f["film"], "short": f["short"], "model": f["camera"],
                    "camera": cam, "film": film, "frame": f.get("frame", sh["frame"]), "date": True,
                    "group": f["group"], "tagline": sh["tagline"], "iso": sh["iso"], "can": sh["can"]})
    doc["recipes"] = out
    SRC.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    print(f"{len(out)} films live: " + ", ".join(r.get("short") or r["name"] for r in out))


if __name__ == "__main__":
    main()
