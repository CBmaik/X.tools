from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QLabel, QPushButton, QSizePolicy, QWidget

from components.alm.ui.cursor_helper import apply_pointer_cursor
from components.alm.http.alm_list_styles import ALM_TAB_BUTTON_STYLE, alm_tab_badge_style


class AlmTabButton(QWidget):
    """ALM 工作区 Tab：完整展示标签文本，右上角圆角角标可超出按钮区域。"""

    clicked = pyqtSignal(bool)

    _BADGE_SIZE = 16
    _BADGE_PAD_H = 6

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmTabButton")
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

        self._button = QPushButton(label, self)
        self._button.setObjectName("AlmTabButtonInner")
        self._button.setCheckable(True)
        apply_pointer_cursor(self._button)
        self._button.clicked.connect(self.clicked.emit)

        self._badge = QLabel(self)
        self._badge.setObjectName("AlmTabBadge")
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._badge.hide()

        self._badge_count: int | None = None
        self._badge_extent = QSize(0, 0)
        self._button_style = ALM_TAB_BUTTON_STYLE
        self._apply_button_style()
        self._layout_children()

    def setStyleSheet(self, style: str) -> None:  # noqa: N802 — Qt API
        self._button_style = style
        self._apply_button_style()
        self._layout_children()
        self.updateGeometry()

    def refresh_badge_theme(self) -> None:
        if self._badge_count is not None:
            self._badge.setStyleSheet(self._badge_stylesheet())

    def setText(self, text: str) -> None:  # noqa: N802
        self._button.setText(text)

    def text(self) -> str:
        return self._button.text()

    def setCheckable(self, checkable: bool) -> None:
        self._button.setCheckable(checkable)

    def setChecked(self, checked: bool) -> None:
        self._button.setChecked(checked)

    def isChecked(self) -> bool:
        return self._button.isChecked()

    def set_badge_count(self, count: int | None) -> None:
        self._badge_count = count
        if count is None:
            self._badge.hide()
            self._badge_extent = QSize(0, 0)
        else:
            self._badge.setText(self._format_count(count))
            self._layout_badge_geometry()
            self._badge.setStyleSheet(self._badge_stylesheet())
            self._badge.show()
            self._badge.raise_()
        self._layout_children()
        self.updateGeometry()

    def sizeHint(self):
        btn_hint = self._button.sizeHint()
        if self._badge_count is None:
            return btn_hint
        ext = self._badge_extent
        return QSize(btn_hint.width() + ext.width(), btn_hint.height() + ext.height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layout_children()

    @staticmethod
    def _format_count(count: int) -> str:
        return str(max(0, int(count)))

    def _badge_font_size(self) -> int:
        digits = len(self._badge.text())
        if digits >= 6:
            return 8
        if digits >= 4:
            return 9
        return 10

    def _badge_pad_horizontal(self) -> int:
        digits = len(self._badge.text())
        if digits >= 6:
            return 7
        if digits >= 4:
            return 6
        return self._BADGE_PAD_H

    def _badge_stylesheet(self) -> str:
        return alm_tab_badge_style(
            diameter=self._BADGE_SIZE,
            font_size=self._badge_font_size(),
        )

    def _apply_button_style(self) -> None:
        self._button.setStyleSheet(self._button_style)

    def _layout_badge_geometry(self) -> None:
        text = self._badge.text()
        font = self._badge.font()
        font.setPointSize(self._badge_font_size())
        self._badge.setFont(font)
        metrics = QFontMetrics(font)
        text_w = metrics.horizontalAdvance(text)
        height = self._BADGE_SIZE
        pad = self._badge_pad_horizontal()
        width = height if len(text) <= 1 else max(height, text_w + pad)
        self._badge.setFixedSize(width, height)
        half_w = width // 2 + 1
        half_h = height // 2 + 1
        self._badge_extent = QSize(half_w, half_h)

    def _layout_children(self) -> None:
        btn_hint = self._button.sizeHint()
        top_pad = self._badge_extent.height() if self._badge_count is not None else 0
        self._button.setGeometry(0, top_pad, btn_hint.width(), btn_hint.height())
        self._reposition_badge()

    def _reposition_badge(self) -> None:
        if not self._badge.isVisible():
            return
        btn = self._button.geometry()
        badge_w = self._badge.width()
        badge_h = self._badge.height()
        x = btn.right() - badge_w // 2
        y = btn.top() - badge_h // 2
        self._badge.move(x, y)
