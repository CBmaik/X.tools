"""可排序列表头：在标签右侧绘制统一的矢量排序指示器。"""
from __future__ import annotations

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QHeaderView

from components.table.sort_state_manager import SortStateManager


class SortIndicatorHeaderView(QHeaderView):
    """在可排序列右侧绘制 chevron 排序图标（未排序 / 升序 / 降序）。"""

    ICON_SLOT_W = 18
    ICON_RIGHT_MARGIN = 8
    CHEVRON_W = 8.0
    CHEVRON_H = 4.0
    HINT_GAP = 2.0
    TEXT_PAD_H = 10

    def __init__(self, orientation: Qt.Orientation, parent=None):
        super().__init__(orientation, parent)
        self._sortable_columns: set[int] = set()
        self._active_column = -1
        self._active_order = None

    def set_sortable_columns(self, columns: set[int]) -> None:
        self._sortable_columns = set(columns)
        # 不抬高全局 minimumSectionSize：否则复选框/序号紧凑列会被钳到过宽
        try:
            vp = self.viewport()
            if vp is not None and self.model() is not None:
                vp.update()
        except RuntimeError:
            pass

    def set_sort_indicator(self, column: int, order) -> None:
        self._active_column = column if column is not None else -1
        self._active_order = order
        try:
            vp = self.viewport()
            if vp is not None:
                vp.update()
        except RuntimeError:
            pass

    def icon_reserve_right(self, logical_index: int) -> int:
        """可排序列右侧为图标预留的像素（供测试与绘制共用）。"""
        if logical_index in self._sortable_columns:
            return self.ICON_SLOT_W + self.ICON_RIGHT_MARGIN
        return 0

    def text_draw_width(self, section_width: int, logical_index: int) -> int:
        """标题文字可用宽度（扣除左右 padding 与图标槽）。"""
        reserve = self.icon_reserve_right(logical_index)
        return max(0, section_width - 2 * self.TEXT_PAD_H - reserve)

    @staticmethod
    def _muted_icon_color() -> QColor:
        from utils.theme_palette import is_app_dark, text_secondary

        base = QColor(text_secondary())
        alpha = 140 if is_app_dark() else 120
        base.setAlpha(alpha)
        return base

    @staticmethod
    def _active_icon_color() -> QColor:
        from utils.theme_palette import is_app_dark

        return QColor("#6ed4ff") if is_app_dark() else QColor("#005a9e")

    @staticmethod
    def _header_vdiv_color() -> QColor:
        from utils.design_tokens import color as token_color
        from utils.theme_palette import is_app_dark

        return QColor(token_color("border-subtle", dark=is_app_dark()))

    def _paint_section_right_divider(self, painter: QPainter, rect: QRect) -> None:
        """图标槽填充后重绘右缘竖线，避免盖住 QSS border-right。"""
        if rect.width() <= 0 or rect.height() <= 0:
            return
        painter.save()
        painter.setPen(QPen(self._header_vdiv_color(), 1.0))
        x = rect.right()
        # 避开底边 1px，避免与 border-bottom 交叠变粗
        y1 = rect.top()
        y2 = rect.bottom() - 1
        if y2 >= y1:
            painter.drawLine(x, y1, x, y2)
        painter.restore()

    def paintSection(self, painter: QPainter, rect, logicalIndex: int) -> None:
        if logicalIndex not in self._sortable_columns:
            super().paintSection(painter, rect, logicalIndex)
            return

        reserve = self.icon_reserve_right(logicalIndex)
        icon_rect = QRect(
            rect.right() - reserve + 1,
            rect.top(),
            max(0, reserve),
            rect.height(),
        )
        # 左区：完整 section（含文字）；右区再裁剪绘制同一 section 背景，避免半透明补色块
        painter.save()
        painter.setClipRect(rect.adjusted(0, 0, -reserve, 0))
        super().paintSection(painter, rect, logicalIndex)
        painter.restore()
        if icon_rect.width() > 0:
            painter.save()
            painter.setClipRect(icon_rect)
            super().paintSection(painter, rect, logicalIndex)
            painter.restore()

        self._paint_section_right_divider(painter, rect)
        self._paint_sort_glyph(painter, rect, logicalIndex)

    def _paint_sort_glyph(self, painter: QPainter, rect, logicalIndex: int) -> None:
        cx = rect.right() - self.ICON_RIGHT_MARGIN - self.ICON_SLOT_W * 0.5
        cy = rect.center().y() + 0.5

        is_active = (
            logicalIndex == self._active_column
            and self._active_order is not None
        )
        color = self._active_icon_color() if is_active else self._muted_icon_color()
        pen = QPen(color)
        pen.setWidthF(1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if is_active and self._active_order == SortStateManager.SORT_ASC:
            self._draw_chevron(painter, cx, cy, "up")
        elif is_active and self._active_order == SortStateManager.SORT_DESC:
            self._draw_chevron(painter, cx, cy, "down")
        else:
            self._draw_hint_chevrons(painter, cx, cy)

        painter.restore()

    def _draw_hint_chevrons(self, painter: QPainter, cx: float, cy: float) -> None:
        half_gap = (self.CHEVRON_H + self.HINT_GAP) * 0.5
        self._draw_chevron(painter, cx, cy - half_gap, "up")
        self._draw_chevron(painter, cx, cy + half_gap, "down")

    def _draw_chevron(self, painter: QPainter, cx: float, cy: float, direction: str) -> None:
        w = self.CHEVRON_W
        h = self.CHEVRON_H
        path = QPainterPath()
        if direction == "up":
            path.moveTo(cx - w * 0.5, cy + h * 0.35)
            path.lineTo(cx, cy - h * 0.65)
            path.lineTo(cx + w * 0.5, cy + h * 0.35)
        else:
            path.moveTo(cx - w * 0.5, cy - h * 0.35)
            path.lineTo(cx, cy + h * 0.65)
            path.lineTo(cx + w * 0.5, cy - h * 0.35)
        painter.drawPath(path)


def ensure_sort_indicator_header(table) -> SortIndicatorHeaderView:
    """将表格水平表头替换为带排序图标的 HeaderView（幂等）。"""
    header = table.horizontalHeader()
    if isinstance(header, SortIndicatorHeaderView):
        return header

    replacement = SortIndicatorHeaderView(Qt.Orientation.Horizontal, table)
    replacement.setDefaultAlignment(header.defaultAlignment())
    replacement.setHighlightSections(header.highlightSections())
    replacement.setMinimumSectionSize(header.minimumSectionSize())
    replacement.setStretchLastSection(header.stretchLastSection())
    replacement.setSectionsClickable(header.sectionsClickable())
    replacement.setSectionsMovable(header.sectionsMovable())
    replacement.setFont(header.font())
    for col in range(header.count()):
        replacement.resizeSection(col, header.sectionSize(col))
        replacement.setSectionResizeMode(col, header.sectionResizeMode(col))
    table.setHorizontalHeader(replacement)
    replacement.setVisible(True)
    replacement.updateGeometry()
    return replacement
