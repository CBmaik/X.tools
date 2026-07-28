"""ALM 筛选区「创建日期」区间控件，供 BI 等页面复用。"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QWidget

from components.alm.ui.alm_member_filter_panel import _FilterDatePicker

_FILTER_CONTROL_HEIGHT = 28
_FILTER_LABEL_WIDTH = 48
_DATE_BOX_WIDTH = 318
DATE_BOX_WIDTH = _DATE_BOX_WIDTH
_LABEL_CONTROL_SPACING = 4
# 带字段标签时整组固定宽（标签 + 间距 + 日期盒）
LABELED_DATE_RANGE_WIDTH = _FILTER_LABEL_WIDTH + _LABEL_CONTROL_SPACING + _DATE_BOX_WIDTH


class AlmCreatedDateRangeBox(QFrame):
    """开始/至 双日期选择，交互与 ALM 筛选面板一致。"""

    date_range_changed = pyqtSignal(str, str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        with_field_label: bool = False,
        field_label: str = "创建日期",
    ) -> None:
        super().__init__(parent)
        self._with_field_label = with_field_label
        self._suppress_signal = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(_LABEL_CONTROL_SPACING)

        if with_field_label:
            label = QLabel(field_label)
            label.setObjectName("AlmFilterFieldLabel")
            label.setFixedWidth(_FILTER_LABEL_WIDTH)
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            outer.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._date_box = QFrame(self)
        self._date_box.setObjectName("CreatedDateBox")
        self._date_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._date_box.setAutoFillBackground(False)
        self._date_box.setFixedHeight(_FILTER_CONTROL_HEIGHT)
        self._date_box.setMinimumWidth(_DATE_BOX_WIDTH)
        self._date_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        created_layout = QHBoxLayout(self._date_box)
        created_layout.setContentsMargins(6, 2, 6, 2)
        created_layout.setSpacing(6)

        start_label = QLabel("开始")
        start_label.setObjectName("AlmCreatedDateBoundLabel")
        start_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        created_layout.addWidget(start_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._start_edit = self._build_date_picker()
        created_layout.addWidget(self._start_edit, 0, Qt.AlignmentFlag.AlignVCenter)

        range_sep = QLabel("至")
        range_sep.setObjectName("AlmCreatedDateRangeSep")
        range_sep.setAlignment(Qt.AlignmentFlag.AlignCenter)
        created_layout.addWidget(range_sep, 0, Qt.AlignmentFlag.AlignVCenter)

        self._end_edit = self._build_date_picker()
        created_layout.addWidget(self._end_edit, 0, Qt.AlignmentFlag.AlignVCenter)

        created_layout.addStretch(1)
        outer.addWidget(self._date_box, 1, Qt.AlignmentFlag.AlignVCenter)

    def apply_theme(self) -> None:
        from components.alm.ui.alm_member_filter_panel import _filter_panel_stylesheet
        from components.alm.http.alm_list_styles import alm_filter_field_control_stylesheet

        if self._with_field_label:
            field_style = alm_filter_field_control_stylesheet()
            for label in self.findChildren(QLabel, "AlmFilterFieldLabel"):
                label.setStyleSheet(field_style)
        self._date_box.setStyleSheet(_filter_panel_stylesheet())
        for picker in self._date_box.findChildren(_FilterDatePicker):
            picker.apply_picker_theme()

    def selected_range(self) -> tuple[str, str]:
        start = self._start_edit.date_value()
        end = self._end_edit.date_value()
        if start and end and start > end:
            start, end = end, start
        return start, end

    def set_date_range(self, start: str, end: str) -> None:
        self._suppress_signal = True
        self._start_edit.blockSignals(True)
        self._end_edit.blockSignals(True)
        try:
            self._start_edit.set_date_value(start)
            self._end_edit.set_date_value(end)
        finally:
            self._start_edit.blockSignals(False)
            self._end_edit.blockSignals(False)
            self._suppress_signal = False

    def _build_date_picker(self) -> _FilterDatePicker:
        picker = _FilterDatePicker(self._date_box)
        picker.dateTimeChanged.connect(self._on_date_changed)
        return picker

    def _on_date_changed(self, _date_time) -> None:
        if self._suppress_signal:
            return
        start, end = self.selected_range()
        self.date_range_changed.emit(start, end)
