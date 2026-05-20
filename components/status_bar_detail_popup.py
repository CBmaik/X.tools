"""状态栏指标点击后展示与 toolTip 一致的富文本详情（Popup，点外部关闭）。"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPoint, Qt, QEvent
from PyQt6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget


_popup_widget: Optional["StatusBarDetailPopup"] = None
_popup_anchor: Optional[QWidget] = None


def close_status_bar_detail() -> None:
    global _popup_widget, _popup_anchor
    if _popup_widget is not None:
        w = _popup_widget
        _popup_widget = None
        _popup_anchor = None
        w.hide()
        w.deleteLater()


def toggle_status_bar_detail(anchor: QWidget) -> None:
    global _popup_widget, _popup_anchor
    if _popup_widget is not None and _popup_anchor is anchor and _popup_widget.isVisible():
        close_status_bar_detail()
        return

    if _popup_widget is not None:
        close_status_bar_detail()

    html = (anchor.toolTip() or "").strip()
    if not html:
        return

    pop = StatusBarDetailPopup(anchor, html)
    _popup_widget = pop
    _popup_anchor = anchor
    pop._position_near_anchor()
    pop.show()


class ClickableStatusLabel(QLabel):
    """状态栏可点击标签：左键切换详情弹层。"""

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            toggle_status_bar_detail(self)
            event.accept()
            return
        super().mousePressEvent(event)


class StatusBarDetailPopup(QWidget):
    def __init__(self, anchor: QWidget, html: str):
        super().__init__(None)
        self._anchor = anchor
        self.setWindowFlags(
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(0)

        label = QLabel(self)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setText(html)
        label.setWordWrap(True)
        label.setMaximumWidth(320)
        label.setOpenExternalLinks(False)
        label.setStyleSheet(
            "color: #e8e8e8; font-size: 11px; background: transparent;"
        )
        layout.addWidget(label)

        self.setObjectName("statusBarDetailPopupRoot")
        self.setStyleSheet(
            """
            #statusBarDetailPopupRoot {
                background-color: #2e3033;
                border: 1px solid #45484d;
                border-radius: 4px;
            }
            """
        )

    def _position_near_anchor(self) -> None:
        self.adjustSize()
        w, h = self.width(), self.height()
        top_left = self._anchor.mapToGlobal(QPoint(0, 0))
        screen = QApplication.screenAt(top_left)
        if screen is None:
            screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None

        x = top_left.x()
        y = top_left.y() - h - 4

        if geo is not None:
            if y < geo.top():
                y = top_left.y() + self._anchor.height() + 4
            x = max(geo.left() + 4, min(x, geo.right() - w - 4))
            y = max(geo.top() + 4, min(y, geo.bottom() - h - 4))

        self.move(QPoint(x, y))

    def hideEvent(self, event: QEvent) -> None:
        super().hideEvent(event)
        global _popup_widget, _popup_anchor
        if _popup_widget is self:
            _popup_widget = None
            _popup_anchor = None
            self.deleteLater()
