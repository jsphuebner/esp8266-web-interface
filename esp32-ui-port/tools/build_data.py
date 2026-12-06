# PlatformIO pre-script: turns ui/ (plain sources) into data/ (what goes on
# the ESP8266's LittleFS).
#
# Plain-English summary
#   * Text files (html, js, css, json, svg) are gzipped. The firmware always
#     serves <name>.gz when it exists, so only the .gz goes on the device.
#   * Files that are already .gz, and pictures, are copied as they are.
#   * fs-manifest.json lists what the image ships (the Files page uses it to
#     tell built-in files from your own) and carries a build id that the
#     firmware uses for browser caching (ETag).
#
# Copyright (C) 2026 contributors to this ESP8266 port. GPL-3.0-or-later.
import gzip
import json
import os
import shutil
import time

try:
    Import("env")  # noqa: F821 - provided by PlatformIO
    project = env.subst("$PROJECT_DIR")  # noqa: F821
except NameError:  # run by hand: python3 tools/build_data.py
    project = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

src = os.path.join(project, "ui")
dst = os.path.join(project, "data")
TEXT = (".html", ".js", ".css", ".json", ".svg")

shutil.rmtree(dst, ignore_errors=True)
os.makedirs(dst)
files = {}
for name in sorted(os.listdir(src)):
    path = os.path.join(src, name)
    if not os.path.isfile(path):
        continue
    if name.endswith(TEXT):
        with open(path, "rb") as fh:
            raw = fh.read().replace(b"\r\n", b"\n")
        out = name + ".gz"
        with open(os.path.join(dst, out), "wb") as fh:
            with gzip.GzipFile(fileobj=fh, mode="wb", compresslevel=9, mtime=0) as gz:
                gz.write(raw)
    else:
        out = name
        shutil.copy2(path, os.path.join(dst, out))
    files[out] = os.path.getsize(os.path.join(dst, out))

build = os.environ.get("OI_FS_BUILD") or time.strftime("%Y%m%d%H%M%S", time.gmtime())
files["fs-manifest.json"] = None
with open(os.path.join(dst, "fs-manifest.json"), "w", encoding="utf-8") as fh:
    json.dump({"v": 2, "build": build, "files": files}, fh, separators=(",", ":"))
total = sum(v for v in files.values() if v)
print("build_data: %d files, %d bytes (%.1f KB) in data/, build %s" % (len(files), total, total / 1024, build))
