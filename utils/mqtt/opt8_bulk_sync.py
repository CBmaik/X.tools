"""opt=8 批量 EdgeSync 同步状态（per-tab thread-local 风格标志）。"""

from __future__ import annotations

import threading

_active_tabs: set[str] = set()
_guard = threading.Lock()


def set_opt8_bulk_sync_active(tab_title: str, active: bool) -> None:
    key = str(tab_title or "").strip()
    if not key:
        return
    with _guard:
        if active:
            _active_tabs.add(key)
        else:
            _active_tabs.discard(key)


def is_opt8_bulk_sync_active(tab_title: str) -> bool:
    key = str(tab_title or "").strip()
    if not key:
        return False
    with _guard:
        return key in _active_tabs
