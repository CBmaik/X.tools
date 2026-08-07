"""Plan 模式：从助手回复解析结构化计划 / 执行中 ask。"""

from __future__ import annotations

import json
import re
from typing import Any

from components.test_mgmt.test_mgmt_plan_panel import normalize_plan

_PLAN_JSON_RE = re.compile(
    r"```(?:json)?\s*(\{[\s\S]*?\})\s*```",
    re.IGNORECASE,
)
_NUMBERED_RE = re.compile(
    r"^\s*(?:\d+[\.\)、]|[-*•])\s+(.+)$",
    re.MULTILINE,
)
_ASK_HINT_RE = re.compile(
    r"请选择|请回复.*选|确认.*范围|选哪个|选择哪个|指定.*文件",
    re.IGNORECASE,
)


PLAN_SYSTEM_EXTRA = """# Plan Mode

你当前处于 Plan（规划）模式。只输出可审阅的执行计划，禁止假装已完成用例编写、评审结论或报告正文。

输出要求：
1. 先用 Markdown 写清：标题、概述、编号步骤（简洁、可执行）。
2. 正文末尾必须附加一个 JSON 代码块，格式严格如下：
```json
{"title":"计划标题","overview":"一句话概述","todos":[{"id":"t1","content":"步骤说明","status":"pending","kind":"generic"}]}
```
3. todos 至少 2 条，id 使用 t1、t2…；status 一律为 pending。
4. 执行/批跑/冒烟类步骤建议 `"kind":"case_run"`；写盘/导出类建议 `"kind":"write"`；纯查阅用 `"read"`；需用户确认用 `"ask"`（也可省略，宿主会按文案推断）。
5. 不要输出与计划无关的长篇交付物。"""


EXECUTE_ASK_SYSTEM_EXTRA = """# Execution Interaction

执行 Approved Plan 时：
1. 用 `todo_write` 跟踪步骤进度（优先沿用计划 id；任意时刻最多一个 `in_progress`）。
   - **每完成一个可交付步骤必须立刻 `todo_write`** 将该步标为 `done`，并推进下一步为 `in_progress`。
   - **宿主会拒绝无证据的 done**：`case_run` 类步骤须先有成功的 `case_run`/`case_run_suite`/`e2e_run`；`write` 类须先有成功写盘产物。收到 `ok:false` 后先跑真实工具再 `todo_write`。
2. 若下一步必须由用户做选择（例如选文件、确认范围、选模块）：
   - 用简短 Markdown 说明原因与候选项。
   - 正文末尾必须附加 ask JSON 代码块（不要只用长表格代替交互）：
```json
{"ask":{"todo_id":"t1","title":"确认测试范围","prompt":"请选择本次要处理的文件","type":"single_choice","options":[{"id":"o1","label":"文件A.txt"},{"id":"o2","label":"文件B.xlsx"}],"allow_supplement":true}}
```
   - options 至少 2 条；label 写用户能看懂的文件名或选项名。
   - 发出 ask 后停止继续执行，等待用户在界面确认。
3. 若无需用户选择，不要输出 ask JSON，直接推进步骤（并用 `todo_write` 更新状态）。
4. 禁止用 Todo 替代真实工具（`read_file` / `shell` / `write_file` / `case_run` 等）。"""


APPROVED_PLAN_HEADER = "# Approved Plan"


def format_approved_plan_block(plan: dict[str, Any] | None) -> str:
    data = normalize_plan(plan)
    lines = [
        APPROVED_PLAN_HEADER,
        "",
        f"Title: {data['title']}",
    ]
    overview = str(data.get("overview") or "").strip()
    if overview:
        lines.append(f"Overview: {overview}")
    lines.append("")
    lines.append("Todos (status: pending|in_progress|done; cancelled omitted):")
    for todo in data.get("todos") or []:
        status = str(todo.get("status") or "pending")
        if status == "cancelled":
            continue
        if status == "done":
            mark = "[x]"
        elif status == "in_progress":
            mark = "[~]"
        else:
            mark = "[ ]"
        lines.append(f"- {mark} {todo.get('id')}: {todo.get('content')} ({status})")
    lines.append("")
    lines.append(
        "Track progress with todo_write (merge=true, reuse ids). "
        "At most one in_progress at a time."
    )
    return "\n".join(lines)


