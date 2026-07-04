"""状态栏指标点击后展示与 toolTip 一致的富文本详情（Popup，点外部关闭）。"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QHideEvent
from PyQt6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from utils.theme_palette import is_app_dark, text_primary


def _popup_surface_stylesheet() -> str:
    from utils.glass_styles import glass_border, glass_fill, glass_highlight_border

    dark = is_app_dark()
    bg = glass_fill(strong=True, dark=dark)
    border = glass_border(strong=False, dark=dark)
    top = glass_highlight_border(dark=dark)
    return f"""
    #statusBarDetailPopupRoot {{
        background: {bg};
        border: 1px solid {border};
        border-top: 1px solid {top};
        border-radius: 10px;
    }}
    """


def refresh_status_bar_detail_theme() -> None:
    """主题切换时刷新仍打开的状态栏详情弹层。"""
    if _popup_widget is not None and _popup_widget.isVisible():
        _popup_widget.apply_theme()


_popup_widget: Optional["StatusBarDetailPopup"] = None
_popup_anchor: Optional[QWidget] = None
_STATUS_DETAIL_ATTR = "_status_detail_html"


def set_status_bar_detail(widget: QWidget, html: str) -> None:
    """保存点击详情 HTML，且不触发悬停 toolTip。"""
    setattr(widget, _STATUS_DETAIL_ATTR, html or "")
    widget.setToolTip("")


def status_bar_detail_html(widget: QWidget) -> str:
    return (getattr(widget, _STATUS_DETAIL_ATTR, "") or "").strip()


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

    html = status_bar_detail_html(anchor)
    if not html:
        return

    pop = StatusBarDetailPopup(anchor, html)
    _popup_widget = pop
    _popup_anchor = anchor
    pop._position_near_anchor()
    pop.show()


class ClickableStatusLabel(QLabel):
    """状态栏可点击标签：左键切换详情弹层（无悬停 toolTip）。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._status_detail_html = ""
        self.setToolTip("")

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
        label.setObjectName("StatusBarDetailLabel")
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setText(html)
        label.setWordWrap(True)
        label.setMaximumWidth(320)
        label.setOpenExternalLinks(False)
        self._detail_label = label
        self._apply_label_style()
        layout.addWidget(label)

        self.setObjectName("statusBarDetailPopupRoot")
        self._apply_surface_style()

    def _apply_label_style(self) -> None:
        if getattr(self, "_detail_label", None) is not None:
            self._detail_label.setStyleSheet(
                f"color: {text_primary()}; font-size: 11px; background: transparent;"
            )

    def _apply_surface_style(self) -> None:
        self.setStyleSheet(_popup_surface_stylesheet())

    def apply_theme(self) -> None:
        self._apply_surface_style()
        self._apply_label_style()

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

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        global _popup_widget, _popup_anchor
        if _popup_widget is self:
            _popup_widget = None
            _popup_anchor = None
            self.deleteLater()
