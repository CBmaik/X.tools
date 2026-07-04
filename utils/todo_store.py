from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from utils.path_manager import global_path_manager

_TODO_FILE = "todos.json"
_MAX_TEXT_LEN = 500
_MAX_GROUP_NAME_LEN = 32
_MAX_GROUPS = 20
_DEFAULT_GROUP_ID = "default"
ALL_GROUP_ID = "__all__"
ALL_GROUP_LABEL = "全部待办事项"
_DATA_VERSION = 1

_DATE_FMT = "%Y-%m-%d"


@dataclass
class TodoGroup:
    id: str
    name: str
    order: int = 0

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> TodoGroup | None:
        group_id = str(raw.get("id", "")).strip()
        name = _normalize_group_name(str(raw.get("name", "")).strip())
        if not group_id or not name:
            return None
        try:
            order = int(raw.get("order", 0))
        except (TypeError, ValueError):
            order = 0
        return cls(id=group_id, name=name, order=order)


@dataclass
class TodoItem:
    id: str
    text: str
    done: bool = False
    created_at: str = field(default_factory=lambda: _now_iso())
    due_date: str = ""
    group_id: str = _DEFAULT_GROUP_ID

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> TodoItem | None:
        text = str(raw.get("text", "")).strip()
        todo_id = str(raw.get("id", "")).strip()
        if not text or not todo_id:
            return None
        due_date = _normalize_due_date(str(raw.get("due_date", "")).strip())
        group_id = str(raw.get("group_id", _DEFAULT_GROUP_ID)).strip() or _DEFAULT_GROUP_ID
        return cls(
            id=todo_id,
            text=text,
            done=bool(raw.get("done", False)),
            created_at=str(raw.get("created_at", "")).strip() or _now_iso(),
            due_date=due_date,
            group_id=group_id,
        )


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _todo_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), _TODO_FILE)


def _normalize_group_name(value: str) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        return ""
    if len(normalized) > _MAX_GROUP_NAME_LEN:
        normalized = normalized[:_MAX_GROUP_NAME_LEN]
    return normalized


def _default_document() -> dict[str, Any]:
    return {
        "version": _DATA_VERSION,
        "active_group_id": ALL_GROUP_ID,
        "groups": [
            {
                "id": _DEFAULT_GROUP_ID,
                "name": "默认",
                "order": 0,
            }
        ],
        "items": [],
    }


def _parse_groups(raw: dict[str, Any]) -> list[TodoGroup]:
    groups: list[TodoGroup] = []
    for entry in raw.get("groups", []):
        if isinstance(entry, dict):
            group = TodoGroup.from_dict(entry)
            if group is not None:
                groups.append(group)
    if not groups:
        groups.append(TodoGroup(id=_DEFAULT_GROUP_ID, name="默认", order=0))
    groups.sort(key=lambda item: (item.order, item.name))
    return groups


def _parse_items(raw: dict[str, Any]) -> list[TodoItem]:
    items: list[TodoItem] = []
    for entry in raw.get("items", []):
        if isinstance(entry, dict):
            item = TodoItem.from_dict(entry)
            if item is not None:
                items.append(item)
    return items


def _normalize_document(raw: Any) -> dict[str, Any]:
    if isinstance(raw, list):
        items = _parse_items({"items": raw})
        for item in items:
            item.group_id = _DEFAULT_GROUP_ID
        doc = _default_document()
        doc["items"] = [asdict(item) for item in _sort(items)]
        return doc

    if not isinstance(raw, dict):
        return _default_document()

    groups = _parse_groups(raw)
    items = _parse_items(raw)
    group_ids = {group.id for group in groups}
    for item in items:
        if item.group_id not in group_ids:
            item.group_id = _DEFAULT_GROUP_ID

    active_group_id = str(raw.get("active_group_id", "")).strip()
    if active_group_id == ALL_GROUP_ID:
        pass
    elif active_group_id not in group_ids:
        active_group_id = ALL_GROUP_ID

    return {
        "version": _DATA_VERSION,
        "active_group_id": active_group_id,
        "groups": [asdict(group) for group in groups],
        "items": [asdict(item) for item in _sort(items)],
    }


def _read_document() -> dict[str, Any]:
    path = _todo_path()
    if not os.path.isfile(path):
        return _default_document()
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return _default_document()
    return _normalize_document(data)


