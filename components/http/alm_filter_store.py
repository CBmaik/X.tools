from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any

from utils.path_manager import global_path_manager

ALM_FILTER_FILE = "alm_filter.json"
FILTER_MEMBERS_KEY = "members"
FILTER_STATUSES_KEY = "statuses"
FILTER_STATUSES_BY_TAB_KEY = "statuses_by_tab"
STATUS_TAB_WORK_ITEMS = "work_items"
STATUS_TAB_DEFECTS = "defects"
STATUS_TAB_TEST_PLANS = "test_plans"
STATUS_TAB_TEST_CASES = "test_cases"
FILTER_CREATED_START_KEY = "created_start"
FILTER_CREATED_END_KEY = "created_end"
FILTER_CREATED_DATES_BY_TAB_KEY = "created_dates_by_tab"
FILTER_PANEL_VISIBLE_KEY = "panel_visible"
FILTER_SKIP_REQUEST_WITHOUT_MEMBERS_KEY = "skip_request_without_members"
FILTER_PAGE_SEARCH_KEY = "page_search"
FILTER_PAGE_SEARCH_BY_TAB_KEY = "page_search_by_tab"
DEFAULT_SKIP_REQUEST_WITHOUT_MEMBERS = True
CREATED_DATE_SHARED_TAB_KEYS: tuple[str, ...] = (
    STATUS_TAB_WORK_ITEMS,
    STATUS_TAB_DEFECTS,
    STATUS_TAB_TEST_PLANS,
    STATUS_TAB_TEST_CASES,
)
FILTER_UPDATED_AT_KEY = "updated_at"
DEFAULT_CREATED_START = "2026-01-01"
DEFAULT_CREATED_END = ""

STATUS_TO_DO = "to_do"
STATUS_IN_PROGRESS = "in_progress"
STATUS_DONE = "done"

# UI 文案 -> 持久化 / GraphQL statusCategory_in
ALM_STATUS_OPTIONS: tuple[tuple[str, str], ...] = (
    ("未开始", STATUS_TO_DO),
    ("进行中", STATUS_IN_PROGRESS),
    ("已完成", STATUS_DONE),
)
STATUS_LABEL_BY_CATEGORY = {category: label for label, category in ALM_STATUS_OPTIONS}
VALID_STATUS_CATEGORIES = frozenset({STATUS_TO_DO, STATUS_IN_PROGRESS, STATUS_DONE})
STATUS_CATEGORY_ORDER = [STATUS_TO_DO, STATUS_IN_PROGRESS, STATUS_DONE]
DEFAULT_STATUS_CATEGORIES = [STATUS_TO_DO, STATUS_IN_PROGRESS]
DEFAULT_DEFECT_STATUS_CATEGORIES = list(STATUS_CATEGORY_ORDER)

_LEGACY_STATUS_LABEL_TO_CATEGORY = {
    "未开始": STATUS_TO_DO,
    "进行中": STATUS_IN_PROGRESS,
    "已完成": STATUS_DONE,
}


def normalize_page_search_by_tab(raw: Any) -> dict[str, str]:
    by_tab: dict[str, str] = {}
    if not isinstance(raw, dict):
        return by_tab
    for tab_key in (
        STATUS_TAB_WORK_ITEMS,
        STATUS_TAB_DEFECTS,
        STATUS_TAB_TEST_PLANS,
        STATUS_TAB_TEST_CASES,
    ):
        value = str(raw.get(tab_key, "")).strip()
        if value:
            by_tab[tab_key] = value
    return by_tab


def resolve_page_search_keyword(
    data: dict[str, Any] | None,
    *,
    legacy_by_tab: dict[str, str] | None = None,
) -> str:
    """各 Tab 共用同一列表搜索词；兼容旧的 page_search_by_tab。"""
    if isinstance(data, dict):
        shared = str(data.get(FILTER_PAGE_SEARCH_KEY, "")).strip()
        if shared:
            return shared
    by_tab = legacy_by_tab
    if by_tab is None and isinstance(data, dict):
        by_tab = normalize_page_search_by_tab(data.get(FILTER_PAGE_SEARCH_BY_TAB_KEY))
    if not isinstance(by_tab, dict):
        return ""
    for tab_key in (
        STATUS_TAB_WORK_ITEMS,
        STATUS_TAB_DEFECTS,
        STATUS_TAB_TEST_PLANS,
        STATUS_TAB_TEST_CASES,
    ):
        value = str(by_tab.get(tab_key, "")).strip()
        if value:
            return value
    return ""


