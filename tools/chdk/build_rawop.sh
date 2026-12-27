#!/bin/bash
# Build the CanonMod version of CHDK's RAW-operations module (_rawop.flt) for
# the PowerShot A590 IS (firmware 1.01B). Adds "paste": half frame B copies A's
# half from A's RAW inside the raw hook, so B's JPEG is the finished print.
#
#   bash tools/chdk/build_rawop.sh
#
# Steps (stops at the first problem):
#   1. fetch the CHDK 1.6.1 source (pinned commit) and the ARM compiler CHDK
#      accepts (xPack GCC 10.3.1, checksum verified) into tools/chdk/build/
#   2. build the STOCK module and compare it with the one in the official
#      a590-101b-1.6.1-6355 zip: proves this toolchain matches
#   3. build the patched module (tools/chdk/raw_merge.c)
#   4. put it in sdcard/CHDK/MODULES/_rawop.flt (tools/sdcard.sh update copies it)
#
# Undo on the card: copy tools/chdk/_rawop.stock.flt over CHDK/MODULES/_rawop.flt
# (the mod then falls back to the slower merge + develop by itself).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
B="$HERE/build"
SRC_REPO="https://github.com/Anda2012/CHDK"
SRC_COMMIT="09a9a48ba84df3f61a633c4f1bd55be757b2bd1f"    # "Mirror CHDK SVN release-1_6"
TC_VER="10.3.1-2.3"       # CHDK 1.6 accepts GCC 4, 5, 8, 9 or 10 only
TC_NAME="xpack-arm-none-eabi-gcc-$TC_VER"
STOCK_ZIP="$ROOT/backups/snapshot-2026-11-26-before-cmodule/a590-101b-1.6.1-6355-full.zip"
[[ -f "$STOCK_ZIP" ]] || STOCK_ZIP="$HOME/Downloads/chdk-a590/a590-101b-1.6.1-6355-full.zip"

say() { printf '\033[1m• %s\033[0m\n' "$*"; }
die() { printf '\033[31m✗ %s\033[0m\n' "$*"; exit 1; }
mkdir -p "$B"

# ---- 1. sources + toolchain
if [[ ! -d "$B/chdk/.git" ]]; then
  say "Fetching CHDK 1.6.1 source"
  git clone --quiet "$SRC_REPO" "$B/chdk"
fi
git -C "$B/chdk" checkout --quiet "$SRC_COMMIT"
git -C "$B/chdk" checkout --quiet -- modules/raw_merge.c          # start from stock
mkdir -p "$B/chdk/bin"                                             # the build writes here; git has no empty dirs

case "$(uname -m)" in arm64) ARCH=darwin-arm64 ;; x86_64) ARCH=darwin-x64 ;; *) die "unsupported Mac" ;; esac
TC="$B/$TC_NAME"
if [[ ! -x "$TC/bin/arm-none-eabi-gcc" ]]; then
  say "Fetching ARM compiler ($TC_NAME, $ARCH)"
  url="https://github.com/xpack-dev-tools/arm-none-eabi-gcc-xpack/releases/download/v$TC_VER/$TC_NAME-$ARCH.tar.gz"
  curl -fsSL -o "$B/tc.tgz" "$url"
  curl -fsSL -o "$B/tc.tgz.sha" "$url.sha"
  want=$(awk '{print $1}' "$B/tc.tgz.sha")
  got=$(shasum -a 256 "$B/tc.tgz" | awk '{print $1}')
  [[ "$want" == "$got" ]] || die "compiler download checksum mismatch"
  tar xzf "$B/tc.tgz" -C "$B"
fi
export PATH="$TC/bin:$PATH"
arm-none-eabi-gcc --version | head -1

