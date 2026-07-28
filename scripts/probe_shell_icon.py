"""Probe how Windows Shell reads an executable's associated icon."""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXE = PROJECT_ROOT / "pack" / "dist" / "X.tools.exe"


def probe_shell_icon(exe_path: Path) -> dict:
    import ctypes
    import ctypes.wintypes as wt

    shell32 = ctypes.windll.shell32
    user32 = ctypes.windll.user32

    class SHFILEINFO(ctypes.Structure):
        _fields_ = [
            ("hIcon", wt.HICON),
            ("iIcon", ctypes.c_int),
            ("dwAttributes", wt.DWORD),
            ("szDisplayName", wt.WCHAR * 260),
            ("szTypeName", wt.WCHAR * 80),
        ]

    fi = SHFILEINFO()
    flags = 0x000000100 | 0x000000010  # SHGFI_ICON | SHGFI_USEFILEATTRIBUTES
    attrs = 0x80  # FILE_ATTRIBUTE_NORMAL
    ret = shell32.SHGetFileInfoW(str(exe_path), attrs, ctypes.byref(fi), ctypes.sizeof(fi), flags)

    large = (wt.HICON * 1)()
    small = (wt.HICON * 1)()
    extracted = shell32.ExtractIconExW(str(exe_path), 0, large, small, 1)

    result = {
        "exe_path": str(exe_path.resolve()),
        "shgetfileinfo_ok": bool(ret),
        "shgetfileinfo_icon": int(fi.hIcon or 0),
        "extract_icon_ex_count": int(extracted),
        "extract_large_icon": int(large[0] or 0),
        "extract_small_icon": int(small[0] or 0),
        "type_name": fi.szTypeName,
    }

    if fi.hIcon:
        user32.DestroyIcon(fi.hIcon)
    if large[0]:
        user32.DestroyIcon(large[0])
    if small[0]:
        user32.DestroyIcon(small[0])
    return result


def main() -> int:
    exe_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_EXE
    if not exe_path.is_file():
        print(f"[FAIL] Executable not found: {exe_path}", file=sys.stderr)
        return 1

    result = probe_shell_icon(exe_path)
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
