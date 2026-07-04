"""日志列表数据模型（QAbstractListModel）。

替代旧的 QPlainTextEdit 全量文档：模型持有筛选后的日志条目引用（指向
TabLogsManager dict，单一数据源，不复制文本）+ 预格式化显示文本列表。
QListView 据此仅渲染可见行，消除 600 行 QTextDocument 的内存与滚动脆弱性。
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QAbstractListModel, QModelIndex, Qt


class LogListModel(QAbstractListModel):
    """单列日志模型：行 = 一条日志，DisplayRole = 预格式化展示文本。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries: list[dict] = []        # 筛选后日志 dict 引用（单一数据源）
        self._display_texts: list[str] = []   # 与 _entries 索引对齐的展示文本
        self._search_keyword: str = ""

    # ------ 只读访问 ------

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._entries)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if not index.isValid():
            return None
        row = index.row()
        if not (0 <= row < len(self._display_texts)):
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return self._display_texts[row]
        if role == Qt.ItemDataRole.UserRole:
            # 原始日志 dict（供 delegate/tooltip/复制）
            entry = self._entries[row] if 0 <= row < len(self._entries) else None
            return entry
        return None

    def entries(self) -> list[dict]:
        return self._entries

    def items(self) -> list:
        """兼容旧 VirtualLogList.items 属性。"""
        return self._entries

    def raw_entry_at(self, row: int) -> Optional[dict]:
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def raw_message_at(self, row: int) -> str:
        entry = self.raw_entry_at(row)
        if not entry:
            return ""
        msg = entry.get("message") or ""
        return msg if isinstance(msg, str) else ("" if msg is None else str(msg))

    def display_text_at(self, row: int) -> str:
        if 0 <= row < len(self._display_texts):
            return self._display_texts[row]
        return ""

    def search_keyword(self) -> str:
        return self._search_keyword

    # ------ 批量更新（主线程 apply diff） ------

    def set_search_keyword(self, keyword: str) -> None:
        self._search_keyword = keyword or ""

    def begin_replace_all(self) -> None:
        self.beginResetModel()

    def end_replace_all(self, entries: list[dict], display_texts: list[str]) -> None:
        self._entries = entries
        self._display_texts = display_texts
        self.endResetModel()

    def replace_all(self, entries: list[dict], display_texts: list[str]) -> None:
        """全量替换的便捷封装。"""
        self.begin_replace_all()
        self.end_replace_all(entries, display_texts)

    def begin_append_tail(self, n: int) -> None:
        if n <= 0:
            return
        first = len(self._entries)
        self.beginInsertRows(QModelIndex(), first, first + n - 1)

    def end_append_tail(self, new_entries: list[dict], new_texts: list[str]) -> None:
        self._entries.extend(new_entries)
        self._display_texts.extend(new_texts)
        self.endInsertRows()

    def append_tail(self, new_entries: list[dict], new_texts: list[str]) -> None:
        """尾部追加的便捷封装。"""
        if not new_entries:
            return
        self.begin_append_tail(len(new_entries))
        self.end_append_tail(new_entries, new_texts)

    def trim_head(self, keep: int) -> int:
        """裁剪头部至保留最近 keep 条，返回移除条数。模型化裁剪天然无像素错位。"""
        if keep < 0 or len(self._entries) <= keep:
            return 0
        remove_count = len(self._entries) - keep
        self.beginRemoveRows(QModelIndex(), 0, remove_count - 1)
        self._entries = self._entries[remove_count:]
        self._display_texts = self._display_texts[remove_count:]
        self.endRemoveRows()
        return remove_count

    def clear(self) -> None:
        self.beginResetModel()
        self._entries = []
        self._display_texts = []
        self.endResetModel()
