from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_PATH_PREFIX_RE = re.compile(r"^[\s|｜／/\\>]+")
_PATH_SPLIT_RE = re.compile(r"[|｜]")


@dataclass(frozen=True)
class TestPlanModuleSelection:
    kind: str  # all | library | module
    label: str = ""
    library_uuid: str = ""
    module_uuid: str = ""
    module_uuids: frozenset[str] = frozenset()


@dataclass
class TestPlanModuleTreeNode:
    node_id: str
    label: str
    kind: str
    library_uuid: str = ""
    module_uuid: str = ""
    descendant_module_uuids: frozenset[str] = frozenset()
    children: list[TestPlanModuleTreeNode] = field(default_factory=list)


def normalize_module_display_name(raw: str) -> str:
    """去掉 ONES 路径前缀竖线/分隔符，仅保留当前层级可读名称。"""
    text = str(raw or "").strip()
    if not text:
        return "未命名模块"
    text = _PATH_PREFIX_RE.sub("", text).strip()
    if _PATH_SPLIT_RE.search(text):
        parts = [part.strip() for part in _PATH_SPLIT_RE.split(text) if part.strip()]
        if parts:
            return parts[-1]
    return text or "未命名模块"


def _module_position(record: dict[str, Any]) -> int:
    try:
        return int(record.get("position", 0))
    except (TypeError, ValueError):
        return 0


def _collect_descendant_module_uuids(node: TestPlanModuleTreeNode) -> frozenset[str]:
    tokens: set[str] = set()
    if node.module_uuid:
        tokens.add(node.module_uuid)
    for child in node.children:
        tokens.update(_collect_descendant_module_uuids(child))
    return frozenset(tokens)


def build_test_plan_module_tree(modules: list[dict[str, Any]]) -> TestPlanModuleTreeNode:
    """将 testcaseModules 扁平列表构造成「所有用例 → 用例库 → 模块树」。"""
    all_root = TestPlanModuleTreeNode(
        node_id="__all__",
        label="所有用例",
        kind="all",
        descendant_module_uuids=frozenset(),
    )
    if not modules:
        return all_root

    by_uuid: dict[str, dict[str, Any]] = {}
    for item in modules:
        if not isinstance(item, dict):
            continue
        token = str(item.get("uuid", "")).strip()
        if token:
            by_uuid[token] = item

    children_by_parent: dict[str, list[str]] = {}
    library_roots: dict[str, list[str]] = {}
    library_names: dict[str, str] = {}

    for token, item in by_uuid.items():
        library = item.get("testcaseLibrary")
        if not isinstance(library, dict):
            library = {}
        library_uuid = str(library.get("uuid", "")).strip()
        library_name = str(library.get("name", "")).strip() or "未命名用例库"
        if library_uuid:
            library_names[library_uuid] = library_name

        parent = item.get("parent")
        parent_uuid = ""
        if isinstance(parent, dict):
            parent_uuid = str(parent.get("uuid", "")).strip()

        if parent_uuid and parent_uuid in by_uuid:
            children_by_parent.setdefault(parent_uuid, []).append(token)
        elif library_uuid:
            library_roots.setdefault(library_uuid, []).append(token)
        elif library_uuid:
            library_roots.setdefault(library_uuid, []).append(token)
        else:
            children_by_parent.setdefault("__orphan__", []).append(token)

    orphan_uuids = children_by_parent.pop("__orphan__", [])
    if orphan_uuids:
        library_names["__orphan__"] = "未分类"
        library_roots["__orphan__"] = orphan_uuids

    def _build_module_node(module_uuid: str) -> TestPlanModuleTreeNode | None:
        item = by_uuid.get(module_uuid)
        if item is None:
            return None
        child_nodes: list[TestPlanModuleTreeNode] = []
        for child_uuid in sorted(
            children_by_parent.get(module_uuid, []),
            key=lambda uid: (_module_position(by_uuid.get(uid, {})), str(by_uuid.get(uid, {}).get("name", ""))),
        ):
            child = _build_module_node(child_uuid)
            if child is not None:
                child_nodes.append(child)
        library = item.get("testcaseLibrary")
        lib_uuid = ""
        if isinstance(library, dict):
            lib_uuid = str(library.get("uuid", "")).strip()
        node = TestPlanModuleTreeNode(
            node_id=f"mod:{module_uuid}",
            label=normalize_module_display_name(str(item.get("name", ""))),
            kind="module",
            library_uuid=lib_uuid,
            module_uuid=module_uuid,
            children=child_nodes,
        )
        node.descendant_module_uuids = _collect_descendant_module_uuids(node)
        return node

    library_nodes: list[TestPlanModuleTreeNode] = []
    for library_uuid in sorted(library_names, key=lambda uid: library_names.get(uid, "")):
        root_module_uuids = sorted(
            library_roots.get(library_uuid, []),
            key=lambda uid: (_module_position(by_uuid.get(uid, {})), str(by_uuid.get(uid, {}).get("name", ""))),
        )
        module_children: list[TestPlanModuleTreeNode] = []
        library_descendants: set[str] = set()
        for module_uuid in root_module_uuids:
            module_node = _build_module_node(module_uuid)
            if module_node is None:
                continue
            module_children.append(module_node)
            library_descendants.update(module_node.descendant_module_uuids)
        library_nodes.append(
            TestPlanModuleTreeNode(
                node_id=f"lib:{library_uuid}",
                label=normalize_module_display_name(library_names.get(library_uuid, "未命名用例库")),
                kind="library",
                library_uuid=library_uuid,
                children=module_children,
                descendant_module_uuids=frozenset(library_descendants),
            )
        )

    all_root.children = library_nodes
    all_descendants: set[str] = set()
    for library_node in library_nodes:
        all_descendants.update(library_node.descendant_module_uuids)
    all_root.descendant_module_uuids = frozenset(all_descendants)
    return all_root


def selection_for_node(node: TestPlanModuleTreeNode) -> TestPlanModuleSelection:
    return TestPlanModuleSelection(
        kind=node.kind,
        label=node.label,
        library_uuid=node.library_uuid,
        module_uuid=node.module_uuid,
        module_uuids=node.descendant_module_uuids,
    )
