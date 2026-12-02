#!/usr/bin/env python3
"""Talk to the A590 over the USB cable (CHDK running) - no need to take the SD card out.

  python3 tools/camera_usb.py info            check the connection
  python3 tools/camera_usb.py push            copy CanonMod (scripts, recipes, colours,
                                              stickers, clock) onto the card
  python3 tools/camera_usb.py pull            download new photos + ROLL.CSV to backups/
  python3 tools/camera_usb.py reboot          restart the camera (loads a pushed build)

Setup (once): brew install libusb ; python3 -m pip install pyusb==1.2.1
Before each use: plug the camera in with its USB cable and switch it on.
macOS's "ptpcamerad" grabs cameras automatically; this tool stops it first.

How: standard PTP (the protocol cameras use for photo transfer) to list and
download JPEGs, plus CHDK's PTP extension (operation 0x9999) to upload files,
download any file (ROLL.CSV) and run Lua. Protocol per CHDK core/ptp.h.
"""
import argparse
import struct
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIBUSB = "/opt/homebrew/lib/libusb-1.0.dylib"

# PTP container types / operations
CMD, DATA, RESP = 1, 2, 3
OP_GET_DEVICE_INFO, OP_OPEN_SESSION, OP_CLOSE_SESSION = 0x1001, 0x1002, 0x1003
OP_GET_STORAGE_IDS, OP_GET_OBJECT_HANDLES, OP_GET_OBJECT_INFO, OP_GET_OBJECT = 0x1004, 0x1007, 0x1008, 0x1009
RC_OK = 0x2001
OP_CHDK = 0x9999
CHDK_VERSION, CHDK_TEMPDATA, CHDK_UPLOAD, CHDK_DOWNLOAD, CHDK_EXEC = 0, 4, 5, 6, 7
FMT_JPEG = 0x3801


class PTPError(Exception):
    pass


