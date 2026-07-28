from __future__ import annotations

from PyQt6.QtCore import QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QBrush, QColor, QFontMetrics, QLinearGradient, QPainter, QPen, QPainterPath
from PyQt6.QtWidgets import QCheckBox, QSizePolicy

from utils.qt_font_utils import ensure_positive_point_size
from components.alm.theme_bridge.component_styles import todo_popup_is_dark
from components.alm.theme_bridge import global_theme_manager


class FilterCheckBox(QCheckBox):
    """自绘圆角复选框：细描边、Teal 填充、抗锯齿勾选。"""

    INDICATOR_SIZE = 16
    TEXT_GAP = 8
    PADDING_RIGHT = 4
    MIN_HEIGHT = 24

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._indicator_hover = False
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.apply_theme()

    @classmethod
    def _colors_for_theme(cls, *, contrast_popup: bool = False) -> dict[str, QColor]:
        dark = todo_popup_is_dark() if contrast_popup else global_theme_manager.is_dark
        if dark:
            return {
                "text": QColor(232, 234, 237),
                "text_disabled": QColor(232, 234, 237, 120),
                "border": QColor(255, 255, 255, 72),
                "border_hover": QColor(255, 255, 255, 118),
                "fill": QColor(255, 255, 255, 12),
                "fill_hover": QColor(255, 255, 255, 22),
                "check_top": QColor(20, 184, 166),
                "check_bottom": QColor(13, 148, 136),
            }
        # 浅色底（含待办弹窗反色浅底）：描边需足够对比，避免白底+白描边看不见
        if contrast_popup:
            return {
                "text": QColor(26, 29, 33),
                "text_disabled": QColor(102, 112, 133, 160),
                "border": QColor(148, 163, 184),
                "border_hover": QColor(100, 116, 139),
                "fill": QColor(255, 255, 255),
                "fill_hover": QColor(241, 245, 249),
                "check_top": QColor(13, 148, 136),
                "check_bottom": QColor(15, 118, 110),
            }
        return {
            "text": QColor(26, 29, 33),
            "text_disabled": QColor(102, 112, 133, 160),
            "border": QColor(208, 213, 221),
            "border_hover": QColor(152, 162, 179),
            "fill": QColor(255, 255, 255),
            "fill_hover": QColor(242, 244, 247),
            "check_top": QColor(13, 148, 136),
            "check_bottom": QColor(15, 118, 110),
        }

    def apply_theme(self, *, contrast_popup: bool = False) -> None:
        colors = self._colors_for_theme(contrast_popup=contrast_popup)
        self._COLOR_TEXT = colors["text"]
        self._COLOR_BORDER = colors["border"]
        self._COLOR_BORDER_HOVER = colors["border_hover"]
        self._COLOR_FILL = colors["fill"]
        self._COLOR_FILL_HOVER = colors["fill_hover"]
        self._COLOR_CHECK_TOP = colors["check_top"]
        self._COLOR_CHECK_BOTTOM = colors["check_bottom"]
        self._COLOR_TEXT_DISABLED = colors["text_disabled"]
        self.setStyleSheet(
            f"""
            QCheckBox {{
                spacing: 8px;
                color: {colors['text'].name(QColor.NameFormat.HexArgb)};
                font-size: 13px;
                background: transparent;
                border: none;
                padding: 0;
            }}
            QCheckBox::indicator {{
                width: 0px;
                height: 0px;
                border: none;
                background: transparent;
            }}
            """
        )
        self.setFont(ensure_positive_point_size(self.font(), default_pt=13))
        self.update()

    def _indicator_rect(self) -> QRect:
        size = self.INDICATOR_SIZE
        top = max(0, (self.height() - size) // 2)
        return QRect(0, top, size, size)

    def _text_rect(self, indicator: QRect) -> QRect:
        left = indicator.right() + self.TEXT_GAP + 1
        right = max(left + 1, self.width() - self.PADDING_RIGHT)
        return QRect(left, 0, right - left, self.height())

    def _content_width(self) -> int:
        metrics = QFontMetrics(self.font())
        text_width = metrics.horizontalAdvance(self.text())
        return self.INDICATOR_SIZE + self.TEXT_GAP + text_width + self.PADDING_RIGHT

    def sizeHint(self) -> QSize:
        metrics = QFontMetrics(self.font())
        return QSize(
            self._content_width(),
            max(self.MIN_HEIGHT, metrics.height() + 6),
        )

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def enterEvent(self, event) -> None:
        self._indicator_hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._indicator_hover = False
        self.update()
        super().leaveEvent(event)

    def hitButton(self, pos) -> bool:
        hit = self._indicator_rect().adjusted(-6, -6, 6, 6)
        return hit.contains(pos)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        indicator = self._indicator_rect()
        checked = self.isChecked()
        hover = self._indicator_hover and self.isEnabled()

        self._paint_indicator(painter, indicator, checked=checked, hover=hover)

        text_color = self._COLOR_TEXT if self.isEnabled() else self._COLOR_TEXT_DISABLED
        painter.setPen(text_color)
        painter.setFont(ensure_positive_point_size(self.font(), default_pt=13))
        painter.drawText(
            self._text_rect(indicator),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.text(),
        )

    def _paint_indicator(
        self,
        painter: QPainter,
        rect: QRect,
        *,
        checked: bool,
        hover: bool,
    ) -> None:
        box = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = 4.0

        if checked:
            gradient = QLinearGradient(box.topLeft(), box.bottomLeft())
            gradient.setColorAt(0.0, self._COLOR_CHECK_TOP)
            gradient.setColorAt(1.0, self._COLOR_CHECK_BOTTOM)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(gradient))
            painter.drawRoundedRect(box, radius, radius)
            self._paint_checkmark(painter, box)
            return

        border = self._COLOR_BORDER_HOVER if hover else self._COLOR_BORDER
        fill = self._COLOR_FILL_HOVER if hover else self._COLOR_FILL
        painter.setPen(QPen(border, 1.2))
        painter.setBrush(QBrush(fill))
        painter.drawRoundedRect(box, radius, radius)

    def _paint_checkmark(self, painter: QPainter, box: QRectF) -> None:
        pen = QPen(QColor(255, 255, 255), 1.65)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        path = QPainterPath()
        path.moveTo(box.left() + box.width() * 0.20, box.top() + box.height() * 0.54)
        path.lineTo(box.left() + box.width() * 0.40, box.top() + box.height() * 0.74)
        path.lineTo(box.left() + box.width() * 0.80, box.top() + box.height() * 0.28)
        painter.drawPath(path)
