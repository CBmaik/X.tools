"""日志 PlainText 视图滚动锚点：verticalScrollBar value。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from components.log.qt_virtual_log_list import VirtualLogList


@dataclass(frozen=True, slots=True)
class ScrollAnchor:
    scroll_value: int

    def adjusted(self, *, head_removed: int = 0, row_count: int | None = None) -> ScrollAnchor:
        """保留 API 兼容；PlainText 模式下 head trim 通常走增量删块，不微调 value。"""
        _ = head_removed, row_count
        return ScrollAnchor(scroll_value=max(0, int(self.scroll_value)))


def capture_anchor(vlist: VirtualLogList) -> ScrollAnchor | None:
    if not vlist.items:
        return None
    sb = vlist._editor.verticalScrollBar()
    return ScrollAnchor(scroll_value=int(sb.value()))


def restore_anchor(
    vlist: VirtualLogList,
    anchor: ScrollAnchor | None,
    *,
    head_removed: int = 0,
) -> bool:
    if anchor is None or not vlist.items:
        return False
    _ = head_removed
    adj = anchor.adjusted()
    sb = vlist._editor.verticalScrollBar()
    with vlist._scroll_guard.programmatic():
        sb.setValue(min(adj.scroll_value, sb.maximum()))
    return True


def is_scroll_at_bottom(vlist: VirtualLogList) -> bool:
    if not vlist.items:
        return True
    from utils.log.config import config

    sb = vlist._editor.verticalScrollBar()
    slack = int(getattr(config, "SCROLL_BOTTOM_SLACK_PX", 5) or 5)
    return sb.value() >= sb.maximum() - slack
