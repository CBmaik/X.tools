"""Plan todo_write 宿主门禁：done 必须有工具证据（Case Hub / 写盘等）。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

TODO_KINDS = frozenset({"generic", "read", "write", "case_run", "ask"})
CASE_RUN_TOOLS = frozenset({"case_run", "case_run_suite", "e2e_run"})
WRITE_TOOLS = frozenset(
    {"write_file", "write_workbook", "case_export", "case_freeze", "search_replace"}
)

_CASE_KIND_RE = re.compile(
    r"case_run|批跑|执行用例|跑用例|冒烟|e2e|打开.*搜索|浏览器.*执行|有头|执行.*用例",
    re.IGNORECASE,
)
_WRITE_KIND_RE = re.compile(
    r"生成|写入|落盘|导出|write_file|write_workbook|case_export|固化|xlsx|用例表",
    re.IGNORECASE,
)
_READ_KIND_RE = re.compile(
    r"读取|查阅|分析|ingest|extract|预读|list_files|grep",
    re.IGNORECASE,
)
_ASK_KIND_RE = re.compile(r"确认|选择|询问|ask", re.IGNORECASE)


def infer_todo_kind(content: str, kind: str | None = None) -> str:
    """从显式 kind 或 content 推断 todo 类型。"""
    explicit = str(kind or "").strip().lower()
    if explicit in TODO_KINDS:
        return explicit
    text = str(content or "")
    if _CASE_KIND_RE.search(text):
        return "case_run"
    if _WRITE_KIND_RE.search(text):
        return "write"
    if _ASK_KIND_RE.search(text):
        return "ask"
    if _READ_KIND_RE.search(text):
        return "read"
    return "generic"


def default_requires_for_kind(kind: str) -> list[str]:
    k = str(kind or "generic").strip().lower()
    if k == "case_run":
        return ["case_run", "case_run_suite", "e2e_run"]
    if k == "write":
        return list(WRITE_TOOLS)
    return []


def _as_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        s = value.strip()
        return [s] if s else []
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            s = str(item or "").strip()
            if s:
                out.append(s)
        return out
    return []


def enrich_todo(item: dict[str, Any]) -> dict[str, Any]:
    """规范化单条 todo（含 kind / requires；保留宿主 evidence）。"""
    data = dict(item or {})
    content = str(data.get("content") or "").strip()
    kind = infer_todo_kind(content, str(data.get("kind") or "") or None)
    requires = _as_str_list(data.get("requires"))
    if not requires:
        requires = default_requires_for_kind(kind)
    evidence_in = data.get("evidence") if isinstance(data.get("evidence"), dict) else {}
    evidence = {
        "tools": _as_str_list(evidence_in.get("tools")),
        "paths": _as_str_list(evidence_in.get("paths")),
        "updated_at": str(evidence_in.get("updated_at") or "").strip(),
    }
    out: dict[str, Any] = {
        "id": str(data.get("id") or "").strip(),
        "content": content,
        "status": str(data.get("status") or "pending").strip().lower() or "pending",
        "kind": kind,
        "requires": requires,
        "evidence": evidence,
    }
    return out


def _ok_exec_set(tools: list[str] | set[str] | frozenset[str] | None) -> set[str]:
    return {str(t).strip() for t in (tools or []) if str(t).strip()}


def _has_write_evidence(
    *,
    turn_artifact_paths: list[str] | None,
    evidence_paths: list[str] | None,
) -> bool:
    paths = [str(p).strip() for p in (turn_artifact_paths or []) if str(p).strip()]
    for p in evidence_paths or []:
        s = str(p or "").strip()
        if not s:
            continue
        try:
            if Path(s).is_file():
                return True
        except OSError:
            continue
        if s in paths:
            return True
    return bool(paths)


def validate_todo_write(
    plan: dict[str, Any] | None,
    patch_todos: list[Any] | None,
    *,
    merge: bool = True,
    turn_exec_ok_tools: list[str] | set[str] | None = None,
    turn_artifact_paths: list[str] | None = None,
    session_exec_ok_tools: list[str] | set[str] | None = None,
) -> tuple[list[dict[str, Any]] | None, list[str]]:
    """校验 todo_write 补丁。

    返回 (accepted_patches, errors)。
    - 失败时 accepted_patches 为 None，plan 不应被修改。
    - 成功时返回可交给 merge_plan_todos 的 patches（可含宿主写入的 evidence）。
    """
    from components.test_mgmt.test_mgmt_plan_panel import normalize_plan

    current = normalize_plan(plan)
    by_id = {str(t.get("id")): enrich_todo(t) for t in (current.get("todos") or [])}
    patches_in = patch_todos if isinstance(patch_todos, list) else []
    if not patches_in:
        return None, ["todo_write 需要非空 todos 数组"]

    exec_ok = _ok_exec_set(turn_exec_ok_tools) | _ok_exec_set(session_exec_ok_tools)
    artifacts = [str(p).strip() for p in (turn_artifact_paths or []) if str(p).strip()]

    accepted: list[dict[str, Any]] = []
    errors: list[str] = []
    done_transitions = 0

    for i, raw in enumerate(patches_in):
        if not isinstance(raw, dict):
            continue
        tid = str(raw.get("id") or f"t{i + 1}").strip() or f"t{i + 1}"
        prev = by_id.get(tid)
        content = str(raw.get("content") or (prev or {}).get("content") or "").strip()
        new_status = str(raw.get("status") or "").strip().lower()
        kind = infer_todo_kind(
            content,
            str(raw.get("kind") or (prev or {}).get("kind") or "") or None,
        )
        requires = _as_str_list(raw.get("requires")) or _as_str_list(
            (prev or {}).get("requires")
        ) or default_requires_for_kind(kind)

        patch: dict[str, Any] = {"id": tid}
        if raw.get("content"):
            patch["content"] = content
        if raw.get("kind") or kind:
            patch["kind"] = kind
        if requires:
            patch["requires"] = requires
        if new_status:
            patch["status"] = new_status

        old_status = str((prev or {}).get("status") or "pending").strip().lower()
        becoming_done = new_status == "done" and old_status != "done"
        if becoming_done:
            done_transitions += 1
            need = set(requires) if requires else set(default_requires_for_kind(kind))
            if kind == "case_run" or (need & CASE_RUN_TOOLS):
                hit = exec_ok & (need or CASE_RUN_TOOLS)
                if not hit:
                    errors.append(
                        f"{tid}（{content or kind}）标为 done 前需成功调用 "
                        f"{'/'.join(sorted(need or CASE_RUN_TOOLS))}。"
                    )
                    continue
                patch["evidence"] = {
                    "tools": sorted(hit),
                    "paths": [],
                    "updated_at": "",
                }
            elif kind == "write" or (need & WRITE_TOOLS):
                prev_ev = (prev or {}).get("evidence") if isinstance((prev or {}).get("evidence"), dict) else {}
                if not _has_write_evidence(
                    turn_artifact_paths=artifacts,
                    evidence_paths=_as_str_list(prev_ev.get("paths")),
                ):
                    errors.append(
                        f"{tid}（{content or kind}）标为 done 前需有成功写盘产物"
                        "（write_file / write_workbook / case_export 等）。"
                    )
                    continue
                patch["evidence"] = {
                    "tools": sorted(exec_ok & WRITE_TOOLS),
                    "paths": list(artifacts[:8]),
                    "updated_at": "",
                }
            # read / generic / ask：允许 done（批量作弊由下方统一拦截）

        accepted.append(patch)

    # 同一 turn 仅靠 todo_write 批量标 done（≥2）且无任何执行/写盘证据 → 拒绝
    if done_transitions >= 2 and not exec_ok and not artifacts:
        return None, [
            "禁止在无真实工具证据时同一轮将多条 todo 标为 done；"
            "请先调用 case_run / write_file 等，再逐条 todo_write。"
        ]

    if errors:
        return None, errors
    if not accepted:
        return None, ["todo_write 无可合并的有效项"]
    return accepted, []
