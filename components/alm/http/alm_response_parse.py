from __future__ import annotations

import json
import re
from typing import Any

from components.alm.ui.alm_test_plan_case_progress import (
    decode_test_plan_case_counts,
    encode_test_plan_case_counts,
    format_test_plan_tested_cases,
)
from components.alm.http.alm_table_helpers import (
    _html_to_plain_text,
    _looks_like_html,
    format_alm_parent_uuid_display,
    format_alm_sub_task_progress,
    format_alm_task_manhour_summary,
    format_alm_task_status,
    format_alm_timestamp,
    format_test_plan_case_result_label,
    normalize_test_plan_case_result_key,
)
from components.alm.http.alm_request_worker import (
    ALM_DEFECT_LEVEL_FIELD,
    ALM_DEFECT_PENDING_REGRESSION_TIME_FIELD,
    ALM_DEFECT_QUALITY_FIELD,
    ALM_DEFECT_REGRESSION_FAIL_STAY_COUNT_FIELD,
    ALM_DEFECT_SOFTWARE_PROBLEM_CATEGORY_FIELD,
    ALM_DEFECT_SOFTWARE_TYPE_FIELD,
    ALM_DEFECT_STAGE_FIELD,
)
from components.alm.http.alm_ui_constants import AlmTaskRow

_alm_project_name_by_uuid: dict[str, str] = {}

_IMPORTANT_PRIORITY_NAMES = frozenset({"优先级", "priority", "Priority"})
_IMPORTANT_SPRINT_NAMES = frozenset({"所属迭代", "迭代", "sprint", "Sprint"})


def iter_important_field_entries(task: dict[str, Any]) -> list[dict[str, Any]]:
    """ALM 的 importantField 可能是对象或数组，统一为条目列表。"""
    raw = task.get("importantField")
    if isinstance(raw, list):
        return [entry for entry in raw if isinstance(entry, dict)]
    if isinstance(raw, dict):
        return [raw]
    return []


def important_field_value(task: dict[str, Any], *names: str) -> str:
    name_set = {str(name).strip() for name in names if str(name).strip()}
    for entry in iter_important_field_entries(task):
        if str(entry.get("name", "")).strip() in name_set:
            return str(entry.get("value", "") or "").strip()
    return ""


def task_priority_visual(task: dict[str, Any]) -> tuple[str, str, str, str]:
    """返回 (value, bgColor, color, uuid)。"""
    priority = task.get("priority")
    if isinstance(priority, dict):
        value = str(priority.get("value", "")).strip()
        if value:
            return (
                value,
                str(priority.get("bgColor", "")).strip(),
                str(priority.get("color", "")).strip(),
                str(priority.get("uuid", "")).strip(),
            )
    for entry in iter_important_field_entries(task):
        if str(entry.get("name", "")).strip() in _IMPORTANT_PRIORITY_NAMES:
            return (
                str(entry.get("value", "") or entry.get("name", "")).strip(),
                str(entry.get("bgColor", "")).strip(),
                str(entry.get("color", "")).strip(),
                "",
            )
    return "", "", "", ""


def task_sprint_fields(task: dict[str, Any]) -> tuple[str, str, str]:
    """返回 (uuid, name, key)；无 sprint 对象时回退 importantField 中的迭代名。"""
    sprint = task.get("sprint")
    if isinstance(sprint, dict):
        sprint_uuid = str(sprint.get("uuid", "")).strip()
        sprint_name = str(sprint.get("name", "")).strip()
        sprint_key = str(sprint.get("key", "")).strip()
        if sprint_uuid or sprint_name:
            return sprint_uuid, sprint_name, sprint_key
    sprint_name = important_field_value(task, *_IMPORTANT_SPRINT_NAMES)
    return "", sprint_name, ""


def _dict_field(value: Any, key: str) -> str:
    if isinstance(value, dict):
        return str(value.get(key, "")).strip()
    return ""


def _scalar_field(task: dict[str, Any], key: str) -> str:
    value = task.get(key)
    if value is None:
        return ""
    return str(value).strip()


def task_option_field_visual(task: dict[str, Any], field_key: str) -> tuple[str, str, str, str]:
    """返回选项类自定义字段的 (value, bgColor, color, uuid)。"""
    raw = task.get(field_key)
    if isinstance(raw, dict):
        return (
            str(raw.get("value", "")).strip(),
            str(raw.get("bgColor", "")).strip(),
            str(raw.get("color", "")).strip(),
            str(raw.get("uuid", "")).strip(),
        )
    if raw is None:
        return "", "", "", ""
    return str(raw).strip(), "", "", ""


def _manhour_statistic_mode(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("manhourStatisticMode", "")).strip()
    return ""


def canonicalize_important_fields(task: dict[str, Any]) -> list[dict[str, str]]:
    """将 importantField 规范为可 JSON 序列化的列表，便于入库与 AI 检索。"""
    normalized: list[dict[str, str]] = []
    for entry in iter_important_field_entries(task):
        normalized.append(
            {
                "field_uuid": str(entry.get("fieldUUID", "")).strip(),
                "name": str(entry.get("name", "")).strip(),
                "value": str(entry.get("value", "") or "").strip(),
                "bg_color": str(entry.get("bgColor", "")).strip(),
                "color": str(entry.get("color", "")).strip(),
            }
        )
    return normalized


def important_fields_json(task: dict[str, Any]) -> str:
    payload = canonicalize_important_fields(task)
    if not payload:
        return ""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _description_field_plain(description: Any) -> str:
    if description is None:
        return ""
    if isinstance(description, str):
        token = description.strip()
        if not token:
            return ""
        return _html_to_plain_text(token) if _looks_like_html(token) else token
    if isinstance(description, dict):
        for key in ("text", "plain", "content", "value"):
            token = str(description.get(key, "")).strip()
            if token:
                return _html_to_plain_text(token) if _looks_like_html(token) else token
        html_value = str(description.get("html", "")).strip()
        if html_value:
            return _html_to_plain_text(html_value)
        return ""
    if isinstance(description, list):
        return ""
    token = str(description).strip()
    return _html_to_plain_text(token) if _looks_like_html(token) else token


def _description_text_from_task(task: dict[str, Any]) -> str:
    """优先 descriptionText（API 纯文本）；无纯文本时再解析 description 富文本。"""
    description_text = task.get("descriptionText")
    if description_text is not None and not isinstance(description_text, (dict, list)):
        plain = str(description_text).strip()
        if plain:
            return plain
    return _description_field_plain(task.get("description"))


def _format_update_stamp_display(stamp: str) -> str:
    from .alm_task_db_sql import _normalize_create_time_to_ms

    raw = str(stamp or "").strip()
    if not raw:
        return ""
    normalized_ms = _normalize_create_time_to_ms(raw)
    if normalized_ms is not None:
        return format_alm_timestamp(str(normalized_ms))
    return format_alm_timestamp(raw)


