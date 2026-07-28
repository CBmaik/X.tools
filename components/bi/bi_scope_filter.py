"""BI 工作区共用：项目 / 迭代 / 创建日期筛选条与状态。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt, QObject, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from components.alm.ui.alm_created_date_range import AlmCreatedDateRangeBox
from components.alm.ui.searchable_filter_combo import SearchableFilterCombo, SearchableMultiFilterCombo
from components.alm.http.alm_list_styles import alm_filter_field_control_stylesheet
from components.alm.http.bi_filter_store import (
    load_bi_defect_creators,
    load_bi_escape_created_period,
    load_bi_escape_defect_filters,
    load_bi_filter_state,
    load_bi_work_item_assignees,
    load_bi_work_item_created_period,
    save_bi_defect_creators,
    save_bi_escape_created_period,
    save_bi_escape_defect_filters,
    save_bi_filter_selection,
    save_bi_preview_sprint_selection,
    save_bi_work_item_assignees,
    save_bi_work_item_created_period,
)
from components.common.ui_debounce import UiDebounceTimer

_EMPTY_PROJECT_PLACEHOLDER = "暂无项目（请先同步缺陷数据）"
_EMPTY_SPRINT_PLACEHOLDER = "请先选择项目"
_EMPTY_SPRINT_NO_DATA = "暂无迭代数据"

_BI_FILTER_LABEL_WIDTH = 40
_BI_FILTER_GROUP_SPACING = 4
_BI_TOOLBAR_SPACING = 12
_BI_SEPARATOR_WIDTH = 8
_BI_PROJECT_MIN_W = 160
_BI_PROJECT_MAX_W = 420
_BI_COMBO_MIN_W = 140
_BI_COMBO_MAX_W = 280
# 单行估算时的余量（滚动条/边框等）
_BI_REFLOW_FIT_SLACK = 24


class BiScopeFilterController(QObject):
    """各 BI 子页共用一套筛选状态，变更后持久化并同步所有已挂载的筛选条。"""

    filters_changed = pyqtSignal()
    preview_scope_changed = pyqtSignal()
    work_item_members_changed = pyqtSignal()
    work_item_period_changed = pyqtSignal()
    defect_creators_changed = pyqtSignal()
    escape_defect_filters_changed = pyqtSignal()
    escape_period_changed = pyqtSignal()
    project_changed = pyqtSignal(str, str)
    sprint_changed = pyqtSignal(str, str)
    scope_changed = pyqtSignal(str, str, str, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._bars: list[BiScopeFilterBar] = []
        self._project_options: list[dict[str, Any]] = []
        self._sprint_options: list[dict[str, Any]] = []
        self._sprint_options_cache_key: tuple[str, str] | None = None
        self._scope_cache_valid = False
        self._cached_filter_signature: tuple[tuple[str, str], ...] = ()
        self._suppress_project_signal = False
        self._suppress_sprint_signal = False
        self._suppress_date_signal = False
        self._suppress_assignee_signal = False
        self._suppress_period_signal = False
        self._suppress_creator_signal = False
        self._suppress_escape_defect_signal = False
        self._suppress_escape_period_signal = False
        self._active_bar: BiScopeFilterBar | None = None
        self._work_item_assignees: list[dict[str, str]] = []
        self._defect_creators: list[dict[str, str]] = []
        self._software_problem_categories: list[str] = []
        self._defect_stage_values: list[str] = []
        self._defect_level_values: list[str] = []
        self._escape_years: list[int] = []
        self._escape_quarters: list[int] = []
        self._async_loader: BiScopeFilterAsyncLoader | None = None
        self._sprint_options_request_id = 0
        self._escape_defect_options_request_id = 0
        self._escape_year_options_request_id = 0
        self._load_work_item_assignees()
        self._load_defect_creators()
        self._load_escape_defect_filters()
        self._load_escape_created_period()

    def _ensure_async_loader(self) -> BiScopeFilterAsyncLoader:
        if self._async_loader is None:
            from components.bi.bi_scope_filter_async import BiScopeFilterAsyncLoader

            self._async_loader = BiScopeFilterAsyncLoader(parent=self)
            self._async_loader.creator_options_loaded.connect(self._on_creator_options_loaded)
            self._async_loader.assignee_options_loaded.connect(self._on_assignee_options_loaded)
            self._async_loader.period_options_loaded.connect(self._on_period_options_loaded)
            self._async_loader.sprint_options_loaded.connect(self._on_sprint_options_loaded)
            self._async_loader.escape_defect_options_loaded.connect(
                self._on_escape_defect_options_loaded
            )
            self._async_loader.escape_year_options_loaded.connect(
                self._on_escape_year_options_loaded
            )
            self._async_loader.project_options_loaded.connect(self._on_project_options_loaded)
            self._async_loader.error.connect(self._on_async_loader_error)
        return self._async_loader

    def _load_work_item_assignees(self) -> None:
        uuids, names = load_bi_work_item_assignees()
        count = max(len(uuids), len(names))
        self._work_item_assignees = []
        for index in range(count):
            uuid = uuids[index] if index < len(uuids) else ""
            name = names[index] if index < len(names) else ""
            if uuid or name:
                self._work_item_assignees.append(
                    {"assign_uuid": uuid, "assign_name": name}
                )

    def _load_defect_creators(self) -> None:
        uuids, names = load_bi_defect_creators()
        self._defect_creators = [
            {"owner_uuid": uuids[i], "owner_name": names[i]}
            for i in range(min(len(uuids), len(names)))
            if uuids[i] or names[i]
        ]

    def _load_escape_defect_filters(self) -> None:
        categories, stages, levels = load_bi_escape_defect_filters()
        self._software_problem_categories = list(categories)
        self._defect_stage_values = list(stages)
        self._defect_level_values = list(levels)

    def _load_escape_created_period(self) -> None:
        years, quarters = load_bi_escape_created_period()
        self._escape_years = [int(value) for value in years if str(value).isdigit()]
        self._escape_quarters = [
            int(value) for value in quarters if str(value).isdigit() and 1 <= int(value) <= 4
        ]

    def bind_member_search(self, callback) -> None:
        """兼容旧入口；工作项负责人已改为本地库下拉，不再走成员搜索。"""
        _ = callback

    def set_user_group_records(self, groups: list[dict[str, str]]) -> None:
        _ = groups

    def selected_work_item_members(self) -> list[dict[str, str]]:
        """兼容旧接口：返回带 name/uuid 的负责人记录，供摘要文案使用。"""
        records: list[dict[str, str]] = []
        for item in self._work_item_assignees:
            uuid = str(item.get("assign_uuid", "") or "").strip()
            name = str(item.get("assign_name", "") or "").strip()
            if not uuid and not name:
                continue
            records.append({"uuid": uuid, "name": name or uuid})
        return records

    def resolved_work_item_assignee_filters(self) -> tuple[list[str], list[str]]:
        """返回工作项负责人 uuid 与姓名列表。"""
        assign_uuids: list[str] = []
        assign_names: list[str] = []
        for item in self._work_item_assignees:
            uuid = str(item.get("assign_uuid", "") or "").strip()
            name = str(item.get("assign_name", "") or "").strip()
            if uuid:
                assign_uuids.append(uuid)
            elif name:
                assign_names.append(name)
        return assign_uuids, assign_names

    def selected_work_item_years(self) -> list[int]:
        for bar in self._bars:
            if bar.include_work_item_created_period and bar.created_period_filter is not None:
                return bar.created_period_filter.selected_years()
        saved_years, _ = load_bi_work_item_created_period()
        return [int(value) for value in saved_years if str(value).isdigit()]

    def selected_work_item_months(self) -> list[int]:
        years = self.selected_work_item_years()
        if len(years) != 1:
            return []
        for bar in self._bars:
            if bar.include_work_item_created_period and bar.created_period_filter is not None:
                return bar.created_period_filter.selected_months()
        _, saved_months = load_bi_work_item_created_period()
        months: list[int] = []
        for token in saved_months:
            if str(token).isdigit():
                month = int(token)
                if 1 <= month <= 12:
                    months.append(month)
        return sorted(set(months))

    def selected_defect_creators(self) -> list[dict[str, str]]:
        return [dict(creator) for creator in self._defect_creators]

    def resolved_defect_creator_filters(self) -> tuple[list[str], list[str]]:
        """返回创建人 uuid 和 name 列表（用于查询）。"""
        owner_uuids: list[str] = []
        owner_names: list[str] = []
        for creator in self._defect_creators:
            uuid = str(creator.get("owner_uuid", "")).strip()
            name = str(creator.get("owner_name", "")).strip()
            if uuid:
                owner_uuids.append(uuid)
            elif name:
                owner_names.append(name)
        return owner_uuids, owner_names

    def selected_software_problem_categories(self) -> list[str]:
        return [str(value).strip() for value in self._software_problem_categories if str(value).strip()]

    def selected_defect_stage_values(self) -> list[str]:
        return [str(value).strip() for value in self._defect_stage_values if str(value).strip()]

    def selected_defect_level_values(self) -> list[str]:
        return [str(value).strip() for value in self._defect_level_values if str(value).strip()]

    def _live_escape_categories_from_bar(self, bar: BiScopeFilterBar) -> list[str]:
        if bar.software_problem_category_filter is None:
            return self.selected_software_problem_categories()
        return [
            str(item.get("value", "") or "").strip()
            for item in bar.software_problem_category_filter.selected_items()
            if str(item.get("value", "") or "").strip()
        ]

    def _live_escape_stages_from_bar(self, bar: BiScopeFilterBar) -> list[str]:
        if bar.defect_stage_filter is None:
            return self.selected_defect_stage_values()
        return [
            str(item.get("value", "") or "").strip()
            for item in bar.defect_stage_filter.selected_items()
            if str(item.get("value", "") or "").strip()
        ]

    def _live_escape_levels_from_bar(self, bar: BiScopeFilterBar) -> list[str]:
        if bar.defect_level_filter is None:
            return self.selected_defect_level_values()
        return [
            str(item.get("value", "") or "").strip()
            for item in bar.defect_level_filter.selected_items()
            if str(item.get("value", "") or "").strip()
        ]

    def _live_creators_from_bar(self, bar: BiScopeFilterBar) -> tuple[list[str], list[str]]:
        if not bar.include_creator_filter or bar.creator_filter is None:
            return self.resolved_defect_creator_filters()
        owner_uuids: list[str] = []
        owner_names: list[str] = []
        for creator in bar.creator_filter.selected_items():
            uuid = str(creator.get("owner_uuid", "") or "").strip()
            name = str(creator.get("owner_name", "") or "").strip()
            if uuid:
                owner_uuids.append(uuid)
            elif name:
                owner_names.append(name)
        return owner_uuids, owner_names

    def selected_escape_years(self) -> list[int]:
        for bar in self._bars:
            if bar.include_escape_created_period and bar.escape_created_period_filter is not None:
                years = bar.escape_created_period_filter.selected_years()
                if years:
                    return years
                # 年选项已就绪且 UI 空选：视为未选，禁止回退旧缓存（否则清选后图不更新）
                available = list(
                    getattr(bar.escape_created_period_filter, "_available_years", None) or []
                )
                if available:
                    return []
                if self._escape_years:
                    return sorted({int(value) for value in self._escape_years}, reverse=True)
                return []
        return sorted({int(value) for value in self._escape_years}, reverse=True)

    def selected_escape_quarters(self) -> list[int]:
        years = self.selected_escape_years()
        if not years:
            return []
        for bar in self._bars:
            if bar.include_escape_created_period and bar.escape_created_period_filter is not None:
                # UI 空选 = 全部季度，禁止回退到旧的 _escape_quarters 缓存
                return list(bar.escape_created_period_filter.selected_quarters())
        return sorted(
            {
                int(value)
                for value in self._escape_quarters
                if 1 <= int(value) <= 4
            }
        )

    def refresh_escape_period_options(self, *, project: dict[str, str] | None = None) -> None:
        """按当前项目从本地缺陷库异步刷新逃逸率创建年份选项。"""
        if project is None:
            selected = self.selected_project()
            project_uuid = str(selected.get("project_uuid", "") or "").strip()
            project_name = str(selected.get("project_name", "") or "").strip()
            if not project_uuid and not project_name:
                saved = load_bi_filter_state()
                project_uuid = str(saved.get("project_uuid", "") or "").strip()
                project_name = str(saved.get("project_name", "") or "").strip()
        else:
            project_uuid = str(project.get("project_uuid", "") or "").strip()
            project_name = str(project.get("project_name", "") or "").strip()
            # 明确传入空项目：清空年份选项
            if not project_uuid and not project_name:
                self._apply_escape_year_options(
                    [],
                    preferred_years=[],
                    preferred_quarters=[],
                    allow_empty_clear=True,
                )
                return
        # 空项目 = 全部项目：仍加载全库年份选项
        if self._async_loader is None:
            self._ensure_async_loader()
        self._escape_year_options_request_id += 1
        request_id = self._escape_year_options_request_id
        owner_uuids, owner_names = self.resolved_defect_creator_filters()
        loader = self._ensure_async_loader()
        loader.load_escape_year_options(
            project_uuid=project_uuid,
            project_name=project_name,
            owner_uuids=owner_uuids,
            owner_names=owner_names,
            request_id=request_id,
        )

    def _on_escape_year_options_loaded(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        if int(payload.get("request_id", -1)) != self._escape_year_options_request_id:
            return
        years = list(payload.get("years") or [])
        saved_years, saved_quarters = load_bi_escape_created_period()
        self._apply_escape_year_options(years, saved_years, saved_quarters)

    def _apply_escape_year_options(
        self,
        year_options: list,
        preferred_years: list[str] | None = None,
        preferred_quarters: list[str] | None = None,
        *,
        allow_empty_clear: bool = False,
    ) -> None:
        normalized = [int(value) for value in year_options if str(value).isdigit()]
        persisted, persisted_quarters = load_bi_escape_created_period()
        # DB 空选项但有持久化年：用持久化年回填 UI，避免切页不刷
        if not normalized and not allow_empty_clear:
            seed_years = list(self._escape_years) or [
                int(value) for value in persisted if str(value).isdigit()
            ]
            if seed_years:
                normalized = sorted({int(value) for value in seed_years}, reverse=True)
            else:
                return

        preferred = list(preferred_years or [])
        if not preferred and self._escape_years:
            preferred = [str(year) for year in self._escape_years]
        if not preferred and persisted:
            preferred = [str(year) for year in persisted if str(year).isdigit()]
        preferred_q = list(preferred_quarters or [])
        if not preferred_q and self._escape_quarters:
            preferred_q = [str(quarter) for quarter in self._escape_quarters]
        if not preferred_q and persisted_quarters:
            preferred_q = [str(quarter) for quarter in persisted_quarters]
        years_before = list(self._escape_years)
        quarters_before = list(self._escape_quarters)
        self._suppress_escape_period_signal = True
        for bar in self._bars:
            if not bar.include_escape_created_period or bar.escape_created_period_filter is None:
                continue
            bar.escape_created_period_filter.set_year_options(
                normalized,
                preferred_years=preferred,
                preferred_quarters=preferred_q,
            )
        self._suppress_escape_period_signal = False
        self._escape_years = self.selected_escape_years()
        self._escape_quarters = self.selected_escape_quarters()
        save_bi_escape_created_period(
            years=[str(year) for year in self._escape_years],
            quarters=[str(quarter) for quarter in self._escape_quarters],
        )
        # 仅年季真正变化时通知，避免选项异步回填误触发二次刷图
        if (
            list(self._escape_years) != years_before
            or list(self._escape_quarters) != quarters_before
        ):
            self.filters_changed.emit()

    def refresh_defect_creator_options(self) -> None:
        """根据当前项目异步刷新创建人选项。"""
        saved_uuids, saved_names = load_bi_defect_creators()
        project = self.selected_project()
        project_uuid = project.get("project_uuid", "")
        project_name = project.get("project_name", "")

        if self._async_loader is None:
            self._ensure_async_loader()

        self._async_loader.load_creator_options(
            tab_id=id(self),
            project_uuid=project_uuid,
            project_name=project_name,
        )

    def refresh_work_item_assignee_options(self) -> None:
        """根据当前项目异步刷新工作项负责人选项（与项目同源：本地快照库）。"""
        project = self.selected_work_item_project()
        project_uuid = project.get("project_uuid", "")
        project_name = project.get("project_name", "")

        if self._async_loader is None:
            self._ensure_async_loader()

        self._async_loader.load_assignee_options(
            tab_id=id(self),
            project_uuid=project_uuid,
            project_name=project_name,
        )

    def _on_creator_options_loaded(self, _tab_id: int, options: list[dict[str, Any]]) -> None:
        """创建人选项异步加载完成回调。"""
        saved_uuids, saved_names = load_bi_defect_creators()
        self._suppress_creator_signal = True
        for bar in self._bars:
            if not bar.include_creator_filter or bar.creator_filter is None:
                continue
            bar.creator_filter.set_options(
                options,
                preferred_uuids=saved_uuids,
                preferred_names=saved_names,
            )
        self._suppress_creator_signal = False

    def _on_assignee_options_loaded(self, _tab_id: int, options: list[dict[str, Any]]) -> None:
        """工作项负责人选项异步加载完成回调。"""
        saved_uuids, saved_names = load_bi_work_item_assignees()
        self._suppress_assignee_signal = True
        for bar in self._bars:
            if not bar.include_member_filter or bar.assignee_filter is None:
                continue
            if not options:
                bar.assignee_filter.set_empty_state("暂无负责人", enabled=False)
            else:
                bar.assignee_filter.set_options(
                    options,
                    preferred_uuids=saved_uuids,
                    preferred_names=saved_names,
                )
        self._suppress_assignee_signal = False
        # 选项回填后同步内存选中，并刷新年/月依赖
        for bar in self._bars:
            if bar.include_member_filter and bar.assignee_filter is not None:
                self._sync_work_item_assignees_from_bar(bar)
                break
        self.refresh_work_item_period_options()

    def refresh_escape_defect_filter_options(self) -> None:
        """根据当前项目异步刷新软件问题分类 / 缺陷所属阶段选项。"""
        project = self.selected_project()
        project_uuid = project.get("project_uuid", "")
        project_name = project.get("project_name", "")

        if not project_uuid and not project_name:
            self._apply_escape_defect_options([], [], [], {})
            return

        if self._async_loader is None:
            self._ensure_async_loader()

        self._escape_defect_options_request_id += 1
        request_id = self._escape_defect_options_request_id
        loader = self._ensure_async_loader()
        loader.load_escape_defect_options(project_uuid, project_name, request_id)

    def _on_escape_defect_options_loaded(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        if int(payload.get("request_id", -1)) != self._escape_defect_options_request_id:
            return
        categories = list(payload.get("software_problem_categories") or [])
        stages = list(payload.get("defect_stages") or [])
        levels = list(payload.get("defect_levels") or [])
        saved_categories, saved_stages, saved_levels = load_bi_escape_defect_filters()
        self._apply_escape_defect_options(
            categories,
            stages,
            levels,
            {
                "preferred_categories": saved_categories,
                "preferred_stages": saved_stages,
                "preferred_levels": saved_levels,
            },
        )

    def _apply_escape_defect_options(
        self,
        category_options: list,
        stage_options: list,
        level_options: list,
        preferred: dict,
    ) -> None:
        category_values = {
            str(item.get("value", "") or "").strip()
            for item in (category_options or [])
            if isinstance(item, dict) and str(item.get("value", "") or "").strip()
        }
        stage_values = {
            str(item.get("value", "") or "").strip()
            for item in (stage_options or [])
            if isinstance(item, dict) and str(item.get("value", "") or "").strip()
        }
        level_values = {
            str(item.get("value", "") or "").strip()
            for item in (level_options or [])
            if isinstance(item, dict) and str(item.get("value", "") or "").strip()
        }
        preferred_categories = [
            str(value).strip()
            for value in (preferred.get("preferred_categories") or [])
            if str(value).strip() and str(value).strip() in category_values
        ]
        preferred_stages = [
            str(value).strip()
            for value in (preferred.get("preferred_stages") or [])
            if str(value).strip() and str(value).strip() in stage_values
        ]
        preferred_levels = [
            str(value).strip()
            for value in (preferred.get("preferred_levels") or [])
            if str(value).strip() and str(value).strip() in level_values
        ]
        # 合并当前条 live 选中（且仍存在于新选项中），避免异步回填清空用户刚选的分类
        for bar in self._bars:
            if not bar.include_escape_defect_filters:
                continue
            preferred_categories = list(
                dict.fromkeys(
                    preferred_categories
                    + [
                        value
                        for value in self._live_escape_categories_from_bar(bar)
                        if value in category_values
                    ]
                )
            )
            preferred_stages = list(
                dict.fromkeys(
                    preferred_stages
                    + [
                        value
                        for value in self._live_escape_stages_from_bar(bar)
                        if value in stage_values
                    ]
                )
            )
            preferred_levels = list(
                dict.fromkeys(
                    preferred_levels
                    + [
                        value
                        for value in self._live_escape_levels_from_bar(bar)
                        if value in level_values
                    ]
                )
            )
            break
        self._suppress_escape_defect_signal = True
        for bar in self._bars:
            if not bar.include_escape_defect_filters:
                continue
            if bar.software_problem_category_filter is not None:
                bar.software_problem_category_filter.set_options(
                    category_options,
                    preferred_uuids=preferred_categories,
                    preferred_names=preferred_categories,
                )
            if bar.defect_stage_filter is not None:
                bar.defect_stage_filter.set_options(
                    stage_options,
                    preferred_uuids=preferred_stages,
                    preferred_names=preferred_stages,
                )
            if bar.defect_level_filter is not None:
                bar.defect_level_filter.set_options(
                    level_options,
                    preferred_uuids=preferred_levels,
                    preferred_names=preferred_levels,
                )
        self._suppress_escape_defect_signal = False
        # 以 UI 实际选中为准：禁止「框显示已选、查询/摘要仍按未筛选」
        applied_categories: list[str] = []
        applied_stages: list[str] = []
        applied_levels: list[str] = []
        for bar in self._bars:
            if not bar.include_escape_defect_filters:
                continue
            applied_categories = self._live_escape_categories_from_bar(bar)
            applied_stages = self._live_escape_stages_from_bar(bar)
            applied_levels = self._live_escape_levels_from_bar(bar)
            break
        previous = (
            tuple(self._software_problem_categories),
            tuple(self._defect_stage_values),
            tuple(self._defect_level_values),
        )
        self._software_problem_categories = list(applied_categories)
        self._defect_stage_values = list(applied_stages)
        self._defect_level_values = list(applied_levels)
        save_bi_escape_defect_filters(
            software_problem_categories=applied_categories,
            defect_stage_values=applied_stages,
            defect_level_values=applied_levels,
        )
        current = (
            tuple(self._software_problem_categories),
            tuple(self._defect_stage_values),
            tuple(self._defect_level_values),
        )
        # 选项回填后按 UI 真实选中重算；无变化且无选中时不刷，避免空选项空转
        if current != previous or applied_categories or applied_stages or applied_levels:
            self.filters_changed.emit()

    def _on_async_loader_error(self, error_type: str, error_msg: str) -> None:
        """异步加载错误回调。"""
        from components.alm.http.alm_logging import global_logger

        global_logger.warning("[BI] async loader error type=%s: %s", error_type, error_msg)

    def refresh_work_item_period_options(self) -> None:
        """异步刷新工作项创建时间周期选项。"""
        saved_years, saved_months = load_bi_work_item_created_period()
        project = self.selected_work_item_project()
        assign_uuids, assign_names = self.resolved_work_item_assignee_filters()
        project_uuid = project.get("project_uuid", "")
        project_name = project.get("project_name", "")

        if self._async_loader is None:
            self._ensure_async_loader()

        self._async_loader.load_period_options(
            tab_id=id(self),
            project_uuid=project_uuid,
            project_name=project_name,
            assign_uuids=assign_uuids,
            assign_names=assign_names,
        )

    def _on_period_options_loaded(self, _tab_id: int, years: list[int]) -> None:
        """工作项周期选项异步加载完成回调。"""
        saved_years, saved_months = load_bi_work_item_created_period()
        project = self.selected_work_item_project()
        assign_uuids, assign_names = self.resolved_work_item_assignee_filters()

        self._suppress_period_signal = True
        for bar in self._bars:
            if not bar.include_work_item_created_period or bar.created_period_filter is None:
                continue
            bar.created_period_filter.set_query_scope(
                project_uuid=project.get("project_uuid", ""),
                project_name=project.get("project_name", ""),
                assign_uuids=assign_uuids,
                assign_names=assign_names,
            )
            bar.created_period_filter.set_year_options(
                years,
                preferred_years=saved_years,
                preferred_months=saved_months,
            )
        self._suppress_period_signal = False

    def register_bar(self, bar: BiScopeFilterBar) -> None:
        if bar not in self._bars:
            self._bars.append(bar)
        bar.bind_controller(self)
        if bar.include_member_filter and bar.assignee_filter is not None:
            self._suppress_assignee_signal = True
            bar.assignee_filter.set_options(
                [],
                preferred_uuids=[a.get("assign_uuid", "") for a in self._work_item_assignees],
                preferred_names=[a.get("assign_name", "") for a in self._work_item_assignees],
            )
            self._suppress_assignee_signal = False
            self.refresh_work_item_assignee_options()
        if bar.include_creator_filter and bar.creator_filter is not None:
            self._suppress_creator_signal = True
            bar.creator_filter.set_options(
                [],
                preferred_uuids=[c.get("owner_uuid", "") for c in self._defect_creators],
                preferred_names=[c.get("owner_name", "") for c in self._defect_creators],
            )
            self._suppress_creator_signal = False
            self.refresh_defect_creator_options()
        if bar.include_escape_defect_filters:
            # 等异步选项就绪再回填选中，避免空 options + preferred 造成「显示已选但未生效」
            self.refresh_escape_defect_filter_options()
        if bar.include_escape_created_period and bar.escape_created_period_filter is not None:
            saved_years, saved_quarters = load_bi_escape_created_period()
            # 用持久化年份作临时选项，避免先清空再异步回填导致「请先选择年份」
            seed_years = [int(value) for value in saved_years if str(value).isdigit()]
            self._suppress_escape_period_signal = True
            bar.escape_created_period_filter.set_year_options(
                seed_years,
                preferred_years=saved_years,
                preferred_quarters=saved_quarters,
            )
            self._suppress_escape_period_signal = False
            if seed_years:
                self._escape_years = [
                    int(value) for value in saved_years if str(value).isdigit()
                ]
                self._escape_quarters = [
                    int(value)
                    for value in saved_quarters
                    if str(value).isdigit() and 1 <= int(value) <= 4
                ]
            self.refresh_escape_period_options()
        if bar.include_work_item_created_period:
            self.refresh_work_item_period_options()

    def set_active_bar(self, bar: BiScopeFilterBar | None) -> None:
        """将后续 selected_filters 锚定到指定筛选条（切页/刷逃逸图前调用）。"""
        if bar is not None and bar in self._bars:
            self._active_bar = bar

    def selected_filters(
        self,
        *,
        source_bar: BiScopeFilterBar | None = None,
    ) -> dict[str, str | list[str]]:
        bar = source_bar if source_bar is not None else self._resolve_source_bar()
        saved = load_bi_filter_state()
        if bar is None:
            owner_uuids, owner_names = self.resolved_defect_creator_filters()
            return {
                "project_uuid": str(saved.get("project_uuid", "") or "").strip(),
                "project_name": str(saved.get("project_name", "") or "").strip(),
                "sprint_uuid": str(saved.get("sprint_uuid", "") or "").strip(),
                "sprint_name": str(saved.get("sprint_name", "") or "").strip(),
                "created_start": str(saved.get("created_start", "") or "").strip(),
                "created_end": str(saved.get("created_end", "") or "").strip(),
                "owner_uuids": owner_uuids,
                "owner_names": owner_names,
                "software_problem_category_values": [],
                "defect_stage_values": [],
                "defect_level_values": [],
                "escape_years": [],
                "escape_quarters": [],
            }
        filters = bar.read_filters()
        escape_scope_bar = bool(
            bar.include_escape_defect_filters or bar.include_escape_created_period
        )
        if bar.sprint_multi_select:
            # 多选迭代预览条：单迭代字段回退到共享持久化
            filters["sprint_uuid"] = str(saved.get("sprint_uuid", "") or "").strip()
            filters["sprint_name"] = str(saved.get("sprint_name", "") or "").strip()
        elif not bar.include_sprint_filter:
            if escape_scope_bar:
                # 逃逸页隐藏迭代：按全部迭代口径，勿串用邮件页持久化迭代
                filters["sprint_uuid"] = ""
                filters["sprint_name"] = ""
            else:
                # 无迭代组件的条：不覆盖共享持久化的迭代选择
                filters["sprint_uuid"] = str(saved.get("sprint_uuid", "") or "").strip()
                filters["sprint_name"] = str(saved.get("sprint_name", "") or "").strip()
        if not bar.include_created_date:
            filters["created_start"] = str(saved.get("created_start", "") or "").strip()
            filters["created_end"] = str(saved.get("created_end", "") or "").strip()
        if bar.include_creator_filter:
            owner_uuids, owner_names = self._live_creators_from_bar(bar)
        elif escape_scope_bar:
            # 逃逸页隐藏创建人：按全部创建人口径
            owner_uuids, owner_names = [], []
        else:
            owner_uuids, owner_names = self.resolved_defect_creator_filters()
        filters["owner_uuids"] = owner_uuids
        filters["owner_names"] = owner_names
        # 逃逸专用字段：优先读本条 live UI，避免「全部」空选仍沿用旧缓存
        if bar.include_escape_defect_filters:
            filters["software_problem_category_values"] = self._live_escape_categories_from_bar(bar)
            filters["defect_stage_values"] = self._live_escape_stages_from_bar(bar)
            filters["defect_level_values"] = self._live_escape_levels_from_bar(bar)
        else:
            filters["software_problem_category_values"] = []
            filters["defect_stage_values"] = []
            filters["defect_level_values"] = []
        if bar.include_escape_created_period and bar.escape_created_period_filter is not None:
            # 锚定当前条 live UI，避免扫到其它 bar / 空选回退旧缓存
            period = bar.escape_created_period_filter
            years = list(period.selected_years())
            if not years:
                available = list(getattr(period, "_available_years", None) or [])
                if not available and self._escape_years:
                    # 年选项尚未就绪时短暂回填，避免切页瞬间空年清图
                    years = sorted({int(value) for value in self._escape_years}, reverse=True)
            filters["escape_years"] = years
            # 空季度 = 全部季度（禁止回退 _escape_quarters）
            filters["escape_quarters"] = list(period.selected_quarters()) if years else []
        else:
            filters["escape_years"] = []
            filters["escape_quarters"] = []
        return filters

    def selected_scope(self) -> dict[str, str]:
        return dict(self.selected_filters())

    def selected_project(self) -> dict[str, str]:
        filters = self.selected_filters()
        return {
            "project_uuid": filters.get("project_uuid", ""),
            "project_name": filters.get("project_name", ""),
        }

    def invalidate_scope_cache(self) -> None:
        self._scope_cache_valid = False
        self._sprint_options_cache_key = None

    def refresh_scope_options(self, *, force: bool = False) -> None:
        signature = self._filter_signature()
        if not force and self._scope_cache_valid and signature == self._cached_filter_signature:
            return

        saved = load_bi_filter_state()
        self._suppress_date_signal = True
        for bar in self._bars:
            if bar.include_created_date:
                bar.created_date_range.set_date_range(
                    saved.get("created_start", ""),
                    saved.get("created_end", ""),
                )
        self._suppress_date_signal = False

        preferred = {
            "project_uuid": saved.get("project_uuid", ""),
            "project_name": saved.get("project_name", ""),
            "sprint_uuid": saved.get("sprint_uuid", ""),
            "sprint_name": saved.get("sprint_name", ""),
            "preview_sprint_uuids": list(saved.get("preview_sprint_uuids", []) or []),
            "preview_sprint_names": list(saved.get("preview_sprint_names", []) or []),
        }
        loader = self._ensure_async_loader()
        loader.load_project_options(preferred)

    def _on_project_options_loaded(self, payload: object) -> None:
        data = payload if isinstance(payload, dict) else {}
        options = data.get("options") if isinstance(data.get("options"), list) else []
        preferred = data.get("preferred") if isinstance(data.get("preferred"), dict) else {}
        self.set_project_options(
            options,
            preferred_uuid=str(preferred.get("project_uuid", "") or ""),
            preferred_name=str(preferred.get("project_name", "") or ""),
            preferred_sprint_uuid=str(preferred.get("sprint_uuid", "") or ""),
            preferred_sprint_name=str(preferred.get("sprint_name", "") or ""),
            preferred_preview_sprint_uuids=list(
                preferred.get("preview_sprint_uuids", []) or []
            ),
            preferred_preview_sprint_names=list(
                preferred.get("preview_sprint_names", []) or []
            ),
        )
        self._scope_cache_valid = True
        self._cached_filter_signature = self._filter_signature()
        self.refresh_work_item_period_options()

    def refresh_scope_options_on_page_switch(self) -> bool:
        previous = self._cached_filter_signature
        self.refresh_scope_options()
        return self._cached_filter_signature != previous

    def set_project_options(
        self,
        options: list[dict[str, Any]],
        *,
        preferred_uuid: str = "",
        preferred_name: str = "",
        preferred_sprint_uuid: str = "",
        preferred_sprint_name: str = "",
        preferred_preview_sprint_uuids: list[str] | None = None,
        preferred_preview_sprint_names: list[str] | None = None,
    ) -> None:
        self._project_options = list(options or [])
        previous_filters = self.selected_filters()
        self._suppress_project_signal = True

        if not self._project_options:
            for bar in self._bars:
                bar.project_combo.set_empty_state(_EMPTY_PROJECT_PLACEHOLDER, enabled=False)
            self._suppress_project_signal = False
            self._set_sprint_placeholder(_EMPTY_SPRINT_PLACEHOLDER, enabled=False)
            if self.selected_filters() != previous_filters:
                self._persist_and_emit_filters(refresh_metrics=False)
            return

        for bar in self._bars:
            bar.project_combo.set_options(
                self._project_options,
                preferred_uuid=preferred_uuid,
                preferred_name=preferred_name,
            )
        self._suppress_project_signal = False

        project = self.selected_project()
        use_saved_sprint = self._project_selected(project) and self._project_matches_saved(
            project,
            {"project_uuid": preferred_uuid, "project_name": preferred_name},
        )
        self._reload_sprint_options(
            project,
            preferred_uuid=preferred_sprint_uuid if use_saved_sprint else "",
            preferred_name=preferred_sprint_name if use_saved_sprint else "",
            preferred_preview_uuids=preferred_preview_sprint_uuids if use_saved_sprint else [],
            preferred_preview_names=preferred_preview_sprint_names if use_saved_sprint else [],
        )

        if self.selected_filters() != previous_filters:
            self._persist_and_emit_filters()

    def sync_all_bars(self) -> None:
        """切换子页时把持久化筛选同步到各筛选条 UI。"""
        if self._scope_cache_valid and self._project_options:
            self._sync_all_bars_from_cache()
            return
        self.refresh_scope_options(force=True)

    def _sync_all_bars_from_cache(self) -> None:
        saved = load_bi_filter_state()
        self._suppress_date_signal = True
        for bar in self._bars:
            if bar.include_created_date:
                bar.created_date_range.set_date_range(
                    saved.get("created_start", ""),
                    saved.get("created_end", ""),
                )
        self._suppress_date_signal = False

        preferred_uuid = str(saved.get("project_uuid", "") or "").strip()
        preferred_name = str(saved.get("project_name", "") or "").strip()
        self._suppress_project_signal = True
        for bar in self._bars:
            bar.project_combo.set_options(
                self._project_options,
                preferred_uuid=preferred_uuid,
                preferred_name=preferred_name,
            )
        self._suppress_project_signal = False

        project = self.selected_project()
        use_saved_sprint = self._project_selected(project) and self._project_matches_saved(
            project,
            {"project_uuid": preferred_uuid, "project_name": preferred_name},
        )
        self._reload_sprint_options(
            project,
            preferred_uuid=str(saved.get("sprint_uuid", "") or "").strip()
            if use_saved_sprint
            else "",
            preferred_name=str(saved.get("sprint_name", "") or "").strip()
            if use_saved_sprint
            else "",
            preferred_preview_uuids=list(saved.get("preview_sprint_uuids", []) or [])
            if use_saved_sprint
            else [],
            preferred_preview_names=list(saved.get("preview_sprint_names", []) or [])
            if use_saved_sprint
            else [],
            reload_from_db=False,
        )

    def on_project_selection_changed(self, bar: BiScopeFilterBar) -> None:
        if self._suppress_project_signal or not bar.project_combo.is_interactive():
            return
        self._active_bar = bar
        if bar.include_sprint_filter:
            self._reload_sprint_options(bar.read_project(), preferred_uuid="", preferred_name="")
            save_bi_preview_sprint_selection(sprint_uuids=[], sprint_names=[])
            self.preview_scope_changed.emit()
        if bar.include_creator_filter:
            self.refresh_defect_creator_options()
            save_bi_defect_creators(creator_uuids=[], creator_names=[])
        if bar.include_member_filter:
            save_bi_work_item_assignees(assign_uuids=[], assign_names=[])
            self._work_item_assignees = []
            self._suppress_assignee_signal = True
            if bar.assignee_filter is not None:
                bar.assignee_filter.set_empty_state("加载中…", enabled=False)
            self._suppress_assignee_signal = False
            self.refresh_work_item_assignee_options()
        if bar.include_escape_defect_filters:
            save_bi_escape_defect_filters(
                software_problem_categories=[],
                defect_stage_values=[],
                defect_level_values=[],
            )
            self._software_problem_categories = []
            self._defect_stage_values = []
            self._defect_level_values = []
            # 立刻清空 UI，避免异步选项回填时用旧 live 选中「假已选」
            self._suppress_escape_defect_signal = True
            if bar.software_problem_category_filter is not None:
                bar.software_problem_category_filter.set_empty_state(
                    "加载中…",
                    enabled=False,
                )
            if bar.defect_stage_filter is not None:
                bar.defect_stage_filter.set_empty_state(
                    "加载中…",
                    enabled=False,
                )
            if bar.defect_level_filter is not None:
                bar.defect_level_filter.set_empty_state(
                    "加载中…",
                    enabled=False,
                )
            self._suppress_escape_defect_signal = False
            self.refresh_escape_defect_filter_options()
        if bar.include_escape_created_period:
            self.refresh_escape_period_options(project=bar.read_project())
        if bar.include_work_item_created_period:
            self.refresh_work_item_period_options()
        self._persist_and_emit_filters()

    def on_defect_creator_changed(self, bar: BiScopeFilterBar) -> None:
        if self._suppress_creator_signal or bar.creator_filter is None:
            return
        self._active_bar = bar
        creators = bar.creator_filter.selected_items()
        self._defect_creators = [dict(creator) for creator in creators]
        save_bi_defect_creators(
            creator_uuids=[c.get("owner_uuid", "") for c in creators],
            creator_names=[c.get("owner_name", "") for c in creators],
        )
        if bar.include_escape_created_period:
            self.refresh_escape_period_options()
        # 只走 filters_changed，避免与 defect_creators_changed 双触发页面刷新
        self._persist_and_emit_filters()

    def on_escape_defect_filters_changed(self, bar: BiScopeFilterBar) -> None:
        if self._suppress_escape_defect_signal:
            return
        self._active_bar = bar
        categories: list[str] = []
        stages: list[str] = []
        levels: list[str] = []
        if bar.software_problem_category_filter is not None:
            categories = [
                str(item.get("value", "") or "").strip()
                for item in bar.software_problem_category_filter.selected_items()
                if str(item.get("value", "") or "").strip()
            ]
        if bar.defect_stage_filter is not None:
            stages = [
                str(item.get("value", "") or "").strip()
                for item in bar.defect_stage_filter.selected_items()
                if str(item.get("value", "") or "").strip()
            ]
        if bar.defect_level_filter is not None:
            levels = [
                str(item.get("value", "") or "").strip()
                for item in bar.defect_level_filter.selected_items()
                if str(item.get("value", "") or "").strip()
            ]
        self._software_problem_categories = categories
        self._defect_stage_values = stages
        self._defect_level_values = levels
        save_bi_escape_defect_filters(
            software_problem_categories=categories,
            defect_stage_values=stages,
            defect_level_values=levels,
        )
        # 只走 filters_changed，避免与 escape_defect_filters_changed 双触发
        self._persist_and_emit_filters()

    def on_escape_period_changed(self, bar: BiScopeFilterBar) -> None:
        if self._suppress_escape_period_signal or bar.escape_created_period_filter is None:
            return
        self._active_bar = bar
        years = bar.escape_created_period_filter.selected_years()
        quarters = bar.escape_created_period_filter.selected_quarters()
        self._escape_years = list(years)
        self._escape_quarters = list(quarters)
        save_bi_escape_created_period(
            years=[str(year) for year in years],
            quarters=[str(quarter) for quarter in quarters],
        )
        # 只走 filters_changed，避免与 escape_period_changed 双触发
        self._persist_and_emit_filters()

    def on_sprint_selection_changed(self, bar: BiScopeFilterBar) -> None:
        if self._suppress_sprint_signal or not bar.include_sprint_filter:
            return
        if bar.sprint_selector is None or not bar.sprint_selector.is_interactive():
            return
        self._active_bar = bar
        if bar.sprint_multi_select:
            self._persist_preview_sprint_selection(bar)
            return
        self._persist_and_emit_filters()

    def selected_preview_sprints(self) -> list[dict[str, str]]:
        for bar in self._bars:
            if bar.sprint_multi_select:
                return bar.read_sprint_items()
        saved = load_bi_filter_state()
        uuids = list(saved.get("preview_sprint_uuids", []) or [])
        names = list(saved.get("preview_sprint_names", []) or [])
        items: list[dict[str, str]] = []
        for index, uuid in enumerate(uuids):
            name = names[index] if index < len(names) else ""
            if uuid or name:
                items.append({"sprint_uuid": uuid, "sprint_name": name})
        return items

    def resolved_escape_chart_sprints(self) -> list[dict[str, str]]:
        """逃逸率柱状图横轴：已选迭代，或项目下全部迭代。"""
        filters = self.selected_filters()
        sprint_uuid = str(filters.get("sprint_uuid", "") or "").strip()
        sprint_name = str(filters.get("sprint_name", "") or "").strip()
        if sprint_uuid or sprint_name:
            return [{"sprint_uuid": sprint_uuid, "sprint_name": sprint_name}]
        items: list[dict[str, str]] = []
        for option in self._sprint_options:
            if not isinstance(option, dict):
                continue
            uuid = str(option.get("sprint_uuid", "") or option.get("uuid", "") or "").strip()
            name = str(option.get("sprint_name", "") or option.get("name", "") or "").strip()
            if uuid or name:
                items.append({"sprint_uuid": uuid, "sprint_name": name})
        return items

    def selected_preview_project(self) -> dict[str, str]:
        for bar in self._bars:
            if bar.sprint_multi_select:
                return bar.read_project()
        filters = self.selected_filters()
        return {
            "project_uuid": filters.get("project_uuid", ""),
            "project_name": filters.get("project_name", ""),
        }

    def selected_work_item_project(self) -> dict[str, str]:
        for bar in self._bars:
            if bar.include_member_filter and not bar.include_sprint_filter:
                return bar.read_project()
        return self.selected_preview_project()

    def on_created_date_changed(self, bar: BiScopeFilterBar) -> None:
        if self._suppress_date_signal:
            return
        self._active_bar = bar
        self._persist_and_emit_filters()

    def on_work_item_members_changed(self, bar: BiScopeFilterBar) -> None:
        if self._suppress_assignee_signal or bar.assignee_filter is None:
            return
        self._active_bar = bar
        self._sync_work_item_assignees_from_bar(bar)
        self.refresh_work_item_period_options()
        self.work_item_members_changed.emit()

    def _sync_work_item_assignees_from_bar(self, bar: BiScopeFilterBar) -> None:
        if bar.assignee_filter is None:
            return
        assignees = bar.assignee_filter.selected_items()
        self._work_item_assignees = [dict(item) for item in assignees]
        save_bi_work_item_assignees(
            assign_uuids=[str(item.get("assign_uuid", "") or "").strip() for item in assignees],
            assign_names=[str(item.get("assign_name", "") or "").strip() for item in assignees],
        )

    def on_work_item_period_changed(self, bar: BiScopeFilterBar) -> None:
        if self._suppress_period_signal or bar.created_period_filter is None:
            return
        self._active_bar = bar
        years = [str(year) for year in bar.created_period_filter.selected_years()]
        months = (
            [f"{month:02d}" for month in bar.created_period_filter.selected_months()]
            if len(years) == 1
            else []
        )
        save_bi_work_item_created_period(years=years, months=months)
        self.work_item_period_changed.emit()

    def _resolve_source_bar(self) -> BiScopeFilterBar | None:
        if self._active_bar is not None:
            return self._active_bar
        for bar in self._bars:
            if bar.project_combo.is_interactive():
                return bar
        return self._bars[0] if self._bars else None

    def _single_sprint_bars(self) -> list[BiScopeFilterBar]:
        return [
            bar
            for bar in self._bars
            if bar.include_sprint_filter and not bar.sprint_multi_select
        ]

    def _multi_sprint_bars(self) -> list[BiScopeFilterBar]:
        return [
            bar
            for bar in self._bars
            if bar.include_sprint_filter and bar.sprint_multi_select
        ]

    def _filter_signature(self) -> tuple[tuple[str, str], ...]:
        return tuple(sorted(self.selected_filters().items()))

    def _project_selected(self, project: dict[str, str]) -> bool:
        return bool(str(project.get("project_uuid", "") or "").strip()) or bool(
            str(project.get("project_name", "") or "").strip()
        )

    def _project_matches_saved(self, project: dict[str, str], saved: dict[str, str]) -> bool:
        project_uuid = str(project.get("project_uuid", "") or "").strip()
        project_name = str(project.get("project_name", "") or "").strip()
        saved_uuid = str(saved.get("project_uuid", "") or "").strip()
        saved_name = str(saved.get("project_name", "") or "").strip()
        if not project_uuid and not project_name and not saved_uuid and not saved_name:
            return True
        if project_uuid and saved_uuid:
            return project_uuid == saved_uuid
        return bool(project_name) and project_name == saved_name

    def _set_sprint_placeholder(self, text: str, *, enabled: bool) -> None:
        self._suppress_sprint_signal = True
        for bar in self._bars:
            if not bar.include_sprint_filter or bar.sprint_selector is None:
                continue
            bar.sprint_selector.set_empty_state(text, enabled=enabled)
        self._sprint_options = []
        self._suppress_sprint_signal = False

    def _reload_sprint_options(
        self,
        project: dict[str, str],
        *,
        preferred_uuid: str = "",
        preferred_name: str = "",
        preferred_preview_uuids: list[str] | None = None,
        preferred_preview_names: list[str] | None = None,
        reload_from_db: bool = True,
    ) -> None:
        project_uuid = str(project.get("project_uuid", "") or "").strip()
        project_name = str(project.get("project_name", "") or "").strip()
        if not project_uuid and not project_name:
            self._set_sprint_placeholder(_EMPTY_SPRINT_PLACEHOLDER, enabled=False)
            return

        cache_key = (project_uuid, project_name)
        preferred = {
            "preferred_uuid": preferred_uuid,
            "preferred_name": preferred_name,
            "preferred_preview_uuids": list(preferred_preview_uuids or []),
            "preferred_preview_names": list(preferred_preview_names or []),
        }
        if not reload_from_db and self._sprint_options_cache_key == cache_key:
            self._apply_sprint_options(self._sprint_options, preferred)
            return

        self._sprint_options_request_id += 1
        request_id = self._sprint_options_request_id
        loader = self._ensure_async_loader()
        loader.load_sprint_options(project_uuid, project_name, request_id, preferred)

    def _on_sprint_options_loaded(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        if int(payload.get("request_id", -1)) != self._sprint_options_request_id:
            return
        project_uuid = str(payload.get("project_uuid", "") or "")
        project_name = str(payload.get("project_name", "") or "")
        options = list(payload.get("options") or [])
        preferred = dict(payload.get("preferred") or {})
        self._sprint_options = options
        self._sprint_options_cache_key = (project_uuid, project_name)
        self._apply_sprint_options(options, preferred)

    def _apply_sprint_options(self, options: list, preferred: dict) -> None:
        self._suppress_sprint_signal = True
        if not options:
            self._set_sprint_placeholder(_EMPTY_SPRINT_NO_DATA, enabled=False)
            return
        preferred_uuid = str(preferred.get("preferred_uuid", "") or "")
        preferred_name = str(preferred.get("preferred_name", "") or "")
        preview_uuids = list(preferred.get("preferred_preview_uuids") or [])
        preview_names = list(preferred.get("preferred_preview_names") or [])
        for bar in self._single_sprint_bars():
            if bar.sprint_selector is None:
                continue
            bar.sprint_selector.set_options(
                options,
                preferred_uuid=preferred_uuid,
                preferred_name=preferred_name,
            )
        for bar in self._multi_sprint_bars():
            if bar.sprint_selector is None:
                continue
            bar.sprint_selector.set_options(
                options,
                preferred_uuids=preview_uuids,
                preferred_names=preview_names,
            )
        self._suppress_sprint_signal = False

    def _persist_preview_sprint_selection(self, source_bar: BiScopeFilterBar) -> None:
        items = source_bar.read_sprint_items()
        self._suppress_sprint_signal = True
        for bar in self._multi_sprint_bars():
            if bar is source_bar or bar.sprint_selector is None:
                continue
            bar.sprint_selector.apply_selection(items, emit=False)
        self._suppress_sprint_signal = False
        save_bi_preview_sprint_selection(
            sprint_uuids=[item.get("sprint_uuid", "") for item in items],
            sprint_names=[item.get("sprint_name", "") for item in items],
        )
        self.preview_scope_changed.emit()

    def _persist_and_emit_filters(self, *, refresh_metrics: bool = True) -> None:
        filters = self.selected_filters()
        save_bi_filter_selection(
            project_uuid=filters["project_uuid"],
            project_name=filters["project_name"],
            sprint_uuid=filters["sprint_uuid"],
            sprint_name=filters["sprint_name"],
            created_start=filters["created_start"],
            created_end=filters["created_end"],
        )
        self._cached_filter_signature = self._filter_signature()
        if refresh_metrics:
            self.filters_changed.emit()
        self.project_changed.emit(filters["project_uuid"], filters["project_name"])
        self.sprint_changed.emit(filters["sprint_uuid"], filters["sprint_name"])
        self.scope_changed.emit(
            filters["project_uuid"],
            filters["project_name"],
            filters["sprint_uuid"],
            filters["sprint_name"],
        )


class BiScopeFilterBar(QWidget):
    """项目 / 迭代筛选条；可选创建日期和创建人。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        include_created_date: bool = False,
        sprint_multi_select: bool = False,
        include_member_filter: bool = False,
        include_sprint_filter: bool = True,
        include_work_item_created_period: bool = False,
        include_creator_filter: bool = False,
        include_escape_defect_filters: bool = False,
        include_escape_created_period: bool = False,
        layout_profile: str = "",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiScopeFilterBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.include_created_date = bool(include_created_date)
        self.sprint_multi_select = bool(sprint_multi_select)
        self.include_member_filter = bool(include_member_filter)
        self.include_sprint_filter = bool(include_sprint_filter)
        self.include_work_item_created_period = bool(include_work_item_created_period)
        self.include_creator_filter = bool(include_creator_filter)
        self.include_escape_defect_filters = bool(include_escape_defect_filters)
        self.include_escape_created_period = bool(include_escape_created_period)
        self.layout_profile = str(layout_profile or "").strip().lower()
        self._escape_layout = self.layout_profile == "escape"
        self._controller: BiScopeFilterController | None = None
        self.assignee_filter = None
        self.sprint_selector = None
        self.created_period_filter = None
        self.escape_created_period_filter = None
        self.creator_filter = None
        self.software_problem_category_filter = None
        self.defect_stage_filter = None
        self.defect_level_filter = None
        self.created_date_range: AlmCreatedDateRangeBox | None = None

        # reflow slots: (widget, stretch, lane) lane=primary|secondary|date
        self._reflow_slots: list[tuple[QWidget, int, str]] = []
        self._reflow_mode: str | None = None
        self._reflow_debounce = UiDebounceTimer(self, self._reflow_filter_rows, delay_ms=50)

        root = QVBoxLayout(self)
        if self._escape_layout:
            root.setContentsMargins(12, 10, 12, 10)
            root.setSpacing(8)
        else:
            root.setContentsMargins(12, 10, 12, 10)
            root.setSpacing(8)

        short_label_w = 24 if self._escape_layout else _BI_FILTER_LABEL_WIDTH
        long_label_w = 72 if self._escape_layout else 84

        self._row1_host = QWidget(self)
        self._row1_host.setObjectName("BiScopeFilterRow1")
        self._row1_layout = QHBoxLayout(self._row1_host)
        self._row1_layout.setContentsMargins(0, 0, 0, 0)
        self._row1_layout.setSpacing(_BI_TOOLBAR_SPACING)

        self._row2_host = QWidget(self)
        self._row2_host.setObjectName("BiScopeFilterRow2")
        self._row2_layout = QHBoxLayout(self._row2_host)
        self._row2_layout.setContentsMargins(0, 0, 0, 0)
        self._row2_layout.setSpacing(_BI_TOOLBAR_SPACING)
        self._row2_host.hide()

        if self.include_member_filter:
            self.assignee_filter = SearchableMultiFilterCombo(
                self,
                uuid_key="assign_uuid",
                name_key="assign_name",
                placeholder="请选择负责人",
                clearable=True,
                cleared_placeholder="全部负责人",
            )
            self._configure_secondary_combo(self.assignee_filter)
            group = self._build_filter_field_group("负责人", self.assignee_filter)
            self._reflow_slots.append((group, 1, "secondary"))

        self.project_combo = SearchableFilterCombo(
            self,
            uuid_key="project_uuid",
            name_key="project_name",
            placeholder="请选择项目",
            clearable=True,
            cleared_placeholder="全部项目",
        )
        self.project_combo.setMinimumWidth(_BI_PROJECT_MIN_W)
        self.project_combo.setMaximumWidth(
            360 if self._escape_layout else _BI_PROJECT_MAX_W
        )
        self.project_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        project_group = self._build_filter_field_group(
            "项目",
            self.project_combo,
            label_width=short_label_w,
        )
        self._reflow_slots.append((project_group, 3, "primary"))

        if self.include_creator_filter:
            self.creator_filter = SearchableMultiFilterCombo(
                self,
                uuid_key="owner_uuid",
                name_key="owner_name",
                placeholder="请选择创建人",
                clearable=True,
                cleared_placeholder="全部创建人",
            )
            self._configure_secondary_combo(self.creator_filter)
            self._reflow_slots.append(
                (self._build_filter_field_group("创建人", self.creator_filter), 1, "secondary")
            )

        if self.include_work_item_created_period:
            from components.bi.bi_work_item_created_period_filter import BiWorkItemCreatedPeriodFilter

            self.created_period_filter = BiWorkItemCreatedPeriodFilter(self)
            self.created_period_filter.setMinimumWidth(260)
            self.created_period_filter.setMaximumWidth(_BI_COMBO_MAX_W + 40)
            self.created_period_filter.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
            )
            self._reflow_slots.append((self.created_period_filter, 1, "date"))

        if self.include_sprint_filter:
            if self.sprint_multi_select:
                self.sprint_selector = SearchableMultiFilterCombo(
                    self,
                    uuid_key="sprint_uuid",
                    name_key="sprint_name",
                    placeholder="请选择迭代",
                    clearable=True,
                    cleared_placeholder="全部迭代",
                )
            else:
                self.sprint_selector = SearchableFilterCombo(
                    self,
                    uuid_key="sprint_uuid",
                    name_key="sprint_name",
                    placeholder="请选择迭代",
                    clearable=True,
                    cleared_placeholder="全部迭代",
                )
            self._configure_secondary_combo(self.sprint_selector)
            self._reflow_slots.append(
                (self._build_filter_field_group("迭代", self.sprint_selector), 1, "secondary")
            )

        if self.include_created_date:
            from components.common.created_date_range import (
                DATE_BOX_WIDTH,
                LABELED_DATE_RANGE_WIDTH,
            )

            self.created_date_range = AlmCreatedDateRangeBox(self, with_field_label=True)
            self.created_date_range.setFixedWidth(LABELED_DATE_RANGE_WIDTH)
            self.created_date_range.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )
            date_box = self.created_date_range.findChild(QFrame, "CreatedDateBox")
            if date_box is not None:
                date_box.setFixedWidth(DATE_BOX_WIDTH)
                date_box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            self._reflow_slots.append((self.created_date_range, 0, "date"))

        if self.include_escape_created_period:
            from components.bi.bi_escape_created_period_filter import BiEscapeCreatedPeriodFilter

            self.escape_created_period_filter = BiEscapeCreatedPeriodFilter(self)
            self.escape_created_period_filter.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
            self._reflow_slots.append(
                (self.escape_created_period_filter, 0, "date")
            )

        root.addWidget(self._row1_host, 0)
        root.addWidget(self._row2_host, 0)

        if self.include_escape_defect_filters:
            defect_host = QWidget(self)
            defect_host.setObjectName("BiScopeFilterDefectRow")
            row2 = QHBoxLayout(defect_host)
            row2.setContentsMargins(0, 0, 0, 0)
            row2.setSpacing(8)

            self.software_problem_category_filter = SearchableMultiFilterCombo(
                self,
                uuid_key="value",
                name_key="value",
                placeholder="请选择软件问题分类",
                clearable=True,
                cleared_placeholder="全部软件问题分类",
            )
            self._configure_escape_defect_combo(
                self.software_problem_category_filter, min_w=160, max_w=220
            )
            row2.addWidget(
                self._build_filter_field_group(
                    "软件问题分类",
                    self.software_problem_category_filter,
                    label_width=long_label_w,
                ),
                0,
            )
            row2.addWidget(self._build_filter_section_separator(), 0, Qt.AlignmentFlag.AlignVCenter)

            self.defect_stage_filter = SearchableMultiFilterCombo(
                self,
                uuid_key="value",
                name_key="value",
                placeholder="请选择缺陷所属阶段",
                clearable=True,
                cleared_placeholder="全部缺陷所属阶段",
            )
            self._configure_escape_defect_combo(
                self.defect_stage_filter, min_w=160, max_w=220
            )
            row2.addWidget(
                self._build_filter_field_group(
                    "缺陷所属阶段",
                    self.defect_stage_filter,
                    label_width=long_label_w,
                ),
                0,
            )
            row2.addWidget(self._build_filter_section_separator(), 0, Qt.AlignmentFlag.AlignVCenter)

            self.defect_level_filter = SearchableMultiFilterCombo(
                self,
                uuid_key="value",
                name_key="value",
                placeholder="请选择缺陷等级",
                clearable=True,
                cleared_placeholder="全部缺陷等级",
            )
            self._configure_escape_defect_combo(
                self.defect_level_filter, min_w=120, max_w=160
            )
            row2.addWidget(
                self._build_filter_field_group(
                    "缺陷等级",
                    self.defect_level_filter,
                    label_width=long_label_w,
                ),
                0,
            )
            row2.addStretch(1)
            root.addWidget(defect_host, 0)

        self._apply_shell_stylesheet()
        self._reflow_filter_rows()

    @staticmethod
    def _configure_secondary_combo(combo: QWidget) -> None:
        combo.setMinimumWidth(_BI_COMBO_MIN_W)
        combo.setMaximumWidth(_BI_COMBO_MAX_W)
        combo.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    @staticmethod
    def _configure_escape_defect_combo(combo: QWidget, *, min_w: int, max_w: int) -> None:
        combo.setMinimumWidth(min_w)
        combo.setMaximumWidth(max_w)
        combo.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def _clear_box_layout(self, layout: QHBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is None:
                continue
            if widget.objectName() == "AlmFilterSectionSeparator":
                widget.deleteLater()
            else:
                widget.setParent(self)

    def _append_slot_row(
        self,
        layout: QHBoxLayout,
        slots: list[tuple[QWidget, int, str]],
        *,
        with_separators: bool,
        pack_left: bool = True,
    ) -> None:
        """左对齐紧凑排布：仅项目可伸展（受 maxWidth 约束），余量交给尾部 stretch。"""
        for index, (widget, _stretch, lane) in enumerate(slots):
            if with_separators and index > 0:
                layout.addWidget(
                    self._build_filter_section_separator(),
                    0,
                    Qt.AlignmentFlag.AlignVCenter,
                )
            if lane == "primary":
                layout.addWidget(widget, 1)
            elif lane == "date" and not self._escape_layout:
                # 邮件页创建日期 Fixed，其它 date 类（工作项周期）紧凑
                stretch = 0
                layout.addWidget(widget, stretch, Qt.AlignmentFlag.AlignVCenter)
            else:
                layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        if pack_left:
            layout.addStretch(1)

    def _slot_min_width(self, widget: QWidget, lane: str) -> int:
        """估算筛选项在单行中的最小占位宽。"""
        hint = max(int(widget.minimumWidth()), int(widget.minimumSizeHint().width()), 0)
        if hint > 0:
            return hint
        if lane == "primary":
            return _BI_FILTER_LABEL_WIDTH + _BI_FILTER_GROUP_SPACING + _BI_PROJECT_MIN_W
        if lane == "date":
            return 280
        return _BI_FILTER_LABEL_WIDTH + _BI_FILTER_GROUP_SPACING + _BI_COMBO_MIN_W

    def _estimate_slots_row_width(self, slots: list[tuple[QWidget, int, str]]) -> int:
        if not slots:
            return 0
        total = 0
        for index, (widget, _stretch, lane) in enumerate(slots):
            if index > 0:
                total += _BI_TOOLBAR_SPACING + _BI_SEPARATOR_WIDTH
            total += self._slot_min_width(widget, lane)
        return total + _BI_REFLOW_FIT_SLACK

    def _can_fit_single_row(self, available: int) -> bool:
        """能一行放下则一行；仅当内容最小宽明显超出可用宽才折行。"""
        if available <= 0:
            return True
        needed = self._estimate_slots_row_width(list(self._reflow_slots))
        return available >= needed

    def _reflow_filter_rows(self) -> None:
        if not self._reflow_slots:
            return
        # 可用宽：去掉外壳左右 padding
        pad = 24
        available = max(0, self.width() - pad)
        # escape：主区始终单行（缺陷筛选另占次行）
        if self._escape_layout:
            wide = True
        else:
            wide = self._can_fit_single_row(available)
        mode = "wide" if wide else "narrow"
        if mode == self._reflow_mode and self._row1_layout.count() > 0:
            return
        self._reflow_mode = mode

        self._clear_box_layout(self._row1_layout)
        self._clear_box_layout(self._row2_layout)

        primary = [s for s in self._reflow_slots if s[2] == "primary"]
        dates = [s for s in self._reflow_slots if s[2] == "date"]
        secondary = [s for s in self._reflow_slots if s[2] == "secondary"]

        if wide:
            self._append_slot_row(
                self._row1_layout, list(self._reflow_slots), with_separators=True
            )
            self._row2_host.hide()
        else:
            row1_slots = primary + dates
            self._append_slot_row(self._row1_layout, row1_slots, with_separators=True)
            if secondary:
                self._append_slot_row(self._row2_layout, secondary, with_separators=True)
                self._row2_host.show()
            else:
                self._row2_host.hide()

        field_style = alm_filter_field_control_stylesheet()
        for separator in self.findChildren(QLabel, "AlmFilterSectionSeparator"):
            separator.setStyleSheet(field_style)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reflow_debounce.schedule()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._reflow_filter_rows()

    def bind_controller(self, controller: BiScopeFilterController) -> None:
        self._controller = controller
        if self.assignee_filter is not None:
            self.assignee_filter.selection_changed.connect(self._on_members_changed)
        self.project_combo.selection_changed.connect(self._on_project_changed)
        if self.creator_filter is not None:
            self.creator_filter.selection_changed.connect(self._on_creator_changed)
        if self.software_problem_category_filter is not None:
            self.software_problem_category_filter.selection_changed.connect(
                self._on_escape_defect_filters_changed
            )
        if self.defect_stage_filter is not None:
            self.defect_stage_filter.selection_changed.connect(
                self._on_escape_defect_filters_changed
            )
        if self.defect_level_filter is not None:
            self.defect_level_filter.selection_changed.connect(
                self._on_escape_defect_filters_changed
            )
        if self.sprint_selector is not None:
            self.sprint_selector.selection_changed.connect(self._on_sprint_changed)
        if self.created_date_range is not None:
            self.created_date_range.date_range_changed.connect(self._on_date_changed)
        if self.created_period_filter is not None:
            self.created_period_filter.selection_changed.connect(self._on_period_changed)
        if self.escape_created_period_filter is not None:
            self.escape_created_period_filter.selection_changed.connect(
                self._on_escape_period_changed
            )

    def read_sprint_items(self) -> list[dict[str, str]]:
        if self.sprint_selector is None:
            return []
        if self.sprint_multi_select and isinstance(self.sprint_selector, SearchableMultiFilterCombo):
            return self.sprint_selector.selected_items()
        selected = self.sprint_selector.selected()
        uuid = str(selected.get("sprint_uuid", "") or "").strip()
        name = str(selected.get("sprint_name", "") or "").strip()
        if not uuid and not name:
            return []
        return [{"sprint_uuid": uuid, "sprint_name": name}]

    def read_project(self) -> dict[str, str]:
        return self.project_combo.selected()

    def read_filters(self) -> dict[str, str]:
        project = self.project_combo.selected()
        sprint_uuid = ""
        sprint_name = ""
        if self.sprint_selector is not None:
            sprint = self.sprint_selector.selected()
            sprint_uuid = sprint.get("sprint_uuid", "")
            sprint_name = sprint.get("sprint_name", "")
        created_start = ""
        created_end = ""
        if self.created_date_range is not None:
            created_start, created_end = self.created_date_range.selected_range()
        return {
            "project_uuid": project.get("project_uuid", ""),
            "project_name": project.get("project_name", ""),
            "sprint_uuid": sprint_uuid,
            "sprint_name": sprint_name,
            "created_start": created_start,
            "created_end": created_end,
        }

    def _apply_shell_stylesheet(self) -> None:
        from components.bi.bi_metric_styles import bi_scope_filter_bar_stylesheet

        self.setStyleSheet(bi_scope_filter_bar_stylesheet(escape_layout=self._escape_layout))

    def apply_theme(self) -> None:
        self._apply_shell_stylesheet()
        field_style = alm_filter_field_control_stylesheet()
        for label in self.findChildren(QLabel, "AlmFilterFieldLabel"):
            label.setStyleSheet(field_style)
        for separator in self.findChildren(QLabel, "AlmFilterSectionSeparator"):
            separator.setStyleSheet(field_style)
        self.project_combo.apply_theme()
        if self.creator_filter is not None:
            self.creator_filter.apply_theme()
        if self.software_problem_category_filter is not None:
            self.software_problem_category_filter.apply_theme()
        if self.defect_stage_filter is not None:
            self.defect_stage_filter.apply_theme()
        if self.defect_level_filter is not None:
            self.defect_level_filter.apply_theme()
        if self.sprint_selector is not None:
            self.sprint_selector.apply_theme()
        if self.created_date_range is not None:
            self.created_date_range.apply_theme()
        if self.assignee_filter is not None:
            self.assignee_filter.apply_theme()
        if self.created_period_filter is not None:
            self.created_period_filter.apply_theme()
        if self.escape_created_period_filter is not None:
            self.escape_created_period_filter.apply_theme()

    def _on_members_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_work_item_members_changed(self)

    def _on_project_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_project_selection_changed(self)

    def _on_creator_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_defect_creator_changed(self)

    def _on_escape_defect_filters_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_escape_defect_filters_changed(self)

    def _on_sprint_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_sprint_selection_changed(self)

    def _on_date_changed(self, _start: str, _end: str) -> None:
        if self._controller is not None:
            self._controller.on_created_date_changed(self)

    def _on_period_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_work_item_period_changed(self)

    def _on_escape_period_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_escape_period_changed(self)

    @staticmethod
    def _build_filter_section_separator() -> QLabel:
        from components.common.filter_field_group import build_filter_section_separator

        return build_filter_section_separator(width=_BI_SEPARATOR_WIDTH)

    @classmethod
    def _build_filter_field_group(
        cls,
        label_text: str,
        control: QWidget,
        *,
        label_width: int = _BI_FILTER_LABEL_WIDTH,
    ) -> QWidget:
        from components.common.filter_field_group import build_filter_field_group

        return build_filter_field_group(
            label_text,
            control,
            label_width=label_width,
            spacing=_BI_FILTER_GROUP_SPACING,
        )
