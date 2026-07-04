"""多轮会话槽位：继承上一轮筛选，支持「缺陷呢」「只要逾期的」等追问。"""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from components.ai.alm_query_intent import (
    extract_deadline_mode,
    extract_status_categories,
    merge_snapshot_tool_args,
    merge_test_plan_tool_args,
    mentions_actual_result,
)

SLOT_KEYS = (
    "dataset",
    "status_categories",
    "assignee_names",
    "project_names",
    "sprint_names",
    "priority_values",
    "deadline_mode",
    "keyword",
    "search_fields",
    "select_fields",
    "project_match_fuzzy",
    "sprint_match_fuzzy",
)

_DATASET_SWITCH = re.compile(r"^(缺陷|工作项|任务|工单|测试计划|计划|用例)(呢|吗|？|\?)?$")
_CLEAR_SLOTS = re.compile(r"新对话|换个话题|不要筛选|取消筛选|查全库|不限项目|不限条件")
_ONLY_DEADLINE = re.compile(r"只要|仅|只看|限定").search
_INHERIT_ALL = re.compile(
    r"^那|那么|继续|同上|一样|同样|还有|呢$|详细|具体|展开|多说",
)


@dataclass
class AlmQuerySlots:
    dataset: str = "work_items"
    status_categories: list[str] = field(default_factory=list)
    assignee_names: list[str] = field(default_factory=list)
    project_names: list[str] = field(default_factory=list)
    sprint_names: list[str] = field(default_factory=list)
    priority_values: list[str] = field(default_factory=list)
    deadline_mode: str = ""
    keyword: str = ""
    search_fields: list[str] = field(default_factory=list)
    select_fields: list[str] = field(default_factory=list)
    project_match_fuzzy: bool = True
    sprint_match_fuzzy: bool = True
    last_tool: str = ""
    last_total: int = 0
    plan_uuid: str = ""
    plan_name: str = ""
    result_values: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": self.dataset,
            "status_categories": list(self.status_categories),
            "assignee_names": list(self.assignee_names),
            "project_names": list(self.project_names),
            "sprint_names": list(self.sprint_names),
            "priority_values": list(self.priority_values),
            "deadline_mode": self.deadline_mode,
            "keyword": self.keyword,
            "search_fields": list(self.search_fields),
            "select_fields": list(self.select_fields),
            "project_match_fuzzy": self.project_match_fuzzy,
            "sprint_match_fuzzy": self.sprint_match_fuzzy,
            "last_tool": self.last_tool,
            "last_total": self.last_total,
            "plan_uuid": self.plan_uuid,
            "plan_name": self.plan_name,
            "result_values": list(self.result_values),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> AlmQuerySlots:
        if not raw:
            return cls()
        slots = cls()
        dataset = str(raw.get("dataset", "")).strip()
        if dataset in {
            "work_items",
            "defects",
            "test_plans",
            "test_plan_cases",
            "test_plan_steps",
            "test_cases",
        }:
            slots.dataset = dataset
        for key in (
            "status_categories",
            "assignee_names",
            "project_names",
            "sprint_names",
            "priority_values",
            "search_fields",
            "select_fields",
        ):
            value = raw.get(key)
            if isinstance(value, list):
                setattr(slots, key, [str(item).strip() for item in value if str(item).strip()])
        slots.deadline_mode = str(raw.get("deadline_mode", "")).strip()
        slots.keyword = str(raw.get("keyword", "")).strip()
        slots.project_match_fuzzy = bool(raw.get("project_match_fuzzy", True))
        slots.sprint_match_fuzzy = bool(raw.get("sprint_match_fuzzy", True))
        slots.last_tool = str(raw.get("last_tool", "")).strip()
        slots.last_total = int(raw.get("last_total") or 0)
        slots.plan_uuid = str(raw.get("plan_uuid", "")).strip()
        slots.plan_name = str(raw.get("plan_name", "")).strip()
        result_values = raw.get("result_values")
        if isinstance(result_values, list):
            slots.result_values = [
                str(item).strip() for item in result_values if str(item).strip()
            ]
        return slots