def extract_task_snapshot_fields(task: dict[str, Any]) -> dict[str, str]:
    """从 ALM 工作项/缺陷 task 字典提取全部结构化字段（与 alm_task_snapshots 列名一致）。"""
    status = task.get("status")
    project = task.get("project")
    owner = task.get("owner")
    assign = task.get("assign")
    priority_value, priority_bg, priority_fg, priority_uuid = task_priority_visual(task)
    sprint_uuid, sprint_name, sprint_key = task_sprint_fields(task)
    priority_obj = task.get("priority")
    priority_position = ""
    if isinstance(priority_obj, dict) and priority_obj.get("position") is not None:
        priority_position = str(priority_obj.get("position", "")).strip()

    defect_type_value, defect_type_bg, defect_type_fg, _defect_type_uuid = (
        task_option_field_visual(task, ALM_DEFECT_SOFTWARE_TYPE_FIELD)
    )
    defect_level_value, defect_level_bg, defect_level_fg, _defect_level_uuid = (
        task_option_field_visual(task, ALM_DEFECT_LEVEL_FIELD)
    )
    defect_quality_value, defect_quality_bg, defect_quality_fg, _defect_quality_uuid = (
        task_option_field_visual(task, ALM_DEFECT_QUALITY_FIELD)
    )
    problem_category_value, problem_category_bg, problem_category_fg, _ = (
        task_option_field_visual(task, ALM_DEFECT_SOFTWARE_PROBLEM_CATEGORY_FIELD)
    )
    defect_stage_value, defect_stage_bg, defect_stage_fg, _ = task_option_field_visual(
        task, ALM_DEFECT_STAGE_FIELD
    )

    return {
        "assign_uuid": _dict_field(assign, "uuid"),
        "assign_key": _dict_field(assign, "key"),
        "owner_uuid": _dict_field(owner, "uuid"),
        "owner_key": _dict_field(owner, "key"),
        "deadline": _scalar_field(task, "deadline"),
        "server_update_stamp": _scalar_field(task, "serverUpdateStamp"),
        "task_number": _scalar_field(task, "number"),
        "status_uuid": _dict_field(status, "uuid"),
        "status_category": _dict_field(status, "category"),
        "project_uuid": _dict_field(project, "uuid"),
        "project_name": _dict_field(project, "name"),
        "project_key": _dict_field(project, "key"),
        "owner_name": _dict_field(owner, "name"),
        "priority_uuid": priority_uuid or _dict_field(priority_obj, "uuid"),
        "priority_value": priority_value,
        "priority_bg_color": priority_bg,
        "priority_color": priority_fg,
        "priority_position": priority_position,
        "sprint_uuid": sprint_uuid,
        "sprint_name": sprint_name,
        "sprint_key": sprint_key,
        "issue_type_uuid": _dict_field(task.get("issueType"), "uuid"),
        "issue_type_scope_uuid": _dict_field(task.get("issueTypeScope"), "uuid"),
        "issue_type_manhour_mode": _manhour_statistic_mode(task.get("issueType")),
        "sub_issue_type_uuid": _dict_field(task.get("subIssueType"), "uuid"),
        "sub_issue_type_manhour_mode": _manhour_statistic_mode(task.get("subIssueType")),
        "parent_uuid": _dict_field(task.get("parent"), "uuid"),
        "path": _scalar_field(task, "path"),
        "position": _scalar_field(task, "position"),
        "estimated_hours": _scalar_field(task, "estimatedHours"),
        "remaining_manhour": _scalar_field(task, "remainingManhour"),
        "total_estimated_hours": _scalar_field(task, "totalEstimatedHours"),
        "total_manhour": _scalar_field(task, "totalManhour"),
        "total_remaining_hours": _scalar_field(task, "totalRemainingHours"),
        "sub_task_count": _scalar_field(task, "subTaskCount"),
        "sub_task_done_count": _scalar_field(task, "subTaskDoneCount"),
        "important_fields_json": important_fields_json(task),
        "description_text": _description_text_from_task(task),
        "rdm_project_number": _scalar_field(task, "_LLQqmDX7"),
        "completed_item_appear_time_raw": _scalar_field(
            task,
            "_3o75KFma",
        ),
        "defect_software_type_value": defect_type_value,
        "defect_software_type_bg_color": defect_type_bg,
        "defect_software_type_color": defect_type_fg,
        "defect_level_value": defect_level_value,
        "defect_level_bg_color": defect_level_bg,
        "defect_level_color": defect_level_fg,
        "defect_quality_value": defect_quality_value,
        "defect_quality_bg_color": defect_quality_bg,
        "defect_quality_color": defect_quality_fg,
        "defect_pending_regression_time_raw": _scalar_field(
            task,
            ALM_DEFECT_PENDING_REGRESSION_TIME_FIELD,
        ),
        "defect_regression_fail_stay_count": _scalar_field(
            task,
            ALM_DEFECT_REGRESSION_FAIL_STAY_COUNT_FIELD,
        ),
        "defect_software_problem_category_value": problem_category_value,
        "defect_software_problem_category_bg_color": problem_category_bg,
        "defect_software_problem_category_color": problem_category_fg,
        "defect_stage_value": defect_stage_value,
        "defect_stage_bg_color": defect_stage_bg,
        "defect_stage_color": defect_stage_fg,
    }

_PARSED_KEY = "_parsed_alm_response_json"
_PARSE_FAILED_KEY = "_parsed_alm_response_failed"
_BUCKET_TASKS_KEY = "_parsed_alm_bucket_tasks"
_BUCKET_TEST_PLANS_KEY = "_parsed_alm_bucket_test_plans"
_BUCKET_TEST_CASES_KEY = "_parsed_alm_bucket_test_cases"
_BUCKET_TEST_PLAN_CASES_KEY = "_parsed_alm_bucket_test_plan_cases"
_TEST_CASE_LIBRARIES_KEY = "_parsed_alm_test_case_libraries"
_PAGE_INFO_KEY = "_parsed_alm_page_info"
_TOTAL_COUNT_KEY = "_parsed_alm_total_count"


def parse_alm_response_preview(result: dict[str, Any]) -> dict[str, Any] | None:
    """同一 result 字典内只解析一次 response_preview，供多处提取逻辑复用。"""
    if result.get(_PARSE_FAILED_KEY):
        return None

    cached = result.get(_PARSED_KEY)
    if cached is not None:
        return cached if isinstance(cached, dict) else None

    preview = str(result.get("response_preview", "")).strip()
    if not preview:
        result[_PARSE_FAILED_KEY] = True
        return None

    try:
        payload = json.loads(preview)
    except json.JSONDecodeError:
        result[_PARSE_FAILED_KEY] = True
        return None

    if not isinstance(payload, dict):
        result[_PARSE_FAILED_KEY] = True
        return None

    result[_PARSED_KEY] = payload
    return payload


def collect_alm_response_tasks(result: dict[str, Any]) -> list[dict[str, Any]]:
    """从已解析的 ALM 响应中收集 tasks，同一 result 只遍历 buckets 一次。"""
    cached = result.get(_BUCKET_TASKS_KEY)
    if cached is not None:
        return cached if isinstance(cached, list) else []

    extracted: list[dict[str, Any]] = []
    payload = parse_alm_response_preview(result)
    if payload is None:
        result[_BUCKET_TASKS_KEY] = extracted
        return extracted

    data = payload.get("data")
    if not isinstance(data, dict):
        result[_BUCKET_TASKS_KEY] = extracted
        return extracted

    buckets = data.get("buckets")
    if not isinstance(buckets, list):
        result[_BUCKET_TASKS_KEY] = extracted
        return extracted

    for bucket in buckets:
        if not isinstance(bucket, dict):
            continue
        tasks = bucket.get("tasks")
        if not isinstance(tasks, list):
            continue
        for task in tasks:
            if isinstance(task, dict):
                extracted.append(task)

    result[_BUCKET_TASKS_KEY] = extracted
    return extracted


def _append_testcase_plans_from_bucket(
    extracted: list[dict[str, Any]],
    bucket: dict[str, Any],
) -> None:
    plans = bucket.get("testcasePlans")
    if not isinstance(plans, list):
        return
    for plan in plans:
        if isinstance(plan, dict):
            extracted.append(plan)


def collect_alm_test_plan_tasks(result: dict[str, Any]) -> list[dict[str, Any]]:
    """从 QUERY_TESTPLAN_LIST 响应中收集 testcasePlans。"""
    cached = result.get(_BUCKET_TEST_PLANS_KEY)
    if cached is not None:
        return cached if isinstance(cached, list) else []

    extracted: list[dict[str, Any]] = []
    payload = parse_alm_response_preview(result)
    if payload is None:
        result[_BUCKET_TEST_PLANS_KEY] = extracted
        return extracted

    data = payload.get("data")
    if not isinstance(data, dict):
        result[_BUCKET_TEST_PLANS_KEY] = extracted
        return extracted

    buckets = data.get("buckets")
    if isinstance(buckets, dict):
        _append_testcase_plans_from_bucket(extracted, buckets)
    elif isinstance(buckets, list):
        for bucket in buckets:
            if isinstance(bucket, dict):
                _append_testcase_plans_from_bucket(extracted, bucket)

    result[_BUCKET_TEST_PLANS_KEY] = extracted
    return extracted


