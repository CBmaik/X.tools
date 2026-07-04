"""Dependency stamp helpers for build_exe.bat."""

from __future__ import annotations

import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
STAMP = ROOT / ".build-venv" / ".deps.stamp"
REQ_FILES = (ROOT / "requirements.txt", ROOT / "build-requirements.txt")


def _hash() -> str:
    payload = b"".join(path.read_bytes() for path in REQ_FILES)
    return hashlib.sha256(payload).hexdigest()[:16]


def main() -> int:
    action = (sys.argv[1] if len(sys.argv) > 1 else "check").strip().lower()
    if action == "check":
        current = _hash()
        if STAMP.is_file():
            try:
                saved = STAMP.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeDecodeError):
                saved = ""
            if saved == current:
                print("skip")
                return 0
        print("install")
        return 0
    if action == "write":
        STAMP.parent.mkdir(parents=True, exist_ok=True)
        STAMP.write_text(_hash(), encoding="utf-8")
        return 0
    print(f"unknown action: {action}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
