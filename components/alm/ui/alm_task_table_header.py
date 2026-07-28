from __future__ import annotations

from PyQt6.QtCore import QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QMouseEvent, QPainter
from PyQt6.QtWidgets import QHeaderView

from components.alm.ui.icon_paint_utils import paint_settings_gear_icon
from components.alm.support.color_utils import qcolor_from_css


class AlmTaskTableHeader(QHeaderView):
    """ALM 表头：列设置齿轮绘制在最后一列内部右侧。"""

    SETTINGS_BTN_WIDTH = 36
    SETTINGS_RIGHT_PAD = 6
    SETTINGS_TEXT_RESERVE = 42

    settings_clicked = pyqtSignal()

    def __init__(self, orientation: Qt.Orientation, parent=None) -> None:
        super().__init__(orientation, parent)
        self._settings_hovered = False
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def _last_visible_section(self) -> int:
        for section in range(self.count() - 1, -1, -1):
            if not self.isSectionHidden(section):
                return section
        return -1

    def _section_viewport_rect(self, section: int) -> QRect:
        if section < 0:
            return QRect()
        return QRect(
            self.sectionViewportPosition(section),
            0,
            self.sectionSize(section),
            self.viewport().height(),
        )

    def _settings_rect_in(self, section_rect: QRect) -> QRect:
        if not section_rect.isValid() or section_rect.width() < self.SETTINGS_BTN_WIDTH + 12:
            return QRect()
        return QRect(
            section_rect.right() - self.SETTINGS_BTN_WIDTH - self.SETTINGS_RIGHT_PAD + 1,
            section_rect.top(),
            self.SETTINGS_BTN_WIDTH,
            section_rect.height(),
        )

    def settings_rect(self) -> QRect:
        """齿轮按钮区域：最后一列内部的右侧。"""
        section = self._last_visible_section()
        return self._settings_rect_in(self._section_viewport_rect(section))

    def _header_tokens(self):
        from components.alm.theme_bridge import global_theme_manager

        return global_theme_manager.tokens

    def _settings_icon_color(self, *, hovered: bool) -> str:
        tokens = self._header_tokens()
        if hovered:
            return tokens.alm_table_header_settings_icon_hover
        return tokens.alm_table_header_settings_icon

    def _settings_hover_bg(self) -> QColor:
        from components.alm.theme_bridge import global_theme_manager

        if global_theme_manager.is_dark:
            return QColor(255, 255, 255, 40)
        return qcolor_from_css(self._header_tokens().accent_soft)

    def _paint_settings_button(self, painter: QPainter, rect: QRect) -> None:
        if rect.width() < 18 or rect.height() < 18:
            return
        if self._settings_hovered:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            hover_rect = rect.adjusted(0, 3, 0, -3)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._settings_hover_bg())
            painter.drawRoundedRect(hover_rect, 5, 5)
        color = self._settings_icon_color(hovered=self._settings_hovered)
        paint_settings_gear_icon(
            painter,
            rect,
            color,
            hovered=self._settings_hovered,
            pad_ratio=0.14,
        )

    def _section_label(self, logical_index: int) -> str:
        model = self.model()
        if model is None:
            return ""
        value = model.headerData(logical_index, self.orientation(), Qt.ItemDataRole.DisplayRole)
        return str(value or "").strip()

    def paintSection(self, painter: QPainter, rect: QRect, logical_index: int) -> None:  # noqa: N802
        if not rect.isValid():
            return

        tokens = self._header_tokens()
        header_bg = qcolor_from_css(tokens.alm_table_header_bg)
        header_bottom = qcolor_from_css(tokens.alm_table_header_border)
        section_divider = qcolor_from_css(tokens.alm_table_border)
        text_color = qcolor_from_css(tokens.alm_table_header_text)

        painter.fillRect(rect, header_bg)
        painter.setPen(header_bottom)
        painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())

        last_section = self._last_visible_section()
        if logical_index != last_section:
            painter.setPen(section_divider)
            painter.drawLine(rect.right(), rect.top(), rect.right(), rect.bottom())

        text = self._section_label(logical_index)
        right_pad = self.SETTINGS_TEXT_RESERVE if logical_index == last_section else 10
        text_rect = rect.adjusted(10, 0, -right_pad, 0)
        if text and text_rect.width() > 8:
            painter.save()
            painter.setPen(text_color)
            elided = painter.fontMetrics().elidedText(
                text,
                Qt.TextElideMode.ElideRight,
                max(0, text_rect.width()),
            )
            painter.drawText(
                text_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                elided,
            )
            painter.restore()

        if logical_index == last_section:
            self._paint_settings_button(painter, self._settings_rect_in(rect))

    def paintEvent(self, event) -> None:  # noqa: N802
        tokens = self._header_tokens()
        painter = QPainter(self.viewport())
        painter.fillRect(self.viewport().rect(), qcolor_from_css(tokens.alm_table_header_bg))
        painter.end()
        super().paintEvent(event)

    def apply_theme(self) -> None:
        from PyQt6.QtGui import QPalette
        from components.alm.support.color_utils import qss_color

        tokens = self._header_tokens()
        header_bg = qcolor_from_css(tokens.alm_table_header_bg)
        bg = qss_color(tokens.alm_table_header_bg)
        if header_bg.isValid():
            palette = self.palette()
            palette.setColor(QPalette.ColorRole.Base, header_bg)
            palette.setColor(QPalette.ColorRole.Window, header_bg)
            self.setPalette(palette)
            self.viewport().setPalette(palette)
            self.setAutoFillBackground(True)
            self.viewport().setAutoFillBackground(True)
        self.setStyleSheet(
            f"QHeaderView {{ background-color: {bg}; border: none; }}"
        )
        self.viewport().setStyleSheet(f"background-color: {bg}; border: none;")
        self.viewport().update()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        gear_rect = self.settings_rect()
        hovered = gear_rect.isValid() and gear_rect.contains(event.pos())
        if hovered != self._settings_hovered:
            self._settings_hovered = hovered
            self.viewport().update()
            self.setCursor(
                Qt.CursorShape.PointingHandCursor if hovered else Qt.CursorShape.ArrowCursor
            )
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._settings_hovered:
            self._settings_hovered = False
            self.viewport().update()
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        gear_rect = self.settings_rect()
        if (
            event.button() == Qt.MouseButton.LeftButton
            and gear_rect.isValid()
            and gear_rect.contains(event.pos())
        ):
            self.settings_clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)
