"""BI 单指标卡片控件。"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout, QWidget

from components.bi.bi_metric_defect_scope import bi_metric_supports_drilldown
from components.bi.bi_metric_styles import bi_metric_card_stylesheet
from components.bi.bi_metric_types import BiMetricDefinition, BiMetricValue
from components.common.cursor_helper import POINTER_CURSOR


class _BiMetricValueLabel(QLabel):
    clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._clickable = False

    def set_clickable(self, enabled: bool) -> None:
        self._clickable = bool(enabled)
        self.setProperty("clickable", "true" if self._clickable else "false")
        self.setCursor(POINTER_CURSOR if self._clickable else Qt.CursorShape.ArrowCursor)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if (
            self._clickable
            and event is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class BiMetricCard(QFrame):
    """标题 + 大号数值，样式对齐设计稿。"""

    value_clicked = pyqtSignal(str)

    def __init__(
        self,
        definition: BiMetricDefinition,
        parent: QWidget | None = None,
        *,
        min_height: int = 96,
    ) -> None:
        super().__init__(parent)
        self._definition = definition
        self.setObjectName("BiMetricCard")
        self.setProperty("metric_key", definition.key)
        self.setMinimumHeight(min_height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(4)

        self._title_label = QLabel(definition.title, self)
        self._title_label.setObjectName("BiMetricCardTitle")
        self._title_label.setWordWrap(True)
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self._title_label, 0)

        hint_text = definition.subtitle_text
        self._hint_label = QLabel(hint_text, self)
        self._hint_label.setObjectName("BiMetricCardHint")
        self._hint_label.setWordWrap(True)
        self._hint_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        if hint_text:
            layout.addWidget(self._hint_label, 0)
        else:
            self._hint_label.hide()

        layout.addSpacing(2)

        self._value_label = _BiMetricValueLabel(self)
        self._value_label.setObjectName("BiMetricCardValue")
        self._value_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._value_label.clicked.connect(self._emit_value_clicked)
        layout.addWidget(self._value_label, 1)

        self.apply_theme()
        self.set_value(
            BiMetricValue(display=definition.placeholder, pending=True, tooltip="指标计算待接入")
        )

    @property
    def metric_key(self) -> str:
        return self._definition.key

    def apply_theme(self) -> None:
        self.setStyleSheet(bi_metric_card_stylesheet())

    def set_value(self, value: BiMetricValue) -> None:
        display = str(value.display if value.display != "" else self._definition.placeholder)
        self._value_label.setText(display)
        self._value_label.setProperty("status", value.status)
        self._value_label.setProperty("pending", "true" if value.pending else "false")
        self._value_label.style().unpolish(self._value_label)
        self._value_label.style().polish(self._value_label)

        clickable = (
            not value.pending
            and bi_metric_supports_drilldown(self._definition.key)
            and display.strip() not in {"", "—"}
        )
        self._value_label.set_clickable(clickable)

        tooltip = str(value.tooltip or "").strip()
        if value.pending and not tooltip:
            tooltip = "指标计算待接入"
        elif clickable:
            drill_tip = "点击查看缺陷列表"
            tooltip = f"{tooltip}\n{drill_tip}" if tooltip else drill_tip
        self.setToolTip(tooltip)
        self._value_label.setToolTip(self.toolTip())

    def _emit_value_clicked(self) -> None:
        self.value_clicked.emit(self._definition.key)