def empty_slots() -> AlmQuerySlots:
    return AlmQuerySlots()


def slots_to_tool_base(slots: AlmQuerySlots | None) -> dict[str, Any]:
    if slots is None:
        return {}
    base: dict[str, Any] = {"dataset": slots.dataset}
    if slots.status_categories:
        base["status_categories"] = list(slots.status_categories)
    if slots.assignee_names:
        base["assignee_names"] = list(slots.assignee_names)
    if slots.project_names:
        base["project_names"] = list(slots.project_names)
        base["project_match_fuzzy"] = slots.project_match_fuzzy
    if slots.sprint_names:
        base["sprint_names"] = list(slots.sprint_names)
        base["sprint_match_fuzzy"] = slots.sprint_match_fuzzy
    if slots.priority_values:
        base["priority_values"] = list(slots.priority_values)
    if slots.deadline_mode:
        base["deadline_mode"] = slots.deadline_mode
    if slots.keyword:
        base["keyword"] = slots.keyword
    if slots.search_fields:
        base["search_fields"] = list(slots.search_fields)
    if slots.select_fields:
        base["select_fields"] = list(slots.select_fields)
    if slots.plan_uuid:
        base["plan_uuid"] = slots.plan_uuid
    if slots.plan_name:
        base["plan_name"] = slots.plan_name
    if slots.result_values:
        base["result_values"] = list(slots.result_values)
    return base


def _detect_dataset_switch(prompt: str) -> str | None:
    match = _DATASET_SWITCH.match(prompt.strip())
    if not match:
        return None
    kind = match.group(1)
    mapping = {
        "缺陷": "defects",
        "工作项": "work_items",
        "任务": "work_items",
        "工单": "work_items",
        "测试计划": "test_plans",
        "计划": "test_plans",
        "用例": "test_plan_cases",
    }
    return mapping.get(kind)


def is_slot_followup(prompt: str) -> bool:
    text = prompt.strip()
    if not text:
        return False
    if _detect_dataset_switch(text):
        return True
    if _INHERIT_ALL.search(text):
        return True
    if extract_deadline_mode(text):
        return True
    if extract_status_categories(text) and len(text) <= 24:
        return True
    if re.search(r"实际结果|步骤结果|预期结果", text) and len(text) <= 40:
        return True
    return bool(re.search(r"换成|改查|只看|只要|同样|同上", text))


