#!/usr/bin/env python3
"""Patch a saved 512-byte FAT boot sector so Canon cameras boot CHDK from it.

CHDK autoboot = the string "BOOTDISK" at offset 0x40 (FAT12/16) or 0x1E0 (FAT32)
of the partition's boot sector, plus the card's lock switch set to locked.
Used by tools/sdcard.sh bootable. Exits non-zero (and writes nothing) if the
sector doesn't look like a FAT boot sector.
"""
import sys


def patch(b: bytearray) -> int:
    if len(b) != 512 or b[510:512] != b"\x55\xaa":
        raise ValueError("not a valid boot sector (missing 55AA signature)")
    if b[82:87] == b"FAT32":
        off = 0x1E0
    elif b[54:59] in (b"FAT16", b"FAT12"):
        off = 0x40
    else:
        raise ValueError("unknown FAT type")
    b[off:off + 8] = b"BOOTDISK"
    return off


def main() -> None:
    path = sys.argv[1]
    b = bytearray(open(path, "rb").read())
    try:
        off = patch(b)
    except ValueError as e:
        sys.exit(f"refusing: {e}")
    open(path, "wb").write(b)
    print(f"patched BOOTDISK at offset {off:#x}")


if __name__ == "__main__":
    main()
