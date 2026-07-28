"""库内项目/迭代名纠错：从快照表 DISTINCT 缓存并解析用户口语名称。"""

from __future__ import annotations

import difflib
import time
from dataclasses import dataclass, field
from typing import Any

from components.alm.http.alm_task_db_schema import _connect, _table_exists

_CACHE_TTL_SEC = 45.0
_catalog_cache: dict[str, tuple[float, dict[str, list[str]]]] = {}


@dataclass
class EntityResolveResult:
    kind: str
    originals: list[str] = field(default_factory=list)
    resolved: list[str] = field(default_factory=list)
    suggestions: dict[str, list[str]] = field(default_factory=dict)
    matched_exact: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "originals": list(self.originals),
            "resolved": list(self.resolved),
            "suggestions": {key: list(values) for key, values in self.suggestions.items()},
            "matched_exact": self.matched_exact,
        }


def _normalize_label(value: str) -> str:
    return str(value or "").strip().casefold()


def _load_name_catalog(table: str, column: str) -> list[str]:
    with _connect() as conn:
        if not _table_exists(conn, table):
            return []
        rows = conn.execute(
            f"""
            SELECT DISTINCT TRIM({column}) AS label
            FROM {table}
            WHERE TRIM(COALESCE({column}, '')) != ''
            ORDER BY label COLLATE NOCASE ASC
            LIMIT 800
            """,
        ).fetchall()
    return [str(row[0]).strip() for row in rows if str(row[0] or "").strip()]


def get_entity_catalog(dataset: str) -> dict[str, list[str]]:
    """返回 {projects, sprints, assignees} 名称列表（带 TTL 缓存）。"""
    key = "defects" if dataset == "defects" else "work_items"
    now = time.monotonic()
    cached = _catalog_cache.get(key)
    if cached is not None and now - cached[0] < _CACHE_TTL_SEC:
        return dict(cached[1])

    table = "alm_defect_snapshots" if dataset == "defects" else "alm_task_snapshots"
    assign_col = "owner_name" if dataset == "defects" else "assign_name"
    assignees = list(
        dict.fromkeys(
            _load_name_catalog(table, assign_col)
            + (_load_name_catalog(table, "assign_name") if dataset == "defects" else [])
        )
    )
    catalog = {
        "projects": _load_name_catalog(table, "project_name"),
        "sprints": _load_name_catalog(table, "sprint_name"),
        "assignees": assignees,
    }
    _catalog_cache[key] = (now, catalog)
    return dict(catalog)


def invalidate_entity_catalog_cache() -> None:
    _catalog_cache.clear()


def _score_candidate(query: str, label: str) -> float:
    q = _normalize_label(query)
    label_norm = _normalize_label(label)
    if not q or not label_norm:
        return 0.0
    if q == label_norm:
        return 1.0
    if q in label_norm or label_norm in q:
        return 0.86 + min(len(q), len(label_norm)) / max(len(q), len(label_norm), 1) * 0.1
    return difflib.SequenceMatcher(None, q, label_norm).ratio()


def resolve_entity_names(
    candidates: list[str],
    catalog: list[str],
    *,
    kind: str,
) -> EntityResolveResult:
    """将口语项目/迭代名映射为库内标准名；不确定时保留原值并给出建议。"""
    originals = [str(name).strip() for name in candidates if str(name).strip()]
    if not originals:
        return EntityResolveResult(kind=kind)

    if not catalog:
        return EntityResolveResult(kind=kind, originals=originals, resolved=list(originals))

    resolved: list[str] = []
    suggestions: dict[str, list[str]] = {}
    exact_hit = True

    for raw in originals:
        norm = _normalize_label(raw)
        exact = next((label for label in catalog if _normalize_label(label) == norm), "")
        if exact:
            if exact not in resolved:
                resolved.append(exact)
            continue

        scored = sorted(
            ((label, _score_candidate(raw, label)) for label in catalog),
            key=lambda item: item[1],
            reverse=True,
        )
        top = [(label, score) for label, score in scored if score >= 0.55][:5]
        if not top:
            if raw not in resolved:
                resolved.append(raw)
            exact_hit = False
            continue

        best_label, best_score = top[0]
        if best_score >= 0.92 or (len(top) == 1 and best_score >= 0.72):
            if best_label not in resolved:
                resolved.append(best_label)
            exact_hit = False
            continue

        if len(top) >= 2 and top[0][1] - top[1][1] < 0.08:
            suggestions[raw] = [label for label, _ in top[:3]]
            if raw not in resolved:
                resolved.append(raw)
            exact_hit = False
            continue

        if best_score >= 0.78:
            if best_label not in resolved:
                resolved.append(best_label)
            exact_hit = False
            continue

        suggestions[raw] = [label for label, _ in top[:3]]
        if raw not in resolved:
            resolved.append(raw)
        exact_hit = False

    return EntityResolveResult(
        kind=kind,
        originals=originals,
        resolved=resolved or list(originals),
        suggestions=suggestions,
        matched_exact=exact_hit and bool(resolved),
    )


def resolve_snapshot_entities(
    dataset: str,
    *,
    project_names: list[str] | None = None,
    sprint_names: list[str] | None = None,
    assignee_names: list[str] | None = None,
) -> dict[str, Any]:
    """解析项目/迭代/负责人名；供 query_snapshots 写入 entity_resolution。"""
    catalog = get_entity_catalog(dataset)
    project_result = resolve_entity_names(
        list(project_names or []),
        catalog.get("projects") or [],
        kind="project",
    )
    sprint_result = resolve_entity_names(
        list(sprint_names or []),
        catalog.get("sprints") or [],
        kind="sprint",
    )
    assignee_result = resolve_entity_names(
        list(assignee_names or []),
        catalog.get("assignees") or [],
        kind="assignee",
    )
    use_exact = (
        not project_result.suggestions
        and not sprint_result.suggestions
        and not assignee_result.suggestions
    )
    return {
        "projects": project_result.to_dict(),
        "sprints": sprint_result.to_dict(),
        "assignees": assignee_result.to_dict(),
        "resolved_project_names": project_result.resolved,
        "resolved_sprint_names": sprint_result.resolved,
        "resolved_assignee_names": assignee_result.resolved,
        "use_exact_match": use_exact,
    }
