"""Post-build checks for dist/ST-Frontend.exe and runtime folders."""

from __future__ import annotations

import glob
import os
import sys

APP_NAME = "ST-Frontend.exe"
MIN_EXE_BYTES = 5 * 1024 * 1024
RUNTIME_DIRS = ("config", "data", "logs")
PLAYWRIGHT_DIR = "ms-playwright"


def main() -> int:
    root = os.path.dirname(os.path.abspath(__file__))
    dist = os.path.join(root, "dist")
    exe = os.path.join(dist, APP_NAME)
    errors: list[str] = []

    if not os.path.isfile(exe):
        errors.append(f"missing executable: {exe}")
    else:
        size = os.path.getsize(exe)
        if size < MIN_EXE_BYTES:
            errors.append(f"executable too small ({size} bytes): {exe}")

    for folder in RUNTIME_DIRS:
        path = os.path.join(dist, folder)
        if not os.path.isdir(path):
            errors.append(f"missing runtime folder: {path}")

    pw_root = os.path.join(dist, PLAYWRIGHT_DIR)
    if not glob.glob(os.path.join(pw_root, "chromium-*")):
        errors.append(f"missing Playwright Chromium under: {pw_root}")

    if errors:
        print("[VERIFY] FAILED")
        for item in errors:
            print(f"  - {item}")
        return 1

    size_mb = os.path.getsize(exe) // (1024 * 1024)
    print("[VERIFY] OK")
    print(f"  exe: {exe} ({size_mb} MB)")
    print(f"  runtime: {', '.join(RUNTIME_DIRS)}")
    print(f"  playwright: {pw_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
