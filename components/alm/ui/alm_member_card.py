"""ALM 左侧成员卡：布局/表面样式复用 MQTT FileCard。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QChildEvent, QEvent, Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from components.alm.ui.cursor_helper import apply_pointer_cursor
from components.alm.ui.member_avatar import MemberAvatarLabel
from components.card_metric_row import CardMetricRow
from utils import file_card_styles as fcs
from utils.file_card_styles import FILE_CARD_HEIGHT_PX
from utils.left_container.layout_constants import LEFT_CONTENT_PAD_H, LEFT_MARGIN_H

__all__ = [
    "AlmMemberCard",
    "AlmMemberCardMetrics",
    "member_card_metric_items",
    "ALM_MEMBER_CARD_EMPTY_STYLE",
    "ALM_MEMBER_CARD_STYLE",
    "ALM_MEMBER_CARD_STYLE_FOCUSED",
]

# 兼容旧 import：样式改由 FileCard 表面 QSS 驱动
ALM_MEMBER_CARD_STYLE = ""
ALM_MEMBER_CARD_STYLE_FOCUSED = ""
ALM_MEMBER_CARD_EMPTY_STYLE = ""

_MEMBER_METRIC_FIELDS: tuple[tuple[str, str, Any], ...] = (
    ("task_count", "任务", fcs.points_metric_colors),
    ("defect_count", "缺陷", fcs.event_metric_colors),
    ("test_plan_exec_count", "执行", fcs.services_metric_colors),
    ("test_case_count", "用例", fcs.points_metric_colors),
)

_CARD_INNER_TOP = 10
_CARD_INNER_BOTTOM = 10


def member_card_metric_items(record: dict[str, Any]) -> list[tuple[int, str]]:
    items: list[tuple[int, str]] = []
    for field, label, _colors in _MEMBER_METRIC_FIELDS:
        count = int(record.get(field, 0) or 0)
        if count:
            items.append((count, label))
    return items


def _make_metric_row(parent: QWidget, colors_fn) -> CardMetricRow:
    row = CardMetricRow(parent)
    palette = colors_fn()
    row.set_palette(
        accent=palette.accent, label_fg=palette.label_fg, value_fg=palette.value_fg
    )
    return row


def member_card_empty_stylesheet() -> str:
    """空态虚线卡：圆角/边框语义对齐 FileCard surface。"""
    from utils.design_tokens import color, radius
    from utils.theme_palette import is_app_dark

    dark = is_app_dark()
    r = radius("md")
    return f"""
QFrame#AlmMemberCardEmpty {{
    background: {color("surface-elevated", dark=dark)};
    border: 1px dashed {color("border", dark=dark)};
    border-radius: {r}px;
}}
QFrame#AlmMemberCardEmpty QLabel {{
    color: {color("muted", dark=dark)};
    background: transparent;
    border: none;
    font-size: 12px;
}}
"""


class AlmMemberCardMetrics(QWidget):
    """兼容旧 API：内部不再用于新卡布局（保留供测试/外部引用）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmMemberCardMetrics")
        self.hide()

    def set_record(self, record: dict[str, Any], *, focused: bool = False) -> None:
        del record, focused

    def apply_theme(self, *, focused: bool | None = None) -> None:
        del focused


