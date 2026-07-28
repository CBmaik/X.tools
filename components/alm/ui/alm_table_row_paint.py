from __future__ import annotations

from PyQt6.QtCore import QModelIndex, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QStyle, QStyleOptionViewItem

from components.alm.support.color_utils import qcolor_from_css


_ROW_EVEN = QColor(20, 22, 25)
_ROW_ODD = QColor(26, 29, 34)
_ROW_HOVER = QColor(255, 255, 255, 14)
_ROW_SELECTED = QColor(24, 144, 255, 38)
_ROW_DIVIDER = QColor(45, 50, 58)
_TEXT_PRIMARY = QColor(240, 242, 245)
_TEXT_SECONDARY = QColor(210, 214, 220)
_TEXT_MUTED = QColor(158, 166, 178)


def refresh_alm_table_row_paint_colors() -> None:
    from components.alm.theme_bridge import global_theme_manager

    global _ROW_EVEN, _ROW_ODD, _ROW_HOVER, _ROW_SELECTED, _ROW_DIVIDER
    global _TEXT_PRIMARY, _TEXT_SECONDARY, _TEXT_MUTED
    t = global_theme_manager.tokens
    _ROW_EVEN = qcolor_from_css(t.row_even)
    _ROW_ODD = qcolor_from_css(t.row_odd)
    _ROW_HOVER = qcolor_from_css(t.row_hover)
    _ROW_SELECTED = qcolor_from_css(t.row_selected)
    _ROW_DIVIDER = qcolor_from_css(t.row_divider)
    _TEXT_PRIMARY = qcolor_from_css(t.table_text_primary)
    _TEXT_SECONDARY = qcolor_from_css(t.table_text_secondary)
    _TEXT_MUTED = qcolor_from_css(t.table_text_muted)


def paint_alm_table_row_background(
    painter: QPainter,
    option: QStyleOptionViewItem,
    row_index: int,
    *,
    view_column: int | None = None,
    column_count: int | None = None,
) -> None:
    rect = option.rect
    state = option.state
    if state & QStyle.StateFlag.State_Selected:
        painter.fillRect(rect, _ROW_SELECTED)
    else:
        base = _ROW_ODD if row_index % 2 else _ROW_EVEN
        painter.fillRect(rect, base)
        if state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(rect, _ROW_HOVER)

    painter.setPen(_ROW_DIVIDER)
    painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
    if (
        view_column is not None
        and column_count is not None
        and column_count > 0
        and view_column < column_count - 1
    ):
        x = rect.right()
        painter.drawLine(x, rect.top(), x, rect.bottom())


def alm_text_color_for_column(column: int) -> QColor:
    if column == 0:
        return _TEXT_PRIMARY
    if column == 5:
        return _TEXT_MUTED
    return _TEXT_SECONDARY


def alm_link_text_color() -> QColor:
    from components.alm.theme_bridge import global_theme_manager

    return qcolor_from_css(global_theme_manager.tokens.link_accent)
