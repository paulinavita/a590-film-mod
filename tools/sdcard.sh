#!/usr/bin/env bash
# CanonMod SD card helper (macOS).
#
#   tools/sdcard.sh list                          show mounted cards
#   tools/sdcard.sh ver     /Volumes/CARD         add ver.req (firmware check)
#   tools/sdcard.sh install /Volumes/CARD [zip]   CHDK zip + CanonMod onto card
#   tools/sdcard.sh update  /Volumes/CARD         only re-copy CanonMod scripts/recipes
#   tools/sdcard.sh backup  /Volumes/CARD         copy ROLL.CSV + settings into backups/
#   tools/sdcard.sh format  /Volumes/CARD [NAME] ERASE card (FAT16 <=2GB, else FAT32)
#   tools/sdcard.sh bootable /Volumes/CARD       CHDK auto-starts when card is locked
#   tools/sdcard.sh eject   /Volumes/CARD
#
# NEUTRAL=1 with install/update: a card for any owner, not the wedding one: no
# Wedding looks (Receipt, Photo Strip, Viewfinder), no boot screen, no RINGS sticker.
#
# [zip] = the CHDK "full" zip for A590 from https://mighty-hoernsche.de/
#         (if left out, the newest a590-101b*.zip in ~/Downloads is used).
# Set FW=100e to look for the 1.00E zip instead.
#
# Safety: only writes to a removable /Volumes/* disk (not your Mac's drive),
# asks before writing; only the "format" command erases, and it asks first.

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FW="${FW:-101b}"

red()   { printf '\033[31m%s\033[0m\n' "$*"; }
green() { printf '\033[32m%s\033[0m\n' "$*"; }
info()  { printf '• %s\n' "$*"; }
die()   { red "✗ $*"; exit 1; }