class AlmMemberCard(QFrame):
    """成员卡：表面/字号/指标行复用 MQTT FileCard 视觉语言。"""

    clicked = pyqtSignal()
    AVATAR_SIZE = 48  # 与 FileCard.AVATAR_SIZE 一致

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmMemberCard")
        self.setAutoFillBackground(False)
        self.setStyleSheet("background: transparent; border: none;")
        self.setFixedHeight(FILE_CARD_HEIGHT_PX)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        apply_pointer_cursor(self)
        self.setMouseTracking(True)
        self._focused = False
        self._hovered = False
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setSpacing(0)
        # 与 MQTT FileCard 相同：左右 LEFT_MARGIN_H，滚动条可贴容器右缘
        outer.setContentsMargins(LEFT_MARGIN_H, 0, LEFT_MARGIN_H, 0)

        self.background_widget = QWidget(self)
        self.background_widget.setObjectName("FileCardSurface")
        self.background_widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.background_widget.setStyleSheet(fcs.card_background_stylesheet())

        bg = QVBoxLayout(self.background_widget)
        bg.setSpacing(0)
        pad = LEFT_CONTENT_PAD_H
        bg.setContentsMargins(pad, _CARD_INNER_TOP, pad, _CARD_INNER_BOTTOM)

        main_row = QWidget(self.background_widget)
        main_row.setObjectName("FileCardMainRow")
        main_row.setStyleSheet("background: transparent; border: none;")
        main_row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        row = QHBoxLayout(main_row)
        row.setSpacing(10)
        row.setContentsMargins(0, 0, 0, 0)

        self._avatar = MemberAvatarLabel("", size=self.AVATAR_SIZE, parent=main_row)
        self._avatar.setObjectName("MemberAvatar")

        left = QWidget(main_row)
        left.setObjectName("FileCardLeftColumn")
        left.setStyleSheet("background: transparent; border: none;")
        left.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        left_layout = QVBoxLayout(left)
        left_layout.setSpacing(3)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addStretch(1)

        self._name_label = QLabel("")
        self._name_label.setObjectName("FileCardTitle")
        self._name_label.setStyleSheet(fcs.file_name_label_stylesheet())
        left_layout.addWidget(self._name_label)

        self._meta_label = QLabel("")
        self._meta_label.setObjectName("FileCardMeta")
        self._meta_label.setStyleSheet(fcs.meta_label_stylesheet())
        self._meta_label.hide()
        left_layout.addWidget(self._meta_label)
        left_layout.addStretch(1)

        right = QWidget(main_row)
        right.setObjectName("FileCardRightColumn")
        right.setStyleSheet("background: transparent; border: none;")
        right.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self._right_layout = QVBoxLayout(right)
        self._right_layout.setSpacing(6)
        self._right_layout.setContentsMargins(0, 0, 0, 0)
        self._right_layout.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._right_layout.addStretch(1)
        self._metric_rows: list[tuple[str, CardMetricRow, Any]] = []
        for field, label, colors_fn in _MEMBER_METRIC_FIELDS:
            metric = _make_metric_row(right, colors_fn)
            metric.setObjectName(f"AlmMemberMetric_{field}")
            metric.hide()
            self._right_layout.addWidget(metric)
            self._metric_rows.append((field, metric, colors_fn))
        self._empty_metric = QLabel("暂无数据")
        self._empty_metric.setObjectName("FileCardMeta")
        self._empty_metric.setStyleSheet(fcs.meta_label_stylesheet())
        self._empty_metric.hide()
        self._right_layout.addWidget(self._empty_metric)
        self._right_layout.addStretch(1)
        self._right_column = right

        row.addWidget(self._avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(left, 1)
        row.addWidget(right, 0)
        bg.addWidget(main_row, 1)
        outer.addWidget(self.background_widget)

        # 兼容旧刷新路径
        self._alm_name_label = self._name_label
        self._alm_metrics_widget = None

    def set_member(
        self,
        title: str,
        record: dict[str, Any],
        *,
        focused: bool = False,
        meta: str = "",
    ) -> None:
        self._focused = focused
        self._alm_focused = focused  # type: ignore[attr-defined]
        self._avatar.setObjectName("MemberAvatar")
        self._avatar.set_member_name(title)

        self._name_label.setText(title)
        if meta:
            self._meta_label.setText(meta)
            self._meta_label.show()
        else:
            self._meta_label.hide()

        visible = 0
        for field, metric, _colors_fn in self._metric_rows:
            count = int(record.get(field, 0) or 0)
            label = next(lbl for f, lbl, _ in _MEMBER_METRIC_FIELDS if f == field)
            if count:
                metric.set_metric(label, count)
                metric.show()
                visible += 1
            else:
                metric.hide()
        if visible:
            self._empty_metric.hide()
        else:
            self._empty_metric.show()
        self._sync_right_column_width()
        self.apply_theme(focused=focused)

    def _sync_right_column_width(self) -> None:
        widths: list[int] = []
        for _field, metric, _colors in self._metric_rows:
            if metric.isHidden():
                continue
            widths.append(max(metric.minimumWidth(), metric.sizeHint().width()))
        if self._empty_metric.isVisible():
            widths.append(max(48, self._empty_metric.sizeHint().width()))
        self._right_column.setFixedWidth(max(widths) if widths else 48)

    def apply_theme(self, *, focused: bool | None = None) -> None:
        if focused is not None:
            self._focused = focused
            self._alm_focused = focused  # type: ignore[attr-defined]
        hovered = self._hovered or self.underMouse()
        self.background_widget.setStyleSheet(
            fcs.card_background_stylesheet(focused=self._focused, hovered=hovered)
        )
        self._name_label.setStyleSheet(
            fcs.file_name_label_stylesheet(focused=self._focused)
        )
        self._meta_label.setStyleSheet(fcs.meta_label_stylesheet())
        self._empty_metric.setStyleSheet(fcs.meta_label_stylesheet())
        for _field, metric, colors_fn in self._metric_rows:
            palette = colors_fn()
            metric.set_palette(
                accent=palette.accent,
                label_fg=palette.label_fg,
                value_fg=palette.value_fg,
            )

    def childEvent(self, event: QChildEvent | None) -> None:
        super().childEvent(event)
        if (
            event is not None
            and event.type() == QEvent.Type.ChildAdded
            and isinstance(event.child(), QWidget)
        ):
            apply_pointer_cursor(event.child(), recursive=True)

    def enterEvent(self, event) -> None:  # noqa: ANN001
        self._hovered = True
        self.apply_theme()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: ANN001
        self._hovered = False
        self.apply_theme()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)
