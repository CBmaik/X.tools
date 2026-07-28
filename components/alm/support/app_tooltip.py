"""ALM cell tooltip helpers (ported from ST)."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QWidget

from components.alm.http.alm_list_styles import ALM_MEMBER_AVATAR_SIZE
from components.alm.support.pointed_tooltip import hide_pointed_tooltip, show_pointed_tooltip

TEXT_CELL_INSET = 20
MEMBER_CELL_TEXT_INSET = 10 + ALM_MEMBER_AVATAR_SIZE + 8 + 10


def text_is_elided(
    metrics: QFontMetrics,
    text: str,
    cell_width: int,
    *,
    inset: int = TEXT_CELL_INSET,
) -> bool:
    text = str(text or "").strip()
    if not text:
        return False
    available = max(0, int(cell_width) - int(inset))
    return metrics.elidedText(text, Qt.TextElideMode.ElideRight, available) != text


def show_elided_cell_tooltip(
    *,
    global_pos: QPoint,
    paint_text: str,
    tooltip_text: str,
    metrics: QFontMetrics,
    cell_width: int,
    anchor_widget: QWidget,
    cell_rect: QRect,
    inset: int = TEXT_CELL_INSET,
) -> bool:
    paint_text = str(paint_text or "").strip()
    tooltip_text = str(tooltip_text or paint_text or "").strip()
    if not paint_text or not text_is_elided(metrics, paint_text, cell_width, inset=inset):
        hide_pointed_tooltip()
        return False
    global_rect = QRect(
        anchor_widget.mapToGlobal(cell_rect.topLeft()),
        cell_rect.size(),
    )
    return show_pointed_tooltip(
        tooltip_text,
        anchor_widget=anchor_widget,
        anchor_global_rect=global_rect,
        target_global=global_pos,
    )
