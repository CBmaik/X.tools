"""BI 工作区筛选状态持久化。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from components.alm.http.alm_filter_store import (
    DEFAULT_CREATED_END,
    DEFAULT_CREATED_START,
    member_record_identity,
    normalize_member_record,
)
from components.bi.bi_config_store import (
    SECTION_FILTER,
    load_bi_config_section,
    save_bi_config_section,
)

BI_FILTER_FILE = "bi_config.json"  # legacy alias → unified config
FILTER_PROJECT_UUID_KEY = "project_uuid"
FILTER_PROJECT_NAME_KEY = "project_name"
FILTER_SPRINT_UUID_KEY = "sprint_uuid"
FILTER_SPRINT_NAME_KEY = "sprint_name"
FILTER_PREVIEW_SPRINT_UUIDS_KEY = "preview_sprint_uuids"
FILTER_PREVIEW_SPRINT_NAMES_KEY = "preview_sprint_names"
FILTER_PREVIEW_CHART_STYLE_KEY = "preview_chart_style"
FILTER_PREVIEW_CHART_STYLES_KEY = "preview_chart_styles"
FILTER_PREVIEW_CHART_LAYOUTS_KEY = "preview_chart_layouts"
FILTER_VISIBLE_METRIC_KEYS_KEY = "visible_metric_keys"
FILTER_VISIBLE_METRIC_KEYS_BY_PAGE_KEY = "visible_metric_keys_by_page"
FILTER_METRIC_ORDER_BY_PAGE_KEY = "metric_order_by_page"
FILTER_CREATED_START_KEY = "created_start"
FILTER_CREATED_END_KEY = "created_end"
FILTER_WORK_ITEM_MEMBERS_KEY = "work_item_members"
FILTER_WORK_ITEM_ASSIGN_UUIDS_KEY = "work_item_assign_uuids"
FILTER_WORK_ITEM_ASSIGN_NAMES_KEY = "work_item_assign_names"
FILTER_WORK_ITEM_YEARS_KEY = "work_item_years"
FILTER_WORK_ITEM_MONTHS_KEY = "work_item_months"
FILTER_DEFECT_CREATOR_UUIDS_KEY = "defect_creator_uuids"
FILTER_DEFECT_CREATOR_NAMES_KEY = "defect_creator_names"
FILTER_DEFECT_SOFTWARE_PROBLEM_CATEGORIES_KEY = "defect_software_problem_categories"
FILTER_DEFECT_STAGE_VALUES_KEY = "defect_stage_values"
FILTER_DEFECT_LEVEL_VALUES_KEY = "defect_level_values"
FILTER_ESCAPE_YEARS_KEY = "escape_years"
FILTER_ESCAPE_QUARTERS_KEY = "escape_quarters"
FILTER_UPDATED_AT_KEY = "updated_at"


def _load_filter_data() -> dict[str, Any]:
    return load_bi_config_section(SECTION_FILTER)


def _save_filter_data(payload: dict[str, Any]) -> None:
    save_bi_config_section(SECTION_FILTER, payload)


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for item in value:
        token = str(item or "").strip()
        if token:
            items.append(token)
    return items


_VALID_PREVIEW_CHART_STYLES = frozenset({"line", "bar", "pie", "donut"})


def _normalize_preview_chart_style(value: Any) -> str:
    token = str(value or "").strip().lower()
    if token in {"donut", "ring", "doughnut"}:
        return "donut"
    if token in _VALID_PREVIEW_CHART_STYLES:
        return token
    return "line"


def _normalize_preview_chart_styles_map(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    styles: dict[str, str] = {}
    for key, raw_style in value.items():
        metric_key = str(key or "").strip()
        if not metric_key:
            continue
        styles[metric_key] = _normalize_preview_chart_style(raw_style)
    return styles


def _normalize_preview_chart_layouts_map(value: Any) -> dict[str, dict[str, int]]:
    if not isinstance(value, dict):
        return {}
    from components.bi.bi_metric_chart_layout import (
        normalize_col_span,
        normalize_fixed_width,
        normalize_min_height,
    )

    layouts: dict[str, dict[str, int]] = {}
    for key, raw_layout in value.items():
        metric_key = str(key or "").strip()
        if not metric_key or not isinstance(raw_layout, dict):
            continue
        layout: dict[str, int] = {
            "col_span": normalize_col_span(raw_layout.get("col_span", 1)),
            "min_height": normalize_min_height(raw_layout.get("min_height")),
        }
        fixed_width = normalize_fixed_width(raw_layout.get("fixed_width"))
        if fixed_width is not None:
            layout["fixed_width"] = fixed_width
        layouts[metric_key] = layout
    return layouts


def resolve_preview_chart_style(
    metric_key: str,
    styles: dict[str, str] | None = None,
    *,
    legacy_style: str = "line",
) -> str:
    token = str(metric_key or "").strip()
    mapping = dict(styles or {})
    if token and token in mapping:
        return mapping[token]
    return _normalize_preview_chart_style(legacy_style)


def resolve_preview_chart_layout(
    metric_key: str,
    layouts: dict[str, dict[str, int]] | None = None,
) -> dict[str, int]:
    from components.bi.bi_metric_chart_layout import (
        DEFAULT_CHART_HEIGHT,
        normalize_col_span,
        normalize_fixed_width,
        normalize_min_height,
    )

    token = str(metric_key or "").strip()
    mapping = dict(layouts or {})
    raw = mapping.get(token) if token else None
    if not isinstance(raw, dict):
        return {"col_span": 1, "min_height": DEFAULT_CHART_HEIGHT}
    layout: dict[str, int] = {
        "col_span": normalize_col_span(raw.get("col_span", 1)),
        "min_height": normalize_min_height(raw.get("min_height", DEFAULT_CHART_HEIGHT)),
    }
    fixed_width = normalize_fixed_width(raw.get("fixed_width"))
    if fixed_width is not None:
        layout["fixed_width"] = fixed_width
    return layout


def _normalize_member_records(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    members: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            continue
        record = normalize_member_record(item)
        if record is None:
            continue
        identity = member_record_identity(record)
        if identity in seen:
            continue
        seen.add(identity)
        members.append(record)
    return members


def load_bi_work_item_members() -> list[dict[str, str]]:
    data = _load_filter_data()
    return _normalize_member_records(data.get(FILTER_WORK_ITEM_MEMBERS_KEY))


def save_bi_work_item_members(members: list[dict[str, str]]) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    payload[FILTER_WORK_ITEM_MEMBERS_KEY] = _normalize_member_records(members)
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def load_bi_work_item_assignees() -> tuple[list[str], list[str]]:
    """工作项可视化负责人筛选；兼容旧版 work_item_members 记录。"""
    data = _load_filter_data()
    uuids = _normalize_string_list(data.get(FILTER_WORK_ITEM_ASSIGN_UUIDS_KEY))
    names = _normalize_string_list(data.get(FILTER_WORK_ITEM_ASSIGN_NAMES_KEY))
    if uuids or names:
        return uuids, names
    # 旧版成员 chips → 负责人 uuid/name（忽略用户组）
    from components.alm.http.alm_filter_store import MEMBER_KIND_KEY, MEMBER_KIND_USER_GROUP

    migrated_uuids: list[str] = []
    migrated_names: list[str] = []
    for record in _normalize_member_records(data.get(FILTER_WORK_ITEM_MEMBERS_KEY)):
        if str(record.get(MEMBER_KIND_KEY, "")).strip() == MEMBER_KIND_USER_GROUP:
            continue
        uuid = str(record.get("uuid", "") or "").strip()
        name = str(record.get("name", "") or "").strip()
        if not uuid and not name:
            continue
        migrated_uuids.append(uuid)
        migrated_names.append(name)
    return migrated_uuids, migrated_names


def save_bi_work_item_assignees(*, assign_uuids: list[str], assign_names: list[str]) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    payload[FILTER_WORK_ITEM_ASSIGN_UUIDS_KEY] = _normalize_string_list(assign_uuids)
    payload[FILTER_WORK_ITEM_ASSIGN_NAMES_KEY] = _normalize_string_list(assign_names)
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def _normalize_work_item_year_values(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    years: list[str] = []
    seen: set[str] = set()
    for item in value:
        token = str(item or "").strip()
        if not token.isdigit() or len(token) != 4:
            continue
        if token in seen:
            continue
        seen.add(token)
        years.append(token)
    return sorted(years, reverse=True)


def _normalize_work_item_month_values(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    months: list[str] = []
    seen: set[str] = set()
    for item in value:
        token = str(item or "").strip()
        if not token.isdigit():
            continue
        month = int(token)
        if month < 1 or month > 12:
            continue
        normalized = f"{month:02d}"
        if normalized in seen:
            continue
        seen.add(normalized)
        months.append(normalized)
    return sorted(months)


def load_bi_work_item_created_period() -> tuple[list[str], list[str]]:
    data = _load_filter_data()
    years = _normalize_work_item_year_values(data.get(FILTER_WORK_ITEM_YEARS_KEY))
    months = _normalize_work_item_month_values(data.get(FILTER_WORK_ITEM_MONTHS_KEY))
    if len(years) != 1:
        months = []
    return years, months


def save_bi_work_item_created_period(
    *,
    years: list[str],
    months: list[str],
) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    normalized_years = _normalize_work_item_year_values(years)
    normalized_months = (
        _normalize_work_item_month_values(months)
        if len(normalized_years) == 1
        else []
    )
    payload[FILTER_WORK_ITEM_YEARS_KEY] = normalized_years
    payload[FILTER_WORK_ITEM_MONTHS_KEY] = normalized_months
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def load_bi_filter_state() -> dict[str, str | list[str] | dict[str, str]]:
    data = _load_filter_data()
    preview_chart_styles = _normalize_preview_chart_styles_map(data.get(FILTER_PREVIEW_CHART_STYLES_KEY))
    preview_chart_layouts = _normalize_preview_chart_layouts_map(data.get(FILTER_PREVIEW_CHART_LAYOUTS_KEY))
    legacy_chart_style = _normalize_preview_chart_style(data.get(FILTER_PREVIEW_CHART_STYLE_KEY))
    work_item_years = _normalize_work_item_year_values(data.get(FILTER_WORK_ITEM_YEARS_KEY))
    return {
        "project_uuid": str(data.get(FILTER_PROJECT_UUID_KEY, "") or "").strip(),
        "project_name": str(data.get(FILTER_PROJECT_NAME_KEY, "") or "").strip(),
        "sprint_uuid": str(data.get(FILTER_SPRINT_UUID_KEY, "") or "").strip(),
        "sprint_name": str(data.get(FILTER_SPRINT_NAME_KEY, "") or "").strip(),
        "preview_sprint_uuids": _normalize_string_list(data.get(FILTER_PREVIEW_SPRINT_UUIDS_KEY)),
        "preview_sprint_names": _normalize_string_list(data.get(FILTER_PREVIEW_SPRINT_NAMES_KEY)),
        "preview_chart_style": legacy_chart_style,
        "preview_chart_styles": preview_chart_styles,
        "preview_chart_layouts": preview_chart_layouts,
        "visible_metric_keys": _normalize_string_list(data.get(FILTER_VISIBLE_METRIC_KEYS_KEY)),
        "created_start": str(data.get(FILTER_CREATED_START_KEY, DEFAULT_CREATED_START) or "").strip()
        or DEFAULT_CREATED_START,
        "created_end": str(data.get(FILTER_CREATED_END_KEY, DEFAULT_CREATED_END) or "").strip(),
        "work_item_years": work_item_years,
        "work_item_months": (
            _normalize_work_item_month_values(data.get(FILTER_WORK_ITEM_MONTHS_KEY))
            if len(work_item_years) == 1
            else []
        ),
    }


def save_bi_filter_selection(
    *,
    project_uuid: str,
    project_name: str,
    sprint_uuid: str = "",
    sprint_name: str = "",
    created_start: str = "",
    created_end: str = "",
) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    payload[FILTER_PROJECT_UUID_KEY] = str(project_uuid or "").strip()
    payload[FILTER_PROJECT_NAME_KEY] = str(project_name or "").strip()
    payload[FILTER_SPRINT_UUID_KEY] = str(sprint_uuid or "").strip()
    payload[FILTER_SPRINT_NAME_KEY] = str(sprint_name or "").strip()
    payload[FILTER_CREATED_START_KEY] = str(created_start or "").strip()
    payload[FILTER_CREATED_END_KEY] = str(created_end or "").strip()
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def save_bi_preview_sprint_selection(
    *,
    sprint_uuids: list[str],
    sprint_names: list[str],
) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    payload[FILTER_PREVIEW_SPRINT_UUIDS_KEY] = _normalize_string_list(sprint_uuids)
    payload[FILTER_PREVIEW_SPRINT_NAMES_KEY] = _normalize_string_list(sprint_names)
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def save_bi_preview_chart_style(*, chart_style: str) -> None:
    """兼容旧版全局样式写入；新代码请使用 save_bi_preview_metric_chart_style。"""
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    payload[FILTER_PREVIEW_CHART_STYLE_KEY] = _normalize_preview_chart_style(chart_style)
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def save_bi_preview_metric_chart_style(*, metric_key: str, chart_style: str) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    styles = _normalize_preview_chart_styles_map(payload.get(FILTER_PREVIEW_CHART_STYLES_KEY))
    token = str(metric_key or "").strip()
    if not token:
        return
    styles[token] = _normalize_preview_chart_style(chart_style)
    payload[FILTER_PREVIEW_CHART_STYLES_KEY] = styles
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def save_bi_preview_metric_chart_layout(
    *,
    metric_key: str,
    col_span: int,
    min_height: int,
    fixed_width: int | None = None,
) -> None:
    from components.bi.bi_metric_chart_layout import (
        normalize_col_span,
        normalize_fixed_width,
        normalize_min_height,
    )

    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    layouts = _normalize_preview_chart_layouts_map(payload.get(FILTER_PREVIEW_CHART_LAYOUTS_KEY))
    token = str(metric_key or "").strip()
    if not token:
        return
    layout: dict[str, int] = {
        "col_span": normalize_col_span(col_span),
        "min_height": normalize_min_height(min_height),
    }
    normalized_width = normalize_fixed_width(fixed_width)
    if normalized_width is not None:
        layout["fixed_width"] = normalized_width
    layouts[token] = layout
    payload[FILTER_PREVIEW_CHART_LAYOUTS_KEY] = layouts
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def _visible_keys_from_stored(stored: list[str], all_key_set: set[str]) -> set[str]:
    if not all_key_set:
        return set()
    if not stored:
        return set(all_key_set)
    visible = {key for key in stored if key in all_key_set}
    return visible if visible else set(all_key_set)


def _normalize_visible_metric_keys_by_page(value: Any) -> dict[str, list[str]]:
    if not isinstance(value, dict):
        return {}
    mapping: dict[str, list[str]] = {}
    for scope, raw_keys in value.items():
        token = str(scope or "").strip()
        if not token:
            continue
        mapping[token] = _normalize_string_list(raw_keys)
    return mapping


def merge_metric_display_order(stored: list[str], catalog_keys: list[str]) -> list[str]:
    """合并持久化顺序与目录指标：保留已知顺序，新增指标追加到末尾。"""
    catalog = [str(key or "").strip() for key in catalog_keys if str(key or "").strip()]
    catalog_set = set(catalog)
    if not catalog:
        return []
    order = [key for key in _normalize_string_list(stored) if key in catalog_set]
    for key in catalog:
        if key not in order:
            order.append(key)
    return order


def load_bi_metric_display_order(
    *,
    scope: str = "",
    catalog_keys: list[str] | None = None,
) -> list[str]:
    catalog = [str(key or "").strip() for key in (catalog_keys or []) if str(key or "").strip()]
    if not catalog:
        return []
    data = _load_filter_data()
    scope_token = str(scope or "").strip()
    by_page = _normalize_visible_metric_keys_by_page(data.get(FILTER_METRIC_ORDER_BY_PAGE_KEY))
    if scope_token and scope_token in by_page:
        return merge_metric_display_order(by_page[scope_token], catalog)
    return list(catalog)


def save_bi_metric_display_order(*, scope: str, metric_keys: list[str]) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    scope_token = str(scope or "").strip()
    if not scope_token:
        return
    by_page = _normalize_visible_metric_keys_by_page(payload.get(FILTER_METRIC_ORDER_BY_PAGE_KEY))
    by_page[scope_token] = _normalize_string_list(metric_keys)
    payload[FILTER_METRIC_ORDER_BY_PAGE_KEY] = by_page
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def load_bi_visible_metric_keys(
    *,
    scope: str = "",
    catalog_keys: list[str] | None = None,
) -> set[str]:
    """读取指定页面已勾选的指标 key；未配置或全部失效时默认全部可见。"""
    all_keys = [str(key or "").strip() for key in (catalog_keys or []) if str(key or "").strip()]
    all_key_set = set(all_keys)
    if not all_key_set:
        return set()

    data = _load_filter_data()
    scope_token = str(scope or "").strip()
    by_page = _normalize_visible_metric_keys_by_page(data.get(FILTER_VISIBLE_METRIC_KEYS_BY_PAGE_KEY))
    if scope_token and scope_token in by_page:
        return _visible_keys_from_stored(by_page[scope_token], all_key_set)

    legacy = _normalize_string_list(data.get(FILTER_VISIBLE_METRIC_KEYS_KEY))
    return _visible_keys_from_stored(legacy, all_key_set)


def save_bi_visible_metric_keys(*, scope: str, metric_keys: list[str]) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    scope_token = str(scope or "").strip()
    if not scope_token:
        return
    by_page = _normalize_visible_metric_keys_by_page(payload.get(FILTER_VISIBLE_METRIC_KEYS_BY_PAGE_KEY))
    by_page[scope_token] = _normalize_string_list(metric_keys)
    payload[FILTER_VISIBLE_METRIC_KEYS_BY_PAGE_KEY] = by_page
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def save_bi_project_selection(*, project_uuid: str, project_name: str) -> None:
    state = load_bi_filter_state()
    same_project = (
        str(project_uuid or "").strip() == state.get("project_uuid", "")
        and str(project_name or "").strip() == state.get("project_name", "")
    )
    save_bi_filter_selection(
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid=state.get("sprint_uuid", "") if same_project else "",
        sprint_name=state.get("sprint_name", "") if same_project else "",
        created_start=state.get("created_start", DEFAULT_CREATED_START),
        created_end=state.get("created_end", DEFAULT_CREATED_END),
    )


def load_bi_defect_creators() -> tuple[list[str], list[str]]:
    data = _load_filter_data()
    uuids = _normalize_string_list(data.get(FILTER_DEFECT_CREATOR_UUIDS_KEY))
    names = _normalize_string_list(data.get(FILTER_DEFECT_CREATOR_NAMES_KEY))
    return uuids, names


def save_bi_defect_creators(*, creator_uuids: list[str], creator_names: list[str]) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    payload[FILTER_DEFECT_CREATOR_UUIDS_KEY] = _normalize_string_list(creator_uuids)
    payload[FILTER_DEFECT_CREATOR_NAMES_KEY] = _normalize_string_list(creator_names)
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def load_bi_escape_defect_filters() -> tuple[list[str], list[str], list[str]]:
    data = _load_filter_data()
    categories = _normalize_string_list(data.get(FILTER_DEFECT_SOFTWARE_PROBLEM_CATEGORIES_KEY))
    stages = _normalize_string_list(data.get(FILTER_DEFECT_STAGE_VALUES_KEY))
    levels = _normalize_string_list(data.get(FILTER_DEFECT_LEVEL_VALUES_KEY))
    return categories, stages, levels


def save_bi_escape_defect_filters(
    *,
    software_problem_categories: list[str],
    defect_stage_values: list[str],
    defect_level_values: list[str] | None = None,
) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    payload[FILTER_DEFECT_SOFTWARE_PROBLEM_CATEGORIES_KEY] = _normalize_string_list(
        software_problem_categories
    )
    payload[FILTER_DEFECT_STAGE_VALUES_KEY] = _normalize_string_list(defect_stage_values)
    payload[FILTER_DEFECT_LEVEL_VALUES_KEY] = _normalize_string_list(
        defect_level_values or []
    )
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)


def _normalize_escape_years(value: Any) -> list[str]:
    years: list[str] = []
    seen: set[str] = set()
    for item in _normalize_string_list(value):
        token = str(item).strip()
        if not token.isdigit() or len(token) != 4:
            continue
        if token in seen:
            continue
        seen.add(token)
        years.append(token)
    return sorted(years, reverse=True)


def _normalize_escape_quarters(value: Any, *, years: list[str]) -> list[str]:
    if not years:
        return []
    quarters: list[str] = []
    seen: set[str] = set()
    for item in _normalize_string_list(value):
        token = str(item).strip().upper().removeprefix("Q")
        if not token.isdigit():
            continue
        quarter = int(token)
        if quarter < 1 or quarter > 4:
            continue
        key = str(quarter)
        if key in seen:
            continue
        seen.add(key)
        quarters.append(key)
    return sorted(quarters, key=int)


def load_bi_escape_created_period() -> tuple[list[str], list[str]]:
    data = _load_filter_data()
    years = _normalize_escape_years(data.get(FILTER_ESCAPE_YEARS_KEY))
    quarters = _normalize_escape_quarters(data.get(FILTER_ESCAPE_QUARTERS_KEY), years=years)
    return years, quarters


def save_bi_escape_created_period(*, years: list[str], quarters: list[str]) -> None:
    existing = _load_filter_data()
    payload = dict(existing) if isinstance(existing, dict) else {}
    normalized_years = _normalize_escape_years(years)
    payload[FILTER_ESCAPE_YEARS_KEY] = normalized_years
    payload[FILTER_ESCAPE_QUARTERS_KEY] = _normalize_escape_quarters(
        quarters, years=normalized_years
    )
    payload[FILTER_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _save_filter_data(payload)