def merge_prompt_with_slots(
    prompt: str,
    slots: AlmQuerySlots | None,
    *,
    focused_member_name: str = "",
) -> tuple[dict[str, Any], AlmQuerySlots]:
    """将槽位与当前问句合并为工具参数基底；返回 (base_args, 更新后的 slots)。"""
    working = AlmQuerySlots.from_dict(slots.to_dict() if slots else None)
    text = prompt.strip()

    if _CLEAR_SLOTS.search(text):
        working = empty_slots()

    switch = _detect_dataset_switch(text)
    if switch:
        working.dataset = switch

    status = extract_status_categories(text)
    if status:
        working.status_categories = list(status)

    deadline = extract_deadline_mode(text)
    if deadline:
        working.deadline_mode = deadline
    elif _ONLY_DEADLINE and re.search(r"逾期|截止", text):
        mode = extract_deadline_mode(text) or working.deadline_mode
        if mode:
            working.deadline_mode = mode

    base = slots_to_tool_base(working)
    merged = merge_snapshot_tool_args(text, base, focused_member_name=focused_member_name)
    if working.dataset in {
        "test_plans",
        "test_plan_cases",
        "test_plan_steps",
        "test_cases",
        "actual_results",
    } or working.plan_uuid or mentions_actual_result(text):
        merged = merge_test_plan_tool_args(
            text,
            merged,
            focused_member_name=focused_member_name,
        )

    if merged.get("dataset") in {
        "work_items",
        "defects",
        "test_plans",
        "test_plan_cases",
        "test_plan_steps",
        "test_cases",
        "actual_results",
    }:
        working.dataset = str(merged["dataset"])
    if merged.get("assignee_names"):
        working.assignee_names = list(merged["assignee_names"])
    if merged.get("project_names"):
        working.project_names = list(merged["project_names"])
        working.project_match_fuzzy = bool(merged.get("project_match_fuzzy", True))
    if merged.get("sprint_names"):
        working.sprint_names = list(merged["sprint_names"])
        working.sprint_match_fuzzy = bool(merged.get("sprint_match_fuzzy", True))
    if merged.get("priority_values"):
        working.priority_values = list(merged["priority_values"])
    if merged.get("deadline_mode"):
        working.deadline_mode = str(merged["deadline_mode"])
    if merged.get("keyword"):
        working.keyword = str(merged["keyword"])
    if merged.get("search_fields"):
        working.search_fields = list(merged["search_fields"])
    if merged.get("select_fields"):
        working.select_fields = list(merged["select_fields"])
    merged.setdefault("dataset", working.dataset)
    return merged, working


def update_slots_after_tool_run(
    slots: AlmQuerySlots,
    *,
    prompt: str,
    tool_name: str,
    tool_args: dict[str, Any] | None,
    result: dict[str, Any] | None,
) -> AlmQuerySlots:
    """根据本轮工具调用写回槽位。"""
    updated = AlmQuerySlots.from_dict(slots.to_dict())
    args = tool_args if isinstance(tool_args, dict) else {}
    if args.get("dataset") in {
        "work_items",
        "defects",
        "test_plans",
        "test_plan_cases",
        "test_plan_steps",
        "test_cases",
        "actual_results",
    }:
        updated.dataset = str(args["dataset"])
    for key in (
        "status_categories",
        "assignee_names",
        "project_names",
        "sprint_names",
        "priority_values",
        "search_fields",
        "select_fields",
    ):
        if args.get(key):
            setattr(updated, key, list(args[key]))
    if args.get("deadline_mode"):
        updated.deadline_mode = str(args["deadline_mode"])
    if args.get("keyword"):
        updated.keyword = str(args["keyword"])
    if "project_match_fuzzy" in args:
        updated.project_match_fuzzy = bool(args["project_match_fuzzy"])
    if args.get("plan_uuid"):
        updated.plan_uuid = str(args["plan_uuid"])
    if args.get("plan_name"):
        updated.plan_name = str(args["plan_name"])
    if args.get("result_values"):
        updated.result_values = list(args["result_values"])
    if "sprint_match_fuzzy" in args:
        updated.sprint_match_fuzzy = bool(args["sprint_match_fuzzy"])

    if isinstance(result, dict) and result.get("ok"):
        if result.get("dataset") in {
            "work_items",
            "defects",
            "test_plans",
            "test_plan_cases",
            "test_plan_steps",
            "test_cases",
            "actual_results",
        }:
            updated.dataset = str(result["dataset"])
        if result.get("plan_uuid"):
            updated.plan_uuid = str(result["plan_uuid"])
        if result.get("plan_name"):
            updated.plan_name = str(result["plan_name"])
        updated.last_tool = str(tool_name or "").strip()
        updated.last_total = int(result.get("total") or 0)
        for key in ("project_names", "sprint_names", "priority_values"):
            if result.get(key):
                setattr(updated, key, list(result[key]))
        if result.get("deadline_mode"):
            updated.deadline_mode = str(result["deadline_mode"])
        if result.get("keyword"):
            updated.keyword = str(result["keyword"])

    _, merged_slots = merge_prompt_with_slots(prompt, updated)
    return merged_slots
