"""历史数据表格 Model：三列纯文本，无复选框列语义。"""
from __future__ import annotations

from typing import List

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QColor


class HistoryTableModel(QAbstractTableModel):
    """序号 / 时间 / 数值 — 只读文本列。"""

    def __init__(self, headers: List[str] | None = None, parent=None):
        super().__init__(parent)
        self._headers = headers or ["序号", "时间", "数值"]
        self._rows: list[list[str]] = []
        self._text_color = QColor()
        self._update_theme_colors()

    def _update_theme_colors(self) -> None:
        from utils.theme_palette import text_primary

        self._text_color = QColor(text_primary())

    def apply_theme(self) -> None:
        self._update_theme_colors()
        if not self._rows:
            self.layoutChanged.emit()
            return
        top_left = self.index(0, 0)
        bottom_right = self.index(len(self._rows) - 1, len(self._headers) - 1)
        self.dataChanged.emit(
            top_left,
            bottom_right,
            [Qt.ItemDataRole.ForegroundRole, Qt.ItemDataRole.DisplayRole],
        )

    def set_headers(self, headers: List[str]) -> None:
        self._headers = list(headers)
        if self._headers:
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(self._headers) - 1)

    def set_rows(self, rows: list[list[str]]) -> None:
        self.beginResetModel()
        self._rows = [list(row) for row in rows]
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._headers)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal or role != Qt.ItemDataRole.DisplayRole:
            return None
        if 0 <= section < len(self._headers):
            return self._headers[section]
        return None

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        if row < 0 or row >= len(self._rows) or col < 0 or col >= len(self._headers):
            return None

        if role == Qt.ItemDataRole.DisplayRole:
            row_data = self._rows[row]
            if col < len(row_data):
                return row_data[col]
            return ""

        if role == Qt.ItemDataRole.ForegroundRole:
            return self._text_color

        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        return None
