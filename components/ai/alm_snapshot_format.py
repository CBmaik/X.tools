from __future__ import annotations

import json
from typing import Any

from components.alm.http.alm_table_helpers import (
    format_alm_manhour_micro,
    format_alm_parent_uuid_display,
    format_alm_sub_task_progress,
    format_alm_task_manhour_summary,
    format_alm_timestamp,
)

IMPORTANT_FIELDS_PREVIEW_LIMIT = 12


def parse_important_fields_json(raw: str) -> list[dict[str, str]]:
    text = str(raw or "").strip()
    if not text:
        return []
    try:
        payload = json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return []
    if not isinstance(payload, list):
        return []
    items: list[dict[str, str]] = []
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name", "")).strip()
        value = str(entry.get("value", "") or "").strip()
        if name or value:
            items.append({"name": name, "value": value})
    return items[:IMPORTANT_FIELDS_PREVIEW_LIMIT]


def format_snapshot_record_for_ai(record: dict[str, str]) -> dict[str, Any]:
    """将快照表一行转为 AI 可读结构（含格式化衍生字段，不含 raw_json）。"""
    data = {key: str(value or "").strip() for key, value in record.items()}

    assignee = data.get("assign_name", "")
    owner = data.get("owner_name", "")
    create_raw = data.get("create_time_raw", "")
    deadline_raw = data.get("deadline", "")
    completed_appear_raw = data.get("completed_item_appear_time_raw", "")
    important = parse_important_fields_json(data.get("important_fields_json", ""))

    manhour = format_alm_task_manhour_summary(
        estimated_hours=data.get("estimated_hours", ""),
        remaining_manhour=data.get("remaining_manhour", ""),
        total_manhour=data.get("total_manhour", ""),
    )
    sub_tasks = format_alm_sub_task_progress(
        data.get("sub_task_done_count", ""),
        data.get("sub_task_count", ""),
    )

    brief: dict[str, Any] = {
        "task_uuid": data.get("task_uuid", ""),
        "task_key": data.get("task_key", ""),
        "number": data.get("task_number", ""),
        "name": data.get("task_name", ""),
        "assignee": assignee,
        "assign_uuid": data.get("assign_uuid", ""),
        "owner": owner,
        "owner_uuid": data.get("owner_uuid", ""),
        "create_time": format_alm_timestamp(create_raw) or create_raw,
        "create_time_raw": create_raw,
        "deadline": format_alm_timestamp(deadline_raw) or deadline_raw,
        "deadline_raw": deadline_raw,
        "completed_item_appear_time": format_alm_timestamp(completed_appear_raw)
        or completed_appear_raw,
        "completed_item_appear_time_raw": completed_appear_raw,
        "server_update_stamp": data.get("server_update_stamp", ""),
        "fetched_at": data.get("fetched_at", ""),
        "status": data.get("status_name", ""),
        "status_category": data.get("status_category", ""),
        "status_uuid": data.get("status_uuid", ""),
        "project": data.get("project_name", ""),
        "project_uuid": data.get("project_uuid", ""),
        "project_key": data.get("project_key", ""),
        "sprint": data.get("sprint_name", ""),
        "sprint_uuid": data.get("sprint_uuid", ""),
        "sprint_key": data.get("sprint_key", ""),
        "priority": data.get("priority_value", ""),
        "priority_uuid": data.get("priority_uuid", ""),
        "priority_position": data.get("priority_position", ""),
        "parent_uuid": data.get("parent_uuid", ""),
        "parent_label": format_alm_parent_uuid_display(data.get("parent_uuid", "")),
        "path": data.get("path", ""),
        "position": data.get("position", ""),
        "issue_type_uuid": data.get("issue_type_uuid", ""),
        "issue_type_scope_uuid": data.get("issue_type_scope_uuid", ""),
        "sub_issue_type_uuid": data.get("sub_issue_type_uuid", ""),
        "sub_tasks": sub_tasks,
        "sub_task_count": data.get("sub_task_count", ""),
        "sub_task_done_count": data.get("sub_task_done_count", ""),
        "manhour_summary": manhour,
        "estimated_hours": format_alm_manhour_micro(data.get("estimated_hours", "")),
        "remaining_manhour": format_alm_manhour_micro(data.get("remaining_manhour", "")),
        "total_manhour": format_alm_manhour_micro(data.get("total_manhour", "")),
        "total_estimated_hours": format_alm_manhour_micro(data.get("total_estimated_hours", "")),
        "total_remaining_hours": format_alm_manhour_micro(data.get("total_remaining_hours", "")),
    }
    if important:
        brief["important_fields"] = important

    extra_fields = {
        key: value
        for key, value in data.items()
        if value
        and key not in brief
        and key != "important_fields_json"
    }
    if extra_fields:
        brief["db_fields"] = extra_fields
    return brief