def _append_testcase_cases_from_bucket(
    extracted: list[dict[str, Any]],
    bucket: dict[str, Any],
) -> None:
    cases = bucket.get("testcaseCases")
    if not isinstance(cases, list):
        return
    for case in cases:
        if isinstance(case, dict):
            extracted.append(case)


def collect_alm_test_case_records(result: dict[str, Any]) -> list[dict[str, Any]]:
    """从 library-testcase-list-paged 响应中收集 testcaseCases。"""
    cached = result.get(_BUCKET_TEST_CASES_KEY)
    if cached is not None:
        return cached if isinstance(cached, list) else []

    extracted: list[dict[str, Any]] = []
    payload = parse_alm_response_preview(result)
    if payload is None:
        result[_BUCKET_TEST_CASES_KEY] = extracted
        return extracted

    data = payload.get("data")
    if not isinstance(data, dict):
        result[_BUCKET_TEST_CASES_KEY] = extracted
        return extracted

    buckets = data.get("buckets")
    if isinstance(buckets, dict):
        _append_testcase_cases_from_bucket(extracted, buckets)
    elif isinstance(buckets, list):
        for bucket in buckets:
            if isinstance(bucket, dict):
                _append_testcase_cases_from_bucket(extracted, bucket)

    result[_BUCKET_TEST_CASES_KEY] = extracted
    return extracted


def extract_alm_test_case_library_uuids(result: dict[str, Any]) -> list[str]:
    """解析响应中的 testcaseLibraries，返回 uuid 列表。"""
    cached = result.get(_TEST_CASE_LIBRARIES_KEY)
    if cached is not None:
        return list(cached) if isinstance(cached, list) else []

    uuids: list[str] = []
    seen: set[str] = set()
    payload = parse_alm_response_preview(result)
    if payload is None:
        result[_TEST_CASE_LIBRARIES_KEY] = uuids
        return uuids

    data = payload.get("data")
    if not isinstance(data, dict):
        result[_TEST_CASE_LIBRARIES_KEY] = uuids
        return uuids

    libraries = data.get("testcaseLibraries")
    if isinstance(libraries, list):
        for item in libraries:
            if not isinstance(item, dict):
                continue
            uuid = str(item.get("uuid", "")).strip()
            if uuid and uuid not in seen:
                seen.add(uuid)
                uuids.append(uuid)

    result[_TEST_CASE_LIBRARIES_KEY] = uuids
    return uuids


def format_testcase_case_id_display(case: dict[str, Any]) -> str:
    """用例展示 ID：优先 id（如 T67034），否则从 key 去掉 testcase_case- 前缀。"""
    raw_id = case.get("id")
    if raw_id is not None:
        token = str(raw_id).strip()
        if token and token.lower() != "none":
            return token
    key = str(case.get("key", "")).strip()
    if key.startswith("testcase_case-"):
        return key.split("testcase_case-", 1)[-1]
    return key


def extract_test_case_snapshot_fields(case: dict[str, Any]) -> dict[str, str]:
    """从 testcaseCases 字典提取可落库字段。"""
    assign = case.get("assign")
    if not isinstance(assign, dict):
        assign = {}
    priority = case.get("priority")
    if not isinstance(priority, dict):
        priority = {}
    case_type = case.get("type")
    if not isinstance(case_type, dict):
        case_type = {}
    library = case.get("testcaseLibrary")
    if not isinstance(library, dict):
        library = {}

    from .alm_task_db_sql import _normalize_create_time_to_ms

    priority_value, priority_bg, priority_fg, priority_uuid = task_priority_visual(case)

    def _snapshot_time_raw(field_key: str) -> str:
        normalized_ms = _normalize_create_time_to_ms(case.get(field_key))
        if normalized_ms is not None:
            return str(normalized_ms)
        return str(case.get(field_key, "")).strip()

    return {
        "case_key": str(case.get("key", "")).strip(),
        "case_id": format_testcase_case_id_display(case),
        "case_name": str(case.get("name", "")).strip(),
        "assign_uuid": str(assign.get("uuid", "")).strip(),
        "assign_name": str(assign.get("name", "")).strip(),
        "priority_uuid": str(priority.get("uuid", "")).strip() or priority_uuid,
        "priority_value": priority_value,
        "priority_bg_color": priority_bg,
        "priority_color": priority_fg,
        "type_uuid": str(case_type.get("uuid", "")).strip(),
        "type_value": str(case_type.get("value", "")).strip(),
        "create_time_raw": _snapshot_time_raw("createTime"),
        "update_time_raw": _snapshot_time_raw("updateTime"),
        "library_uuid": str(library.get("uuid", "")).strip(),
        "library_name": str(library.get("name", "")).strip(),
    }


def extract_test_plan_case_snapshot_fields(
    plan_case: dict[str, Any],
    *,
    field_maps: dict[str, dict[str, str]] | None = None,
) -> dict[str, str]:
    """从 testcasePlanCases 单条记录提取可落库字段（含嵌套 testcaseCase）。"""
    case = plan_case.get("testcaseCase")
    if not isinstance(case, dict):
        case = {}

    fields = dict(extract_test_case_snapshot_fields(case))
    maps = field_maps or {}
    priority_uuid = fields.get("priority_uuid", "")
    type_uuid = fields.get("type_uuid", "")
    if not fields.get("priority_value") and priority_uuid:
        fields["priority_value"] = _resolve_testcase_option_label(maps, "priority", priority_uuid)
    if not fields.get("type_value") and type_uuid:
        fields["type_value"] = _resolve_testcase_option_label(maps, "type", type_uuid)

    library_name = _library_name_from_testcase_case(case)
    if library_name:
        fields["library_name"] = library_name

    module = case.get("testcaseModule")
    if not isinstance(module, dict):
        module = {}
    library = case.get("testcaseLibrary")
    if not isinstance(library, dict):
        library = {}
    field_config = library.get("testcaseFieldConfig")
    if not isinstance(field_config, dict):
        field_config = {}

    executor = plan_case.get("executor")
    if not isinstance(executor, dict):
        executor = {}

    from .alm_task_db_sql import normalize_alm_time_raw as _time_raw

    related_wiki = case.get("relatedWikiPage")
    if isinstance(related_wiki, list):
        related_wiki_json = json.dumps(related_wiki, ensure_ascii=False, sort_keys=True)
    else:
        related_wiki_json = ""

    case_uuid = str(case.get("uuid", "") or plan_case.get("inCaseUUID", "")).strip()

    return {
        **fields,
        "plan_case_key": str(plan_case.get("key", "")).strip(),
        "in_case_uuid": str(plan_case.get("inCaseUUID", "")).strip(),
        "result": normalize_test_plan_case_result_key(plan_case.get("result")),
        "note": str(plan_case.get("note", "")).strip(),
        "executed_time_raw": _time_raw(plan_case.get("executedTime")),
        "executor_uuid": str(executor.get("uuid", "")).strip(),
        "executor_name": str(executor.get("name", "")).strip(),
        "case_uuid": case_uuid,
        "name_pinyin": str(case.get("namePinyin", "")).strip(),
        "condition": str(case.get("condition", "")).strip(),
        "desc": str(case.get("desc", "")).strip(),
        "path": str(case.get("path", "")).strip(),
        "field_config_uuid": str(field_config.get("uuid", "")).strip(),
        "field_config_name": str(field_config.get("name", "")).strip(),
        "module_uuid": str(module.get("uuid", "")).strip(),
        "module_path": str(module.get("path", "")).strip(),
        "related_wiki_pages_json": related_wiki_json,
    }


