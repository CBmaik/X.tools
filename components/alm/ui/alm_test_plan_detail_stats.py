from __future__ import annotations

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QMouseEvent, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from components.alm.ui.alm_test_plan_case_progress import (
    decode_test_plan_case_counts,
    encode_test_plan_case_counts,
    format_progress_segment_tooltip,
    hit_test_progress_segment,
    paint_test_plan_case_progress_bar,
)
from components.alm.http.alm_surface_styles import (
    alm_test_plan_detail_meta_emphasis_style,
    alm_test_plan_detail_meta_stat_style,
)
from components.alm.support.pointed_tooltip import hide_pointed_tooltip, show_pointed_tooltip_follow

_DETAIL_PROGRESS_BAR_WIDTH = 250
_META_ROW_SPACING = 8


class _TestPlanDetailProgressBar(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._progress_json = encode_test_plan_case_counts()
        self.setFixedSize(_DETAIL_PROGRESS_BAR_WIDTH, 20)
        self.setMouseTracking(True)
        self._tooltip_active = False

    def set_counts(self, counts: dict[str, int]) -> None:
        self._progress_json = encode_test_plan_case_counts(**counts)
        self.update()

    def _progress_row(self):
        return ("", "", "", "", "", "", "", "", "", "", "", "", "", "", self._progress_json)

    def _clear_tooltip(self) -> None:
        hide_pointed_tooltip()
        self._tooltip_active = False

    def _update_tooltip(self, local_x: int, global_pos: QPoint) -> None:
        segment = hit_test_progress_segment(
            self._progress_row(),
            local_x=local_x,
            cell_width=self.width(),
        )
        if segment is None:
            self._clear_tooltip()
            return
        counts = decode_test_plan_case_counts(self._progress_json)
        text = format_progress_segment_tooltip(segment, counts=counts)
        target = global_pos + QPoint(0, -10)
        show_pointed_tooltip_follow(text, anchor_widget=self, target_global=target)
        self._tooltip_active = True

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._update_tooltip(int(event.position().x()), event.globalPosition().toPoint())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._clear_tooltip()
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._clear_tooltip()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        _ = event
        painter = QPainter(self)
        paint_test_plan_case_progress_bar(painter, self.rect(), self._progress_row())
        painter.end()


class AlmTestPlanDetailStatsBar(QWidget):
    """测试计划详情页内联统计：通过率、已测进度、250px 彩色进度条。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmTestPlanDetailStatsBar")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_META_ROW_SPACING)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        self._pass_rate_label = QLabel("", self)
        self._pass_rate_label.setObjectName("AlmTestPlanDetailPassRate")
        self._pass_rate_label.setStyleSheet(alm_test_plan_detail_meta_emphasis_style())
        layout.addWidget(self._pass_rate_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._tested_label = QLabel("", self)
        self._tested_label.setObjectName("AlmTestPlanDetailTested")
        self._tested_label.setStyleSheet(alm_test_plan_detail_meta_stat_style())
        layout.addWidget(self._tested_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._progress_bar = _TestPlanDetailProgressBar(self)
        layout.addWidget(self._progress_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        self.hide()

    def apply_theme(self) -> None:
        self._pass_rate_label.setStyleSheet(alm_test_plan_detail_meta_emphasis_style())
        self._tested_label.setStyleSheet(alm_test_plan_detail_meta_stat_style())

    def clear_summary(self) -> None:
        self._pass_rate_label.clear()
        self._tested_label.clear()
        self._progress_bar.set_counts({})
        self.hide()

    def set_summary(self, counts: dict[str, int]) -> None:
        passed = max(0, int(counts.get("passed", 0)))
        failed = max(0, int(counts.get("failed", 0)))
        blocked = max(0, int(counts.get("blocked", 0)))
        skipped = max(0, int(counts.get("skipped", 0)))
        todo = max(0, int(counts.get("todo", 0)))
        tested = passed + failed + blocked + skipped
        total = tested + todo
        if total <= 0:
            self.clear_summary()
            return

        pass_rate = (passed / total * 100) if total else 0.0
        self._pass_rate_label.setText(f"通过 {pass_rate:.1f}%")
        self._tested_label.setText(f"已测 {tested}/{total}")
        self._progress_bar.set_counts(
            {
                "passed": passed,
                "failed": failed,
                "blocked": blocked,
                "skipped": skipped,
                "todo": todo,
            }
        )
        self.show()