def _write_document(data: dict[str, Any]) -> bool:
    path = _todo_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = f"{path}.tmp"
    normalized = _normalize_document(data)
    try:
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(normalized, handle, ensure_ascii=False, indent=2)
        os.replace(temp, path)
        return True
    except OSError:
        try:
            if os.path.isfile(temp):
                os.remove(temp)
        except OSError:
            pass
        return False


def _ensure_document() -> dict[str, Any]:
    doc = _read_document()
    path = _todo_path()
    if not os.path.isfile(path):
        _write_document(doc)
    return doc


def load_groups() -> list[TodoGroup]:
    return _parse_groups(_ensure_document())


def get_active_group_id() -> str:
    doc = _ensure_document()
    active = str(doc.get("active_group_id", "")).strip()
    if active == ALL_GROUP_ID:
        return ALL_GROUP_ID
    groups = _parse_groups(doc)
    group_ids = {group.id for group in groups}
    if active in group_ids:
        return active
    return ALL_GROUP_ID


def set_active_group_id(group_id: str) -> bool:
    key = str(group_id or "").strip()
    if not key:
        return False
    doc = _ensure_document()
    if key == ALL_GROUP_ID:
        if doc.get("active_group_id") == ALL_GROUP_ID:
            return True
        doc["active_group_id"] = ALL_GROUP_ID
        return _write_document(doc)
    groups = _parse_groups(doc)
    if key not in {group.id for group in groups}:
        return False
    if doc.get("active_group_id") == key:
        return True
    doc["active_group_id"] = key
    return _write_document(doc)


def is_all_group(group_id: str | None) -> bool:
    return str(group_id or "").strip() == ALL_GROUP_ID


def load_todos(group_id: str | None = None) -> list[TodoItem]:
    items = _parse_items(_ensure_document())
    if group_id is None or is_all_group(group_id):
        return _sort(items)
    key = str(group_id).strip()
    return _sort([item for item in items if item.group_id == key])


def save_todos(items: list[TodoItem]) -> bool:
    doc = _ensure_document()
    doc["items"] = [asdict(item) for item in _sort(items)]
    return _write_document(doc)


def pending_count(items: list[TodoItem] | None = None, *, group_id: str | None = None) -> int:
    if items is not None:
        rows = items
    elif group_id is None or is_all_group(group_id):
        rows = load_todos()
    else:
        rows = load_todos(group_id)
    return sum(1 for item in rows if not item.done)


def has_completed(items: list[TodoItem] | None = None, *, group_id: str | None = None) -> bool:
    if items is not None:
        rows = items
    elif group_id is None or is_all_group(group_id):
        rows = load_todos()
    else:
        rows = load_todos(group_id)
    return any(item.done for item in rows)


def add_todo(text: str, *, group_id: str | None = None) -> bool:
    normalized = str(text or "").strip()
    if not normalized:
        return False
    if len(normalized) > _MAX_TEXT_LEN:
        normalized = normalized[:_MAX_TEXT_LEN]
    target_group = str(group_id or get_active_group_id()).strip() or get_active_group_id()
    if is_all_group(target_group):
        target_group = _DEFAULT_GROUP_ID
    doc = _ensure_document()
    groups = _parse_groups(doc)
    if target_group not in {group.id for group in groups}:
        target_group = groups[0].id
    items = _parse_items(doc)
    items.append(
        TodoItem(
            id=uuid.uuid4().hex,
            text=normalized,
            group_id=target_group,
        )
    )
    doc["items"] = [asdict(item) for item in _sort(items)]
    active = str(doc.get("active_group_id", "")).strip()
    if not is_all_group(active):
        doc["active_group_id"] = target_group
    return _write_document(doc)


def add_group(name: str = "新分组") -> str | None:
    doc = _ensure_document()
    groups = _parse_groups(doc)
    if len(groups) >= _MAX_GROUPS:
        return None
    normalized = _normalize_group_name(name) or "新分组"
    group_id = uuid.uuid4().hex[:12]
    order = max((group.order for group in groups), default=-1) + 1
    groups.append(TodoGroup(id=group_id, name=normalized, order=order))
    doc["groups"] = [asdict(group) for group in sorted(groups, key=lambda item: item.order)]
    doc["active_group_id"] = group_id
    return group_id if _write_document(doc) else None