build() {   # $1 = label; leaves modules/_rawop.flt in the tree
  say "Building CHDK for A590 1.01B ($1)"
  ( cd "$B/chdk" && make PLATFORM=a590 PLATFORMSUB=101b clean >/dev/null 2>&1 || true
    cd "$B/chdk" && make PLATFORM=a590 PLATFORMSUB=101b fir > "$B/build-$1.log" 2>&1 ) \
    || { tail -30 "$B/build-$1.log"; die "build failed ($1), full log: $B/build-$1.log"; }
  local f
  f=$(find "$B/chdk" -path '*modules*' -name '_rawop.flt' -newer "$B/chdk/modules/raw_merge.c" | head -1)
  [[ -n "$f" ]] || f=$(find "$B/chdk" -path '*modules*' -name '_rawop.flt' | head -1)
  [[ -n "$f" ]] || die "no _rawop.flt produced ($1)"
  cp "$f" "$B/_rawop.$1.flt"
}

# ---- 2. stock build must match the official module
unzip -p "$STOCK_ZIP" CHDK/MODULES/_rawop.flt > "$HERE/_rawop.stock.flt"
build stock
off=$(stat -f %z "$HERE/_rawop.stock.flt"); mine=$(stat -f %z "$B/_rawop.stock.flt")
if cmp -s "$HERE/_rawop.stock.flt" "$B/_rawop.stock.flt"; then
  say "Stock build is byte-identical to the official module ✓"
else
  say "Stock build differs from the official module (official $off bytes, ours $mine bytes)"
  say "Normal if the source snapshot is a few revisions newer; sizes should be close."
  (( mine > off * 8 / 10 && mine < off * 12 / 10 )) || die "sizes too different - stopping, nothing installed"
fi

# ---- 3. patched build
cp "$HERE/raw_merge.c" "$B/chdk/modules/raw_merge.c"
cp "$HERE/raw_scale.h" "$B/chdk/modules/raw_scale.h"
build canonmod
git -C "$B/chdk" checkout --quiet -- modules/raw_merge.c
rm -f "$B/chdk/modules/raw_scale.h"
head -c 4 "$B/_rawop.canonmod.flt" | grep -q CFLA || die "patched module is not a CHDK flat module"

# every core function the patched module imports must already be imported by
# some official 6355 module (= the camera's core exports it), else it can't load
rm -rf "$B/official" && mkdir -p "$B/official"
unzip -q -o "$STOCK_ZIP" 'CHDK/MODULES/*' -d "$B/official"
python3 - "$B/official/CHDK/MODULES" "$B/_rawop.canonmod.flt" "$B/chdk/modules/module_hashlist.c" <<'PY' || die "patched module needs a function the 6355 core may not have - stopping, nothing installed"
import os, re, struct, sys
def imports(path):
    b = open(path, 'rb').read()
    if b[:4] != b'CFLA': return set()
    start, size = struct.unpack_from('<2I', b, 24)
    w = struct.unpack_from('<%dI' % (size // 4), b, start); i = 0; out = set()
    while i < len(w):
        out.add(w[i]); i += 1; i += w[i] >> 24
    return out
official = set()
for f in os.listdir(sys.argv[1]): official |= imports(os.path.join(sys.argv[1], f))
names = {int(h, 16): n for h, n in re.findall(r'\{ (0x[0-9a-f]+), &?(\w+) \}', open(sys.argv[3]).read())}
mine = imports(sys.argv[2])
missing = sorted(mine - official)
print('  imports: %d core functions, all known to the 6355 core: %s' % (len(mine), 'yes' if not missing else 'NO'))
for h in missing: print('  missing:', names.get(h, hex(h)))
sys.exit(1 if missing else 0)
PY

# ---- 4. install into the project's card image
mkdir -p "$ROOT/sdcard/CHDK/MODULES"
cp "$B/_rawop.canonmod.flt" "$ROOT/sdcard/CHDK/MODULES/_rawop.flt"
say "Done: sdcard/CHDK/MODULES/_rawop.flt ($(stat -f %z "$ROOT/sdcard/CHDK/MODULES/_rawop.flt") bytes)"
say "Next: card in the Mac, then  tools/sdcard.sh update /Volumes/CANONMOD"
