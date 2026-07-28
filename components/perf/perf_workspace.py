"""Page-performance workspace: left controls + right report (MQTT-like splitter)."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QSplitter, QVBoxLayout, QWidget

from components.perf.perf_control_panel import PerfControlPanel
from components.perf.perf_report_view import PerfReportView
from components.window_controls import WindowControls
from utils.style_manager import global_style_manager
from utils.theme_palette import main_splitter_stylesheet


class PerfWorkspace(QWidget):
    """Horizontal splitter mirroring MQTT left/right container layout."""

    def __init__(self, main_window, parent=None, left_width: int = 540):
        super().__init__(parent or main_window)
        self._main_window = main_window
        self._left_width = left_width

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setStyleSheet(main_splitter_stylesheet())

        self.left = QWidget(self.splitter)
        self.left.setObjectName("perf_left_container")
        self.left.setMinimumWidth(left_width)
        self.left.setStyleSheet(global_style_manager.get_style("window", "left_container"))
        left_layout = QVBoxLayout(self.left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        self.control = PerfControlPanel(main_window, self.left)
        left_layout.addWidget(self.control)

        self.right = QWidget(self.splitter)
        self.right.setObjectName("perf_right_container")
        self.right.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        right_layout = QVBoxLayout(self.right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # 与 MQTT 右侧一致：顶栏右侧放窗口控制（收起 / 最小化 / 最大化 / 关闭）
        self.top_container = QWidget(self.right)
        self.top_container.setObjectName("perf_right_top")
        self.top_container.setStyleSheet(
            global_style_manager.get_style("tab", "top_container")
        )
        top_layout = QHBoxLayout(self.top_container)
        from utils.left_container.layout_constants import LEFT_TOP_BAR_MARGIN_TOP

        m = int(LEFT_TOP_BAR_MARGIN_TOP)
        top_layout.setContentsMargins(m, m, m, m)
        top_layout.setSpacing(0)
        top_layout.addStretch(1)
        self.window_controls = WindowControls(self, main_window=main_window)
        top_layout.addWidget(self.window_controls, 0, Qt.AlignmentFlag.AlignRight)
        right_layout.addWidget(self.top_container)

        self.report = PerfReportView(self.right)
        right_layout.addWidget(self.report, 1)

        self.splitter.addWidget(self.left)
        self.splitter.addWidget(self.right)
        self.splitter.setSizes([left_width, max(400, left_width * 2)])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        layout.addWidget(self.splitter)

        self.control.job_started.connect(lambda: self.report.show_running("测试进行中…"))
        self.control.job_progress.connect(self.report.set_running_status)
        self.control.job_failed.connect(self.report.show_error)
        self.control.report_ready.connect(self.report.show_summary)

        from utils.splitter_hover_filter import SplitterHandleHoverFilter

        self._hover_filter = SplitterHandleHoverFilter(self.splitter, vertical=False)

    def refresh_install_state(self) -> None:
        self.control.refresh_install_state()

    def on_shown(self) -> None:
        """侧栏切到 Perf 时补刷 stale 主题。"""
        mw = getattr(self, "_main_window", None)
        if mw is not None:
            try:
                from utils.theme_applier import catch_up_stale_theme

                catch_up_stale_theme(mw)
            except Exception:
                pass

    def apply_theme(self) -> None:
        sm = global_style_manager
        self.left.setStyleSheet(sm.get_style("window", "left_container"))
        self.right.setStyleSheet(sm.get_style("window", "right_container"))
        self.top_container.setStyleSheet(sm.get_style("tab", "top_container"))
        self.splitter.setStyleSheet(main_splitter_stylesheet())
        hover = getattr(self, "_hover_filter", None)
        if hover is not None and hasattr(hover, "refresh_theme"):
            hover.refresh_theme()
        self.control.apply_theme()
        self.report.apply_theme()
        controls = getattr(self, "window_controls", None)
        if controls is not None and hasattr(controls, "apply_theme"):
            controls.apply_theme()

    def cleanup(self) -> None:
        try:
            self.control.cleanup()
        except Exception:
            pass