def _resolve_testcase_option_label(
    field_maps: dict[str, dict[str, str]],
    field_key: str,
    option_uuid: str,
) -> str:
    token = str(option_uuid or "").strip()
    if not token:
        return ""
    return str(field_maps.get(field_key, {}).get(token, "")).strip()


def extract_testcase_field_option_maps(result: dict[str, Any]) -> dict[str, dict[str, str]]:
    """从 plan-testcase-list 响应 fields 解析 priority/type 等选项 uuid→label。"""
    cached = result.get("_parsed_testcase_field_option_maps")
    if isinstance(cached, dict):
        return cached

    maps: dict[str, dict[str, str]] = {}
    payload = parse_alm_response_preview(result)
    if payload is not None:
        data = payload.get("data")
        if isinstance(data, dict):
            fields = data.get("fields")
            if isinstance(fields, list):
                for field in fields:
                    if not isinstance(field, dict):
                        continue
                    field_key = str(field.get("key", "")).strip()
                    if not field_key:
                        continue
                    options = field.get("options")
                    if not isinstance(options, list):
                        continue
                    option_map = maps.setdefault(field_key, {})
                    for option in options:
                        if not isinstance(option, dict):
                            continue
                        uuid = str(option.get("uuid", "")).strip()
                        value = str(option.get("value", "")).strip()
                        if uuid and value:
                            option_map[uuid] = value
                    aliases = field.get("aliases")
                    if isinstance(aliases, list):
                        for alias in aliases:
                            alias_key = str(alias or "").strip()
                            if alias_key and alias_key not in maps:
                                maps[alias_key] = option_map

    result["_parsed_testcase_field_option_maps"] = maps
    return maps


def _library_name_from_testcase_case(case: dict[str, Any]) -> str:
    library = case.get("testcaseLibrary")
    if not isinstance(library, dict):
        return ""
    name = str(library.get("name", "")).strip()
    if name:
        return name
    config = library.get("testcaseFieldConfig")
    if isinstance(config, dict):
        return str(config.get("name", "")).strip()
    return ""


def _append_testcase_plan_cases_from_bucket(
    extracted: list[dict[str, Any]],
    bucket: dict[str, Any],
) -> None:
    plan_cases = bucket.get("testcasePlanCases")
    if not isinstance(plan_cases, list):
        return
    for item in plan_cases:
        if isinstance(item, dict):
            extracted.append(item)


_BUCKET_TEST_PLAN_MODULES_KEY = "_extracted_testcase_plan_modules"


def collect_test_plan_case_modules(result: dict[str, Any]) -> list[dict[str, Any]]:
    """从 testcase_module_tree_of_plan 响应收集 testcaseModules。"""
    cached = result.get(_BUCKET_TEST_PLAN_MODULES_KEY)
    if cached is not None:
        return cached if isinstance(cached, list) else []

    extracted: list[dict[str, Any]] = []
    payload = parse_alm_response_preview(result)
    if payload is None:
        result[_BUCKET_TEST_PLAN_MODULES_KEY] = extracted
        return extracted

    data = payload.get("data")
    if not isinstance(data, dict):
        result[_BUCKET_TEST_PLAN_MODULES_KEY] = extracted
        return extracted

    plans = data.get("testcasePlans")
    if isinstance(plans, list):
        for plan in plans:
            if not isinstance(plan, dict):
                continue
            modules = plan.get("testcaseModules")
            if isinstance(modules, list):
                for module in modules:
                    if isinstance(module, dict):
                        extracted.append(module)

    result[_BUCKET_TEST_PLAN_MODULES_KEY] = extracted
    return extracted


def collect_alm_test_plan_case_records(result: dict[str, Any]) -> list[dict[str, Any]]:
    """从 plan-testcase-list 响应中收集 testcasePlanCases。"""
    cached = result.get(_BUCKET_TEST_PLAN_CASES_KEY)
    if cached is not None:
        return cached if isinstance(cached, list) else []

    extracted: list[dict[str, Any]] = []
    payload = parse_alm_response_preview(result)
    if payload is None:
        result[_BUCKET_TEST_PLAN_CASES_KEY] = extracted
        return extracted

    data = payload.get("data")
    if not isinstance(data, dict):
        result[_BUCKET_TEST_PLAN_CASES_KEY] = extracted
        return extracted

    buckets = data.get("buckets")
    if isinstance(buckets, dict):
        _append_testcase_plan_cases_from_bucket(extracted, buckets)
    elif isinstance(buckets, list):
        for bucket in buckets:
            if isinstance(bucket, dict):
                _append_testcase_plan_cases_from_bucket(extracted, bucket)

    result[_BUCKET_TEST_PLAN_CASES_KEY] = extracted
    return extracted


def extract_test_plan_summary_from_case_list(
    result: dict[str, Any],
    plan_uuid: str,
) -> dict[str, int]:
    """从 plan-testcase-list 响应 testcasePlans 提取计划用例统计。"""
    token = str(plan_uuid or "").strip()
    summary = {
        "passed": 0,
        "failed": 0,
        "blocked": 0,
        "skipped": 0,
        "todo": 0,
    }
    if not token:
        return summary

    payload = parse_alm_response_preview(result)
    if payload is None:
        return summary
    data = payload.get("data")
    if not isinstance(data, dict):
        return summary
    plans = data.get("testcasePlans")
    if not isinstance(plans, list):
        return summary

    for plan in plans:
        if not isinstance(plan, dict):
            continue
        if str(plan.get("uuid", "")).strip() != token:
            continue
        for key, field in (
            ("passed", "passedCaseCount"),
            ("failed", "failedCaseCount"),
            ("blocked", "blockedCaseCount"),
            ("skipped", "skippedCaseCount"),
            ("todo", "todoCaseCount"),
        ):
            value = plan.get(field)
            try:
                summary[key] = max(0, int(value))
            except (TypeError, ValueError):
                summary[key] = 0
        break
    return summary


