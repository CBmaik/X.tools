"""零结果时自动放宽条件并重试。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable

RELAX_LABELS: dict[str, str] = {
    "entity_exact": "已将项目/迭代名对齐为库内标准名称后重试",
    "drop_keyword": "已去掉关键词条件",
    "drop_priority": "已去掉优先级条件",
    "drop_deadline": "已去掉截止时间条件",
    "drop_status": "已去掉状态条件",
    "drop_project": "已去掉项目条件",
    "drop_sprint": "已去掉迭代条件",
    "drop_assignee": "已去掉负责人条件",
}


def _kwargs_key(kwargs: dict[str, Any]) -> tuple:
    return tuple(sorted((key, repr(kwargs[key])) for key in kwargs))


def build_relaxation_attempts(
    kwargs: dict[str, Any],
    *,
    entity_resolution: dict[str, Any] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """按优先级生成放宽后的参数列表。"""
    from components.ai.alm_ui_context import sanitize_scope

    if isinstance(kwargs.get("scope"), dict):
        kwargs = dict(kwargs)
        kwargs["scope"] = sanitize_scope(kwargs["scope"])
    attempts: list[tuple[str, dict[str, Any]]] = []
    seen: set[tuple] = set()

    def add(step: str, mutated: dict[str, Any]) -> None:
        key = _kwargs_key(mutated)
        if key in seen:
            return
        seen.add(key)
        attempts.append((step, mutated))

    resolution = entity_resolution or {}
    if resolution.get("use_exact_match"):
        exact = deepcopy(kwargs)
        exact["project_names"] = list(resolution.get("resolved_project_names") or exact.get("project_names") or [])
        exact["sprint_names"] = list(resolution.get("resolved_sprint_names") or exact.get("sprint_names") or [])
        exact["project_match_fuzzy"] = False
        exact["sprint_match_fuzzy"] = False
        add("entity_exact", exact)

    steps = (
        ("drop_keyword", {"keyword": "", "search_fields": None}),
        ("drop_priority", {"priority_values": None}),
        ("drop_deadline", {"deadline_mode": None}),
        ("drop_status", {"status_categories": None}),
        ("drop_project", {"project_names": None, "project_match_fuzzy": False}),
        ("drop_sprint", {"sprint_names": None, "sprint_match_fuzzy": False}),
        ("drop_assignee", {"assignee_names": None}),
    )
    current = deepcopy(kwargs)
    for step, patch in steps:
        mutated = deepcopy(current)
        changed = False
        for key, value in patch.items():
            if mutated.get(key) != value:
                mutated[key] = value
                changed = True
        if changed:
            add(step, mutated)
            current = mutated
    return attempts


def query_with_relaxation(
    query_fn: Callable[..., dict[str, Any]],
    *,
    kwargs: dict[str, Any],
    entity_resolution: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """先原条件查询；无结果时按序放宽并重试。"""
    first = query_fn(**kwargs)
    if not first.get("ok"):
        return first
    if int(first.get("total") or 0) > 0:
        return first

    notes: list[str] = []
    suggestions: dict[str, list[str]] = {}
    resolution = entity_resolution or first.get("entity_resolution") or {}
    projects = resolution.get("projects") if isinstance(resolution, dict) else {}
    sprints = resolution.get("sprints") if isinstance(resolution, dict) else {}
    if isinstance(projects, dict):
        for key, values in (projects.get("suggestions") or {}).items():
            suggestions[str(key)] = list(values)
    if isinstance(sprints, dict):
        for key, values in (sprints.get("suggestions") or {}).items():
            suggestions[str(key)] = list(values)

    for step, relaxed_kwargs in build_relaxation_attempts(kwargs, entity_resolution=resolution):
        retry = query_fn(**relaxed_kwargs)
        if not retry.get("ok"):
            continue
        if int(retry.get("total") or 0) <= 0:
            continue
        label = RELAX_LABELS.get(step, step)
        notes.append(label)
        retry["relaxed"] = True
        retry["relaxation_notes"] = notes
        retry["relaxed_from_zero"] = True
        if suggestions:
            retry["entity_suggestions"] = suggestions
        return retry

    first["relaxation_attempted"] = True
    first["relaxation_notes"] = []
    if suggestions:
        first["entity_suggestions"] = suggestions
    return first
