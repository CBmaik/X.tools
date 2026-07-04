"""工作项可视化：创建时间年月级联多选筛选。"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from components.common.searchable_filter_combo import SearchableMultiFilterCombo
from components.http.alm_list_styles import alm_filter_field_control_stylesheet

_BI_FILTER_LABEL_WIDTH = 24
_BI_FILTER_GROUP_SPACING = 4
_MONTH_LABELS = {
    1: "1月",
    2: "2月",
    3: "3月",
    4: "4月",
    5: "5月",
    6: "6月",
    7: "7月",
    8: "8月",
    9: "9月",
    10: "10月",
    11: "11月",
    12: "12月",
}


class BiWorkItemCreatedPeriodFilter(QWidget):
    """年、月均可多选；选多个年份时禁用月份。"""

    selection_changed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BiWorkItemCreatedPeriodFilter")
        self._suppress_signal = False
        self._available_years: list[int] = []
        self._available_months: list[int] = []

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)

        self._year_combo = SearchableMultiFilterCombo(
            self,
            uuid_key="year_value",
            name_key="year_label",
            placeholder="请选择年份",
            clearable=True,
            cleared_placeholder="全部年份",
        )
        self._year_combo.setMinimumWidth(120)
        self._year_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row.addWidget(self._build_field_group("年", self._year_combo), 1)

        row.addWidget(self._build_section_separator(), 0, Qt.AlignmentFlag.AlignVCenter)

        self._month_combo = SearchableMultiFilterCombo(
            self,
            uuid_key="month_value",
            name_key="month_label",
            placeholder="请选择月份",
            clearable=True,
            cleared_placeholder="全部月份",
        )
        self._month_combo.setMinimumWidth(120)
        self._month_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row.addWidget(self._build_field_group("月", self._month_combo), 1)

        self._year_combo.selection_changed.connect(self._on_year_selection_changed)
        self._month_combo.selection_changed.connect(self._on_month_selection_changed)
        self._scope_project_uuid = ""
        self._scope_project_name = ""
        self._scope_assign_uuids: list[str] = []
        self._scope_assign_names: list[str] = []
        self._sync_month_availability()

    def apply_theme(self) -> None:
        field_style = alm_filter_field_control_stylesheet()
        for label in self.findChildren(QLabel, "AlmFilterFieldLabel"):
            label.setStyleSheet(field_style)
        for separator in self.findChildren(QLabel, "AlmFilterSectionSeparator"):
            separator.setStyleSheet(field_style)
        self._year_combo.apply_theme()
        self._month_combo.apply_theme()

    def set_year_options(
        self,
        years: list[int],
        *,
        preferred_years: list[str] | None = None,
        preferred_months: list[str] | None = None,
    ) -> None:
        normalized_years = sorted(
            {int(value) for value in (years or []) if str(value).strip().isdigit()},
            reverse=True,
        )
        self._available_years = normalized_years
        options = [
            {"year_value": str(year), "year_label": f"{year}年"}
            for year in normalized_years
        ]
        preferred = [
            str(value).strip()
            for value in (preferred_years or [])
            if str(value).strip()
        ]
        valid_preferred = [value for value in preferred if value in {str(year) for year in normalized_years}]

        self._suppress_signal = True
        self._year_combo.set_options(
            options,
            preferred_uuids=valid_preferred,
            allow_empty=True,
        )
        self._suppress_signal = False
        self._reload_month_options(preferred_months=preferred_months or [])
        self._sync_month_availability()

    def selected_years(self) -> list[int]:
        years: list[int] = []
        for item in self._year_combo.selected_items():
            token = str(item.get("year_value", "") or "").strip()
            if token.isdigit():
                years.append(int(token))
        return sorted(set(years), reverse=True)

    def selected_months(self) -> list[int]:
        if len(self.selected_years()) != 1:
            return []
        months: list[int] = []
        for item in self._month_combo.selected_items():
            token = str(item.get("month_value", "") or "").strip()
            if token.isdigit():
                month = int(token)
                if 1 <= month <= 12:
                    months.append(month)
        return sorted(set(months))

    def clear_month_selection(self, *, emit: bool = False) -> None:
        self._month_combo.clear_selection(emit=emit)

    def _reload_month_options(self, *, preferred_months: list[str] | None = None) -> None:
        selected_years = self.selected_years()
        if len(selected_years) != 1:
            self._available_months = []
            self._month_combo.set_options([], allow_empty=True)
            return

        from components.http.alm_task_db_load import load_bi_work_item_create_months

        year = selected_years[0]
        months = load_bi_work_item_create_months(
            year=year,
            project_uuid=self._scope_project_uuid,
            project_name=self._scope_project_name,
            assign_uuids=self._scope_assign_uuids,
            assign_names=self._scope_assign_names,
        )
        self._available_months = list(months)
        options = [
            {
                "month_value": f"{month:02d}",
                "month_label": _MONTH_LABELS.get(month, f"{month}月"),
            }
            for month in months
        ]
        preferred = {str(value).strip() for value in (preferred_months or []) if str(value).strip()}
        preferred_uuids = [
            f"{month:02d}"
            for month in months
            if f"{month:02d}" in preferred or str(month) in preferred
        ]
        self._month_combo.set_options(
            options,
            preferred_uuids=preferred_uuids,
            allow_empty=True,
        )

    def set_query_scope(
        self,
        *,
        project_uuid: str = "",
        project_name: str = "",
        assign_uuids: list[str] | None = None,
        assign_names: list[str] | None = None,
    ) -> None:
        self._scope_project_uuid = str(project_uuid or "").strip()
        self._scope_project_name = str(project_name or "").strip()
        self._scope_assign_uuids = list(assign_uuids or [])
        self._scope_assign_names = list(assign_names or [])

    def _on_year_selection_changed(self) -> None:
        if self._suppress_signal:
            return
        previous_months = self.selected_months()
        if len(self.selected_years()) != 1:
            self._suppress_signal = True
            self.clear_month_selection(emit=False)
            self._suppress_signal = False
        else:
            preferred_months = [f"{month:02d}" for month in previous_months]
            self._reload_month_options(preferred_months=preferred_months)
        self._sync_month_availability()
        self.selection_changed.emit()

    def _on_month_selection_changed(self) -> None:
        if self._suppress_signal:
            return
        self.selection_changed.emit()

    def _sync_month_availability(self) -> None:
        year_count = len(self.selected_years())
        if year_count == 0:
            placeholder = "请先选择年份"
            enabled = False
        elif year_count > 1:
            placeholder = "多年份不可选月"
            enabled = False
        else:
            placeholder = "全部月份"
            enabled = bool(self._available_months)
        self._month_combo.set_field_enabled(enabled, placeholder=placeholder)

    @staticmethod
    def _build_section_separator() -> QLabel:
        separator = QLabel("|")
        separator.setObjectName("AlmFilterSectionSeparator")
        separator.setAlignment(Qt.AlignmentFlag.AlignCenter)
        separator.setFixedWidth(12)
        return separator

    @classmethod
    def _build_field_group(cls, label_text: str, control: QWidget) -> QWidget:
        host = QWidget()
        host.setObjectName("BiFilterFieldGroup")
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_BI_FILTER_GROUP_SPACING)
        label = QLabel(label_text)
        label.setObjectName("AlmFilterFieldLabel")
        label.setFixedWidth(_BI_FILTER_LABEL_WIDTH)
        label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(control, 1)
        return host
