"""视口发布列协调器：滚动时仅从 PublishSnapshotStore 重绘，不再异步读 DB。"""
from __future__ import annotations

from PyQt6.QtCore import QObject


class ViewportPrefetchCoordinator(QObject):
    """保留接口以兼容 PointsTableView；发布列冷数据由 PublishHydrator 首开加载。"""

    def __init__(self, table):
        qt_parent = table if isinstance(table, QObject) else None
        super().__init__(qt_parent)
        self._table = table

    def invalidate(self):
        """排序/搜索/模型重置时调用（无进行中的 DB 预取）。"""

    def request_viewport_prefetch(self, top_row: int, bottom_row: int):
        """发布列不再滚动预取 DB；视口重绘由 _sync_viewport_publish_cached 负责。"""
        del top_row, bottom_row