class Camera:
    def __init__(self):
        import usb.backend.libusb1
        import usb.core
        import usb.util
        self.usb = usb
        be = usb.backend.libusb1.get_backend(find_library=lambda _: LIBUSB)
        if be is None:
            raise SystemExit(f"libusb not found at {LIBUSB}. Run: brew install libusb")
        dev = None
        for d in usb.core.find(find_all=True, backend=be):
            for cfg in d:
                for intf in cfg:
                    if intf.bInterfaceClass == 6:          # Still Image (PTP)
                        dev, self.intf = d, intf
                        break
        if dev is None:
            raise SystemExit("No camera found. Plug in the USB cable, switch the camera on, try again.")
        self.dev = dev
        try:
            if dev.is_kernel_driver_active(self.intf.bInterfaceNumber):
                dev.detach_kernel_driver(self.intf.bInterfaceNumber)
        except (NotImplementedError, usb.core.USBError):
            pass
        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass
        try:
            usb.util.claim_interface(dev, self.intf.bInterfaceNumber)
        except usb.core.USBError as e:
            raise SystemExit(f"Camera is busy ({e}). Close Photos / Image Capture and try again.")
        eps = self.intf.endpoints()
        out_ = usb.util.ENDPOINT_OUT
        in_ = usb.util.ENDPOINT_IN
        bulk = usb.util.ENDPOINT_TYPE_BULK
        self.ep_out = next(e for e in eps if usb.util.endpoint_direction(e.bEndpointAddress) == out_ and usb.util.endpoint_type(e.bmAttributes) == bulk)
        self.ep_in = next(e for e in eps if usb.util.endpoint_direction(e.bEndpointAddress) == in_ and usb.util.endpoint_type(e.bmAttributes) == bulk)
        self.tid = 0
        self.name = f"{dev.manufacturer or ''} {dev.product or ''}".strip() if dev.iProduct else "camera"

    # ---------------------------------------------------------------- transport
    def _send(self, ctype, code, payload=b"", params=()):
        body = b"".join(struct.pack("<I", p) for p in params) + payload
        hdr = struct.pack("<IHHI", 12 + len(body), ctype, code, self.tid)
        self.ep_out.write(hdr + body, timeout=20000)

    def _recv(self):
        buf = bytes(self.ep_in.read(64 * 1024, timeout=30000))
        length, ctype, code, tid = struct.unpack("<IHHI", buf[:12])
        while len(buf) < length:
            buf += bytes(self.ep_in.read(max(64 * 1024, length - len(buf)), timeout=30000))
        return ctype, code, buf[12:length]

    def transaction(self, code, params=(), data_out=None, want_data=False):
        self.tid += 1
        self._send(CMD, code, params=params)
        if data_out is not None:
            self._send(DATA, code, payload=data_out)
        data = b""
        ctype, rc, body = self._recv()
        if ctype == DATA:
            data = body
            ctype, rc, body = self._recv()
        if ctype != RESP:
            raise PTPError(f"unexpected container {ctype}")
        if rc != RC_OK:
            raise PTPError(f"camera answered 0x{rc:04x} to 0x{code:04x}")
        rparams = struct.unpack(f"<{len(body) // 4}I", body[: len(body) // 4 * 4]) if body else ()
        return data, rparams

    # ---------------------------------------------------------------- session
    def open(self):
        try:
            self.transaction(OP_OPEN_SESSION, (1,))
        except PTPError as e:
            if "0x201e" not in str(e):          # session already open is fine
                raise
        return self

    def close(self):
        try:
            self.transaction(OP_CLOSE_SESSION)
        except Exception:
            pass
        self.usb.util.release_interface(self.dev, self.intf.bInterfaceNumber)

    # ---------------------------------------------------------------- CHDK
    def chdk_version(self):
        _, p = self.transaction(OP_CHDK, (CHDK_VERSION,))
        return p[:2]

    def upload(self, local: Path, remote: str):
        name = remote.encode()
        payload = struct.pack("<I", len(name)) + name + Path(local).read_bytes()
        self.transaction(OP_CHDK, (CHDK_UPLOAD,), data_out=payload)

    def upload_bytes(self, data: bytes, remote: str):
        name = remote.encode()
        self.transaction(OP_CHDK, (CHDK_UPLOAD,), data_out=struct.pack("<I", len(name)) + name + data)

    def download(self, remote: str) -> bytes:
        self.transaction(OP_CHDK, (CHDK_TEMPDATA, 0), data_out=remote.encode())
        data, _ = self.transaction(OP_CHDK, (CHDK_DOWNLOAD,), want_data=True)
        return data

    def lua(self, code: str):
        self.transaction(OP_CHDK, (CHDK_EXEC, 0), data_out=code.encode() + b"\0")

    # ---------------------------------------------------------------- standard PTP
    def jpegs(self):
        """[(handle, filename)] for every JPEG on the card."""
        data, _ = self.transaction(OP_GET_OBJECT_HANDLES, (0xFFFFFFFF, FMT_JPEG, 0), want_data=True)
        n = struct.unpack("<I", data[:4])[0]
        handles = struct.unpack(f"<{n}I", data[4: 4 + 4 * n])
        out = []
        for h in handles:
            info, _ = self.transaction(OP_GET_OBJECT_INFO, (h,), want_data=True)
            # ObjectInfo: 52 bytes of fixed fields, then the filename as a PTP string
            nchars = info[52]
            name = info[53: 53 + 2 * nchars].decode("utf-16-le").rstrip("\0")
            out.append((h, name))
        return out

    def get_object(self, handle) -> bytes:
        data, _ = self.transaction(OP_GET_OBJECT, (handle,), want_data=True)
        return data


def stop_ptpcamerad():
    # macOS grabs PTP cameras for Photos/Image Capture; it restarts by itself later
    subprocess.run(["killall", "ptpcamerad"], capture_output=True)
    time.sleep(0.5)


def connect():
    stop_ptpcamerad()
    cam = Camera().open()
    return cam


# ---------------------------------------------------------------- commands
MOD_FILES = [
    ("sdcard/CHDK/SCRIPTS/CANONMOD.LUA", "A/CHDK/SCRIPTS/CANONMOD.LUA"),
    ("sdcard/CHDK/SCRIPTS/CALTEST.LUA", "A/CHDK/SCRIPTS/CALTEST.LUA"),
    ("sdcard/CHDK/SCRIPTS/RAWTEST.LUA", "A/CHDK/SCRIPTS/RAWTEST.LUA"),
    ("sdcard/CHDK/LUALIB/CMRECIPE.LUA", "A/CHDK/LUALIB/CMRECIPE.LUA"),
    ("sdcard/CHDK/LUALIB/CMFRAME.LUA", "A/CHDK/LUALIB/CMFRAME.LUA"),
    ("sdcard/CHDK/LUALIB/CMCOLOR.LUA", "A/CHDK/LUALIB/CMCOLOR.LUA"),
    ("sdcard/CHDK/LUALIB/CMFX.LUA", "A/CHDK/LUALIB/CMFX.LUA"),
    ("sdcard/CHDK/GRIDS/CANONMOD.GRD", "A/CHDK/GRIDS/CANONMOD.GRD"),
]


def cmd_info(a):
    cam = connect()
    try:
        major, minor = cam.chdk_version()
        print(f"Connected: {cam.name}   CHDK PTP protocol {major}.{minor}")
        print(f"JPEGs on card: {len(cam.jpegs())}")
    finally:
        cam.close()


def cmd_push(a):
    for script in ("build_recipes.py",):
        subprocess.run([sys.executable, str(ROOT / "tools" / script)], check=True, capture_output=True)
    subprocess.run([sys.executable, str(ROOT / "tools" / "colors.py"), "build"], check=True, capture_output=True)
    subprocess.run([sys.executable, str(ROOT / "tools" / "stickers.py")], check=True, capture_output=True)
    files = list(MOD_FILES)
    stk = ROOT / "sdcard/CHDK/DATA/STK"
    files += [(str(p.relative_to(ROOT)), f"A/CHDK/DATA/STK/{p.name}") for p in sorted(stk.iterdir())]
    cam = connect()
    try:
        cam.chdk_version()
        for local, remote in files:
            cam.upload(ROOT / local, remote)
            back = cam.download(remote)                   # read it back = verified copy
            ok = back == (ROOT / local).read_bytes()
            print(f"{'✓' if ok else '✗ MISMATCH'} {remote}")
            if not ok:
                raise SystemExit("Upload did not verify - nothing else copied.")
        clock = datetime.now()
        cam.upload_bytes(f"{clock.year} {clock.month} {clock.day} {clock.hour} {clock.minute} {clock.second}\n".encode(),
                         "A/CHDK/DATA/CMCLOCK.TXT")
        print(f"✓ camera clock file set to {clock:%Y-%m-%d %H:%M}")
        print("Done. Run 'reboot' (or switch the camera off and on) to load the new build.")
    finally:
        cam.close()


def cmd_pull(a):
    dest = ROOT / "backups" / f"usb-{datetime.now():%Y-%m-%d}"
    dest.mkdir(parents=True, exist_ok=True)
    have = {p.name for p in (ROOT / "backups").rglob("IMG_*.JPG")}
    cam = connect()
    try:
        new = 0
        for h, name in cam.jpegs():
            if name in have:
                continue
            (dest / name).write_bytes(cam.get_object(h))
            new += 1
            print(f"  {name}")
        for remote, local in (("A/CHDK/LOGS/ROLL.CSV", "ROLL.CSV"), ("A/CHDK/DATA/CANONMOD.TXT", "CANONMOD.TXT")):
            try:
                (dest / local).write_bytes(cam.download(remote))
            except PTPError:
                print(f"  (no {remote})")
        print(f"✓ {new} new photo(s) + logs -> {dest.relative_to(ROOT)}")
    finally:
        cam.close()


def cmd_reboot(a):
    cam = connect()
    try:
        cam.lua("reboot()")
        print("Camera is restarting with the new build.")
    except Exception as e:
        print(f"Couldn't restart it ({e}). Switch the camera off and on instead.")
    finally:
        try:
            cam.usb.util.release_interface(cam.dev, cam.intf.bInterfaceNumber)
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("info", "push", "pull", "reboot"):
        sub.add_parser(name)
    a = ap.parse_args()
    try:
        {"info": cmd_info, "push": cmd_push, "pull": cmd_pull, "reboot": cmd_reboot}[a.cmd](a)
    except PTPError as e:
        raise SystemExit(f"Camera error: {e}")


if __name__ == "__main__":
    main()