def _merge_test_plan_case_execution_steps(
    library_steps: list[dict[str, Any]],
    plan_steps: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    plan_by_library_step: dict[str, dict[str, Any]] = {}
    for plan_step in plan_steps:
        if not isinstance(plan_step, dict):
            continue
        case_step = plan_step.get("testcaseCaseStep")
        if not isinstance(case_step, dict):
            continue
        for token in (
            str(case_step.get("uuid", "")).strip(),
            str(case_step.get("key", "")).strip(),
        ):
            if token:
                plan_by_library_step[token] = plan_step

    merged: list[dict[str, Any]] = []
    for library_step in library_steps:
        if not isinstance(library_step, dict):
            continue
        step_uuid = str(library_step.get("uuid", "")).strip()
        step_key = str(library_step.get("key", "")).strip()
        plan_step = plan_by_library_step.get(step_uuid) or plan_by_library_step.get(step_key) or {}
        merged.append(
            {
                "index": library_step.get("index"),
                "desc": str(library_step.get("desc", "")).strip(),
                "expected": str(library_step.get("result", "")).strip(),
                "actual": str(plan_step.get("actualResult", "")).strip(),
                "step_result": str(plan_step.get("stepResult", "")).strip(),
                "library_step_key": step_key,
                "plan_step_key": str(plan_step.get("key", "")).strip(),
            }
        )
    merged.sort(key=lambda item: (item.get("index") is None, item.get("index") or 0))
    return merged


def parse_alm_test_plan_case_detail(result: dict[str, Any]) -> dict[str, Any] | None:
    """解析 plancase-detail GraphQL 响应为弹窗展示结构。"""
    payload = parse_alm_response_preview(result)
    if payload is None:
        return None
    data = payload.get("data")
    if not isinstance(data, dict):
        return None

    plan_cases = data.get("testcasePlanCases")
    if not isinstance(plan_cases, list) or not plan_cases:
        return None
    plan_case = plan_cases[0]
    if not isinstance(plan_case, dict):
        return None

    case = plan_case.get("testcaseCase")
    if not isinstance(case, dict):
        case = {}
    plan = plan_case.get("testcasePlan")
    if not isinstance(plan, dict):
        plan = {}

    library_steps = plan_case.get("testcaseCaseSteps")
    if not isinstance(library_steps, list):
        library_steps = []
    plan_steps = data.get("testcasePlanCaseSteps")
    if not isinstance(plan_steps, list):
        plan_steps = []

    path_modules = case.get("pathModules")
    module_path = ""
    if isinstance(path_modules, list):
        module_path = " / ".join(
            str(item.get("name", "")).strip()
            for item in path_modules
            if isinstance(item, dict) and str(item.get("name", "")).strip()
        )

    nav_cases: list[dict[str, str]] = []
    raw_nav = data.get("testcaseCases")
    if isinstance(raw_nav, list):
        for item in raw_nav:
            if not isinstance(item, dict):
                continue
            nav_cases.append(
                {
                    "uuid": str(item.get("uuid", "")).strip(),
                    "name": str(item.get("name", "")).strip(),
                    "key": str(item.get("key", "")).strip(),
                }
            )

    custom_product = ""
    custom_field = case.get("_AHnjfs3S")
    if isinstance(custom_field, dict):
        custom_product = str(custom_field.get("value", "")).strip()
    design_basis = str(case.get("_2q6f3Kfo", "")).strip()

    executor = plan_case.get("executor")
    if not isinstance(executor, dict):
        executor = {}

    from .alm_task_db_sql import normalize_alm_time_raw

    return {
        "plan_case_key": str(plan_case.get("key", "")).strip(),
        "in_case_uuid": str(plan_case.get("inCaseUUID", "")).strip(),
        "result": normalize_test_plan_case_result_key(plan_case.get("result")),
        "note": str(plan_case.get("note", "")).strip(),
        "executed_time": normalize_alm_time_raw(plan_case.get("executedTime")),
        "executor_name": str(executor.get("name", "")).strip(),
        "case_uuid": str(case.get("uuid", "")).strip(),
        "case_id": format_testcase_case_id_display(case),
        "case_key": str(case.get("key", "")).strip(),
        "case_name": str(case.get("name", "")).strip(),
        "condition": str(case.get("condition", "")).strip(),
        "desc": str(case.get("desc", "")).strip(),
        "assign_name": str((case.get("assign") or {}).get("name", "")).strip()
        if isinstance(case.get("assign"), dict)
        else "",
        "priority_value": str((case.get("priority") or {}).get("value", "")).strip()
        if isinstance(case.get("priority"), dict)
        else "",
        "type_value": str((case.get("type") or {}).get("value", "")).strip()
        if isinstance(case.get("type"), dict)
        else "",
        "create_time": str(case.get("createTime", "")).strip(),
        "update_time": str(case.get("updateTime", "")).strip(),
        "module_path": module_path,
        "custom_product": custom_product,
        "design_basis": design_basis,
        "plan_uuid": str(plan.get("uuid", "")).strip(),
        "plan_name": str(plan.get("name", "")).strip(),
        "plan_status": str((plan.get("status") or {}).get("name", "")).strip()
        if isinstance(plan.get("status"), dict)
        else "",
        "steps": _merge_test_plan_case_execution_steps(library_steps, plan_steps),
        "nav_cases": nav_cases,
    }


def alm_test_plan_case_dict_to_row(
    plan_case: dict[str, Any],
    *,
    field_maps: dict[str, dict[str, str]] | None = None,
) -> AlmTaskRow | None:
    """将 testcasePlanCases 单条记录转为详情表格行。"""
    case = plan_case.get("testcaseCase")
    if not isinstance(case, dict):
        return None

    fields = extract_test_case_snapshot_fields(case)
    maps = field_maps or {}
    priority_uuid = fields.get("priority_uuid", "")
    type_uuid = fields.get("type_uuid", "")
    if not fields.get("priority_value") and priority_uuid:
        fields = dict(fields)
        fields["priority_value"] = _resolve_testcase_option_label(maps, "priority", priority_uuid)
    if not fields.get("type_value") and type_uuid:
        fields = dict(fields)
        fields["type_value"] = _resolve_testcase_option_label(maps, "type", type_uuid)

    case_uuid = str(case.get("uuid", "") or plan_case.get("inCaseUUID", "")).strip()
    case_id_display = fields.get("case_id") or fields.get("case_key")
    if not (fields.get("case_name") or case_uuid or case_id_display):
        return None

    executor = plan_case.get("executor")
    executor_name = ""
    if isinstance(executor, dict):
        executor_name = str(executor.get("name", "")).strip()

    result_raw = normalize_test_plan_case_result_key(plan_case.get("result"))
    result_label = format_test_plan_case_result_label(result_raw)
    executed_raw = str(plan_case.get("executedTime", "")).strip()
    if not executed_raw or executed_raw.lower() == "none":
        executed_display = "-"
    else:
        executed_display = format_alm_timestamp(executed_raw)

    return pack_alm_task_row(
        fields.get("assign_name", ""),
        executor_name,
        fields.get("case_name", ""),
        "",
        fields.get("type_value", ""),
        "",
        "",
        "",
        fields.get("priority_value", ""),
        fields.get("priority_bg_color", ""),
        fields.get("priority_color", ""),
        case_uuid,
        tail=(
            case_id_display,
            "",
            result_raw,
            "",
            executed_display,
            result_label,
            "",
        ),
    )


def alm_test_case_dict_to_row(case: dict[str, Any]) -> AlmTaskRow | None:
    """将 testcaseCases 单条记录转为表格行（ID/名称/维护人/优先级/类型/创建/更新时间）。"""
    fields = extract_test_case_snapshot_fields(case)
    case_uuid = str(case.get("uuid", "")).strip()
    if not (fields.get("case_name") or case_uuid or fields.get("case_id")):
        return None

    return pack_alm_task_row(
        fields.get("assign_name", ""),
        "",
        fields.get("case_name", ""),
        fields.get("create_time_raw", ""),
        fields.get("type_value", ""),
        "",
        fields.get("library_name", ""),
        "",
        fields.get("priority_value", ""),
        fields.get("priority_bg_color", ""),
        fields.get("priority_color", ""),
        case_uuid,
        tail=(
            fields.get("case_id", ""),
            "",
            "",
            "",
            fields.get("update_time_raw", ""),
        ),
    )


def _test_plan_snapshot_derived(plan: dict[str, Any]) -> dict[str, str]:
    """从 testcasePlans 原始 dict 提取负责人/阶段/日期/报告/检查点等派生字段。"""
    assign_names: list[str] = []
    assign_uuids: list[str] = []
    assigns = plan.get("assigns")
    if isinstance(assigns, list):
        for item in assigns:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            if name and name not in assign_names:
                assign_names.append(name)
            token = str(item.get("uuid", "")).strip()
            if token and token not in assign_uuids:
                assign_uuids.append(token)

    report_names: list[str] = []
    reports = plan.get("planReports")
    if isinstance(reports, list):
        for item in reports:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            if name and name not in report_names:
                report_names.append(name)

    check_points_summary = ""
    points = plan.get("checkPoints")
    if isinstance(points, list) and points:
        totals: dict[tuple[str, str], int] = {}
        for item in points:
            if not isinstance(item, dict):
                continue
            result = str(item.get("case_result", "")).strip() or "unknown"
            checkpoint = str(item.get("check_point", "")).strip() or "point"
            totals[(checkpoint, result)] = totals.get((checkpoint, result), 0) + 1
        check_points_summary = " ".join(
            f"{checkpoint}:{result}×{count}"
            for (checkpoint, result), count in sorted(totals.items())
        )

    plan_date_raw = ""
    for key, value in plan.items():
        if not str(key).startswith("_"):
            continue
        if value is None:
            continue
        plan_date_raw = str(value).strip()
        break

    plan_stage = ""
    stage = plan.get("planStage")
    if isinstance(stage, dict):
        plan_stage = str(stage.get("value", "")).strip()

    return {
        "assign_names": "、".join(assign_names),
        "assign_uuids": ",".join(assign_uuids),
        "plan_reports_summary": "、".join(report_names),
        "check_points_summary": check_points_summary,
        "plan_date_raw": plan_date_raw,
        "plan_stage": plan_stage,
    }


def extract_test_plan_snapshot_fields(plan: dict[str, Any]) -> dict[str, str]:
    """从 testcasePlans 单条记录提取结构化字段，供 SQLite 与表格行尾复用。"""
    owner = plan.get("owner")
    if not isinstance(owner, dict):
        owner = {}
    status = plan.get("status")
    if not isinstance(status, dict):
        status = {}
    project = plan.get("relatedProject")
    if not isinstance(project, dict):
        project = {}
    sprint = plan.get("relatedSprint")
    if not isinstance(sprint, dict):
        sprint = {}
    issue_type = plan.get("relatedIssueType")
    if not isinstance(issue_type, dict):
        issue_type = {}

    def _count_field(key: str) -> str:
        value = plan.get(key)
        if value is None:
            return ""
        return str(value).strip()

    project_name = _related_project_name(plan)
    derived = _test_plan_snapshot_derived(plan)
    return {
        "plan_key": str(plan.get("key", "")).strip(),
        "plan_name": str(plan.get("name", "")).strip(),
        "name_pinyin": str(plan.get("namePinyin", "")).strip(),
        "owner_uuid": str(owner.get("uuid", "")).strip(),
        "owner_name": str(owner.get("name", "")).strip(),
        "assign_uuids": derived["assign_uuids"],
        "assign_names": derived["assign_names"],
        "status_uuid": str(status.get("uuid", "")).strip(),
        "status_name": format_alm_task_status(status),
        "status_category": str(status.get("category", "")).strip(),
        "plan_stage": derived["plan_stage"],
        "create_time_raw": str(plan.get("createTime", "")).strip(),
        "plan_date_raw": derived["plan_date_raw"],
        "project_uuid": str(project.get("uuid", "")).strip(),
        "project_name": project_name,
        "project_key": str(project.get("key", "")).strip(),
        "sprint_uuid": str(sprint.get("uuid", "")).strip(),
        "sprint_name": str(sprint.get("name", "")).strip(),
        "issue_type_uuid": str(issue_type.get("uuid", "")).strip(),
        "issue_type_name": str(issue_type.get("name", "")).strip(),
        "todo_case_count": _count_field("todoCaseCount"),
        "passed_case_count": _count_field("passedCaseCount"),
        "failed_case_count": _count_field("failedCaseCount"),
        "blocked_case_count": _count_field("blockedCaseCount"),
        "skipped_case_count": _count_field("skippedCaseCount"),
        "is_sample": "1" if bool(plan.get("isSample")) else "0",
        "plan_reports_summary": derived["plan_reports_summary"],
        "check_points_summary": derived["check_points_summary"],
    }


def build_alm_test_plan_row_tail(plan: dict[str, Any]) -> tuple[str, str, str, str, str, str, str]:
    """行尾：已测用例、父项、用例进度、工时、计划日期、关联缺陷类型、报告/检查点。"""
    fields = extract_test_plan_snapshot_fields(plan)
    summary = fields.get("plan_reports_summary", "") or fields.get("check_points_summary", "")
    progress_json = encode_test_plan_case_counts(
        passed=fields.get("passed_case_count", ""),
        failed=fields.get("failed_case_count", ""),
        blocked=fields.get("blocked_case_count", ""),
        skipped=fields.get("skipped_case_count", ""),
        todo=fields.get("todo_case_count", ""),
    )
    return (
        format_test_plan_tested_cases(decode_test_plan_case_counts(progress_json)),
        "",
        progress_json,
        "",
        fields.get("plan_date_raw", ""),
        fields.get("issue_type_name", ""),
        summary,
    )


def build_alm_test_plan_row_tail_from_snapshot(
    *,
    plan_date_raw: str = "",
    issue_type_name: str = "",
    plan_reports_summary: str = "",
    check_points_summary: str = "",
    passed_case_count: str = "",
    failed_case_count: str = "",
    blocked_case_count: str = "",
    skipped_case_count: str = "",
    todo_case_count: str = "",
    raw_plan: dict[str, Any] | None = None,
) -> tuple[str, str, str, str, str, str, str]:
    if isinstance(raw_plan, dict):
        return build_alm_test_plan_row_tail(raw_plan)

    summary = str(plan_reports_summary or "").strip() or str(check_points_summary or "").strip()
    progress_json = encode_test_plan_case_counts(
        passed=passed_case_count,
        failed=failed_case_count,
        blocked=blocked_case_count,
        skipped=skipped_case_count,
        todo=todo_case_count,
    )
    return (
        format_test_plan_tested_cases(decode_test_plan_case_counts(progress_json)),
        "",
        progress_json,
        "",
        str(plan_date_raw or "").strip(),
        str(issue_type_name or "").strip(),
        summary,
    )


def update_alm_project_name_lookup(project_names_by_uuid: dict[str, str]) -> None:
    """由 ALM stamps 项目列表填充，供测试计划 relatedProject 显示名回退。"""
    global _alm_project_name_by_uuid
    _alm_project_name_by_uuid = {
        str(uuid).strip(): str(name).strip()
        for uuid, name in project_names_by_uuid.items()
        if str(uuid).strip() and str(name).strip()
    }


def _looks_readable_project_label(text: str) -> bool:
    normalized = str(text or "").strip()
    if not normalized:
        return False
    if re.search(r"[\u4e00-\u9fff]", normalized):
        return True
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9._\- ]{0,48}", normalized))


