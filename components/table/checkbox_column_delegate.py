"""复选框列委托：在单元格内水平/垂直居中绘制勾选指示器。"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtWidgets import QStyle, QStyleOptionViewItem, QStyledItemDelegate

from components.table.checkbox_indicator import (
    CHECKBOX_INDICATOR_SIZE,
    paint_checkbox_indicator,
)


class CheckboxColumnDelegate(QStyledItemDelegate):
    """仅用于第 0 列，使 Model/View 勾选框与表头 QCheckBox 对齐。"""

    def paint(self, painter, option: QStyleOptionViewItem, index) -> None:
        if not (index.flags() & Qt.ItemFlag.ItemIsUserCheckable):
            super().paint(painter, option, index)
            return

        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.state &= ~QStyle.StateFlag.State_HasFocus
        if opt.state & QStyle.StateFlag.State_Selected:
            opt.state &= ~QStyle.StateFlag.State_Selected

        check_state = index.data(Qt.ItemDataRole.CheckStateRole)
        if check_state is None:
            check_state = Qt.CheckState.Unchecked

        paint_checkbox_indicator(
            painter,
            opt.rect,
            check_state,
            hover=bool(opt.state & QStyle.StateFlag.State_MouseOver),
            pressed=bool(opt.state & QStyle.StateFlag.State_Sunken),
            enabled=bool(opt.state & QStyle.StateFlag.State_Enabled),
        )

    def sizeHint(self, option, index):
        hint = super().sizeHint(option, index)
        row_h = option.rect.height() if option.rect.height() > 0 else hint.height()
        return QSize(max(hint.width(), CHECKBOX_INDICATOR_SIZE + 16), row_h)
