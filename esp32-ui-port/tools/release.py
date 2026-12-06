#!/usr/bin/env python3
"""
Build the release files for both boards.

  release/firmware_4mb.bin  release/littlefs_4mb.bin   (D1 mini, ESP-12E/F)
  release/firmware_2mb.bin  release/littlefs_2mb.bin   (2 MB modules)
  release/SHA256SUMS
  release/SIZES.txt         flash and RAM use, as reported by the build

Usage: python3 tools/release.py      (needs PlatformIO: pio on PATH or ~/.platformio)

Copyright (C) 2026 contributors to this ESP8266 port. GPL-3.0-or-later.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REL = os.path.join(ROOT, "release")
PIO = shutil.which("pio") or os.path.expanduser("~/.platformio/penv/bin/pio")
BOARDS = [("esp8266_4mb", "4mb"), ("esp8266_2mb", "2mb")]


def run(args, env):
    p = subprocess.run([PIO] + args, cwd=ROOT, env=env, capture_output=True, text=True)
    if p.returncode != 0:
        sys.stdout.write(p.stdout + p.stderr)
        sys.exit("release: '%s' failed" % " ".join(args))
    return p.stdout


def main():
    env = dict(os.environ)
    env.setdefault("OI_FS_BUILD", time.strftime("%Y%m%d%H%M%S", time.gmtime()))
    shutil.rmtree(REL, ignore_errors=True)
    os.makedirs(REL)
    sizes = []
    for e, tag in BOARDS:
        out = run(["run", "-e", e], env)
        ram = re.search(r"RAM:.*\(used (\d+) bytes from (\d+) bytes\)", out)
        fl = re.search(r"Flash:.*\(used (\d+) bytes from (\d+) bytes\)", out)
        run(["run", "-e", e, "-t", "buildfs"], env)
        b = os.path.join(ROOT, ".pio", "build", e)
        shutil.copy2(os.path.join(b, "firmware.bin"), os.path.join(REL, "firmware_%s.bin" % tag))
        shutil.copy2(os.path.join(b, "littlefs.bin"), os.path.join(REL, "littlefs_%s.bin" % tag))
        sizes.append("%s: firmware.bin %d bytes; app %s of %s bytes; static RAM %s of %s bytes; littlefs.bin %d bytes" % (
            e, os.path.getsize(os.path.join(b, "firmware.bin")),
            fl.group(1) if fl else "?", fl.group(2) if fl else "?",
            ram.group(1) if ram else "?", ram.group(2) if ram else "?",
            os.path.getsize(os.path.join(b, "littlefs.bin"))))
    with open(os.path.join(REL, "SIZES.txt"), "w") as fh:
        fh.write("Filesystem build id: %s\n" % env["OI_FS_BUILD"])
        fh.write("\n".join(sizes) + "\n")
    lines = []
    for name in sorted(os.listdir(REL)):
        if name.endswith(".bin"):
            with open(os.path.join(REL, name), "rb") as fh:
                lines.append("%s  %s" % (hashlib.sha256(fh.read()).hexdigest(), name))
    with open(os.path.join(REL, "SHA256SUMS"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(sizes))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