def _project_label_from_name_pinyin(name_pinyin: str) -> str:
    """namePinyin 常为「编号—拼音」或带英文后缀，避免整段拼音作为项目名展示。"""
    normalized = str(name_pinyin or "").strip()
    if not normalized:
        return ""
    for separator in ("—", "---", "–", "-"):
        if separator not in normalized:
            continue
        prefix, suffix = normalized.split(separator, 1)
        prefix = prefix.strip()
        suffix = suffix.strip()
        if " " in suffix:
            tail = suffix.rsplit(" ", 1)[-1].strip()
            if _looks_readable_project_label(tail):
                return f"{prefix} {tail}".strip() if prefix else tail
        if prefix and not suffix:
            return prefix
        if prefix:
            return prefix
    if _looks_readable_project_label(normalized):
        return normalized
    return ""


def _related_project_name(plan: dict[str, Any]) -> str:
    project = plan.get("relatedProject")
    if not isinstance(project, dict):
        return ""
    name = str(project.get("name", "")).strip()
    if name:
        return name
    project_uuid = str(project.get("uuid", "")).strip()
    if project_uuid:
        cached_name = _alm_project_name_by_uuid.get(project_uuid, "").strip()
        if cached_name:
            return cached_name
    return _project_label_from_name_pinyin(str(project.get("namePinyin", "")).strip())


_ALM_TASK_ROW_TAIL_LEN = 26


def _empty_alm_task_row_tail() -> tuple[str, ...]:
    return ("",) * _ALM_TASK_ROW_TAIL_LEN


def _normalize_alm_row_tail(
    tail: tuple[str, ...] | list[str] | None,
) -> tuple[str, ...]:
    normalized = list(_empty_alm_task_row_tail())
    if tail:
        for index, value in enumerate(tail):
            if index < len(normalized):
                normalized[index] = str(value or "").strip()
    return tuple(normalized)


