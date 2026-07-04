"""BI 工作区共用：项目 / 迭代 / 创建日期筛选条与状态。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt, QObject, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from components.common.alm_created_date_range import AlmCreatedDateRangeBox
from components.common.searchable_filter_combo import SearchableFilterCombo, SearchableMultiFilterCombo
from components.http.alm_list_styles import alm_filter_field_control_stylesheet
from components.http.alm_filter_store import (
    MEMBER_KIND_KEY,
    MEMBER_KIND_USER_GROUP,
    member_record_identity,
    normalize_member_record,
)
from components.http.bi_filter_store import (
    load_bi_defect_creators,
    load_bi_filter_state,
    load_bi_work_item_created_period,
    load_bi_work_item_members,
    save_bi_defect_creators,
    save_bi_filter_selection,
    save_bi_preview_sprint_selection,
    save_bi_work_item_created_period,
    save_bi_work_item_members,
)

_EMPTY_PROJECT_PLACEHOLDER = "暂无项目（请先同步缺陷数据）"
_EMPTY_SPRINT_PLACEHOLDER = "请先选择项目"
_EMPTY_SPRINT_NO_DATA = "暂无迭代数据"

_BI_FILTER_LABEL_WIDTH = 40
_BI_FILTER_GROUP_SPACING = 4
_BI_TOOLBAR_SPACING = 10


class BiScopeFilterController(QObject):
    """各 BI 子页共用一套筛选状态，变更后持久化并同步所有已挂载的筛选条。"""

    filters_changed = pyqtSignal()
    preview_scope_changed = pyqtSignal()
    work_item_members_changed = pyqtSignal()
    work_item_period_changed = pyqtSignal()
    defect_creators_changed = pyqtSignal()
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
        self._suppress_member_signal = False
        self._suppress_period_signal = False
        self._suppress_creator_signal = False
        self._active_bar: BiScopeFilterBar | None = None
        self._member_search_callback = None
        self._user_group_records: list[dict[str, str]] = []
        self._work_item_members = load_bi_work_item_members()
        self._defect_creators: list[dict[str, str]] = []
        self._async_loader: BiScopeFilterAsyncLoader | None = None
        self._load_defect_creators()

    def _load_defect_creators(self) -> None:
        uuids, names = load_bi_defect_creators()
        self._defect_creators = [
            {"owner_uuid": uuids[i], "owner_name": names[i]}
            for i in range(min(len(uuids), len(names)))
            if uuids[i] or names[i]
        ]

    def bind_member_search(self, callback) -> None:
        self._member_search_callback = callback
        for bar in self._bars:
            if bar.member_filter is not None:
                bar.member_filter.set_search_callback(callback)

    def set_user_group_records(self, groups: list[dict[str, str]]) -> None:
        self._user_group_records = list(groups or [])
        for bar in self._bars:
            if bar.member_filter is not None:
                bar.member_filter.set_user_group_records(self._user_group_records)

    def selected_work_item_members(self) -> list[dict[str, str]]:
        return [dict(record) for record in self._work_item_members]

    def resolved_work_item_assignee_filters(self) -> tuple[list[str], list[str]]:
        """将成员/用户组筛选展开为工作项负责人 uuid 与姓名列表。"""
        from components.http.alm_task_db_load import lookup_member_records_by_uuids

        assign_uuids: list[str] = []
        assign_names: list[str] = []
        seen: set[str] = set()
        member_field = None
        for bar in self._bars:
            if bar.member_filter is not None:
                member_field = bar.member_filter
                break

        for item in self._work_item_members:
            record = normalize_member_record(item)
            if record is None:
                continue
            if record.get(MEMBER_KIND_KEY) == MEMBER_KIND_USER_GROUP:
                group_uuid = str(record.get("uuid", "")).strip()
                member_uuids = (
                    member_field.member_uuids_for_user_group(group_uuid)
                    if member_field is not None
                    else []
                )
                if not member_uuids:
                    continue
                for member in lookup_member_records_by_uuids(member_uuids):
                    identity = member_record_identity(member)
                    if identity in seen:
                        continue
                    seen.add(identity)
                    uuid = str(member.get("uuid", "")).strip()
                    name = str(member.get("name", "")).strip()
                    if uuid:
                        assign_uuids.append(uuid)
                    elif name:
                        assign_names.append(name)
                continue
            identity = member_record_identity(record)
            if identity in seen:
                continue
            seen.add(identity)
            uuid = str(record.get("uuid", "")).strip()
            name = str(record.get("name", "")).strip()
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

    def refresh_defect_creator_options(self) -> None:
        """根据当前项目异步刷新创建人选项。"""
        saved_uuids, saved_names = load_bi_defect_creators()
        project = self.selected_project()
        project_uuid = project.get("project_uuid", "")
        project_name = project.get("project_name", "")

        if self._async_loader is None:
            from components.bi.bi_scope_filter_async import BiScopeFilterAsyncLoader

            self._async_loader = BiScopeFilterAsyncLoader(parent=self)
            self._async_loader.creator_options_loaded.connect(self._on_creator_options_loaded)
            self._async_loader.error.connect(self._on_async_loader_error)

        self._async_loader.load_creator_options(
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

    def _on_async_loader_error(self, error_type: str, error_msg: str) -> None:
        """异步加载错误回调。"""
        from components.http.alm_logging import global_logger

        global_logger.warning("[BI] async loader error type=%s: %s", error_type, error_msg)

    def refresh_work_item_period_options(self) -> None:
        """异步刷新工作项创建时间周期选项。"""
        saved_years, saved_months = load_bi_work_item_created_period()
        project = self.selected_work_item_project()
        assign_uuids, assign_names = self.resolved_work_item_assignee_filters()
        project_uuid = project.get("project_uuid", "")
        project_name = project.get("project_name", "")

        if self._async_loader is None:
            from components.bi.bi_scope_filter_async import BiScopeFilterAsyncLoader

            self._async_loader = BiScopeFilterAsyncLoader(parent=self)
            self._async_loader.period_options_loaded.connect(self._on_period_options_loaded)
            self._async_loader.error.connect(self._on_async_loader_error)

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
        if bar.member_filter is not None:
            bar.member_filter.set_search_callback(self._member_search_callback)
            bar.member_filter.set_user_group_records(self._user_group_records)
            self._suppress_member_signal = True
            bar.member_filter.set_member_records(self._work_item_members)
            self._suppress_member_signal = False
        if bar.include_creator_filter and bar.creator_filter is not None:
            self._suppress_creator_signal = True
            bar.creator_filter.set_options(
                [],
                preferred_uuids=[c.get("owner_uuid", "") for c in self._defect_creators],
                preferred_names=[c.get("owner_name", "") for c in self._defect_creators],
            )
            self._suppress_creator_signal = False
            self.refresh_defect_creator_options()
        if bar.include_work_item_created_period:
            self.refresh_work_item_period_options()

    def selected_filters(self) -> dict[str, str | list[str]]:
        bar = self._resolve_source_bar()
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
            }
        filters = bar.read_filters()
        if bar.sprint_multi_select:
            filters["sprint_uuid"] = str(saved.get("sprint_uuid", "") or "").strip()
            filters["sprint_name"] = str(saved.get("sprint_name", "") or "").strip()
        if not bar.include_created_date:
            filters["created_start"] = str(saved.get("created_start", "") or "").strip()
            filters["created_end"] = str(saved.get("created_end", "") or "").strip()
        owner_uuids, owner_names = self.resolved_defect_creator_filters()
        filters["owner_uuids"] = owner_uuids
        filters["owner_names"] = owner_names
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

        from components.http.alm_task_db_load import load_defect_project_options

        saved = load_bi_filter_state()
        self._suppress_date_signal = True
        for bar in self._bars:
            if bar.include_created_date:
                bar.created_date_range.set_date_range(
                    saved.get("created_start", ""),
                    saved.get("created_end", ""),
                )
        self._suppress_date_signal = False

        self.set_project_options(
            load_defect_project_options(),
            preferred_uuid=saved.get("project_uuid", ""),
            preferred_name=saved.get("project_name", ""),
            preferred_sprint_uuid=saved.get("sprint_uuid", ""),
            preferred_sprint_name=saved.get("sprint_name", ""),
            preferred_preview_sprint_uuids=list(saved.get("preview_sprint_uuids", []) or []),
            preferred_preview_sprint_names=list(saved.get("preview_sprint_names", []) or []),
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
            self._persist_and_emit_filters()
            self.preview_scope_changed.emit()
        if bar.include_creator_filter:
            self.refresh_defect_creator_options()
            save_bi_defect_creators(creator_uuids=[], creator_names=[])
            self.defect_creators_changed.emit()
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
        self.defect_creators_changed.emit()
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
        if self._suppress_member_signal or bar.member_filter is None:
            return
        self._active_bar = bar
        members = bar.member_filter.selected_member_records()
        self._work_item_members = [dict(record) for record in members]
        save_bi_work_item_members(members)
        self.refresh_work_item_period_options()
        self.work_item_members_changed.emit()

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
        if reload_from_db or self._sprint_options_cache_key != cache_key:
            from components.http.alm_task_db_load import load_defect_sprint_options

            self._sprint_options = load_defect_sprint_options(
                project_uuid=project_uuid,
                project_name=project_name,
            )
            self._sprint_options_cache_key = cache_key
        self._suppress_sprint_signal = True
        if not self._sprint_options:
            self._set_sprint_placeholder(_EMPTY_SPRINT_NO_DATA, enabled=False)
            return
        preview_uuids = list(preferred_preview_uuids or [])
        preview_names = list(preferred_preview_names or [])
        for bar in self._single_sprint_bars():
            if bar.sprint_selector is None:
                continue
            bar.sprint_selector.set_options(
                self._sprint_options,
                preferred_uuid=preferred_uuid,
                preferred_name=preferred_name,
            )
        for bar in self._multi_sprint_bars():
            if bar.sprint_selector is None:
                continue
            bar.sprint_selector.set_options(
                self._sprint_options,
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
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiScopeFilterBar")
        self.include_created_date = bool(include_created_date)
        self.sprint_multi_select = bool(sprint_multi_select)
        self.include_member_filter = bool(include_member_filter)
        self.include_sprint_filter = bool(include_sprint_filter)
        self.include_work_item_created_period = bool(include_work_item_created_period)
        self.include_creator_filter = bool(include_creator_filter)
        self._controller: BiScopeFilterController | None = None
        self.member_filter = None
        self.sprint_selector = None
        self.created_period_filter = None
        self.creator_filter = None

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(_BI_TOOLBAR_SPACING)

        if self.include_member_filter:
            from components.common.alm_member_filter_field import AlmMemberFilterField

            self.member_filter = AlmMemberFilterField(self)
            self.member_filter.setMinimumWidth(280)
            row.addWidget(self._build_filter_field_group("成员", self.member_filter), 1)
            row.addWidget(self._build_filter_section_separator(), 0, Qt.AlignmentFlag.AlignVCenter)

        self.project_combo = SearchableFilterCombo(
            self,
            uuid_key="project_uuid",
            name_key="project_name",
            placeholder="请选择项目",
            clearable=True,
            cleared_placeholder="全部项目",
        )
        self.project_combo.setMinimumWidth(200)
        self.project_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row.addWidget(self._build_filter_field_group("项目", self.project_combo), 1)

        if self.include_creator_filter:
            row.addWidget(self._build_filter_section_separator(), 0, Qt.AlignmentFlag.AlignVCenter)
            self.creator_filter = SearchableMultiFilterCombo(
                self,
                uuid_key="owner_uuid",
                name_key="owner_name",
                placeholder="请选择创建人",
                clearable=True,
                cleared_placeholder="全部创建人",
            )
            self.creator_filter.setMinimumWidth(200)
            self.creator_filter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            row.addWidget(self._build_filter_field_group("创建人", self.creator_filter), 1)

        if self.include_work_item_created_period:
            row.addWidget(self._build_filter_section_separator(), 0, Qt.AlignmentFlag.AlignVCenter)
            from components.bi.bi_work_item_created_period_filter import BiWorkItemCreatedPeriodFilter

            self.created_period_filter = BiWorkItemCreatedPeriodFilter(self)
            self.created_period_filter.setMinimumWidth(260)
            row.addWidget(self.created_period_filter, 1)

        if self.include_sprint_filter:
            row.addWidget(self._build_filter_section_separator(), 0, Qt.AlignmentFlag.AlignVCenter)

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
            self.sprint_selector.setMinimumWidth(200)
            self.sprint_selector.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            row.addWidget(self._build_filter_field_group("迭代", self.sprint_selector), 1)

        self.created_date_range: AlmCreatedDateRangeBox | None = None
        if self.include_created_date:
            row.addWidget(self._build_filter_section_separator(), 0, Qt.AlignmentFlag.AlignVCenter)
            self.created_date_range = AlmCreatedDateRangeBox(self, with_field_label=True)
            row.addWidget(self.created_date_range, 0, Qt.AlignmentFlag.AlignVCenter)

        row.addStretch(1)

    def bind_controller(self, controller: BiScopeFilterController) -> None:
        self._controller = controller
        if self.member_filter is not None:
            self.member_filter.members_changed.connect(self._on_members_changed)
        self.project_combo.selection_changed.connect(self._on_project_changed)
        if self.creator_filter is not None:
            self.creator_filter.selection_changed.connect(self._on_creator_changed)
        if self.sprint_selector is not None:
            self.sprint_selector.selection_changed.connect(self._on_sprint_changed)
        if self.created_date_range is not None:
            self.created_date_range.date_range_changed.connect(self._on_date_changed)
        if self.created_period_filter is not None:
            self.created_period_filter.selection_changed.connect(self._on_period_changed)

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

    def apply_theme(self) -> None:
        field_style = alm_filter_field_control_stylesheet()
        for label in self.findChildren(QLabel, "AlmFilterFieldLabel"):
            label.setStyleSheet(field_style)
        for separator in self.findChildren(QLabel, "AlmFilterSectionSeparator"):
            separator.setStyleSheet(field_style)
        self.project_combo.apply_theme()
        if self.creator_filter is not None:
            self.creator_filter.apply_theme()
        if self.sprint_selector is not None:
            self.sprint_selector.apply_theme()
        if self.created_date_range is not None:
            self.created_date_range.apply_theme()
        if self.member_filter is not None:
            self.member_filter.apply_theme()
        if self.created_period_filter is not None:
            self.created_period_filter.apply_theme()

    def _on_members_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_work_item_members_changed(self)

    def _on_project_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_project_selection_changed(self)

    def _on_creator_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_defect_creator_changed(self)

    def _on_sprint_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_sprint_selection_changed(self)

    def _on_date_changed(self, _start: str, _end: str) -> None:
        if self._controller is not None:
            self._controller.on_created_date_changed(self)

    def _on_period_changed(self) -> None:
        if self._controller is not None:
            self._controller.on_work_item_period_changed(self)

    @staticmethod
    def _build_filter_section_separator() -> QLabel:
        separator = QLabel("|")
        separator.setObjectName("AlmFilterSectionSeparator")
        separator.setAlignment(Qt.AlignmentFlag.AlignCenter)
        separator.setFixedWidth(12)
        return separator

    @classmethod
    def _build_filter_field_group(
        cls,
        label_text: str,
        control: QWidget,
        *,
        label_width: int = _BI_FILTER_LABEL_WIDTH,
    ) -> QWidget:
        host = QWidget()
        host.setObjectName("BiFilterFieldGroup")
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_BI_FILTER_GROUP_SPACING)
        label = QLabel(label_text)
        label.setObjectName("AlmFilterFieldLabel")
        label.setFixedWidth(label_width)
        label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(control, 1)
        return host