def page_search_by_tab_from_keyword(keyword: str) -> dict[str, str]:
    """持久化时仍写入 page_search_by_tab，供旧版本读取。"""
    normalized = str(keyword or "").strip()
    if not normalized:
        return {}
    return {
        STATUS_TAB_WORK_ITEMS: normalized,
        STATUS_TAB_DEFECTS: normalized,
        STATUS_TAB_TEST_PLANS: normalized,
        STATUS_TAB_TEST_CASES: normalized,
    }


def default_status_categories_for_tab(tab_key: str) -> list[str]:
    if tab_key == STATUS_TAB_DEFECTS:
        return list(DEFAULT_DEFECT_STATUS_CATEGORIES)
    return list(DEFAULT_STATUS_CATEGORIES)


def normalize_status_categories(values: Any, *, tab_key: str) -> list[str]:
    statuses: list[str] = []
    if isinstance(values, list):
        for item in values:
            category = normalize_status_category(item)
            if category is not None and category not in statuses:
                statuses.append(category)
    if statuses:
        return statuses
    return default_status_categories_for_tab(tab_key)


def normalize_statuses_by_tab(raw: Any, *, legacy_statuses: Any = None) -> dict[str, list[str]]:
    by_tab: dict[str, list[str]] = {}
    if isinstance(raw, dict):
        for tab_key in (
            STATUS_TAB_WORK_ITEMS,
            STATUS_TAB_DEFECTS,
            STATUS_TAB_TEST_PLANS,
            STATUS_TAB_TEST_CASES,
        ):
            if tab_key in raw:
                by_tab[tab_key] = normalize_status_categories(raw.get(tab_key), tab_key=tab_key)

    if STATUS_TAB_WORK_ITEMS not in by_tab and legacy_statuses is not None:
        by_tab[STATUS_TAB_WORK_ITEMS] = normalize_status_categories(
            legacy_statuses,
            tab_key=STATUS_TAB_WORK_ITEMS,
        )

    for tab_key in (
        STATUS_TAB_WORK_ITEMS,
        STATUS_TAB_DEFECTS,
        STATUS_TAB_TEST_PLANS,
        STATUS_TAB_TEST_CASES,
    ):
        if tab_key not in by_tab:
            by_tab[tab_key] = default_status_categories_for_tab(tab_key)
    return by_tab


def _normalize_created_date_value(value: Any) -> str:
    return str(value or "").strip()


def normalize_created_date_range(raw: Any) -> dict[str, str]:
    if isinstance(raw, dict):
        return {
            "start": _normalize_created_date_value(raw.get("start")),
            "end": _normalize_created_date_value(raw.get("end")),
        }
    return {"start": "", "end": ""}


def default_shared_created_date_range() -> dict[str, str]:
    return {
        "start": DEFAULT_CREATED_START,
        "end": DEFAULT_CREATED_END,
    }


def normalize_created_dates_by_tab(
    raw: Any,
    *,
    legacy_start: str = "",
    legacy_end: str = "",
) -> dict[str, dict[str, str]]:
    legacy_range = normalize_created_date_range(
        {"start": legacy_start or DEFAULT_CREATED_START, "end": legacy_end}
    )
    by_tab: dict[str, dict[str, str]] = {}
    if isinstance(raw, dict):
        for tab_key in (
            STATUS_TAB_WORK_ITEMS,
            STATUS_TAB_DEFECTS,
            STATUS_TAB_TEST_PLANS,
            STATUS_TAB_TEST_CASES,
        ):
            if tab_key in raw:
                by_tab[tab_key] = normalize_created_date_range(raw.get(tab_key))

    for tab_key in CREATED_DATE_SHARED_TAB_KEYS:
        if tab_key not in by_tab:
            by_tab[tab_key] = dict(legacy_range)

    if STATUS_TAB_TEST_PLANS not in by_tab:
        by_tab[STATUS_TAB_TEST_PLANS] = dict(legacy_range)

    return by_tab


def created_date_range_for_tab(
    by_tab: dict[str, dict[str, str]],
    tab_key: str,
) -> tuple[str, str]:
    del tab_key
    entry = (
        by_tab.get(STATUS_TAB_WORK_ITEMS)
        or by_tab.get(STATUS_TAB_TEST_PLANS)
        or default_shared_created_date_range()
    )
    return entry.get("start", ""), entry.get("end", "")


