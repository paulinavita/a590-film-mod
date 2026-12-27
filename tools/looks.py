"""The shelf, resolved: one place that turns recipes/recipes.json into the list every
tool and the camera use.

A recipe may name a "base" recipe and override only what differs:

    {"id": "photostrip", "base": "party", "camera": {"mycolors": "B/W"}, "frame": "strip", ...}

load_recipes() deep-merges each recipe over its base (dicts merge key by key, lists
and plain values are replaced), resolves chains, and drops "base". Readers that need
the full settings (camera Lua, phone app, film curves) all go through here.
"""
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "recipes" / "recipes.json"


def merge(base, over):
    """deep merge: dicts key by key, everything else replaced by `over`"""
    if isinstance(base, dict) and isinstance(over, dict):
        out = copy.deepcopy(base)
        for k, v in over.items():
            out[k] = merge(base.get(k), v) if k in base else copy.deepcopy(v)
        return out
    return copy.deepcopy(over)


def resolve(recipes):
    by_id = {r["id"]: r for r in recipes}
    done = {}

    def one(rid, seen=()):
        if rid in done:
            return done[rid]
        if rid in seen:
            raise SystemExit(f"recipe base loop: {' -> '.join(seen + (rid,))}")
        r = by_id.get(rid)
        if r is None:
            raise SystemExit(f"unknown base recipe {rid!r}")
        if "base" in r:
            full = merge(one(r["base"], seen + (rid,)), {k: v for k, v in r.items() if k != "base"})
            for k in ("locked", "icon", "inspired_by", "short", "model"):   # never inherited
                if k not in r:
                    full.pop(k, None)
        else:
            full = copy.deepcopy(r)
        done[rid] = full
        return full

    return [one(r["id"]) for r in recipes]


def load_recipes(path: Path = SRC):
    """the shelf, in order, every recipe complete"""
    data = json.loads(path.read_text())
    return resolve(data["recipes"])