def build_alm_task_row_tail(task: dict[str, Any]) -> tuple[str, ...]:
    """行尾：编号…切为待回归时间、回归不通过-停留次数。"""
    fields = extract_task_snapshot_fields(task)
    description_text = fields.get("description_text", "")
    return (
        fields.get("task_number", ""),
        format_alm_parent_uuid_display(fields.get("parent_uuid", "")),
        format_alm_sub_task_progress(
            fields.get("sub_task_done_count", ""),
            fields.get("sub_task_count", ""),
        ),
        format_alm_task_manhour_summary(
            estimated_hours=fields.get("estimated_hours", ""),
            remaining_manhour=fields.get("remaining_manhour", ""),
            total_manhour=fields.get("total_manhour", ""),
        ),
        format_alm_timestamp(fields.get("deadline", "")),
        _format_update_stamp_display(fields.get("server_update_stamp", "")),
        description_text,
        fields.get("rdm_project_number", ""),
        format_alm_timestamp(fields.get("completed_item_appear_time_raw", "")),
        fields.get("defect_software_type_value", ""),
        fields.get("defect_software_type_bg_color", ""),
        fields.get("defect_software_type_color", ""),
        fields.get("defect_level_value", ""),
        fields.get("defect_level_bg_color", ""),
        fields.get("defect_level_color", ""),
        fields.get("defect_quality_value", ""),
        fields.get("defect_quality_bg_color", ""),
        fields.get("defect_quality_color", ""),
        format_alm_timestamp(fields.get("defect_pending_regression_time_raw", "")),
        fields.get("defect_regression_fail_stay_count", ""),
        fields.get("defect_software_problem_category_value", ""),
        fields.get("defect_software_problem_category_bg_color", ""),
        fields.get("defect_software_problem_category_color", ""),
        fields.get("defect_stage_value", ""),
        fields.get("defect_stage_bg_color", ""),
        fields.get("defect_stage_color", ""),
    )


def build_alm_task_row_tail_from_snapshot(
    *,
    task_number: str = "",
    parent_uuid: str = "",
    sub_task_done_count: str = "",
    sub_task_count: str = "",
    estimated_hours: str = "",
    remaining_manhour: str = "",
    total_manhour: str = "",
    deadline: str = "",
    server_update_stamp: str = "",
    description_text: str = "",
    rdm_project_number: str = "",
    completed_item_appear_time_raw: str = "",
    defect_software_type_value: str = "",
    defect_software_type_bg_color: str = "",
    defect_software_type_color: str = "",
    defect_level_value: str = "",
    defect_level_bg_color: str = "",
    defect_level_color: str = "",
    defect_quality_value: str = "",
    defect_quality_bg_color: str = "",
    defect_quality_color: str = "",
    defect_pending_regression_time_raw: str = "",
    defect_regression_fail_stay_count: str = "",
    defect_software_problem_category_value: str = "",
    defect_software_problem_category_bg_color: str = "",
    defect_software_problem_category_color: str = "",
    defect_stage_value: str = "",
    defect_stage_bg_color: str = "",
    defect_stage_color: str = "",
    raw_task: dict[str, Any] | None = None,
) -> tuple[str, ...]:
    """从 DB 结构化列组装行尾；缺项时回退 raw_json。"""
    number = str(task_number or "").strip()
    parent = str(parent_uuid or "").strip()
    done = str(sub_task_done_count or "").strip()
    total = str(sub_task_count or "").strip()
    estimated = str(estimated_hours or "").strip()
    remaining = str(remaining_manhour or "").strip()
    logged = str(total_manhour or "").strip()
    deadline_raw = str(deadline or "").strip()
    update_raw = str(server_update_stamp or "").strip()
    description_raw = str(description_text or "").strip()
    rdm_project_raw = str(rdm_project_number or "").strip()
    completed_appear_raw = str(completed_item_appear_time_raw or "").strip()
    defect_type_value_raw = str(defect_software_type_value or "").strip()
    defect_type_bg_raw = str(defect_software_type_bg_color or "").strip()
    defect_type_fg_raw = str(defect_software_type_color or "").strip()
    defect_level_value_raw = str(defect_level_value or "").strip()
    defect_level_bg_raw = str(defect_level_bg_color or "").strip()
    defect_level_fg_raw = str(defect_level_color or "").strip()
    defect_quality_value_raw = str(defect_quality_value or "").strip()
    defect_quality_bg_raw = str(defect_quality_bg_color or "").strip()
    defect_quality_fg_raw = str(defect_quality_color or "").strip()
    pending_regression_time_raw = str(defect_pending_regression_time_raw or "").strip()
    regression_fail_stay_count_raw = str(defect_regression_fail_stay_count or "").strip()
    problem_category_value_raw = str(defect_software_problem_category_value or "").strip()
    problem_category_bg_raw = str(defect_software_problem_category_bg_color or "").strip()
    problem_category_fg_raw = str(defect_software_problem_category_color or "").strip()
    defect_stage_value_raw = str(defect_stage_value or "").strip()
    defect_stage_bg_raw = str(defect_stage_bg_color or "").strip()
    defect_stage_fg_raw = str(defect_stage_color or "").strip()

    if isinstance(raw_task, dict):
        fields = extract_task_snapshot_fields(raw_task)
        if not number:
            number = fields.get("task_number", "")
        if not parent:
            parent = fields.get("parent_uuid", "")
        if not done and not total:
            done = fields.get("sub_task_done_count", "")
            total = fields.get("sub_task_count", "")
        if not estimated and not remaining and not logged:
            estimated = fields.get("estimated_hours", "")
            remaining = fields.get("remaining_manhour", "")
            logged = fields.get("total_manhour", "")
        if not deadline_raw:
            deadline_raw = fields.get("deadline", "")
        if not update_raw:
            update_raw = fields.get("server_update_stamp", "")
        if not description_raw:
            description_raw = fields.get("description_text", "")
        if not rdm_project_raw:
            rdm_project_raw = fields.get("rdm_project_number", "")
        if not completed_appear_raw:
            completed_appear_raw = fields.get("completed_item_appear_time_raw", "")
        if not defect_type_value_raw:
            defect_type_value_raw = fields.get("defect_software_type_value", "")
        if not defect_type_bg_raw:
            defect_type_bg_raw = fields.get("defect_software_type_bg_color", "")
        if not defect_type_fg_raw:
            defect_type_fg_raw = fields.get("defect_software_type_color", "")
        if not defect_level_value_raw:
            defect_level_value_raw = fields.get("defect_level_value", "")
        if not defect_level_bg_raw:
            defect_level_bg_raw = fields.get("defect_level_bg_color", "")
        if not defect_level_fg_raw:
            defect_level_fg_raw = fields.get("defect_level_color", "")
        if not defect_quality_value_raw:
            defect_quality_value_raw = fields.get("defect_quality_value", "")
        if not defect_quality_bg_raw:
            defect_quality_bg_raw = fields.get("defect_quality_bg_color", "")
        if not defect_quality_fg_raw:
            defect_quality_fg_raw = fields.get("defect_quality_color", "")
        if not pending_regression_time_raw:
            pending_regression_time_raw = fields.get("defect_pending_regression_time_raw", "")
        if not regression_fail_stay_count_raw:
            regression_fail_stay_count_raw = fields.get("defect_regression_fail_stay_count", "")
        if not problem_category_value_raw:
            problem_category_value_raw = fields.get("defect_software_problem_category_value", "")
        if not problem_category_bg_raw:
            problem_category_bg_raw = fields.get("defect_software_problem_category_bg_color", "")
        if not problem_category_fg_raw:
            problem_category_fg_raw = fields.get("defect_software_problem_category_color", "")
        if not defect_stage_value_raw:
            defect_stage_value_raw = fields.get("defect_stage_value", "")
        if not defect_stage_bg_raw:
            defect_stage_bg_raw = fields.get("defect_stage_bg_color", "")
        if not defect_stage_fg_raw:
            defect_stage_fg_raw = fields.get("defect_stage_color", "")

    return (
        number,
        format_alm_parent_uuid_display(parent),
        format_alm_sub_task_progress(done, total),
        format_alm_task_manhour_summary(
            estimated_hours=estimated,
            remaining_manhour=remaining,
            total_manhour=logged,
        ),
        format_alm_timestamp(deadline_raw),
        _format_update_stamp_display(update_raw),
        description_raw,
        rdm_project_raw,
        format_alm_timestamp(completed_appear_raw),
        defect_type_value_raw,
        defect_type_bg_raw,
        defect_type_fg_raw,
        defect_level_value_raw,
        defect_level_bg_raw,
        defect_level_fg_raw,
        defect_quality_value_raw,
        defect_quality_bg_raw,
        defect_quality_fg_raw,
        format_alm_timestamp(pending_regression_time_raw),
        regression_fail_stay_count_raw,
        problem_category_value_raw,
        problem_category_bg_raw,
        problem_category_fg_raw,
        defect_stage_value_raw,
        defect_stage_bg_raw,
        defect_stage_fg_raw,
    )