usage() { sed -n '2,21p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }

check_card() {
  local card="${1:-}"
  [[ -n "$card" ]] || die "Give the card path, e.g. /Volumes/NO\ NAME  (see: tools/sdcard.sh list)"
  card="${card%/}"
  [[ -d "$card" ]] || die "$card not found. Is the card inserted?"

  if [[ "${CANONMOD_TEST:-0}" != "1" ]]; then
    [[ "$card" == /Volumes/* ]] || die "$card is not under /Volumes - refusing."
    local inf
    inf="$(diskutil info "$card" 2>/dev/null)" || die "$card is not a mounted disk."
    grep -qE 'Internal: +Yes|Device Location: +Internal' <<<"$inf" && \
      ! grep -qE 'Removable Media: +Removable|Protocol: +Secure Digital|SD Card' <<<"$inf" && \
      die "$card looks like an internal disk - refusing."
    grep -qiE 'File System Personality: +(MS-DOS|FAT)' <<<"$inf" || \
      die "$card is not FAT/FAT32. Format the card IN THE CAMERA first (Menu > Format)."
    grep -qE '(Read-Only Volume|Volume Read-Only|Media Read-Only): +Yes' <<<"$inf" && \
      die "$card is locked (read-only). Slide the card's lock switch UP to copy files, then DOWN again for auto-start."
  fi
  CARD="$card"
}

confirm() {
  [[ "${YES:-0}" == "1" ]] && return 0
  read -r -p "$1 [y/N] " a
  [[ "$a" =~ ^[Yy]$ ]] || die "Cancelled."
}

# remove generated files the build no longer has (a retired frame, curves of films
# that left the shelf...). Only files matching PATTERN inside one of OUR folders are
# touched; anything the build still has is kept.  prune CARD_DIR SRC_DIR PATTERN
prune() {
  local card="$1" src="$2" pat="$3" f rel
  [[ -d "$card" && -d "$src" ]] || return 0
  while IFS= read -r -d '' f; do
    rel="${f#"$card"/}"
    if [[ ! -e "$src/$rel" ]]; then
      rm -f "$f"
      info "Removed old ${card#"$CARD"/}/$rel"
    fi
  done < <(find "$card" -type f -name "$pat" -print0)
}

copy_mod() {
  info "Building recipes, colours, stickers"
  python3 "$ROOT/tools/build_recipes.py" >/dev/null
  python3 "$ROOT/tools/colors.py" build >/dev/null
  python3 "$ROOT/tools/stickers.py" >/dev/null
  python3 "$ROOT/tools/build_curves.py" >/dev/null
  python3 "$ROOT/tools/frame_overlays.py" >/dev/null    # smooth tinted frames (STAMP.OVL)
  info "Copying CanonMod scripts + recipes"
  mkdir -p "$CARD/CHDK/SCRIPTS" "$CARD/CHDK/LUALIB" "$CARD/CHDK/LOGS" "$CARD/CHDK/DATA"
  # -r recursive, no extended attrs / AppleDouble (._ files confuse cameras)
  COPYFILE_DISABLE=1 cp -X "$ROOT"/sdcard/CHDK/SCRIPTS/*.LUA "$CARD/CHDK/SCRIPTS/" 2>/dev/null || \
    COPYFILE_DISABLE=1 cp "$ROOT"/sdcard/CHDK/SCRIPTS/*.LUA "$CARD/CHDK/SCRIPTS/"
  COPYFILE_DISABLE=1 cp "$ROOT"/sdcard/CHDK/LUALIB/*.LUA "$CARD/CHDK/LUALIB/"
  mkdir -p "$CARD/CHDK/DATA/STK"
  COPYFILE_DISABLE=1 cp "$ROOT"/sdcard/CHDK/DATA/STK/* "$CARD/CHDK/DATA/STK/"
  mkdir -p "$CARD/CHDK/DATA/FRM"
  COPYFILE_DISABLE=1 cp -R "$ROOT"/sdcard/CHDK/DATA/FRM/* "$CARD/CHDK/DATA/FRM/"   # -R: RD/ holds the receipt date patches
  # CineStill film strip overlays (tools/cinestill_strip.py --camera), painted by the CanonMod _rawop.flt
  if [[ -d "$ROOT/sdcard/CHDK/DATA/CS" ]]; then
    mkdir -p "$CARD/CHDK/DATA/CS"
    COPYFILE_DISABLE=1 cp "$ROOT"/sdcard/CHDK/DATA/CS/*.OVL "$CARD/CHDK/DATA/CS/"
  fi
  # subtle LED date digits (tools/date_glyphs.py), added as light by the CanonMod _rawop.flt
  if [[ -d "$ROOT/sdcard/CHDK/DATA/DATE" ]]; then
    mkdir -p "$CARD/CHDK/DATA/DATE"
    COPYFILE_DISABLE=1 cp "$ROOT"/sdcard/CHDK/DATA/DATE/* "$CARD/CHDK/DATA/DATE/"
  fi
  # boot picture (tools/boot_image.py), drawn by the CanonMod _rawop.flt
  for b in BOOT.BIN BOOTR.BIN; do                  # playback / shooting-mode palette
    [[ -f "$ROOT/sdcard/CHDK/DATA/$b" ]] && COPYFILE_DISABLE=1 cp "$ROOT/sdcard/CHDK/DATA/$b" "$CARD/CHDK/DATA/"
  done
  # date & time for the camera (its clock battery is flat): CanonMod puts this
  # back into the camera when Canon forgets it, then keeps it going
  date +"%Y %-m %-d %-H %-M %-S" > "$CARD/CHDK/DATA/CMCLOCK.TXT"
  info "Camera clock file set to $(date +"%Y-%m-%d %H:%M") (Mac time)"
  mkdir -p "$CARD/CHDK/GRIDS"
  COPYFILE_DISABLE=1 cp "$ROOT"/sdcard/CHDK/GRIDS/*.GRD "$CARD/CHDK/GRIDS/"
  # film tone curves (CHDK custom RGB curves, one per recipe)
  mkdir -p "$CARD/CHDK/CURVES"
  COPYFILE_DISABLE=1 cp "$ROOT"/sdcard/CHDK/CURVES/CM*.CVF "$CARD/CHDK/CURVES/"
  # old generated files: frames, stickers, CineStill strips, film curves (only ours: CM*.CVF)
  prune "$CARD/CHDK/DATA/FRM" "$ROOT/sdcard/CHDK/DATA/FRM" '*'
  prune "$CARD/CHDK/DATA/STK" "$ROOT/sdcard/CHDK/DATA/STK" '*'
  prune "$CARD/CHDK/DATA/CS"  "$ROOT/sdcard/CHDK/DATA/CS"  '*.OVL'
  prune "$CARD/CHDK/CURVES"   "$ROOT/sdcard/CHDK/CURVES"   'CM*.CVF'

  # CanonMod build of CHDK's RAW module (fast half print), once built by
  # tools/chdk/build_rawop.sh. The card's own copy is kept as _rawop.stk once.
  if [[ -f "$ROOT/sdcard/CHDK/MODULES/_rawop.flt" ]]; then
    mkdir -p "$CARD/CHDK/MODULES"
    if [[ -f "$CARD/CHDK/MODULES/_rawop.flt" && ! -f "$CARD/CHDK/MODULES/_rawop.stk" ]]; then
      cp "$CARD/CHDK/MODULES/_rawop.flt" "$CARD/CHDK/MODULES/_rawop.stk"
    fi
    COPYFILE_DISABLE=1 cp "$ROOT/sdcard/CHDK/MODULES/_rawop.flt" "$CARD/CHDK/MODULES/_rawop.flt"
    info "CanonMod RAW module copied (fast half print; stock copy kept as MODULES/_rawop.stk)"
  fi
}

# NEUTRAL=1: take the wedding parts back off a card copy_mod just filled
neutral_card() {
  [[ "${NEUTRAL:-0}" == "1" ]] || return 0
  info "Neutral card: no Wedding looks, no boot screen, no RINGS sticker"
  local out n f
  out="$(python3 "$ROOT/tools/build_recipes.py" --neutral "$CARD/CHDK/LUALIB/CMRECIPE.LUA")"
  n="$(sed -n 's/.*curves CM01-CM\([0-9][0-9]\).*/\1/p' <<<"$out")"
  [[ -n "$n" ]] || die "Neutral recipe build failed: $out"
  for f in "$CARD"/CHDK/CURVES/CM[0-9][0-9].CVF; do      # the wedding looks' tone curves
    [[ -e "$f" ]] || continue
    local i; i="$(basename "$f" .CVF)"; i="${i#CM}"
    if (( 10#$i > 10#$n )); then rm -f "$f"; info "Removed CHDK/CURVES/$(basename "$f")"; fi
  done
  rm -f "$CARD"/CHDK/DATA/BOOT.BIN "$CARD"/CHDK/DATA/BOOTR.BIN            # boot picture: no boot screen
  rm -f "$CARD"/CHDK/DATA/FRM/RECEIPT.* "$CARD"/CHDK/DATA/FRM/STRIP.* "$CARD"/CHDK/DATA/FRM/VIEWFIND.*
  rm -rf "$CARD"/CHDK/DATA/FRM/RD
  rm -f "$CARD"/CHDK/DATA/STK/RINGS.* "$CARD"/CHDK/DATA/STK/BOOTWED.STK
  grep -v '^RINGS' "$ROOT/sdcard/CHDK/DATA/STK/INDEX.TXT" > "$CARD/CHDK/DATA/STK/INDEX.TXT"
}

clean_mac_junk() {
  find "$CARD" -name '._*' -type f -delete 2>/dev/null || true
  rm -rf "$CARD/.fseventsd" "$CARD/.Trashes" "$CARD/.Spotlight-V100" 2>/dev/null || true
  touch "$CARD/.metadata_never_index" 2>/dev/null || true
}

find_zip() {
  local z="${1:-}"
  if [[ -z "$z" ]]; then
    z="$(ls -t "$HOME"/Downloads/a590-"$FW"*.zip 2>/dev/null | head -1 || true)"
    [[ -n "$z" ]] || die "No CHDK zip given and none matching a590-$FW*.zip in ~/Downloads.
  Download the A590 $FW 'full' build from https://mighty-hoernsche.de/ first."
  fi
  [[ -f "$z" ]] || die "$z not found."
  local listing; listing="$(unzip -l "$z")" || die "$z is not a valid zip."
  grep -qE 'DISKBOOT\.BIN' <<<"$listing" || die "$z doesn't look like a CHDK build (no DISKBOOT.BIN)."
  ZIP="$z"
}

cmd="${1:-}"; shift || true
case "$cmd" in
  list)
    info "Mounted volumes:"
    for v in /Volumes/*; do
      [[ -d "$v" ]] || continue
      fs="$(diskutil info "$v" 2>/dev/null | awk -F': +' '/File System Personality/{print $2}')"
      size="$(diskutil info "$v" 2>/dev/null | awk -F': +' '/Disk Size/{print $2}' | cut -d'(' -f1)"
      printf '   %-30s %-10s %s\n' "$v" "${fs:-?}" "${size:-}"
    done
    ;;

  ver)
    check_card "${1:-}"
    touch "$CARD/ver.req" && touch "$CARD/vers.req"
    clean_mac_junk
    green "✓ ver.req added. Camera: playback mode, hold FUNC.SET + press DISP."
    ;;

  install)
    check_card "${1:-}"
    find_zip "${2:-}"
    info "Card: $CARD"
    info "CHDK: $(basename "$ZIP")"
    confirm "Copy CHDK + CanonMod onto $CARD? (existing photos are kept)"
    info "Unzipping CHDK"
    COPYFILE_DISABLE=1 unzip -oq "$ZIP" -d "$CARD"
    copy_mod
    neutral_card
    clean_mac_junk
    green "✓ Done. Next, in the camera:"
    cat <<'EOF'
   1. Playback mode > MENU > "Firmware Update..." > OK   (starts CHDK once)
      or, to start CHDK automatically every time:
      CHDK menu > Miscellaneous stuff > SD Card > Make Card Bootable,
      then slide the card's lock switch DOWN (locked) and reinsert.
   2. CHDK > Scripting > Load script > RAWTEST.LUA  -> run the bar test first.
   3. Then load CANONMOD.LUA, set Autostart = On.
EOF
    ;;

  update)
    check_card "${1:-}"
    [[ -f "$CARD/DISKBOOT.BIN" ]] || red "! No DISKBOOT.BIN on the card - CHDK not installed yet? Use 'install'."
    copy_mod
    neutral_card
    clean_mac_junk
    green "✓ CanonMod updated on $CARD"
    ;;

  backup)
    check_card "${1:-}"
    dest="$ROOT/backups/$(date +%Y-%m-%d_%H%M)"
    mkdir -p "$dest"
    for f in CHDK/LOGS/ROLL.CSV CHDK/DATA/CANONMOD.TXT CHDK/CCHDK4.CFG; do
      [[ -f "$CARD/$f" ]] && cp "$CARD/$f" "$dest/" && info "saved $f"
    done
    green "✓ Backup in ${dest#$ROOT/}"
    ;;

  format)
    # Erases ONLY this card's partition. FAT16 for cards <= 2 GB (best for CHDK), else FAT32.
    check_card "${1:-}"
    [[ "${CANONMOD_TEST:-0}" == "1" ]] && die "format is never run in test mode."
    name="${2:-CANONMOD}"
    bytes="$(diskutil info "$CARD" | awk -F'[()]' '/Disk Size/{print $2}' | awk '{print $1}')"
    if (( bytes <= 2147483648 )); then fs="MS-DOS FAT16"; else fs="MS-DOS FAT32"; fi
    dev="$(diskutil info "$CARD" | awk -F': +' '/Device Identifier/{print $2}')"
    n_photos="$(find "$CARD/DCIM" -iname '*.jpg' 2>/dev/null | wc -l | tr -d ' ')"
    red "This ERASES everything on $CARD ($dev): $n_photos photo(s) in DCIM will be gone."
    confirm "Format as $fs named $name?"
    # Finder/Quick Look/Terminal often keep the card "busy"; we're erasing anyway.
    diskutil unmount force "$dev" >/dev/null
    diskutil eraseVolume "$fs" "$name" "$dev"
    green "✓ Formatted. Card is now /Volumes/$name"
    ;;

  bootable)
    # Mark the card bootable: CHDK then starts by itself when the card's lock
    # switch is DOWN. Writes 8 bytes ("BOOTDISK") into the FAT boot sector:
    # offset 0x40 for FAT12/16, 0x1E0 for FAT32. Backs the sector up first.
    check_card "${1:-}"
    dev="$(diskutil info "$CARD" | awk -F': +' '/Device Identifier/{print $2}')"
    [[ "$dev" =~ ^disk[0-9]+s[0-9]+$ ]] || die "Unexpected device id '$dev'."
    [[ -f "$CARD/DISKBOOT.BIN" ]] || die "No DISKBOOT.BIN on the card - run 'install' first."
    SUDO="sudo"; [[ -w "/dev/r$dev" ]] && SUDO=""   # disk images in tests need no sudo
    tmp="$(mktemp -d)"
    mkdir -p "$ROOT/backups"
    backup="$ROOT/backups/bootsector-$dev-$(date +%Y%m%d-%H%M%S).bin"
    info "Card: $CARD  ($dev)"
    confirm "Make $CARD bootable? (writes 8 bytes to its boot sector, backup saved first)"
    diskutil unmount "$CARD" >/dev/null || diskutil unmount force "$dev" >/dev/null
    $SUDO dd if="/dev/r$dev" of="$tmp/bs.bin" bs=512 count=1 2>/dev/null
    [[ -n "$SUDO" ]] && $SUDO chown "$(id -u):$(id -g)" "$tmp/bs.bin"   # sudo dd made it root's: patch_bootsector.py must write it
    cp "$tmp/bs.bin" "$backup"
    if ! python3 -I "$ROOT/tools/patch_bootsector.py" "$tmp/bs.bin"; then
      diskutil mount "$dev" >/dev/null; die "Boot sector check failed - nothing written."
    fi
    $SUDO dd if="$tmp/bs.bin" of="/dev/r$dev" bs=512 count=1 2>/dev/null
    $SUDO dd if="/dev/r$dev" of="$tmp/check.bin" bs=512 count=1 2>/dev/null
    cmp -s "$tmp/bs.bin" "$tmp/check.bin" || die "Verify failed! Restore with: sudo dd if=$backup of=/dev/r$dev bs=512 count=1"
    rm -rf "$tmp"
    diskutil mount "$dev" >/dev/null || true
    green "✓ Card is bootable. Backup of the old sector: ${backup#$ROOT/}"
    echo "   1. Eject, slide the card's lock switch DOWN (locked), put it in the camera."
    echo "   2. Turn the camera on normally - CHDK starts by itself (no Firmware Update)."
    echo "   Lock switch UP = normal Canon camera again."
    ;;

  eject)
    check_card "${1:-}"
    clean_mac_junk
    diskutil eject "$CARD" && green "✓ Ejected - safe to remove."
    ;;

  *) usage ;;
esac
