from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QChildEvent, QEvent, Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from components.common.cursor_helper import apply_pointer_cursor
from components.http.alm_list_styles import (
    ALM_MEMBER_CARD_EMPTY_STYLE,
    ALM_MEMBER_CARD_STYLE,
    ALM_MEMBER_CARD_STYLE_FOCUSED,
    member_metric_count_stylesheet,
    member_metric_empty_stylesheet,
    member_metric_label_stylesheet,
)

__all__ = [
    "ALM_MEMBER_CARD_EMPTY_STYLE",
    "ALM_MEMBER_CARD_STYLE",
    "ALM_MEMBER_CARD_STYLE_FOCUSED",
    "AlmMemberCard",
    "AlmMemberCardMetrics",
    "member_card_metric_items",
]

_MEMBER_METRIC_FIELDS: tuple[tuple[str, str], ...] = (
    ("task_count", "任务"),
    ("defect_count", "缺陷"),
    ("test_plan_exec_count", "执行"),
    ("test_case_count", "用例"),
)


def member_card_metric_items(record: dict[str, Any]) -> list[tuple[int, str]]:
    items: list[tuple[int, str]] = []
    for field, label in _MEMBER_METRIC_FIELDS:
        count = int(record.get(field, 0) or 0)
        if count:
            items.append((count, label))
    return items


class AlmMemberCardMetrics(QWidget):
    """成员卡片底部指标行：数字突出、标签弱化，便于快速扫读。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmMemberCardMetrics")
        self.setAutoFillBackground(False)
        self._focused = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._empty_label = QLabel("暂无数据")
        self._empty_label.setObjectName("AlmMemberMetricEmpty")
        root.addWidget(self._empty_label)

        self._metric_host = QWidget(self)
        self._metric_host.setObjectName("AlmMemberMetricHost")
        metric_layout = QHBoxLayout(self._metric_host)
        metric_layout.setContentsMargins(0, 0, 0, 0)
        metric_layout.setSpacing(10)
        self._metric_groups: list[tuple[QLabel, QLabel]] = []
        for _field, label_text in _MEMBER_METRIC_FIELDS:
            group = QWidget(self._metric_host)
            group.setObjectName("AlmMemberMetricGroup")
            group_layout = QHBoxLayout(group)
            group_layout.setContentsMargins(0, 0, 0, 0)
            group_layout.setSpacing(2)
            count_label = QLabel("0")
            count_label.setObjectName("AlmMemberMetricCount")
            label_label = QLabel(label_text)
            label_label.setObjectName("AlmMemberMetricLabel")
            group_layout.addWidget(count_label)
            group_layout.addWidget(label_label)
            metric_layout.addWidget(group)
            self._metric_groups.append((count_label, label_label))
        metric_layout.addStretch(1)
        root.addWidget(self._metric_host, 1)
        self._metric_host.hide()
        self._apply_theme()

    def set_record(self, record: dict[str, Any], *, focused: bool = False) -> None:
        self._focused = focused
        visible_count = 0
        for index, (field, label_text) in enumerate(_MEMBER_METRIC_FIELDS):
            count = int(record.get(field, 0) or 0)
            count_label, label_label = self._metric_groups[index]
            group = count_label.parentWidget()
            if count:
                count_label.setText(str(count))
                label_label.setText(label_text)
                if group is not None:
                    group.show()
                visible_count += 1
            elif group is not None:
                group.hide()

        if visible_count == 0:
            self._metric_host.hide()
            self._empty_label.show()
        else:
            self._empty_label.hide()
            self._metric_host.show()
        self._apply_theme()

    def apply_theme(self, *, focused: bool | None = None) -> None:
        if focused is not None:
            self._focused = focused
        self._apply_theme()

    def _apply_theme(self) -> None:
        focused = self._focused
        self._empty_label.setStyleSheet(member_metric_empty_stylesheet(focused=focused))
        count_style = member_metric_count_stylesheet(focused=focused)
        label_style = member_metric_label_stylesheet(focused=focused)
        for count_label, label_label in self._metric_groups:
            count_label.setStyleSheet(count_style)
            label_label.setStyleSheet(label_style)


class AlmMemberCard(QFrame):
    clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmMemberCard")
        self.setAutoFillBackground(False)
        apply_pointer_cursor(self)

    def childEvent(self, event: QChildEvent | None) -> None:
        super().childEvent(event)
        if (
            event is not None
            and event.type() == QEvent.Type.ChildAdded
            and isinstance(event.child(), QWidget)
        ):
            apply_pointer_cursor(event.child(), recursive=True)

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)