def normalize_ask(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """规范化执行中的用户选择询问。"""
    if not isinstance(raw, dict):
        return None
    payload = raw.get("ask") if isinstance(raw.get("ask"), dict) else raw
    if not isinstance(payload, dict):
        return None
    options_raw = payload.get("options")
    if not isinstance(options_raw, list):
        return None
    options: list[dict[str, str]] = []
    for i, item in enumerate(options_raw, start=1):
        if isinstance(item, str):
            label = item.strip()
            if not label:
                continue
            options.append({"id": f"o{i}", "label": label})
            continue
        if not isinstance(item, dict):
            continue
        label = str(
            item.get("label") or item.get("content") or item.get("name") or ""
        ).strip()
        if not label:
            continue
        oid = str(item.get("id") or f"o{i}").strip() or f"o{i}"
        options.append({"id": oid, "label": label})
    if len(options) < 2:
        return None
    ask_type = str(payload.get("type") or "single_choice").strip() or "single_choice"
    if ask_type not in {"single_choice", "multi_choice"}:
        ask_type = "single_choice"
    return {
        "todo_id": str(payload.get("todo_id") or "").strip(),
        "title": str(payload.get("title") or "请选择").strip() or "请选择",
        "prompt": str(payload.get("prompt") or payload.get("overview") or "").strip(),
        "type": ask_type,
        "options": options,
        "allow_supplement": bool(payload.get("allow_supplement", True)),
    }


def _strip_json_fence(text: str, predicate) -> str:
    """去掉匹配 predicate 的文末 JSON 代码块，保留可读 Markdown。"""
    body = str(text or "")
    matches = list(_PLAN_JSON_RE.finditer(body))
    if not matches:
        return body.strip()
    for match in reversed(matches):
        blob = match.group(1)
        try:
            raw = json.loads(blob)
        except json.JSONDecodeError:
            continue
        if isinstance(raw, dict) and predicate(raw):
            cleaned = (body[: match.start()] + body[match.end() :]).strip()
            return cleaned or body.strip()
    return body.strip()


def strip_plan_json_fence(text: str) -> str:
    """去掉文末 plan JSON 代码块，保留可读 Markdown。"""
    return _strip_json_fence(
        text,
        lambda raw: raw.get("todos") is not None or raw.get("title") is not None,
    )


def strip_ask_json_fence(text: str) -> str:
    """去掉文末 ask JSON 代码块。"""
    return _strip_json_fence(
        text,
        lambda raw: isinstance(raw.get("ask"), dict) or raw.get("options") is not None,
    )


def parse_ask_from_assistant_text(text: str) -> dict[str, Any] | None:
    """从助手全文提取 ask；失败时对「请选择」类文案做编号列表启发式。"""
    body = str(text or "")
    for match in reversed(list(_PLAN_JSON_RE.finditer(body))):
        blob = match.group(1)
        try:
            raw = json.loads(blob)
        except json.JSONDecodeError:
            continue
        ask = normalize_ask(raw if isinstance(raw, dict) else None)
        if ask is not None:
            return ask

    start = body.rfind("{")
    if start >= 0:
        candidate = body[start:]
        try:
            raw = json.loads(candidate)
            ask = normalize_ask(raw if isinstance(raw, dict) else None)
            if ask is not None:
                return ask
        except json.JSONDecodeError:
            pass

    return _heuristic_ask_from_text(body)


def _heuristic_ask_from_text(body: str) -> dict[str, Any] | None:
    if not _ASK_HINT_RE.search(body):
        return None
    options: list[dict[str, str]] = []
    for i, m in enumerate(_NUMBERED_RE.finditer(body), start=1):
        label = m.group(1).strip()
        label = re.sub(r"\|.*$", "", label).strip()
        if len(label) < 2:
            continue
        if label.startswith("#"):
            continue
        options.append({"id": f"o{i}", "label": label})
        if len(options) >= 8:
            break
    if len(options) < 2:
        return None
    title = "请选择"
    for line in body.splitlines():
        s = line.strip()
        if "确认" in s or "选择" in s or "范围" in s:
            cleaned = s.lstrip("#").strip()
            if 4 <= len(cleaned) <= 48:
                title = cleaned
                break
    return normalize_ask(
        {
            "title": title,
            "prompt": "请选择一项以继续执行计划",
            "type": "single_choice",
            "options": options,
            "allow_supplement": True,
        }
    )


def parse_plan_from_assistant_text(text: str) -> dict[str, Any]:
    """从助手全文提取 plan；失败时用编号列表启发式。"""
    body = str(text or "")
    for match in reversed(list(_PLAN_JSON_RE.finditer(body))):
        blob = match.group(1)
        try:
            raw = json.loads(blob)
        except json.JSONDecodeError:
            continue
        if isinstance(raw, dict) and (
            raw.get("todos") is not None or raw.get("title") is not None
        ):
            return normalize_plan(raw)

    start = body.rfind("{")
    if start >= 0:
        candidate = body[start:]
        try:
            raw = json.loads(candidate)
            if isinstance(raw, dict) and isinstance(raw.get("todos"), list):
                return normalize_plan(raw)
        except json.JSONDecodeError:
            pass

    todos: list[dict[str, str]] = []
    for i, m in enumerate(_NUMBERED_RE.finditer(body), start=1):
        content = m.group(1).strip()
        if len(content) < 2:
            continue
        todos.append({"id": f"t{i}", "content": content, "status": "pending"})
        if len(todos) >= 12:
            break
    title = "计划"
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("#"):
            title = s.lstrip("#").strip() or title
            break
    return normalize_plan({"title": title, "overview": "", "todos": todos})
