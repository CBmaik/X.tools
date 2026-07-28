"""Verify embedded icon resources in a built X.tools executable."""
from __future__ import annotations

import io
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXE = PROJECT_ROOT / "pack" / "dist" / "X.tools.exe"


def verify_exe_icon(exe_path: Path) -> dict:
    import pefile
    from PIL import Image

    pe = pefile.PE(str(exe_path))
    icon_sizes: list[list[int]] = []
    png_count = 0
    bmp_count = 0
    has_group_icon = False

    for entry in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if entry.id == pefile.RESOURCE_TYPE["RT_GROUP_ICON"]:
            has_group_icon = True
        if entry.id != pefile.RESOURCE_TYPE["RT_ICON"]:
            continue
        for e in entry.directory.entries:
            for e2 in e.directory.entries:
                data = pe.get_data(e2.data.struct.OffsetToData, e2.data.struct.Size)
                if data[:8] == b"\x89PNG\r\n\x1a\n":
                    png_count += 1
                    icon_sizes.append(list(Image.open(io.BytesIO(data)).size))
                else:
                    bmp_count += 1

    return {
        "exe_path": str(exe_path.resolve()),
        "exe_bytes": exe_path.stat().st_size,
        "has_group_icon": has_group_icon,
        "icon_entry_count": len(icon_sizes) + bmp_count,
        "png_count": png_count,
        "bmp_count": bmp_count,
        "icon_sizes": sorted(icon_sizes),
        "has_any_icon": has_group_icon and (png_count + bmp_count) > 0,
    }


def main() -> int:
    exe_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_EXE
    if not exe_path.is_file():
        print(f"[FAIL] Executable not found: {exe_path}", file=sys.stderr)
        return 1

    try:
        result = verify_exe_icon(exe_path)
    except Exception as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1

    print(
        f"[OK] icons={result['icon_entry_count']} "
        f"bmp={result['bmp_count']} png={result['png_count']} "
        f"group={result['has_group_icon']}"
    )
    return 0 if result["has_any_icon"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
