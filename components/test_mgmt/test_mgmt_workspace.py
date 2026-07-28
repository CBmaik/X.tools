"""测试管理工作区：空白左右容器 + 右侧窗口控制（与 Perf/MQTT 布局一致）。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSplitter, QVBoxLayout, QWidget

from components.common.app_page_chrome import build_app_page_header
from utils.style_manager import global_style_manager
from utils.theme_palette import main_splitter_stylesheet


class TestMgmtWorkspace(QWidget):
    """水平分割：左侧空白容器 + 右侧标题栏（含窗口控制）与空白内容区。"""

    def __init__(self, main_window, parent=None, left_width: int = 360):
        super().__init__(parent or main_window)
        self._main_window = main_window
        self._left_width = left_width

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setStyleSheet(main_splitter_stylesheet())

        self.left = QWidget(self.splitter)
        self.left.setObjectName("test_mgmt_left_container")
        self.left.setMinimumWidth(left_width)
        self.left.setStyleSheet(global_style_manager.get_style("window", "left_container"))
        left_layout = QVBoxLayout(self.left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)
        left_layout.addStretch(1)

        self.right = QWidget(self.splitter)
        self.right.setObjectName("test_mgmt_right_container")
        self.right.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        right_layout = QVBoxLayout(self.right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.header = build_app_page_header(
            self.right,
            title="测试管理",
            main_window=main_window,
            include_window_controls=True,
        )
        right_layout.addWidget(self.header)

        self.body = QWidget(self.right)
        self.body.setObjectName("TestMgmtBody")
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(18, 18, 18, 18)
        body_layout.setSpacing(0)
        placeholder = QLabel("测试管理（空白容器）", self.body)
        placeholder.setObjectName("TestMgmtPlaceholder")
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body_layout.addWidget(placeholder, 1)
        right_layout.addWidget(self.body, 1)

        self.splitter.addWidget(self.left)
        self.splitter.addWidget(self.right)
        self.splitter.setSizes([left_width, max(400, left_width * 2)])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        layout.addWidget(self.splitter)

        from utils.splitter_hover_filter import SplitterHandleHoverFilter

        self._hover_filter = SplitterHandleHoverFilter(self.splitter, vertical=False)

    def on_shown(self) -> None:
        mw = getattr(self, "_main_window", None)
        if mw is not None:
            try:
                from utils.theme_applier import catch_up_stale_theme

                catch_up_stale_theme(mw)
            except Exception:
                pass

    def apply_theme(self) -> None:
        from components.common.app_page_chrome import apply_workspace_page_chrome_theme
        from components.alm.http.alm_surface_styles import workspace_body_style
        from utils.theme_palette import text_muted

        sm = global_style_manager
        self.left.setStyleSheet(sm.get_style("window", "left_container"))
        self.right.setStyleSheet(sm.get_style("window", "right_container"))
        self.splitter.setStyleSheet(main_splitter_stylesheet())
        hover = getattr(self, "_hover_filter", None)
        if hover is not None and hasattr(hover, "refresh_theme"):
            hover.refresh_theme()
        apply_workspace_page_chrome_theme(self.right)
        self.body.setStyleSheet(workspace_body_style())
        placeholder = self.body.findChild(QLabel, "TestMgmtPlaceholder")
        if placeholder is not None:
            placeholder.setStyleSheet(
                f"color: {text_muted()}; font-size: 13px; background: transparent; border: none;"
            )

    def cleanup(self) -> None:
        pass