def pack_alm_task_row(
    assign_name: str,
    creator_name: str,
    task_name: str,
    create_time: str,
    status_label: str,
    status_category: str,
    project_name: str,
    sprint_name: str,
    priority_value: str,
    priority_bg: str,
    priority_fg: str,
    task_uuid: str,
    *,
    tail: tuple[str, ...] | list[str] | None = None,
) -> AlmTaskRow:
    row_tail = _normalize_alm_row_tail(tail)
    return (
        assign_name,
        creator_name,
        task_name,
        create_time,
        status_label,
        status_category,
        project_name,
        sprint_name,
        priority_value,
        priority_bg,
        priority_fg,
        task_uuid,
        *row_tail,
    )


def alm_test_plan_dict_to_row(plan: dict[str, Any]) -> AlmTaskRow | None:
    """将 testcasePlans 单条记录转为表格行（含用例统计、计划日期、关联信息等）。"""
    fields = extract_test_plan_snapshot_fields(plan)
    plan_uuid = str(plan.get("uuid", "")).strip()
    plan_name = fields.get("plan_name", "")
    if not (plan_name or plan_uuid or fields.get("plan_key")):
        return None

    assign_name = fields.get("assign_names", "")
    creator_name = fields.get("owner_name", "")
    if not assign_name and creator_name:
        assign_name = creator_name

    return pack_alm_task_row(
        assign_name,
        creator_name,
        plan_name,
        fields.get("create_time_raw", ""),
        fields.get("status_name", ""),
        fields.get("status_category", ""),
        fields.get("project_name", ""),
        fields.get("sprint_name", ""),
        fields.get("plan_stage", ""),
        "",
        "",
        plan_uuid,
        tail=build_alm_test_plan_row_tail(plan),
    )


def alm_task_dict_to_row(task: dict[str, Any]) -> AlmTaskRow | None:
    """将单条 ALM task 字典转为表格行；无有效字段时返回 None。"""
    assign = task.get("assign")
    if not isinstance(assign, dict):
        assign = {}
    assign_name = str(assign.get("name", "")).strip()
    owner = task.get("owner")
    if not isinstance(owner, dict):
        owner = {}
    creator_name = str(owner.get("name", "")).strip()
    if not assign_name and creator_name:
        assign_name = creator_name
    task_name = str(task.get("name", "")).strip()
    task_uuid = str(task.get("uuid", "")).strip()
    create_time = str(task.get("createTime", "")).strip()
    project_name = ""
    project = task.get("project")
    if isinstance(project, dict):
        project_name = str(project.get("name", "")).strip()
    _sprint_uuid, sprint_name, _sprint_key = task_sprint_fields(task)
    priority_value, priority_bg, priority_fg, _priority_uuid = task_priority_visual(task)
    status_value = task.get("status")
    status_label = format_alm_task_status(status_value)
    status_category = ""
    if isinstance(status_value, dict):
        status_category = str(status_value.get("category", "")).strip()
    row_tail = build_alm_task_row_tail(task)
    if not (
        assign_name
        or creator_name
        or task_name
        or create_time
        or status_label
        or status_category
        or project_name
        or sprint_name
        or priority_value
        or any(row_tail)
    ):
        return None
    return pack_alm_task_row(
        assign_name,
        creator_name,
        task_name,
        create_time,
        status_label,
        status_category,
        project_name,
        sprint_name,
        priority_value,
        priority_bg,
        priority_fg,
        task_uuid,
        tail=row_tail,
    )


def alm_page_info_has_next(page_info: dict[str, Any]) -> bool | None:
    value = page_info.get("hasNextPage")
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes"}:
            return True
        if normalized in {"false", "0", "no"}:
            return False
    return None


def extract_alm_response_page_info(result: dict[str, Any]) -> dict[str, Any]:
    """解析 pageInfo，同一 result 只解析一次。"""
    cached = result.get(_PAGE_INFO_KEY)
    if cached is not None:
        return cached if isinstance(cached, dict) else {}

    page_info: dict[str, Any] = {}
    payload = parse_alm_response_preview(result)
    if payload is not None:
        data = payload.get("data")
        if isinstance(data, dict):
            buckets = data.get("buckets")
            if isinstance(buckets, dict):
                candidate = buckets.get("pageInfo")
                if isinstance(candidate, dict):
                    page_info = candidate
            elif isinstance(buckets, list):
                for bucket in buckets:
                    if not isinstance(bucket, dict):
                        continue
                    candidate = bucket.get("pageInfo")
                    if isinstance(candidate, dict):
                        page_info = candidate
                        break

    result[_PAGE_INFO_KEY] = page_info
    return page_info


def _extract_page_info_total_count(page_info: Any) -> int | None:
    if not isinstance(page_info, dict):
        return None
    total_count = page_info.get("totalCount")
    if isinstance(total_count, bool):
        return None
    if isinstance(total_count, int):
        return total_count
    if isinstance(total_count, float) and total_count.is_integer():
        return int(total_count)
    if isinstance(total_count, str):
        normalized = total_count.strip()
        if normalized.isdigit():
            return int(normalized)
    return None


def extract_alm_response_total_count(result: dict[str, Any]) -> int | None:
    """解析 pageInfo.totalCount，同一 result 只解析一次。"""
    if _TOTAL_COUNT_KEY in result:
        cached = result.get(_TOTAL_COUNT_KEY)
        return cached if isinstance(cached, int) else None

    total_count: int | None = None
    payload = parse_alm_response_preview(result)
    if payload is not None:
        data = payload.get("data")
        if isinstance(data, dict):
            buckets = data.get("buckets")
            if isinstance(buckets, dict):
                total_count = _extract_page_info_total_count(buckets.get("pageInfo"))
            elif isinstance(buckets, list):
                counts = [
                    count
                    for bucket in buckets
                    if isinstance(bucket, dict)
                    for count in [_extract_page_info_total_count(bucket.get("pageInfo"))]
                    if count is not None
                ]
                if len(counts) == 1:
                    total_count = counts[0]
                elif counts:
                    total_count = sum(counts)

    result[_TOTAL_COUNT_KEY] = total_count
    return total_count


def parse_alm_task_detail(result: dict[str, Any]) -> dict[str, Any] | None:
    """解析工作项详情 GraphQL 响应中的 task 对象。"""
    payload = parse_alm_response_preview(result)
    if payload is None:
        return None
    data = payload.get("data")
    if not isinstance(data, dict):
        return None
    task = data.get("task")
    return task if isinstance(task, dict) else None