def normalize_status_category(value: Any) -> str | None:
    normalized = str(value or "").strip()
    if not normalized:
        return None
    if normalized in VALID_STATUS_CATEGORIES:
        return normalized
    return _LEGACY_STATUS_LABEL_TO_CATEGORY.get(normalized)

MEMBER_NAME_KEY = "name"
MEMBER_KEY_KEY = "key"
MEMBER_UUID_KEY = "uuid"
MEMBER_KIND_KEY = "kind"
MEMBER_KIND_MEMBER = "member"
MEMBER_KIND_USER_GROUP = "user_group"
VALID_MEMBER_KINDS = frozenset({MEMBER_KIND_MEMBER, MEMBER_KIND_USER_GROUP})


def get_alm_filter_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), ALM_FILTER_FILE)


def _read_json(path: str) -> dict[str, Any]:
    if not os.path.exists(path):
        return {}

    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return {}

    return data if isinstance(data, dict) else {}


def normalize_member_record(value: Any) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None

    name = str(value.get(MEMBER_NAME_KEY, "")).strip()
    if not name:
        return None

    kind = str(value.get(MEMBER_KIND_KEY, MEMBER_KIND_MEMBER)).strip() or MEMBER_KIND_MEMBER
    if kind not in VALID_MEMBER_KINDS:
        kind = MEMBER_KIND_MEMBER

    return {
        MEMBER_NAME_KEY: name,
        MEMBER_KEY_KEY: str(value.get(MEMBER_KEY_KEY, "")).strip(),
        MEMBER_UUID_KEY: str(value.get(MEMBER_UUID_KEY, "")).strip(),
        MEMBER_KIND_KEY: kind,
    }


def member_record_identity(record: dict[str, str]) -> str:
    uuid = str(record.get(MEMBER_UUID_KEY, "")).strip()
    if uuid:
        return f"uuid:{uuid}"

    name = str(record.get(MEMBER_NAME_KEY, "")).strip()
    key = str(record.get(MEMBER_KEY_KEY, "")).strip()
    return f"name:{name}|key:{key}"


def member_card_merge_keys(record: dict[str, str]) -> list[str]:
    """左侧成员卡片合并用：同一人的 uuid / 工号 / 姓名应对到同一条目。"""
    name = str(record.get(MEMBER_NAME_KEY, "")).strip()
    key = str(record.get(MEMBER_KEY_KEY, "")).strip()
    uuid = str(record.get(MEMBER_UUID_KEY, "")).strip()
    keys: list[str] = []
    seen: set[str] = set()

    def add(token: str) -> None:
        if token and token not in seen:
            seen.add(token)
            keys.append(token)

    if uuid:
        add(f"uuid:{uuid}")
    if key:
        add(f"key:{key}")
    if name:
        add(f"name:{name}")
        bare_name = name.split("(", 1)[0].strip()
        if bare_name and bare_name != name:
            add(f"name:{bare_name}")
        key_match = re.match(r"^(.+?)\((\d+)\)$", name)
        if key_match:
            parsed_name = key_match.group(1).strip()
            parsed_key = key_match.group(2).strip()
            if parsed_name:
                add(f"name:{parsed_name}")
            if parsed_key:
                add(f"key:{parsed_key}")
    if not keys:
        add(member_record_identity(record))
    return keys