def rename_group(group_id: str, name: str) -> bool:
    key = str(group_id or "").strip()
    normalized = _normalize_group_name(name)
    if not key or not normalized:
        return False
    doc = _ensure_document()
    groups = _parse_groups(doc)
    updated = False
    for group in groups:
        if group.id == key:
            if group.name == normalized:
                return True
            group.name = normalized
            updated = True
            break
    if not updated:
        return False
    doc["groups"] = [asdict(group) for group in sorted(groups, key=lambda item: item.order)]
    return _write_document(doc)


def delete_group(group_id: str) -> bool:
    key = str(group_id or "").strip()
    if not key:
        return False
    doc = _ensure_document()
    groups = _parse_groups(doc)
    if len(groups) <= 1:
        return False
    remaining = [group for group in groups if group.id != key]
    if len(remaining) == len(groups):
        return False
    fallback = _DEFAULT_GROUP_ID if any(group.id == _DEFAULT_GROUP_ID for group in remaining) else remaining[0].id
    items = _parse_items(doc)
    for item in items:
        if item.group_id == key:
            item.group_id = fallback
    doc["groups"] = [asdict(group) for group in sorted(remaining, key=lambda item: item.order)]
    doc["items"] = [asdict(item) for item in _sort(items)]
    active = str(doc.get("active_group_id", "")).strip()
    if active == key:
        doc["active_group_id"] = fallback
    return _write_document(doc)


def _normalize_due_date(value: str) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        return ""
    try:
        parsed = datetime.strptime(normalized, _DATE_FMT).date()
    except ValueError:
        return ""
    return parsed.strftime(_DATE_FMT)


def _mutate_items(mutator: Callable[[list[TodoItem]], bool]) -> bool:
    doc = _ensure_document()
    items = _parse_items(doc)
    if not mutator(items):
        return False
    doc["items"] = [asdict(item) for item in _sort(items)]
    return _write_document(doc)


def set_todo_due_date(todo_id: str, due_date: str) -> bool:
    key = str(todo_id or "").strip()
    if not key:
        return False
    normalized = _normalize_due_date(due_date)
    doc = _ensure_document()
    items = _parse_items(doc)
    for item in items:
        if item.id == key:
            if item.due_date == normalized:
                return True
            item.due_date = normalized
            doc["items"] = [asdict(row) for row in _sort(items)]
            return _write_document(doc)
    return False


def toggle_todo(todo_id: str, *, done: bool) -> bool:
    key = str(todo_id or "").strip()
    if not key:
        return False

    def _apply(items: list[TodoItem]) -> bool:
        for item in items:
            if item.id == key:
                item.done = done
                return True
        return False

    return _mutate_items(_apply)


def update_todo_text(todo_id: str, text: str) -> bool:
    key = str(todo_id or "").strip()
    if not key:
        return False
    normalized = str(text or "").strip()
    if not normalized:
        return False
    if len(normalized) > _MAX_TEXT_LEN:
        normalized = normalized[:_MAX_TEXT_LEN]
    doc = _ensure_document()
    items = _parse_items(doc)
    for item in items:
        if item.id == key:
            if item.text == normalized:
                return True
            item.text = normalized
            doc["items"] = [asdict(row) for row in _sort(items)]
            return _write_document(doc)
    return False


def set_todo_group_id(todo_id: str, group_id: str) -> bool:
    key = str(todo_id or "").strip()
    target = str(group_id or "").strip()
    if not key or not target:
        return False
    doc = _ensure_document()
    groups = _parse_groups(doc)
    if target not in {group.id for group in groups}:
        return False
    items = _parse_items(doc)
    for item in items:
        if item.id == key:
            if item.group_id == target:
                return True
            item.group_id = target
            doc["items"] = [asdict(row) for row in _sort(items)]
            return _write_document(doc)
    return False


def clear_completed(*, group_id: str | None = None) -> bool:
    if group_id is not None and is_all_group(group_id):
        key = ""
    else:
        key = str(group_id).strip() if group_id is not None else ""
    doc = _ensure_document()
    items = _parse_items(doc)
    if key:
        next_items = [item for item in items if not item.done or item.group_id != key]
    else:
        next_items = [item for item in items if not item.done]
    if len(next_items) == len(items):
        return False
    doc["items"] = [asdict(item) for item in _sort(next_items)]
    return _write_document(doc)


def _sort(items: list[TodoItem]) -> list[TodoItem]:
    pending = [item for item in items if not item.done]
    done = [item for item in items if item.done]
    pending.sort(key=lambda item: item.created_at, reverse=True)
    done.sort(key=lambda item: item.created_at, reverse=True)
    return pending + done
