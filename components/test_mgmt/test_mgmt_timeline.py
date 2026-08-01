"""测试管理对话时间线单元（Codex HistoryCell 风格）。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

TimelineKind = Literal[
    "user", "thinking", "step", "assistant", "error", "notice", "explored"
]
TimelineStatus = Literal["pending", "running", "done", "error"]

STEP_TOOL_PREFETCH = "prefetch_project"
STEP_TOOL_ATTACH = "extract_attachments"

MAX_TIMELINE_ITEMS = 80
MAX_THINKING_PERSIST_CHARS = 8_000
MAX_ASSISTANT_PERSIST_CHARS = 24_000
MAX_STEP_BODY_PERSIST_CHARS = 8_000
# 持久化时丢弃完整 prev/new，仅保留审阅所需 id/路径；diff 看 stage 文件
_STRIP_META_TEXT_KEYS = ("prev_text", "new_text")


@dataclass
class TimelineItem:
    """对话区一条可渲染、可持久化的时间线单元。"""

    id: str
    kind: TimelineKind
    status: TimelineStatus = "done"
    title: str = ""
    body: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "title": self.title,
            "body": self.body,
            "meta": dict(self.meta or {}),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "TimelineItem | None":
        if not isinstance(raw, dict):
            return None
        kind = str(raw.get("kind") or "").strip()
        if kind not in {
            "user",
            "thinking",
            "step",
            "assistant",
            "error",
            "notice",
            "explored",
        }:
            return None
        status = str(raw.get("status") or "done").strip() or "done"
        if status not in {"pending", "running", "done", "error"}:
            status = "done"
        item_id = str(raw.get("id") or "").strip() or new_item_id()
        meta = raw.get("meta")
        if not isinstance(meta, dict):
            meta = {}
        return cls(
            id=item_id,
            kind=kind,  # type: ignore[arg-type]
            status=status,  # type: ignore[arg-type]
            title=str(raw.get("title") or ""),
            body=str(raw.get("body") or ""),
            meta=dict(meta),
        )


def new_item_id() -> str:
    return uuid.uuid4().hex[:12]


def _cap_persist_body(kind: str, body: str) -> str:
    text = str(body or "")
    if kind == "thinking":
        limit = MAX_THINKING_PERSIST_CHARS
    elif kind == "assistant":
        limit = MAX_ASSISTANT_PERSIST_CHARS
    elif kind == "step":
        limit = MAX_STEP_BODY_PERSIST_CHARS
    else:
        return text
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "\n…（已截断）"


def serialize_timeline(items: list[TimelineItem]) -> list[dict[str, Any]]:
    pruned = list(items or [])
    if len(pruned) > MAX_TIMELINE_ITEMS:
        pruned = pruned[-MAX_TIMELINE_ITEMS:]
    out: list[dict[str, Any]] = []
    for item in pruned:
        data = item.to_dict()
        if item.kind in {"thinking", "assistant", "step"}:
            data["body"] = _cap_persist_body(item.kind, str(data.get("body") or ""))
        meta = data.get("meta")
        if isinstance(meta, dict):
            meta = dict(meta)
            for key in _STRIP_META_TEXT_KEYS:
                if key in meta:
                    meta.pop(key, None)
            data["meta"] = meta
        out.append(data)
    return out


def deserialize_timeline(raw: list[Any] | None) -> list[TimelineItem]:
    out: list[TimelineItem] = []
    for entry in raw or []:
        item = TimelineItem.from_dict(entry if isinstance(entry, dict) else None)
        if item is not None:
            out.append(item)
    return out


def timeline_from_messages(messages: list[dict[str, str]]) -> list[TimelineItem]:
    """旧会话无 timeline 时，从 messages 退化重建。"""
    items: list[TimelineItem] = []
    for msg in messages or []:
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "")
        content = str(msg.get("content") or "")
        if role == "user":
            items.append(
                TimelineItem(
                    id=new_item_id(),
                    kind="user",
                    status="done",
                    title="你",
                    body=content,
                )
            )
        elif role == "assistant" and content.strip():
            items.append(
                TimelineItem(
                    id=new_item_id(),
                    kind="assistant",
                    status="done",
                    title="助手",
                    body=content,
                )
            )
    return items


def step_summary_from_paths(paths: list[str], *, limit: int = 3) -> str:
    names = [str(p).rsplit("\\", 1)[-1].rsplit("/", 1)[-1] for p in paths if str(p).strip()]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    head = "、".join(names[:limit])
    if len(names) > limit:
        return f"{head} 等 {len(names)} 个"
    return f"{head}（{len(names)}）"


def format_duration_label(duration_ms: int | float | None) -> str:
    if duration_ms is None:
        return ""
    try:
        ms = float(duration_ms)
    except (TypeError, ValueError):
        return ""
    if ms < 0:
        return ""
    seconds = int(round(ms / 1000.0))
    if seconds < 1:
        return "已完成"
    return f"已完成 {seconds}s"


def format_elapsed_label(started_at: float | None, *, now: float | None = None) -> str:
    """running 态实时耗时：进行中 / 进行中 2s。"""
    if started_at is None:
        return "进行中"
    try:
        import time as _time

        t0 = float(started_at)
        t1 = float(now) if now is not None else _time.monotonic()
        seconds = max(0, int(t1 - t0))
    except (TypeError, ValueError):
        return "进行中"
    if seconds < 1:
        return "进行中"
    return f"进行中 {seconds}s"


# title / badge / running verb — single table (body formatters stay as hooks)
TOOL_UI: dict[str, dict[str, str]] = {
    STEP_TOOL_PREFETCH: {"title": "读取项目文件", "badge": "READ", "running": "预读中"},
    STEP_TOOL_ATTACH: {"title": "解析附件", "badge": "FILE", "running": "解析中"},
    "read": {"title": "读取文件", "badge": "READ", "running": "读取中"},
    "read_file": {"title": "读取文件", "badge": "READ", "running": "读取中"},
    "list_files": {"title": "列出文件", "badge": "LS", "running": "枚举中"},
    "search": {"title": "搜索文件", "badge": "SEARCH", "running": "搜索中"},
    "grep": {"title": "搜索内容", "badge": "GREP", "running": "搜索中"},
    "read_lints": {"title": "读取诊断", "badge": "LINT", "running": "诊断中"},
    "shell": {"title": "执行命令", "badge": "SHELL", "running": "执行中"},
    "write_file": {"title": "写入文件", "badge": "WRITE", "running": "写入中"},
    "write_workbook": {"title": "生成表格", "badge": "XLS", "running": "生成中"},
    "search_replace": {"title": "局部替换", "badge": "EDIT", "running": "替换中"},
    "delete_file": {"title": "删除文件", "badge": "DEL", "running": "删除中"},
    "move_file": {"title": "移动文件", "badge": "MOVE", "running": "移动中"},
    "copy_file": {"title": "复制文件", "badge": "COPY", "running": "复制中"},
    "fetch_url": {"title": "抓取网页", "badge": "FETCH", "running": "抓取中"},
    "web_search": {"title": "联网搜索", "badge": "SEARCH", "running": "搜索中"},
    "browser_navigate": {"title": "打开网页", "badge": "NAV", "running": "打开中"},
    "browser_snapshot": {"title": "页面快照", "badge": "SNAP", "running": "快照中"},
    "browser_screenshot": {"title": "页面截图", "badge": "SHOT", "running": "截图中"},
    "browser_click": {"title": "页面点击", "badge": "CLICK", "running": "点击中"},
    "browser_type": {"title": "页面输入", "badge": "TYPE", "running": "输入中"},
    "browser_fill": {"title": "页面填充", "badge": "FILL", "running": "填充中"},
    "browser_scroll": {"title": "页面滚动", "badge": "SCROLL", "running": "滚动中"},
    "browser_press_key": {"title": "页面按键", "badge": "KEY", "running": "按键中"},
    "browser_select_option": {
        "title": "下拉选择",
        "badge": "SELECT",
        "running": "选择中",
    },
    "browser_hover": {"title": "页面悬停", "badge": "HOVER", "running": "悬停中"},
    "browser_navigate_history": {
        "title": "历史导航",
        "badge": "HIST",
        "running": "导航中",
    },
    "browser_wait": {"title": "等待元素", "badge": "WAIT", "running": "等待中"},
    "browser_cookies_export": {
        "title": "导出 Cookie",
        "badge": "COOKIE",
        "running": "导出 Cookie",
    },
    "browser_cookies_import": {
        "title": "导入 Cookie",
        "badge": "COOKIE",
        "running": "导入 Cookie",
    },
    "browser_eval": {"title": "页面脚本", "badge": "EVAL", "running": "执行脚本"},
    "e2e_run": {"title": "E2E 执行", "badge": "E2E", "running": "E2E 中"},
    "e2e_status": {"title": "E2E 状态", "badge": "E2E", "running": "检查中"},
    "e2e_from_trace": {"title": "生成 E2E 脚本", "badge": "E2E", "running": "生成脚本"},
    "todo_write": {"title": "更新任务进度", "badge": "TODO", "running": "更新进度"},
}


def default_step_title(tool: str | None) -> str:
    tool_key = str(tool or "").strip()
    meta = TOOL_UI.get(tool_key)
    return meta["title"] if meta else "执行步骤"


def tool_badge_label(tool: str | None) -> str:
    """步骤条左侧短徽章（Cursor 式工具类型）。"""
    key = str(tool or "").strip()
    meta = TOOL_UI.get(key)
    return meta["badge"] if meta else "TOOL"


def format_tool_args_preview(tool: str | None, arguments: dict | None) -> str:
    """运行中参数预览一行（路径 / 模式 / 表数量）。"""
    key = str(tool or "").strip()
    args = arguments if isinstance(arguments, dict) else {}
    if key in {"read", "read_file", "write_file", "write_workbook", "search_replace", "delete_file", "move_file", "copy_file"}:
        path = str(args.get("path") or args.get("rel") or args.get("dest") or "").strip()
        if path:
            name = path.replace("\\", "/").rsplit("/", 1)[-1]
            return name or path
    if key == "list_files":
        pattern = str(args.get("pattern") or args.get("glob") or "*").strip() or "*"
        return f"pattern: {pattern}"
    if key == "grep":
        pattern = str(args.get("pattern") or args.get("query") or "").strip()
        if pattern:
            return pattern if len(pattern) <= 48 else pattern[:45] + "…"
    if key == "shell":
        command = str(args.get("command") or args.get("cmd") or "").strip()
        if command:
            return command if len(command) <= 80 else command[:77] + "…"
    if key == "fetch_url":
        url = str(args.get("url") or args.get("href") or "").strip()
        if url:
            host = url.replace("https://", "").replace("http://", "").split("/", 1)[0]
            return host or (url if len(url) <= 48 else url[:45] + "…")
    if key == "web_search":
        query = str(args.get("query") or args.get("q") or "").strip()
        if query:
            return query if len(query) <= 48 else query[:45] + "…"
    if key == "todo_write":
        todos = args.get("todos")
        if isinstance(todos, list) and todos:
            bits: list[str] = []
            for item in todos:
                if not isinstance(item, dict):
                    continue
                tid = str(item.get("id") or "").strip()
                status = str(item.get("status") or "").strip().lower()
                if not tid:
                    continue
                if status == "done":
                    bits.append(f"完成 {tid}")
                elif status == "in_progress":
                    bits.append(f"进行中 {tid}")
                elif status == "cancelled":
                    bits.append(f"取消 {tid}")
                elif status:
                    bits.append(f"{status} {tid}")
                else:
                    bits.append(tid)
            if bits:
                text = " / ".join(bits[:4])
                return text if len(text) <= 64 else text[:61] + "…"
            return f"{len(todos)} 项"
        return "更新清单"
    if key == "write_workbook":
        sheets = args.get("sheets")
        if isinstance(sheets, list):
            return f"{len(sheets)} 个工作表"
    if key == STEP_TOOL_ATTACH:
        n = args.get("count")
        if n is not None:
            return f"{n} 个文件"
    if key == STEP_TOOL_PREFETCH:
        root = str(args.get("root") or "").strip()
        if root:
            return root.replace("\\", "/").rsplit("/", 1)[-1] or root
    # 回退：取首个短字符串参数
    for k in ("path", "pattern", "query", "command", "url", "selector"):
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            text = v.strip()
            return text if len(text) <= 48 else text[:45] + "…"
    return ""


def format_tool_running_summary(tool: str | None, arguments: dict | None) -> str:
    preview = format_tool_args_preview(tool, arguments)
    key = str(tool or "").strip()
    meta = TOOL_UI.get(key)
    verb = meta["running"] if meta else "执行中"
    if preview:
        return f"{verb} · {preview}"
    return verb


def format_tool_result_summary(tool: str | None, result: dict | None) -> str:
    """完成后摘要（Cursor 式：文件名 / N 个文件 / 失败原因）。"""
    key = str(tool or "").strip()
    data = result if isinstance(result, dict) else {}
    if not data.get("ok"):
        err = str(data.get("error") or "失败").strip()
        return err[:80] if err else "失败"
    path = str(data.get("path") or "").strip()
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    if key == "list_files":
        count = meta.get("count")
        pattern = str(meta.get("pattern") or "*")
        if isinstance(count, int):
            return f"{count} 个文件 · {pattern}"
        return pattern
    if key in {"read_file", "read"} and path:
        name = path.replace("\\", "/").rsplit("/", 1)[-1]
        kind = str(meta.get("kind") or "").strip()
        return f"{name}" + (f" · {kind}" if kind else "")
    if key in {"write_file", "search_replace"} and path:
        name = path.replace("\\", "/").rsplit("/", 1)[-1]
        prev = str(meta.get("prev_text") or "")
        new = str(meta.get("new_text") or "")
        if prev or new:
            from components.test_mgmt.test_mgmt_agent_tools import diff_plus_minus

            plus, minus = diff_plus_minus(prev, new)
            return f"{name} · +{plus}/−{minus}"
        if key == "write_file":
            nbytes = meta.get("bytes")
            if isinstance(nbytes, int) and nbytes >= 0:
                if nbytes < 1024:
                    size = f"{nbytes} B"
                elif nbytes < 1024 * 1024:
                    size = f"{nbytes / 1024:.1f} KB"
                else:
                    size = f"{nbytes / (1024 * 1024):.1f} MB"
                return f"{name} · {size}"
        reps = meta.get("replacements")
        if isinstance(reps, int):
            return f"{name} · {reps} 处"
        return name
    if key == "grep":
        count = meta.get("count")
        pattern = str(meta.get("pattern") or "")
        if isinstance(count, int):
            p = pattern if len(pattern) <= 28 else pattern[:25] + "…"
            return f"{count} 处 · {p}" if p else f"{count} 处"
        return "完成"
    if key == "delete_file" and path:
        return "已删除 · " + path.replace("\\", "/").rsplit("/", 1)[-1]
    if key in {"move_file", "copy_file"} and path:
        return path.replace("\\", "/").rsplit("/", 1)[-1]
    if key == "write_workbook" and path:
        name = path.replace("\\", "/").rsplit("/", 1)[-1]
        sheets = meta.get("sheets")
        if isinstance(sheets, int):
            return f"{name} · {sheets} 表"
        return name
    if key == "shell":
        code = data.get("exit_code")
        if isinstance(code, int):
            return f"退出码 {code}" if data.get("ok") else f"失败 · exit {code}"
        cmd = str(data.get("command") or "").strip()
        if cmd:
            return cmd if len(cmd) <= 48 else cmd[:45] + "…"
        return "完成"
    if key == "fetch_url":
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        host = str(meta.get("host") or "").strip()
        chars = meta.get("chars")
        title = str(data.get("title") or "").strip()
        label = title or host or str(data.get("url") or "").strip()
        if isinstance(chars, int) and chars > 0:
            return f"{label[:40]} · {chars} 字" if label else f"{chars} 字"
        return label[:48] if label else "完成"
    if key == "web_search":
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        count = meta.get("count")
        query = str(data.get("query") or "").strip()
        if isinstance(count, int):
            q = query if len(query) <= 28 else query[:25] + "…"
            return f"{count} 条 · {q}" if q else f"{count} 条"
        return query[:48] if query else "完成"
    if key.startswith("browser_") or key in {"e2e_run", "e2e_status", "e2e_from_trace"}:
        text = str(data.get("text") or data.get("url") or data.get("selector") or "").strip()
        if text:
            return text if len(text) <= 48 else text[:45] + "…"
        if path and key == "e2e_from_trace":
            name = path.replace("\\", "/").rsplit("/", 1)[-1]
            return name or "完成"
        return "完成"
    if key == "todo_write":
        summary = str(data.get("summary") or "").strip()
        if summary:
            return summary
        todos = data.get("todos")
        if isinstance(todos, list):
            done = sum(
                1
                for t in todos
                if isinstance(t, dict) and str(t.get("status")) == "done"
            )
            active = [
                t
                for t in todos
                if isinstance(t, dict) and str(t.get("status")) != "cancelled"
            ]
            return f"{done}/{len(active)} 完成" if active else "0/0 完成"
        return "进度已更新"
    if path:
        return path.replace("\\", "/").rsplit("/", 1)[-1]
    return "完成"


def format_tool_result_body(tool: str | None, result: dict | None) -> str:
    """步骤展开正文：参数/路径 + 结果摘要文本；write_file 附统一 diff。"""
    import difflib

    key = str(tool or "").strip()
    data = result if isinstance(result, dict) else {}
    lines: list[str] = []
    path = str(data.get("path") or "").strip()
    if path:
        lines.append(path)
    if key == "shell":
        cmd = str(data.get("command") or "").strip()
        if cmd:
            lines.append(f"$ {cmd}")
        code = data.get("exit_code")
        if isinstance(code, int):
            lines.append(f"exit {code}")
        elif data.get("error"):
            lines.append(str(data.get("error")))
        stdout = str(data.get("stdout") or "").strip()
        stderr = str(data.get("stderr") or "").strip()
        if stdout:
            lines.append(stdout[:2000] + ("…" if len(stdout) > 2000 else ""))
        if stderr:
            lines.append("[stderr]")
            lines.append(stderr[:1500] + ("…" if len(stderr) > 1500 else ""))
        if not stdout and not stderr and data.get("text") and not data.get("error"):
            lines.append(str(data.get("text"))[:800])
    elif key == "fetch_url":
        url = str(data.get("url") or "").strip()
        if url:
            lines.append(url)
        title = str(data.get("title") or "").strip()
        if title:
            lines.append(title)
        if data.get("error"):
            lines.append(str(data.get("error")))
        elif data.get("text"):
            text = str(data.get("text") or "")
            lines.append(text[:2500] + ("…" if len(text) > 2500 else ""))
    elif key == "web_search":
        query = str(data.get("query") or "").strip()
        if query:
            lines.append(f"query: {query}")
        if data.get("error"):
            lines.append(str(data.get("error")))
        else:
            results = data.get("results")
            if isinstance(results, list) and results:
                for i, item in enumerate(results[:8], start=1):
                    if not isinstance(item, dict):
                        continue
                    lines.append(f"{i}. {item.get('title') or ''}")
                    u = str(item.get("url") or "").strip()
                    if u:
                        lines.append(f"   {u}")
    elif key.startswith("browser_") or key in {"e2e_run", "e2e_status", "e2e_from_trace"}:
        url = str(data.get("url") or "").strip()
        if url:
            lines.append(url)
        sel = str(data.get("selector") or "").strip()
        if sel:
            lines.append(f"selector: {sel}")
        if key == "browser_type":
            after = str(data.get("value_after") or "")
            wanted = str(data.get("wanted") or "")
            if after or wanted:
                lines.append(f"value_after: {after!r}" + (f" (wanted {wanted!r})" if wanted else ""))
            if "value_matches" in data:
                lines.append(f"value_matches: {data.get('value_matches')}")
            if "hit_ok" in data:
                lines.append(f"hit_ok: {data.get('hit_ok')}")
            probe = data.get("probe")
            if isinstance(probe, dict) and probe:
                ph = str(probe.get("placeholder") or "").strip()
                if ph:
                    lines.append(f"placeholder: {ph}")
                ht = probe.get("hitTarget")
                if isinstance(ht, dict) and ht.get("tag"):
                    lines.append(
                        f"hit: {ht.get('tag')}#{ht.get('id') or ''} {str(ht.get('text') or '')[:30]}"
                    )
        elif key == "browser_click":
            if "hit_ok" in data:
                lines.append(f"hit_ok: {data.get('hit_ok')}")
            if data.get("url_changed") is True:
                lines.append("url_changed: true")
            ae = data.get("activeElement")
            if isinstance(ae, dict) and ae.get("tag"):
                lines.append(f"active: {ae.get('tag')}#{ae.get('id') or ''}")
        if data.get("error"):
            lines.append(str(data.get("error")))
        elif data.get("text"):
            text = str(data.get("text") or "")
            lines.append(text[:2500] + ("…" if len(text) > 2500 else ""))
    elif key == "todo_write":
        summary = str(data.get("summary") or "").strip()
        if summary:
            lines.append(summary)
        if data.get("error"):
            lines.append(str(data.get("error")))
        todos = data.get("todos")
        if isinstance(todos, list):
            for t in todos[:12]:
                if not isinstance(t, dict):
                    continue
                status = str(t.get("status") or "pending").strip().lower()
                content = str(t.get("content") or "").strip()
                tid = str(t.get("id") or "").strip()
                mark = {
                    "done": "✓",
                    "in_progress": "●",
                    "cancelled": "✕",
                    "pending": "○",
                }.get(status, "○")
                label = content or tid
                lines.append(f"{mark} {label}".strip())
    elif data.get("error"):
        lines.append(str(data.get("error")))
    elif key in {"write_file", "search_replace"}:
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        prev = str(meta.get("prev_text") or "")
        new = str(meta.get("new_text") or "")
        if not prev.strip() and new.strip():
            preview = new[:800] + ("…" if len(new) > 800 else "")
            lines.append("（新建文件）")
            if preview:
                lines.append(preview)
        elif prev or new:
            old_lines = prev.splitlines()
            new_lines = new.splitlines()
            diff = list(
                difflib.unified_diff(
                    old_lines,
                    new_lines,
                    fromfile="a",
                    tofile="b",
                    lineterm="",
                    n=2,
                )
            )
            if not diff:
                lines.append("（内容无变化）")
            else:
                # 截断：最多约 120 行 / 6000 字
                clipped = diff[:120]
                body = "\n".join(clipped)
                if len(diff) > 120 or len(body) > 6000:
                    body = body[:6000].rstrip() + "\n…（diff 已截断）"
                lines.append(body)
        elif data.get("text"):
            lines.append(str(data.get("text"))[:400])
    elif data.get("text") and key in {"grep", "list_files", "read_file", "read"}:
        text = str(data.get("text") or "")
        lines.append(text[:3000] + ("…" if len(text) > 3000 else ""))
    elif key == "write_workbook":
        if data.get("text"):
            lines.append(str(data.get("text"))[:400])
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        sheets = meta.get("sheets")
        if isinstance(sheets, int):
            lines.append(f"工作簿已更新 · {sheets} 个工作表")
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    if key == "list_files" and meta.get("pattern"):
        lines.insert(0, f"pattern: {meta.get('pattern')}")
    return "\n".join(lines).strip()


def _escape_step_html(text: str) -> str:
    import html

    return html.escape(str(text or ""), quote=True)


def format_mono_pre_html(text: str, *, muted_color: str = "") -> str:
    """工具输出等宽纯文本（绝不走 Markdown 表门控）。"""
    body = _escape_step_html(text).replace("\n", "<br/>")
    color = muted_color or "inherit"
    return (
        f'<div class="tm-step-mono" style="color:{color};white-space:pre-wrap;'
        f'word-break:break-word;line-height:1.45;">{body}</div>'
    )


def format_diff_body_html(text: str, *, dark: bool = True) -> str:
    """Unified diff / 新建预览 → 着色行 HTML（无 Markdown）。"""
    from utils import design_tokens as tokens

    raw = str(text or "")
    if not raw.strip():
        return ""
    add_bg = "rgba(16,185,129,0.14)" if dark else "rgba(5,150,105,0.12)"
    del_bg = "rgba(248,113,113,0.16)" if dark else "rgba(220,38,38,0.10)"
    try:
        from utils.theme_palette import text_muted as _tm

        muted = _tm()
    except Exception:
        muted = "#9CA3AF" if dark else "#6B7280"
    primary = tokens.color("foreground", dark=dark)
    mono = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    lines_out: list[str] = []
    for line in raw.splitlines():
        esc = _escape_step_html(line)
        if line.startswith("+++") or line.startswith("---"):
            lines_out.append(
                f'<div class="tm-diff-meta" style="color:{muted};font-family:{mono};'
                f'font-size:12px;line-height:1.45;">{esc}</div>'
            )
        elif line.startswith("@@"):
            lines_out.append(
                f'<div class="tm-diff-hunk" style="color:{muted};font-family:{mono};'
                f'font-size:12px;line-height:1.45;opacity:0.85;">{esc}</div>'
            )
        elif line.startswith("+") and not line.startswith("+++"):
            lines_out.append(
                f'<div class="tm-diff-add" style="background:{add_bg};color:{primary};'
                f'font-family:{mono};font-size:12px;line-height:1.45;'
                f'padding:0 4px;border-radius:2px;">{esc}</div>'
            )
        elif line.startswith("-") and not line.startswith("---"):
            lines_out.append(
                f'<div class="tm-diff-del" style="background:{del_bg};color:{primary};'
                f'font-family:{mono};font-size:12px;line-height:1.45;'
                f'padding:0 4px;border-radius:2px;">{esc}</div>'
            )
        elif line.strip().startswith("（"):
            lines_out.append(
                f'<div class="tm-diff-meta" style="color:{muted};font-family:{mono};'
                f'font-size:12px;line-height:1.45;margin-bottom:4px;">{esc}</div>'
            )
        else:
            lines_out.append(
                f'<div class="tm-diff-ctx" style="color:{muted};font-family:{mono};'
                f'font-size:12px;line-height:1.45;">{esc}</div>'
            )
    return (
        '<div class="tm-diff-view" style="overflow-x:auto;max-width:100%;">'
        + "".join(lines_out)
        + "</div>"
    )


def format_todo_step_html(text: str, *, muted_color: str = "") -> str:
    """todo_write 步骤体：紧凑清单行。"""
    muted = muted_color or "inherit"
    rows: list[str] = []
    for line in str(text or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped[0] in "✓●✕○":
            mark = stripped[0]
            rest = stripped[1:].strip()
            rows.append(
                f'<div class="tm-todo-row" style="color:{muted};font-size:12px;'
                f'line-height:1.55;">'
                f'<span style="display:inline-block;width:1.2em;">{mark}</span>'
                f"{_escape_step_html(rest)}</div>"
            )
        else:
            rows.append(
                f'<div style="color:{muted};font-size:12px;line-height:1.55;">'
                f"{_escape_step_html(stripped)}</div>"
            )
    return '<div class="tm-todo-list">' + "".join(rows) + "</div>"


def format_step_body_html(tool: str | None, text: str, *, dark: bool = True) -> str:
    """按工具类型选择 Diff / mono / todo 渲染（禁止 Markdown 表误解析）。"""
    key = str(tool or "").strip()
    raw = str(text or "")
    if not raw.strip():
        return ""
    try:
        from utils.theme_palette import text_muted

        muted = text_muted()
    except Exception:
        muted = "#9CA3AF" if dark else "#6B7280"
    if key in {"write_file", "search_replace"}:
        if any(
            ln.startswith(("+", "-", "@@", "---", "+++"))
            or ln.strip().startswith("（")
            for ln in raw.splitlines()
        ):
            return format_diff_body_html(raw, dark=dark)
        return format_mono_pre_html(raw, muted_color=muted)
    if key == "todo_write":
        return format_todo_step_html(raw, muted_color=muted)
    return format_mono_pre_html(raw, muted_color=muted)


def format_explored_tools_label(count: int) -> str:
    n = max(0, int(count))
    if n <= 0:
        return ""
    if n == 1:
        return "已调用 1 个工具"
    return f"已调用 {n} 个工具"


_EXPLORED_PLUS_MINUS_RE = None


def format_explored_collapsed_summary(
    step_summaries: list[str] | None = None,
    *,
    paths: list[str] | None = None,
    step_count: int = 0,
) -> str:
    """Explored 折叠头短摘要：文件名 · +N/−M（有则显示）。"""
    global _EXPLORED_PLUS_MINUS_RE
    if _EXPLORED_PLUS_MINUS_RE is None:
        import re

        _EXPLORED_PLUS_MINUS_RE = re.compile(r"\+(\d+)\s*/\s*[−\-](\d+)")

    filename = ""
    plus_total: int | None = None
    minus_total: int | None = None
    for raw in step_summaries or []:
        s = str(raw or "").strip()
        if not s:
            continue
        m = _EXPLORED_PLUS_MINUS_RE.search(s)
        if m:
            plus_total = (plus_total or 0) + int(m.group(1))
            minus_total = (minus_total or 0) + int(m.group(2))
        if not filename and " · " in s:
            head = s.split(" · ", 1)[0].strip()
            if head and "/" not in head[:2] and "\\" not in head:
                # 常见：name.md · +12/−3
                if "." in head or head.endswith(("py", "md", "json", "txt", "xlsx")):
                    filename = head
                elif len(head) <= 48 and not head.startswith("已"):
                    filename = head
        elif not filename and s and not s.startswith("已") and len(s) <= 48:
            # 纯文件名摘要
            if "." in s and " " not in s:
                filename = s
    if not filename:
        for p in paths or []:
            name = str(p or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
            if name:
                filename = name
                break
    parts: list[str] = []
    if filename:
        parts.append(filename)
    if plus_total is not None and minus_total is not None:
        parts.append(f"+{plus_total}/−{minus_total}")
    elif int(step_count or 0) > 1 and not parts:
        parts.append(f"{int(step_count)} 步")
    return " · ".join(parts)