def load_alm_filter_state() -> dict[str, Any]:
    data = _read_json(get_alm_filter_path())
    members: list[dict[str, str]] = []
    seen: set[str] = set()

    raw_members = data.get(FILTER_MEMBERS_KEY, [])
    if isinstance(raw_members, list):
        for item in raw_members:
            record = normalize_member_record(item)
            if record is None:
                continue
            identity = member_record_identity(record)
            if identity in seen:
                continue
            seen.add(identity)
            members.append(record)

    statuses_by_tab = normalize_statuses_by_tab(
        data.get(FILTER_STATUSES_BY_TAB_KEY),
        legacy_statuses=data.get(FILTER_STATUSES_KEY),
    )

    created_start = str(data.get(FILTER_CREATED_START_KEY, DEFAULT_CREATED_START)).strip()
    created_end = str(data.get(FILTER_CREATED_END_KEY, DEFAULT_CREATED_END)).strip()
    created_dates_by_tab = normalize_created_dates_by_tab(
        data.get(FILTER_CREATED_DATES_BY_TAB_KEY),
        legacy_start=created_start,
        legacy_end=created_end,
    )
    shared_start, shared_end = created_date_range_for_tab(
        created_dates_by_tab,
        STATUS_TAB_WORK_ITEMS,
    )

    panel_visible = bool(data.get(FILTER_PANEL_VISIBLE_KEY, False))
    skip_without_members = data.get(
        FILTER_SKIP_REQUEST_WITHOUT_MEMBERS_KEY,
        DEFAULT_SKIP_REQUEST_WITHOUT_MEMBERS,
    )
    if not isinstance(skip_without_members, bool):
        skip_without_members = DEFAULT_SKIP_REQUEST_WITHOUT_MEMBERS
    updated_at = str(data.get(FILTER_UPDATED_AT_KEY, "")).strip()
    page_search_by_tab = normalize_page_search_by_tab(data.get(FILTER_PAGE_SEARCH_BY_TAB_KEY))
    page_search = resolve_page_search_keyword(data, legacy_by_tab=page_search_by_tab)
    return {
        FILTER_MEMBERS_KEY: members,
        FILTER_STATUSES_KEY: statuses_by_tab[STATUS_TAB_WORK_ITEMS],
        FILTER_STATUSES_BY_TAB_KEY: statuses_by_tab,
        FILTER_CREATED_START_KEY: shared_start,
        FILTER_CREATED_END_KEY: shared_end,
        FILTER_CREATED_DATES_BY_TAB_KEY: created_dates_by_tab,
        FILTER_PANEL_VISIBLE_KEY: panel_visible,
        FILTER_SKIP_REQUEST_WITHOUT_MEMBERS_KEY: skip_without_members,
        FILTER_PAGE_SEARCH_KEY: page_search,
        FILTER_PAGE_SEARCH_BY_TAB_KEY: page_search_by_tab,
        FILTER_UPDATED_AT_KEY: updated_at,
    }


def save_alm_filter_state(
    *,
    members: list[dict[str, str]],
    panel_visible: bool,
    skip_request_without_members: bool = DEFAULT_SKIP_REQUEST_WITHOUT_MEMBERS,
    statuses: list[str] | None = None,
    statuses_by_tab: dict[str, list[str]] | None = None,
    created_start: str = "",
    created_end: str = "",
    created_dates_by_tab: dict[str, dict[str, str]] | None = None,
    page_search: str | None = None,
    page_search_by_tab: dict[str, str] | None = None,
) -> None:
    path = get_alm_filter_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)

    normalized_members: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in members:
        record = normalize_member_record(item)
        if record is None:
            continue
        identity = member_record_identity(record)
        if identity in seen:
            continue
        seen.add(identity)
        normalized_members.append(record)

    normalized_statuses_by_tab = normalize_statuses_by_tab(statuses_by_tab, legacy_statuses=statuses)

    normalized_created_dates_by_tab = normalize_created_dates_by_tab(
        created_dates_by_tab,
        legacy_start=created_start,
        legacy_end=created_end,
    )
    shared_start, shared_end = created_date_range_for_tab(
        normalized_created_dates_by_tab,
        STATUS_TAB_WORK_ITEMS,
    )

    payload = {
        FILTER_MEMBERS_KEY: normalized_members,
        FILTER_STATUSES_KEY: normalized_statuses_by_tab[STATUS_TAB_WORK_ITEMS],
        FILTER_STATUSES_BY_TAB_KEY: normalized_statuses_by_tab,
        FILTER_CREATED_START_KEY: shared_start,
        FILTER_CREATED_END_KEY: shared_end,
        FILTER_CREATED_DATES_BY_TAB_KEY: normalized_created_dates_by_tab,
        FILTER_PANEL_VISIBLE_KEY: bool(panel_visible),
        FILTER_SKIP_REQUEST_WITHOUT_MEMBERS_KEY: bool(skip_request_without_members),
        FILTER_PAGE_SEARCH_KEY: str(page_search or "").strip(),
        FILTER_PAGE_SEARCH_BY_TAB_KEY: normalize_page_search_by_tab(
            page_search_by_tab
            if page_search_by_tab is not None
            else page_search_by_tab_from_keyword(page_search or "")
        ),
        FILTER_UPDATED_AT_KEY: datetime.now().isoformat(timespec="seconds"),
    }

    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temp_path, path)
