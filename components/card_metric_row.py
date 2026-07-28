"""Quiet metric row for device cards: accent dot + muted label + value."""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

_DOT_SIZE = 5
_ROW_H = 18
_GAP_DOT = 6
_GAP_TEXT = 4
# 数字列预留宽度（覆盖常见三位数，避免列对齐抖动）
_VALUE_MIN_DIGITS = "999"


class _AccentDot(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = QColor("#0D9488")
        self.setFixedSize(_DOT_SIZE, _DOT_SIZE)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_color(self, color: QColor) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(0, 0, _DOT_SIZE, _DOT_SIZE)


class CardMetricRow(QWidget):
    """Right-aligned quiet metric: ● label  value（按内容定宽，避免中文被裁切）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CardMetricRow")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # Fixed：宽度由内容锁定，布局不得压缩导致中文裁切
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(_ROW_H)

        self._dot = _AccentDot(self)
        self._label = QLabel(self)
        self._value = QLabel(self)
        self._label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self._value.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        self._label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._value.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._label.setTextFormat(Qt.TextFormat.PlainText)
        self._value.setTextFormat(Qt.TextFormat.PlainText)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        # 无左侧 stretch：宽度=内容宽，由父级 AlignRight 右对齐，避免被挤扁裁字
        layout.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addSpacing(_GAP_DOT)
        layout.addWidget(self._label, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addSpacing(_GAP_TEXT)
        layout.addWidget(self._value, 0, Qt.AlignmentFlag.AlignVCenter)

        self.setStyleSheet("background: transparent; border: none;")
        self._label.setStyleSheet("background: transparent; border: none;")
        self._value.setStyleSheet("background: transparent; border: none;")
        self._apply_default_fonts()

    def _apply_default_fonts(self) -> None:
        label_font = QFont(self.font())
        label_font.setPixelSize(10)
        label_font.setWeight(QFont.Weight.Normal)
        self._label.setFont(label_font)
        value_font = QFont(self.font())
        value_font.setPixelSize(11)
        value_font.setWeight(QFont.Weight.DemiBold)
        self._value.setFont(value_font)

    def _has_value(self) -> bool:
        # 用 isHidden 而非 isVisible：父级未 show 时 isVisible 恒为 False，会漏算数字列宽度
        return (not self._value.isHidden()) and bool(self._value.text())

    def _content_width(self) -> int:
        label_fm = QFontMetrics(self._label.font())
        value_fm = QFontMetrics(self._value.font())
        label_text = self._label.text() or ""
        # 额外 1px，避免部分中文字体 advance 偏紧导致裁切
        label_w = max(
            label_fm.horizontalAdvance(label_text) + 1,
            label_fm.boundingRect(label_text).width(),
        )
        w = _DOT_SIZE + _GAP_DOT + label_w
        if self._has_value():
            value_w = max(
                value_fm.horizontalAdvance(self._value.text()),
                value_fm.horizontalAdvance(_VALUE_MIN_DIGITS),
            )
            w += _GAP_TEXT + value_w
        return max(32, w)

    def _sync_widths(self) -> None:
        label_fm = QFontMetrics(self._label.font())
        value_fm = QFontMetrics(self._value.font())
        label_text = self._label.text() or ""
        label_w = max(
            label_fm.horizontalAdvance(label_text) + 1,
            label_fm.boundingRect(label_text).width(),
        )
        self._label.setFixedWidth(max(1, label_w))
        if self._has_value():
            value_w = max(
                value_fm.horizontalAdvance(self._value.text()),
                value_fm.horizontalAdvance(_VALUE_MIN_DIGITS),
            )
            self._value.setFixedWidth(max(1, value_w))
        total = self._content_width()
        # Fixed 宽度：布局不可再压缩，彻底避免裁切
        self.setFixedWidth(total)
        self.updateGeometry()

    def set_metric(self, label: str, value: int | str | None = None) -> None:
        self._label.setText(str(label or ""))
        if value is None or value == "":
            self._value.clear()
            self._value.hide()
        else:
            self._value.setText(str(value))
            self._value.show()
        self._sync_widths()

    def set_palette(self, *, accent: QColor, label_fg: QColor, value_fg: QColor) -> None:
        self._dot.set_color(accent)
        self._apply_default_fonts()
        self._label.setStyleSheet(
            f"background: transparent; border: none; color: {label_fg.name()}; font-size: 10px;"
        )
        vf = value_fg
        if vf.alpha() < 255:
            color_css = f"rgba({vf.red()}, {vf.green()}, {vf.blue()}, {vf.alpha() / 255:.2f})"
        else:
            color_css = vf.name()
        self._value.setStyleSheet(
            f"background: transparent; border: none; color: {color_css}; "
            f"font-size: 11px; font-weight: 600;"
        )
        self._sync_widths()

    def sizeHint(self) -> QSize:
        return QSize(self._content_width(), _ROW_H)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()
