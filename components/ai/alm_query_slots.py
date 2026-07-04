"""多轮会话槽位（轻量 stub，MQTT 模式不使用 ALM 筛选继承）。"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any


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
    project_match_fuzzy: bool = False
    sprint_match_fuzzy: bool = False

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
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> AlmQuerySlots:
        if not data:
            return cls()
        return cls(
            dataset=str(data.get("dataset") or "work_items"),
            status_categories=list(data.get("status_categories") or []),
            assignee_names=list(data.get("assignee_names") or []),
            project_names=list(data.get("project_names") or []),
            sprint_names=list(data.get("sprint_names") or []),
            priority_values=list(data.get("priority_values") or []),
            deadline_mode=str(data.get("deadline_mode") or ""),
            keyword=str(data.get("keyword") or ""),
            search_fields=list(data.get("search_fields") or []),
            select_fields=list(data.get("select_fields") or []),
            project_match_fuzzy=bool(data.get("project_match_fuzzy")),
            sprint_match_fuzzy=bool(data.get("sprint_match_fuzzy")),
        )


def empty_slots() -> AlmQuerySlots:
    return AlmQuerySlots()


def clone_slots(slots: AlmQuerySlots | None) -> AlmQuerySlots:
    if slots is None:
        return empty_slots()
    return AlmQuerySlots.from_dict(deepcopy(slots.to_dict()))
