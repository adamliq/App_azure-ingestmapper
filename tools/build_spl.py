#!/usr/bin/env python3
"""Build a deterministic Splunk app package (.spl) for App_Azure_Resource_Inventory.

The archive has one app root, sorted entries, fixed ownership and timestamps,
0644 files and 0755 directories, and no hidden files, editor backups, local/
directories, local.meta or compiled files. It contains no executables.

Usage (from the repository root):  python3 tools/build_spl.py
"""
import gzip
import io
import os
import re
import sys
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "App_Azure_Resource_Inventory"
SRC = os.path.join(ROOT, APP)
DIST = os.path.join(ROOT, "dist")
MTIME = 1796860800  # 2026-12-10T00:00:00Z, fixed for reproducible builds

ALLOWED_EXT = {".conf", ".meta", ".xml", ".csv", ".md", ".txt", ".json", ".manifest", ".png"}
EXCLUDE_DIRS = {"local", "__pycache__", ".git"}


def app_version():
    with open(os.path.join(SRC, "default", "app.conf")) as f:
        m = re.search(r"^\[launcher\][^\[]*?^version\s*=\s*(\S+)", f.read(), re.M | re.S)
    return m.group(1)


def collect():
    entries = []
    for dirpath, dirnames, filenames in os.walk(SRC):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE_DIRS and not d.startswith("."))
        rel_dir = os.path.relpath(dirpath, ROOT)
        entries.append((rel_dir, None))
        for name in sorted(filenames):
            if name.startswith(".") or name.endswith("~") or name == "local.meta":
                continue
            ext = os.path.splitext(name)[1].lower()
            if name != "app.manifest" and ext not in ALLOWED_EXT:
                sys.exit(f"refusing to package unexpected file type: {os.path.join(rel_dir, name)}")
            entries.append((os.path.join(rel_dir, name), os.path.join(dirpath, name)))
    return entries


def main():
    version = app_version()
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, f"{APP}-{version}.spl")
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for arcname, path in collect():
            info = tarfile.TarInfo(arcname.replace(os.sep, "/"))
            info.mtime = MTIME
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            if path is None:
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tar.addfile(info)
            else:
                with open(path, "rb") as f:
                    data = f.read()
                if b"\r\n" in data and not path.endswith(".png"):
                    sys.exit(f"CRLF line endings in {arcname}")
                info.size = len(data)
                info.mode = 0o644
                tar.addfile(info, io.BytesIO(data))
    with open(out, "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=MTIME) as gz:
            gz.write(raw.getvalue())
    print(out)


if __name__ == "__main__":
    main()
