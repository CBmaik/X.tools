"""Replace duplicated import blocks in main_window_alm mixins with mixin_imports."""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
MIXIN_DIR = ROOT / "main_window_alm"

SKIP = frozenset({"mixin_imports.py", "__init__.py", "ui_mixin.py", "request_mixin.py"})

NEW_HEADER = """\
from __future__ import annotations

from main_window_alm.mixin_imports import *  # noqa: F403


"""

# Legacy duplicated block ends before `class Alm` (after style_manager import).
HEADER_END_MARKERS = (
    "from utils.style_manager import global_style_manager",
)

# Drop redundant class-level timing constants on connection (defined on AlmTableMixin).
CONNECTION_ATTRS = """\
    _ALM_COLUMN_WIDTH_SAMPLE_ROW_LIMIT = 60
    _ALM_CONNECTION_PROBE_STALE_SEC = 90
    _ALM_FULL_SYNC_PAGE_GAP_MS = 120
    _ALM_FULL_SYNC_UI_DEBOUNCE_MS = 450

"""


def _strip_legacy_header(text: str, *, filename: str) -> str:
    if "from main_window_alm.mixin_imports import" in text:
        return text
    match = re.search(r"\nclass Alm\w+Mixin", text)
    if not match:
        raise ValueError("no mixin class found")
    body = text[match.start() + 1 :]
    if filename == "connection_mixin.py":
        body = body.replace(CONNECTION_ATTRS, "", 1)
    return NEW_HEADER + body


def main() -> None:
    updated = 0
    for path in sorted(MIXIN_DIR.glob("*.py")):
        if path.name in SKIP:
            continue
        original = path.read_text(encoding="utf-8")
        if "class Alm" not in original and path.name not in SKIP:
            continue
        try:
            new_text = _strip_legacy_header(original, filename=path.name)
        except ValueError as exc:
            print(f"skip {path.name}: {exc}")
            continue
        if new_text == original:
            print(f"unchanged {path.name}")
            continue
        path.write_text(new_text, encoding="utf-8")
        updated += 1
        print(f"updated {path.name}")
    print(f"done ({updated} files)")


if __name__ == "__main__":
    main()
