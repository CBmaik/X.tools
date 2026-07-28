"""BI cascaded year + secondary (month|quarter) multi-select period filter."""

from __future__ import annotations

from typing import Literal

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from components.common.filter_field_group import (
    build_filter_field_group,
    build_filter_section_separator,
)
from components.common.searchable_filter_combo import SearchableMultiFilterCombo
from components.alm.http.alm_list_styles import alm_filter_field_control_stylesheet

SecondaryMode = Literal["month", "quarter"]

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
_QUARTER_OPTIONS = (
    {"quarter_value": "1", "quarter_label": "Q1"},
    {"quarter_value": "2", "quarter_label": "Q2"},
    {"quarter_value": "3", "quarter_label": "Q3"},
    {"quarter_value": "4", "quarter_label": "Q4"},
)


class BiCascadedPeriodFilter(QWidget):
    """Year multi-select + month (single-year) or quarter secondary filter."""

    selection_changed = pyqtSignal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        secondary: SecondaryMode = "month",
        label_width: int = 24,
        object_name: str = "BiCascadedPeriodFilter",
        secondary_max_width: int | None = None,
        year_max_width: int | None = None,
        default_latest_year: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self._secondary_mode: SecondaryMode = secondary
        self._label_width = int(label_width)
        self._default_latest_year = bool(default_latest_year)
        self._suppress_signal = False
        self._available_years: list[int] = []
        self._available_months: list[int] = []
        self._scope_project_uuid = ""
        self._scope_project_name = ""
        self._scope_assign_uuids: list[str] = []
        self._scope_assign_names: list[str] = []
        self._month_request_id = 0
        self._async_loader = None

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self._year_combo = SearchableMultiFilterCombo(
            self,
            uuid_key="year_value",
            name_key="year_label",
            placeholder="请选择年份",
            clearable=True,
            cleared_placeholder="全部年份",
        )
        self._year_combo.setMinimumWidth(96)
        year_policy = (
            QSizePolicy.Policy.Preferred
            if year_max_width is not None
            else QSizePolicy.Policy.Expanding
        )
        if year_max_width is not None:
            self._year_combo.setMaximumWidth(int(year_max_width))
        self._year_combo.setSizePolicy(year_policy, QSizePolicy.Policy.Fixed)
        row.addWidget(
            build_filter_field_group("年", self._year_combo, label_width=self._label_width),
            0,
        )

        row.addWidget(build_filter_section_separator(width=8), 0, Qt.AlignmentFlag.AlignVCenter)

        if secondary == "month":
            secondary_label = "月"
            uuid_key = "month_value"
            name_key = "month_label"
            placeholder = "请选择月份"
            cleared = "全部月份"
        else:
            secondary_label = "季度"
            uuid_key = "quarter_value"
            name_key = "quarter_label"
            placeholder = "请选择季度"
            cleared = "全部季度"

        self._secondary_combo = SearchableMultiFilterCombo(
            self,
            uuid_key=uuid_key,
            name_key=name_key,
            placeholder=placeholder,
            clearable=True,
            cleared_placeholder=cleared,
        )
        self._secondary_combo.setMinimumWidth(96)
        secondary_policy = (
            QSizePolicy.Policy.Preferred
            if secondary_max_width is not None
            else QSizePolicy.Policy.Expanding
        )
        if secondary_max_width is not None:
            self._secondary_combo.setMaximumWidth(int(secondary_max_width))
        self._secondary_combo.setSizePolicy(secondary_policy, QSizePolicy.Policy.Fixed)
        row.addWidget(
            build_filter_field_group(
                secondary_label, self._secondary_combo, label_width=self._label_width
            ),
            0,
        )
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        # Back-compat attribute names used by existing callers / tests.
        self._month_combo = self._secondary_combo
        self._quarter_combo = self._secondary_combo

        self._year_combo.selection_changed.connect(self._on_year_selection_changed)
        self._secondary_combo.selection_changed.connect(self._on_secondary_selection_changed)

        if secondary == "quarter":
            self._install_quarter_options(preferred_quarters=[])
        self._sync_secondary_availability()

    def apply_theme(self) -> None:
        field_style = alm_filter_field_control_stylesheet()
        for label in self.findChildren(QLabel, "AlmFilterFieldLabel"):
            label.setStyleSheet(field_style)
        for separator in self.findChildren(QLabel, "AlmFilterSectionSeparator"):
            separator.setStyleSheet(field_style)
        self._year_combo.apply_theme()
        self._secondary_combo.apply_theme()

    def set_year_options(
        self,
        years: list[int],
        *,
        preferred_years: list[str] | None = None,
        preferred_months: list[str] | None = None,
        preferred_quarters: list[str] | None = None,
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
        valid_preferred = [
            value for value in preferred if value in {str(year) for year in normalized_years}
        ]
        if self._default_latest_year and not valid_preferred and normalized_years:
            valid_preferred = [str(normalized_years[0])]

        self._suppress_signal = True
        self._year_combo.set_options(
            options,
            preferred_uuids=valid_preferred,
            allow_empty=True,
        )
        if self._secondary_mode == "month":
            self._reload_month_options(preferred_months=preferred_months or [])
        else:
            self._install_quarter_options(preferred_quarters=list(preferred_quarters or []))
        self._suppress_signal = False
        self._sync_secondary_availability()

    def selected_years(self) -> list[int]:
        years: list[int] = []
        for item in self._year_combo.selected_items():
            token = str(item.get("year_value", "") or "").strip()
            if token.isdigit():
                years.append(int(token))
        return sorted(set(years), reverse=True)

    def selected_months(self) -> list[int]:
        if self._secondary_mode != "month" or len(self.selected_years()) != 1:
            return []
        months: list[int] = []
        for item in self._secondary_combo.selected_items():
            token = str(item.get("month_value", "") or "").strip()
            if token.isdigit():
                month = int(token)
                if 1 <= month <= 12:
                    months.append(month)
        return sorted(set(months))

    def selected_quarters(self) -> list[int]:
        if self._secondary_mode != "quarter" or not self.selected_years():
            return []
        quarters: list[int] = []
        for item in self._secondary_combo.selected_items():
            token = str(item.get("quarter_value", "") or "").strip()
            if token.isdigit():
                quarter = int(token)
                if 1 <= quarter <= 4:
                    quarters.append(quarter)
        return sorted(set(quarters))

    def clear_month_selection(self, *, emit: bool = False) -> None:
        if self._secondary_mode == "month":
            self._secondary_combo.clear_selection(emit=emit)

    def clear_quarter_selection(self, *, emit: bool = False) -> None:
        if self._secondary_mode == "quarter":
            self._secondary_combo.clear_selection(emit=emit)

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

    def _reload_month_options(self, *, preferred_months: list[str] | None = None) -> None:
        selected_years = self.selected_years()
        if len(selected_years) != 1:
            self._available_months = []
            self._secondary_combo.set_options([], allow_empty=True)
            return

        year = selected_years[0]
        self._month_request_id += 1
        request_id = self._month_request_id
        if self._async_loader is None:
            from components.bi.bi_scope_filter_async import BiScopeFilterAsyncLoader

            self._async_loader = BiScopeFilterAsyncLoader(parent=self)
            self._async_loader.month_options_loaded.connect(self._on_month_options_loaded)
        self._async_loader.load_month_options(
            year=year,
            project_uuid=self._scope_project_uuid,
            project_name=self._scope_project_name,
            assign_uuids=self._scope_assign_uuids,
            assign_names=self._scope_assign_names,
            preferred_months=list(preferred_months or []),
            request_id=request_id,
        )

    def _on_month_options_loaded(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        if int(payload.get("request_id", -1)) != self._month_request_id:
            return
        months = [int(m) for m in (payload.get("months") or [])]
        preferred_months = list(payload.get("preferred_months") or [])
        self._available_months = list(months)
        options = [
            {
                "month_value": f"{month:02d}",
                "month_label": _MONTH_LABELS.get(month, f"{month}月"),
            }
            for month in months
        ]
        preferred = {str(value).strip() for value in preferred_months if str(value).strip()}
        preferred_uuids = [
            f"{month:02d}"
            for month in months
            if f"{month:02d}" in preferred or str(month) in preferred
        ]
        self._secondary_combo.set_options(
            options,
            preferred_uuids=preferred_uuids,
            allow_empty=True,
        )
        self._sync_secondary_availability()

    def _install_quarter_options(self, *, preferred_quarters: list[str]) -> None:
        preferred = {str(value).strip() for value in preferred_quarters if str(value).strip()}
        preferred_uuids = [
            option["quarter_value"]
            for option in _QUARTER_OPTIONS
            if option["quarter_value"] in preferred
            or f"Q{option['quarter_value']}" in preferred
        ]
        self._secondary_combo.set_options(
            [dict(option) for option in _QUARTER_OPTIONS],
            preferred_uuids=preferred_uuids,
            allow_empty=True,
        )

    def _on_year_selection_changed(self) -> None:
        if self._suppress_signal:
            return
        if self._secondary_mode == "month":
            previous_months = self.selected_months()
            if len(self.selected_years()) != 1:
                self._suppress_signal = True
                self.clear_month_selection(emit=False)
                self._suppress_signal = False
            else:
                preferred_months = [f"{month:02d}" for month in previous_months]
                self._reload_month_options(preferred_months=preferred_months)
        else:
            if not self.selected_years():
                self._suppress_signal = True
                self.clear_quarter_selection(emit=False)
                self._suppress_signal = False
        self._sync_secondary_availability()
        self.selection_changed.emit()

    def _on_secondary_selection_changed(self) -> None:
        if self._suppress_signal:
            return
        self.selection_changed.emit()

    def _sync_secondary_availability(self) -> None:
        if self._secondary_mode == "month":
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
            self._secondary_combo.set_field_enabled(enabled, placeholder=placeholder)
            return

        if not self.selected_years():
            self._secondary_combo.set_field_enabled(False, placeholder="请先选择年份")
            return
        self._secondary_combo.set_field_enabled(True, placeholder="全部季度")

    # Compatibility aliases used by older call sites.
    def _sync_month_availability(self) -> None:
        self._sync_secondary_availability()

    def _sync_quarter_availability(self) -> None:
        self._sync_secondary_availability()

    def _on_month_selection_changed(self) -> None:
        self._on_secondary_selection_changed()

    def _on_quarter_selection_changed(self) -> None:
        self._on_secondary_selection_changed()
