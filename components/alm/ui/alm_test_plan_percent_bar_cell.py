from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath

from components.alm.support.color_utils import qcolor_from_css

BAR_HEIGHT = 8
CELL_HORIZONTAL_INSET = 10
PERCENT_BAR_GAP = 8
MIN_BAR_HIT_WIDTH = 20

_FILL_COLOR = QColor("#0D9488")
_TRACK_COLOR = QColor("#3a3a3c")
_PERCENT_TEXT_COLOR = QColor("#d1d1d6")
_MUTED_TEXT_COLOR = QColor("#aeaeb2")


@dataclass(frozen=True)
class PercentBarCellData:
    percent: int
    percent_label: str
    fill_ratio: float
    muted_text: str = ""


def refresh_test_plan_percent_bar_paint_colors() -> None:
    from components.alm.theme_bridge import global_theme_manager

    global _FILL_COLOR, _TRACK_COLOR, _PERCENT_TEXT_COLOR, _MUTED_TEXT_COLOR
    tokens = global_theme_manager.tokens
    _FILL_COLOR = qcolor_from_css(tokens.primary_btn)
    _TRACK_COLOR = qcolor_from_css(tokens.table_border)
    _PERCENT_TEXT_COLOR = qcolor_from_css(tokens.table_text_secondary)
    _MUTED_TEXT_COLOR = qcolor_from_css(tokens.table_text_muted)


def _percent_text_width(metrics: QFontMetrics, label: str) -> int:
    return metrics.horizontalAdvance(label)


def percent_bar_rect_local(
    cell_width: int,
    cell_height: int,
    *,
    metrics: QFontMetrics,
    data: PercentBarCellData,
) -> QRectF:
    left = float(CELL_HORIZONTAL_INSET)
    percent_width = _percent_text_width(metrics, data.percent_label)
    bar_left = left + float(percent_width) + PERCENT_BAR_GAP
    bar_width = max(0.0, float(cell_width - CELL_HORIZONTAL_INSET) - bar_left)
    top = float(max(0, (cell_height - BAR_HEIGHT) // 2))
    return QRectF(bar_left, top, bar_width, float(BAR_HEIGHT))


def percent_bar_rect(
    cell_rect: QRect,
    *,
    metrics: QFontMetrics,
    data: PercentBarCellData,
) -> QRectF:
    local = percent_bar_rect_local(
        cell_rect.width(),
        cell_rect.height(),
        metrics=metrics,
        data=data,
    )
    return QRectF(
        cell_rect.left() + local.left(),
        cell_rect.top() + local.top(),
        local.width(),
        local.height(),
    )


def hit_test_percent_bar_tooltip(
    *,
    local_x: int,
    local_y: int,
    cell_width: int,
    cell_height: int,
    metrics: QFontMetrics,
    data: PercentBarCellData | None,
    full_cell_on_muted: bool = False,
) -> bool:
    if data is None:
        return False
    if full_cell_on_muted and data.muted_text:
        return (
            CELL_HORIZONTAL_INSET <= local_x <= cell_width - CELL_HORIZONTAL_INSET
            and 0 <= local_y <= cell_height
        )

    bar = percent_bar_rect_local(cell_width, cell_height, metrics=metrics, data=data)
    if bar.width() <= 0:
        return False

    hit = QRectF(bar)
    if hit.width() < MIN_BAR_HIT_WIDTH:
        extra = MIN_BAR_HIT_WIDTH - hit.width()
        hit.setLeft(max(float(CELL_HORIZONTAL_INSET), hit.left() - extra))
        hit.setWidth(MIN_BAR_HIT_WIDTH)
    return hit.contains(float(local_x), float(local_y))


def paint_percent_bar_cell(
    painter: QPainter,
    cell_rect: QRect,
    data: PercentBarCellData | None,
) -> None:
    if data is None:
        return

    metrics = painter.fontMetrics()
    left = cell_rect.left() + CELL_HORIZONTAL_INSET

    painter.save()
    if data.muted_text:
        painter.setPen(_MUTED_TEXT_COLOR)
        painter.drawText(
            cell_rect.adjusted(CELL_HORIZONTAL_INSET, 0, -CELL_HORIZONTAL_INSET, 0),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            data.muted_text,
        )
        painter.restore()
        return

    painter.setPen(_PERCENT_TEXT_COLOR)
    text_rect = QRect(
        left,
        cell_rect.top(),
        _percent_text_width(metrics, data.percent_label),
        cell_rect.height(),
    )
    painter.drawText(
        text_rect,
        int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
        data.percent_label,
    )

    bar = percent_bar_rect(cell_rect, metrics=metrics, data=data)
    if bar.width() <= 0:
        painter.restore()
        return

    radius = BAR_HEIGHT / 2
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_TRACK_COLOR)
    painter.drawRoundedRect(bar, radius, radius)

    fill_width = bar.width() * max(0.0, min(1.0, data.fill_ratio))
    if fill_width > 0:
        clip_path = QPainterPath()
        clip_path.addRoundedRect(bar, radius, radius)
        painter.setClipPath(clip_path)
        painter.setBrush(_FILL_COLOR)
        painter.drawRect(QRectF(bar.left(), bar.top(), fill_width, bar.height()))
    painter.restore()


refresh_test_plan_percent_bar_paint_colors()
