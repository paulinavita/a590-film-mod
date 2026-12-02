#!/usr/bin/env python3
"""Read the camera's real screen palette over USB (needs tools/chdk/chdkptp).

Draws all 256 palette entries plus CHDK's named colours (256..273) as swatches
on the camera screen, dumps the screen overlay (lvdumpimg -bm) and saves what
each entry really looks like:

  python3 tools/chdk/palette_probe.py         -> tools/chdk/a590_palette.json      (playback)
  python3 tools/chdk/palette_probe.py --rec   -> tools/chdk/a590_palette_rec.json  (shooting mode:
                                                 Canon swaps palette entries between the two modes)

Camera: on, in PLAYBACK, USB connected, NO script running (the mod refuses
remote scripts while it runs).
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "a590_palette.json"
CW, CH = 20, 13                    # swatch size: 18 columns x 15 rows = 270 swatches

# redrawn for 6 s: Canon repaints the screen now and then
LUA = (f"local t=get_tick_count() while get_tick_count()-t<6000 do "
       f"for i=0,273 do local x=(i%18)*{CW} local y=(i/18)*{CH} "
       f"draw_rect_filled(x,y,x+{CW - 1},y+{CH - 1},i,i) end sleep(50) end")


def read_pam(p: Path):
    d = p.read_bytes()
    head, px = d.split(b"ENDHDR\n", 1)
    h = dict(l.split(b" ", 1) for l in head.splitlines()[1:] if b" " in l)
    return int(h[b"WIDTH"]), int(h[b"HEIGHT"]), px


def main():
    rec = "--rec" in sys.argv
    out = HERE / ("a590_palette_rec.json" if rec else "a590_palette.json")
    with tempfile.TemporaryDirectory() as td:
        cmd = [str(HERE / "chdkptp"), "-c"] + (["-erec", "-eexec sys.sleep(2500)"] if rec else []) + \
              [f"-elua {LUA}", "-eexec sys.sleep(2500)", "-elvdumpimg -bm"]
        r = subprocess.run(cmd, cwd=td, capture_output=True, text=True, timeout=60)
        dumps = sorted(Path(td).glob("bm_*.pam"))
        if not dumps:
            sys.exit(f"no screen dump; chdkptp said:\n{r.stdout}{r.stderr}")
        w, h, px = read_pam(dumps[-1])
    pal = {}
    for i in range(274):
        x, y = (i % 18) * CW + CW // 2, (i // 18) * CH + CH // 2
        k = (y * w + x) * 4
        pal[str(i)] = list(px[k:k + 4])
    out.write_text(json.dumps(pal, indent=0))
    opaque = sum(1 for v in pal.values() if v[3] > 200)
    print(f"{out.relative_to(HERE.parent.parent)}: {len(pal)} entries, {opaque} opaque")


if __name__ == "__main__":
    main()
