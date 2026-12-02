#!/bin/bash
# Build chdkptp (CHDK's USB remote tool, command-line only) for this Mac, so
# the camera can be driven and read over a USB cable instead of moving the card.
#
#   bash tools/chdk/build_chdkptp.sh
#
# Installs one Homebrew package (libusb-compat: the old libusb-0.1 interface
# chdkptp is written for). Everything else stays in tools/chdk/build/.
# Result: tools/chdk/chdkptp  (wrapper script)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
B="$HERE/build"
SRC_REPO="https://github.com/svn2github/chdkptp"            # mirror of the official svn trunk
SRC_COMMIT="4aec17db7e7a7ee1bb5701053a5ee0d0ea1b1e4c"       # last mirrored revision (2018-09-15)
LUA_SHA="b9e2e4aad6789b3b63a056d442f7b39f0ecfca3ae0f1fc0ae4e9614401b69f4b"  # lua-5.2.4.tar.gz

say() { printf '\033[1m• %s\033[0m\n' "$*"; }
die() { printf '\033[31m✗ %s\033[0m\n' "$*"; exit 1; }
mkdir -p "$B"

# ---- 1. libusb-0.1 interface (Homebrew)
say "libusb-compat (Homebrew)"
brew list libusb-compat >/dev/null 2>&1 || brew install libusb-compat
USB="$(brew --prefix libusb-compat)"
[[ -f "$USB/include/usb.h" ]] || die "libusb-compat headers not found in $USB"

# ---- 2. Lua 5.2 (built here, not installed system-wide)
if [[ ! -f "$B/lua52/lib/liblua.a" ]]; then
  say "Building Lua 5.2.4"
  [[ -f "$B/lua-5.2.4.tar.gz" ]] || curl -fsSL -o "$B/lua-5.2.4.tar.gz" https://www.lua.org/ftp/lua-5.2.4.tar.gz
  [[ "$(shasum -a 256 "$B/lua-5.2.4.tar.gz" | awk '{print $1}')" == "$LUA_SHA" ]] || die "Lua download checksum mismatch"
  rm -rf "$B/lua-5.2.4" && tar xzf "$B/lua-5.2.4.tar.gz" -C "$B"
  make -C "$B/lua-5.2.4" macosx > "$B/lua-build.log" 2>&1 || { tail -20 "$B/lua-build.log"; die "Lua build failed"; }
  make -C "$B/lua-5.2.4" install INSTALL_TOP="$B/lua52" >> "$B/lua-build.log" 2>&1
fi

# ---- 3. chdkptp source + build (CLI only, no GUI, no readline)
[[ -d "$B/chdkptp/.git" ]] || git clone --quiet "$SRC_REPO" "$B/chdkptp"
git -C "$B/chdkptp" checkout --quiet "$SRC_COMMIT"
cat > "$B/chdkptp/config.mk" <<EOF
USE_LUA_52=1
IUP_SUPPORT=0
CD_SUPPORT=0
READLINE_SUPPORT=0
LUASIGNAL_SUPPORT=0
DEBUG=0
LUA_INCLUDE_DIR=$B/lua52/include
LUA_LIB_DIR=$B/lua52/lib
LUA_LIB=lua
LIBUSB_INCLUDE_DIR=$USB/include
LIBUSB_LIB_DIR=$USB/lib
EOF
say "Building chdkptp"
( cd "$B/chdkptp" && make clean >/dev/null 2>&1 || true
  cd "$B/chdkptp" && make > "$B/chdkptp-build.log" 2>&1 ) || { tail -30 "$B/chdkptp-build.log"; die "chdkptp build failed, log: $B/chdkptp-build.log"; }
[[ -x "$B/chdkptp/chdkptp" ]] || die "no chdkptp program produced"

# ---- 4. wrapper
cat > "$HERE/chdkptp" <<EOF
#!/bin/bash
# chdkptp for CanonMod (built by tools/chdk/build_chdkptp.sh)
export LUA_PATH="$B/chdkptp/lua/?.lua"
exec "$B/chdkptp/chdkptp" "\$@"
EOF
chmod +x "$HERE/chdkptp"
"$HERE/chdkptp" -h 2>&1 | head -3 || true
say "Done: tools/chdk/chdkptp"
cat <<'EOF'

To connect:
  1. Camera ON in PLAYBACK, card in (locked), USB cable to the Mac.
  2. macOS grabs cameras for Photos/Image Capture. If chdkptp can't connect,
     run this in another Terminal right before connecting (it only stops the
     camera-import helper; macOS restarts it later):
        killall -STOP ptpcamerad
     and afterwards:  killall -CONT ptpcamerad
  3. Test:  tools/chdk/chdkptp -c -e"lua return get_buildinfo()"
EOF
