"""ALM 迭代时间节点弹窗。"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from components.alm.ui.alm_iteration_timeline import AlmIterationTimelineView
from components.dialogs.base_dialog import ModalDialog
from components.alm.http.alm_surface_styles import alm_timeline_popup_style
from components.alm.theme_bridge import global_theme_manager


class AlmTimelinePopup(ModalDialog):
    current_popup: Optional["AlmTimelinePopup"] = None

    _HOST_MARGIN = 28
    _PREFERRED_WIDTH = 820
    _HOST_SIZE_RATIO = 0.86
    _ABSOLUTE_MIN_WIDTH = 720
    _ABSOLUTE_MIN_HEIGHT = 380
    OVERLAY_OPACITY = 0.38

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmTimelinePopup")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.close_on_overlay_click = True
        self.close_on_esc = True
        self._timeline_view: AlmIterationTimelineView | None = None
        self._build_ui()
        self.apply_theme()
        global_theme_manager.theme_changed.connect(self.apply_theme)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(8)

        header = QWidget(self)
        header.setObjectName("AlmTimelinePopupHeader")
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(0, 0, 0, 6)
        header_row.setSpacing(8)

        title = QLabel("迭代时间节点图", header)
        title.setObjectName("AlmTimelinePopupTitle")
        header_row.addWidget(title)
        header_row.addStretch(1)

        close_btn = QPushButton("×", header)
        close_btn.setObjectName("AlmTimelinePopupClose")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.reject)
        header_row.addWidget(close_btn)
        layout.addWidget(header)

        self._timeline_view = AlmIterationTimelineView(self)
        layout.addWidget(self._timeline_view)

        legend = QLabel(
            "默认聚焦当前节点 · 非当前时段可左右拖动或滚轮浏览 · 点击背景关闭",
            self,
        )
        legend.setObjectName("AlmTimelinePopupLegend")
        legend.setWordWrap(True)
        layout.addWidget(legend)

    def apply_theme(self) -> None:
        self.setStyleSheet(alm_timeline_popup_style())
        if self._timeline_view is not None:
            self._timeline_view.refresh()

    def center_in_parent(self) -> None:
        self._fit_to_host_window()

    @classmethod
    def _popup_chrome_height(cls) -> int:
        return 12 + 10 + 30 + 8 + 24 + 6

    def _resolve_host_window(self) -> QWidget | None:
        parent = self.parentWidget()
        if parent is not None:
            return parent.window()
        active = QApplication.activeWindow()
        if active is not None and active.isWindow():
            return active
        return None

    def _fit_to_host_window(self) -> None:
        host = self._resolve_host_window()
        margin = self._HOST_MARGIN
        content_h = AlmIterationTimelineView.preferred_height()
        chrome_h = self._popup_chrome_height()
        target_h = content_h + chrome_h
        if host is None:
            self.setMinimumSize(self._ABSOLUTE_MIN_WIDTH, self._ABSOLUTE_MIN_HEIGHT)
            self.resize(min(self._PREFERRED_WIDTH, 960), max(self._ABSOLUTE_MIN_HEIGHT, target_h))
            self.center_on_screen()
            return

        host_geo = host.frameGeometry()
        max_w = max(640, host_geo.width() - margin * 2)
        max_h = max(360, host_geo.height() - margin * 2)
        self.setMaximumSize(max_w, max_h)
        min_w = min(self._ABSOLUTE_MIN_WIDTH, max_w)
        min_h = min(self._ABSOLUTE_MIN_HEIGHT, max_h)
        self.setMinimumSize(min_w, min_h)
        target_w = min(self._PREFERRED_WIDTH, int(max_w * self._HOST_SIZE_RATIO))
        target_h = min(max_h, max(min_h, target_h))
        self.resize(max(min_w, target_w), target_h)
        cx = host_geo.x() + (host_geo.width() - self.width()) // 2
        cy = host_geo.y() + (host_geo.height() - self.height()) // 2
        cx = max(host_geo.x() + margin, min(cx, host_geo.x() + host_geo.width() - self.width() - margin))
        cy = max(host_geo.y() + margin, min(cy, host_geo.y() + host_geo.height() - self.height() - margin))
        self.move(cx, cy)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._timeline_view is not None:
            self._timeline_view.refresh()
        self._fit_to_host_window()

    def _finalize_close(self) -> None:
        super()._finalize_close()
        try:
            global_theme_manager.theme_changed.disconnect(self.apply_theme)
        except TypeError:
            pass
        if AlmTimelinePopup.current_popup is self:
            AlmTimelinePopup.current_popup = None
        self.deleteLater()

    @classmethod
    def toggle(cls, anchor: QWidget) -> None:
        host = anchor.window()
        if cls.current_popup is not None and cls.current_popup.isVisible():
            cls.current_popup.reject()
            return
        if cls.current_popup is not None:
            cls.current_popup.reject()
        cls.current_popup = cls(host)
        cls.current_popup.show()
        cls.current_popup.raise_()
        cls.current_popup.activateWindow()
