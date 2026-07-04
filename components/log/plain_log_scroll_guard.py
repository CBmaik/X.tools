"""程序化滚动/写入期间屏蔽 verticalScrollBar 信号，避免误标 is_user_scrolled。"""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Iterator

if TYPE_CHECKING:
    from components.log.qt_virtual_log_list import VirtualLogList


def reset_programmatic_scroll_flag(vlist: VirtualLogList) -> None:
    page_data = getattr(vlist, "_page_data", None)
    if isinstance(page_data, dict):
        page_data["_log_scroll_programmatic"] = False


class ScrollGuard:
    """包裹 VirtualLogList 的程序化文档/滚动操作。"""

    def __init__(self, vlist: VirtualLogList) -> None:
        self._vlist = vlist
        self._page_data = getattr(vlist, "_page_data", None)

    @contextmanager
    def programmatic(self) -> Iterator[None]:
        page_data = self._page_data
        if page_data is not None:
            page_data["_log_scroll_programmatic"] = True

        sb = None
        blocked = False
        we_blocked = False
        try:
            sb = self._vlist._editor.verticalScrollBar()
            blocked = sb.signalsBlocked()
            if not blocked:
                sb.blockSignals(True)
                we_blocked = True
        except RuntimeError:
            sb = None

        try:
            yield
        finally:
            if sb is not None:
                try:
                    if we_blocked:
                        sb.blockSignals(False)
                    else:
                        sb.blockSignals(blocked)
                except RuntimeError:
                    pass
            if page_data is not None:
                page_data["_log_scroll_programmatic"] = False
