"""测试管理 Agent 工具：解析 <tool_call> + 沙箱执行。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from components.test_mgmt.test_mgmt_project_fs import (
    copy_project_file,
    delete_project_file,
    get_staged_overlay_text,
    grep_project,
    list_files,
    move_project_file,
    normalize_root,
    read_project_file,
    resolve_under_root,
    search_replace_project,
    stage_project_text,
    write_project_text,
    write_project_workbook,
)
from components.test_mgmt.test_mgmt_web_tools import (
    FETCH_DEFAULT_MAX_CHARS,
    WEB_SEARCH_DEFAULT_RESULTS,
    fetch_url,
    web_search,
)

TOOL_CALL_RE = re.compile(
    r"<tool_call>\s*(.*?)\s*</tool_call>",
    re.DOTALL | re.IGNORECASE,
)
TOOL_CALL_OPEN_RE = re.compile(r"<tool_call\b", re.IGNORECASE)

TOOL_CALL_CLOSE_RE = re.compile(r"</tool_call\s*>", re.IGNORECASE)

MAX_TOOL_ROUNDS = 12
DEFAULT_OUTPUT_DIR = "output"
# 单次 write_workbook 建议上限，避免 JSON 被模型/接口截断
MAX_RECOMMENDED_SHEET_ROWS = 40
SHELL_DEFAULT_TIMEOUT_SEC = 60
SHELL_MAX_TIMEOUT_SEC = 120
SHELL_STREAM_LIMIT = 24_000  # 单流截断字节约数（按字符计）
# 硬拦截：明显破坏性命令
SHELL_DANGEROUS_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:rm\s+-[rf]{1,2}\s+|del\s+/[fq]\s+|format\s+[a-z]:|"
    r"mkfs\.|dd\s+if=|shutdown\b|reboot\b|"
    r"Remove-Item\s+-Recurse\s+-Force)",
    re.IGNORECASE,
)
# 软确认：首次或疑似危险但仍允许执行
SHELL_CONFIRM_RE = re.compile(
    r"(?:\brm\b|\bdel\b|\brmdir\b|\brd\b|Remove-Item|\bformat\b|"
    r"git\s+push|\bpip\s+install|\bnpm\s+publish|\bcurl\b|\bwget\b|"
    r"Invoke-WebRequest|\bchmod\b|\bchown\b)",
    re.IGNORECASE,
)
# --- Tool registry (single source of truth) ---------------------------------

def _params(
    properties: dict[str, Any] | None = None,
    required: list[str] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "object", "properties": properties or {}}
    if required:
        out["required"] = list(required)
    return out


_TAB_PROP = {
    "description": '浏览器页签：0-based 索引、标题（精确/包含）、或 "new"',
}

# Each spec: name, description, parameters, prompt (SYSTEM_EXTRA bullet; None=skip),
# flags: ask_blocked, readonly_parallel, browser_ui, e2e_trace_action, e2e_trace_comment,
# openai (include in AGENT_OPENAI_TOOLS; default True), alias_of.
TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "list_files",
        "description": "按 glob 列出项目内文件",
        "parameters": _params(
            {
                "pattern": {"type": "string", "description": "glob，如 **/*.md"},
                "limit": {"type": "integer", "description": "最多返回条数"},
            }
        ),
        "prompt": '`list_files` — 按 glob 列出项目文件。arguments: `{"pattern":"**/*.md","limit":50}`（pattern/glob 可选，支持 `**/*`）',
        "readonly_parallel": True,
    },
    {
        "name": "glob",
        "description": "list_files 别名",
        "parameters": _params({"pattern": {"type": "string"}, "limit": {"type": "integer"}}),
        "prompt": None,
        "readonly_parallel": True,
        "openai": False,
        "alias_of": "list_files",
    },
    {
        "name": "grep",
        "description": "项目内内容搜索",
        "parameters": _params(
            {
                "pattern": {"type": "string"},
                "glob": {"type": "string"},
                "path": {"type": "string"},
                "case_insensitive": {"type": "boolean"},
                "max_matches": {"type": "integer"},
            },
            ["pattern"],
        ),
        "prompt": '`grep` — 项目内内容搜索。arguments: `{"pattern":"关键词或正则","glob":"*.md","path":"output","case_insensitive":true,"max_matches":50}`',
        "readonly_parallel": True,
    },
    {
        "name": "read_file",
        "description": "读取项目内文件",
        "parameters": _params(
            {
                "path": {"type": "string"},
                "offset": {"type": "integer"},
                "limit": {"type": "integer"},
            },
            ["path"],
        ),
        "prompt": '`read_file` — 读取项目内文件。arguments: `{"path":"相对或绝对路径","offset":1,"limit":80}`（offset/limit 为 1-based 行号，可选）',
        "readonly_parallel": True,
    },
    {
        "name": "search_replace",
        "description": "局部替换文件内容",
        "parameters": _params(
            {
                "path": {"type": "string"},
                "old_string": {"type": "string"},
                "new_string": {"type": "string"},
                "replace_all": {"type": "boolean"},
            },
            ["path", "old_string", "new_string"],
        ),
        "prompt": '`search_replace` — 局部替换（优先于整文件覆写）。arguments: `{"path":"a.md","old_string":"旧","new_string":"新","replace_all":false}`',
        "ask_blocked": True,
    },
    {
        "name": "write_file",
        "description": "新建、覆写或追加文本文件；大文件请分片并 append=true",
        "parameters": _params(
            {
                "path": {"type": "string"},
                "content": {"type": "string"},
                "overwrite": {"type": "boolean"},
                "append": {"type": "boolean"},
            },
            ["path", "content"],
        ),
        "prompt": '`write_file` — 新建/覆写/追加文本。arguments: `{"path":"output/说明.md","content":"...","append":false}`\n   - `append:true`：在现有内容（含待审阅暂存）末尾追加，用于分片写大文件',
        "ask_blocked": True,
    },
    {
        "name": "write_workbook",
        "description": "生成 xlsx 表格",
        "parameters": _params(
            {
                "path": {"type": "string"},
                "sheets": {"type": "array", "items": {"type": "object"}},
                "overwrite": {"type": "boolean"},
            },
            ["path", "sheets"],
        ),
        "prompt": '`write_workbook` — 生成 xlsx。arguments: `{"path":"output/用例.xlsx","sheets":[{"name":"用例","rows":[["列1","列2"],["a","b"]]}]}`',
        "ask_blocked": True,
    },
    {
        "name": "delete_file",
        "description": "删除项目内文件",
        "parameters": _params({"path": {"type": "string"}}, ["path"]),
        "prompt": '`delete_file` — 删除项目内文件（拒目录）。arguments: `{"path":"output/旧.md"}`',
        "ask_blocked": True,
    },
    {
        "name": "move_file",
        "description": "移动项目内文件",
        "parameters": _params(
            {
                "src": {"type": "string"},
                "dest": {"type": "string"},
            },
            ["src", "dest"],
        ),
        "prompt": '`move_file` / `copy_file` — 移动或复制。arguments: `{"src":"a.md","dest":"b.md"}`',
        "ask_blocked": True,
    },
    {
        "name": "copy_file",
        "description": "复制项目内文件",
        "parameters": _params(
            {
                "src": {"type": "string"},
                "dest": {"type": "string"},
            },
            ["src", "dest"],
        ),
        "prompt": None,  # covered by move_file bullet
        "ask_blocked": True,
    },
    {
        "name": "shell",
        "description": "在项目根目录执行 shell 命令",
        "parameters": _params(
            {
                "command": {"type": "string"},
                "timeout_sec": {"type": "number"},
            },
            ["command"],
        ),
        "prompt": '`shell` — 在项目根目录执行命令。arguments: `{"command":"pytest -q","timeout_sec":60}`',
        "ask_blocked": True,
    },
    {
        "name": "fetch_url",
        "description": "抓取网页正文",
        "parameters": _params(
            {"url": {"type": "string"}, "max_chars": {"type": "integer"}},
            ["url"],
        ),
        "prompt": '`fetch_url` — 抓取网页正文（HTTP，无登录态）。arguments: `{"url":"https://example.com","max_chars":8000}`',
        "readonly_parallel": True,
    },
    {
        "name": "web_search",
        "description": "联网搜索",
        "parameters": _params(
            {"query": {"type": "string"}, "max_results": {"type": "integer"}},
            ["query"],
        ),
        "prompt": '`web_search` — 联网搜索。arguments: `{"query":"关键词","max_results":5}`',
        "readonly_parallel": True,
    },
    {
        "name": "todo_write",
        "description": "更新执行计划 todo 进度",
        "parameters": _params(
            {
                "merge": {"type": "boolean"},
                "todos": {"type": "array", "items": {"type": "object"}},
            },
            ["todos"],
        ),
        "prompt": '`todo_write` — 更新执行进度。arguments: `{"merge":true,"todos":[{"id":"t1","status":"in_progress"}]}`（仅执行期）。`case_run`/`write` 类步骤须先有对应成功工具结果再标 `done`，否则宿主返回 ok:false',
    },
    {
        "name": "read_lints",
        "description": "对项目内 Python 文件做本地语法诊断（py_compile）",
        "parameters": _params(
            {
                "paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "相对或绝对 .py 路径列表",
                },
                "path": {"type": "string", "description": "单个 .py 路径"},
            }
        ),
        "prompt": '`read_lints` — 对项目内 `.py` 跑本地诊断（py_compile）。arguments: `{"paths":["a.py"]}` 或 `{"path":"a.py"}`',
        "readonly_parallel": True,
    },
    {
        "name": "browser_navigate",
        "description": "在右侧内嵌浏览器打开 http(s) URL",
        "parameters": _params(
            {
                "url": {"type": "string"},
                "timeout_ms": {"type": "integer"},
                "wait_until": {
                    "type": "string",
                    "description": "load（默认）| domcontentloaded | networkidle（load + DOM complete + 短 quiet，非真实网络空闲）",
                    "enum": ["load", "domcontentloaded", "networkidle"],
                },
                "tab": dict(_TAB_PROP),
            },
            ["url"],
        ),
        "prompt": '`browser_navigate` — 在右侧内嵌浏览器打开 URL（可见）。arguments: `{"url":"https://example.com","wait_until":"load","tab":0}`（wait_until: load|domcontentloaded|networkidle≈load+短quiet；可选 tab: 浏览器页签索引/标题/`"new"`）',
        "browser_ui": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_snapshot",
        "description": "读取内嵌浏览器当前页：text=可见文本；elements=可交互元素+ref",
        "parameters": _params(
            {
                "mode": {
                    "type": "string",
                    "description": "text（默认）或 elements",
                    "enum": ["text", "elements"],
                },
                "max_chars": {"type": "integer"},
                "max_elements": {"type": "integer"},
                "frame_selector": {
                    "type": "string",
                    "description": "同域 iframe 的 CSS；跨域不可访问",
                },
                "tab": dict(_TAB_PROP),
            }
        ),
        "prompt": '`browser_snapshot` — 读取内嵌页。arguments: `{"mode":"text","max_chars":8000}` 或 `{"mode":"elements","frame_selector":"iframe#app"}`（elements 返回带 ref 的可交互列表；同域 iframe 用 frame_selector）',
        "browser_ui": True,
        "readonly_parallel": True,
        "e2e_trace_comment": True,
    },
    {
        "name": "browser_screenshot",
        "description": "内嵌浏览器视口截图，保存到项目 output/browser/",
        "parameters": _params({"tab": dict(_TAB_PROP)}),
        "prompt": '`browser_screenshot` — 视口截图保存到 `output/browser/`。arguments: `{}`',
        "browser_ui": True,
        "readonly_parallel": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_click",
        "description": "在内嵌页点击：提供 selector（CSS）或 ref（来自 snapshot elements）",
        "parameters": _params(
            {
                "selector": {"type": "string"},
                "ref": {"type": "string", "description": "如 e1"},
                "frame_selector": {"type": "string"},
                "tab": dict(_TAB_PROP),
            }
        ),
        "prompt": '`browser_click` — 点击（CSS 或 snapshot ref）。先 scrollIntoView + 中心 hit-test；被遮挡时 `ok:false` 并返回 `hitTarget`/`overlays`。成功时含 `url_changed`/`activeElement`。arguments: `{"selector":"button.submit"}` 或 `{"ref":"e1"}`',
        "browser_ui": True,
        "ask_blocked": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_type",
        "description": "在内嵌页输入：提供 selector 或 ref，以及 text",
        "parameters": _params(
            {
                "selector": {"type": "string"},
                "ref": {"type": "string"},
                "text": {"type": "string"},
                "clear": {"type": "boolean"},
                "frame_selector": {"type": "string"},
                "tab": dict(_TAB_PROP),
            },
            ["text"],
        ),
        "prompt": '`browser_type` — 输入（input/textarea）。返回 `value_after`/`value_matches`/`hit_ok`/`probe`；被遮挡或无法聚焦时 `ok:false`。arguments: `{"selector":"input#q","text":"hello","clear":true}` 或 `{"ref":"e2","text":"hello"}`',
        "browser_ui": True,
        "ask_blocked": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_fill",
        "description": "在内嵌页填充 contenteditable / 通用可编辑区域（input/textarea 用 browser_type）",
        "parameters": _params(
            {
                "selector": {"type": "string"},
                "ref": {"type": "string"},
                "text": {"type": "string"},
                "clear": {"type": "boolean"},
                "frame_selector": {"type": "string"},
                "tab": dict(_TAB_PROP),
            },
            ["text"],
        ),
        "prompt": '`browser_fill` — 填充 contenteditable/可编辑 div。arguments: `{"selector":"div[contenteditable]","text":"hello","clear":true}` 或 `{"ref":"e3","text":"..."}`（input/textarea 仍用 browser_type）',
        "browser_ui": True,
        "ask_blocked": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_scroll",
        "description": "滚动内嵌页窗口或元素：delta_y 和/或 to=top|bottom|into_view",
        "parameters": _params(
            {
                "selector": {"type": "string", "description": "省略则滚动窗口"},
                "ref": {"type": "string"},
                "delta_y": {"type": "integer", "description": "垂直滚动像素，正=向下"},
                "to": {
                    "type": "string",
                    "description": "top|bottom|into_view（into_view 需 selector/ref）",
                    "enum": ["top", "bottom", "into_view"],
                },
                "frame_selector": {"type": "string"},
                "tab": dict(_TAB_PROP),
            }
        ),
        "prompt": '`browser_scroll` — 滚动。arguments: `{"delta_y":400}` 或 `{"selector":"#list","to":"bottom"}` 或 `{"ref":"e5","to":"into_view"}`',
        "browser_ui": True,
        "ask_blocked": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_press_key",
        "description": "在内嵌页按键：Enter/Tab/Escape/Arrow* 等，可选 modifiers 与聚焦目标",
        "parameters": _params(
            {
                "key": {"type": "string", "description": "如 Enter、Tab、ArrowDown"},
                "modifiers": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "ctrl/shift/alt/meta",
                },
                "selector": {"type": "string"},
                "ref": {"type": "string"},
                "frame_selector": {"type": "string"},
                "tab": dict(_TAB_PROP),
            },
            ["key"],
        ),
        "prompt": '`browser_press_key` — 按键。arguments: `{"key":"Enter"}` 或 `{"key":"Tab","ref":"e2"}` 或 `{"key":"a","modifiers":["ctrl"]}`',
        "browser_ui": True,
        "ask_blocked": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_select_option",
        "description": "选择 <select> 选项：按 value、label 或 index",
        "parameters": _params(
            {
                "selector": {"type": "string"},
                "ref": {"type": "string"},
                "value": {"type": "string"},
                "label": {"type": "string"},
                "index": {"type": "integer"},
                "frame_selector": {"type": "string"},
                "tab": dict(_TAB_PROP),
            }
        ),
        "prompt": '`browser_select_option` — 下拉选择。arguments: `{"selector":"select#country","label":"中国"}` 或 `{"ref":"e4","value":"cn"}` 或 `{"selector":"select","index":2}`',
        "browser_ui": True,
        "ask_blocked": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_hover",
        "description": "在内嵌页悬停元素（mouseover/mouseenter + elementFromPoint 校验）",
        "parameters": _params(
            {
                "selector": {"type": "string"},
                "ref": {"type": "string"},
                "frame_selector": {"type": "string"},
                "tab": dict(_TAB_PROP),
            }
        ),
        "prompt": '`browser_hover` — 悬停。arguments: `{"selector":".menu-item"}` 或 `{"ref":"e2"}`',
        "browser_ui": True,
        "ask_blocked": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_navigate_history",
        "description": "内嵌浏览器历史导航：back|forward|reload",
        "parameters": _params(
            {
                "action": {
                    "type": "string",
                    "description": "back|forward|reload",
                    "enum": ["back", "forward", "reload"],
                },
                "timeout_ms": {"type": "integer"},
                "tab": dict(_TAB_PROP),
            },
            ["action"],
        ),
        "prompt": '`browser_navigate_history` — 后退/前进/刷新。arguments: `{"action":"back"}` 或 `{"action":"reload","timeout_ms":15000}`',
        "browser_ui": True,
        "ask_blocked": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_wait",
        "description": "等待内嵌页元素可见/隐藏，或页面文本出现",
        "parameters": _params(
            {
                "selector": {"type": "string"},
                "ref": {"type": "string"},
                "state": {
                    "type": "string",
                    "description": "visible（默认）| hidden | text",
                    "enum": ["visible", "hidden", "text"],
                },
                "text": {
                    "type": "string",
                    "description": "state=text 时要匹配的页面正文片段",
                },
                "timeout_ms": {"type": "integer"},
                "frame_selector": {"type": "string"},
                "tab": dict(_TAB_PROP),
            }
        ),
        "prompt": '`browser_wait` — 等待。arguments: `{"selector":"#ready","state":"visible","timeout_ms":10000}`（visible=存在+布局盒+非hidden+中心可命中；hidden|text 同前）',
        "browser_ui": True,
        "e2e_trace_action": True,
    },
    {
        "name": "browser_cookies_export",
        "description": "导出内嵌浏览器 Cookie（含 HttpOnly）到 output/browser/cookies_*.json",
        "parameters": _params(
            {
                "domain": {
                    "type": "string",
                    "description": "可选域名过滤；默认当前页 host",
                },
                "tab": dict(_TAB_PROP),
            }
        ),
        "prompt": '`browser_cookies_export` — 导出当前页 Cookie 到 `output/browser/cookies_*.json`（含 HttpOnly）。arguments: `{"domain":"example.com"}`',
        "browser_ui": True,
        "readonly_parallel": True,
        "e2e_trace_comment": True,
    },
    {
        "name": "browser_cookies_import",
        "description": "从 JSON 导入 Cookie 到内嵌浏览器，可选 reload",
        "parameters": _params(
            {
                "path": {"type": "string", "description": "cookies_*.json 路径"},
                "reload": {"type": "boolean", "description": "导入后是否刷新当前页"},
                "tab": dict(_TAB_PROP),
            }
        ),
        "prompt": '`browser_cookies_import` — 从 JSON 导入 Cookie，可选 reload。arguments: `{"path":"output/browser/cookies_x.json","reload":true}`',
        "browser_ui": True,
        "ask_blocked": True,
        "e2e_trace_comment": True,
    },
    {
        "name": "browser_eval",
        "description": "在内嵌页执行 JS 表达式，返回 JSON 可序列化结果（软拦截危险模式）",
        "parameters": _params(
            {
                "expression": {"type": "string"},
                "timeout_ms": {"type": "integer"},
                "max_chars": {"type": "integer"},
                "tab": dict(_TAB_PROP),
            },
            ["expression"],
        ),
        "prompt": '`browser_eval` — 执行返回 JSON 可序列化值的 JS 表达式（软拦截 fetch/eval 等）。arguments: `{"expression":"document.title"}`',
        "browser_ui": True,
        "ask_blocked": True,
        "e2e_trace_comment": True,
    },
    {
        "name": "e2e_run",
        "description": "用 Playwright 执行 E2E 脚本或项目内脚本文件",
        "parameters": _params(
            {
                "script": {"type": "string"},
                "path": {"type": "string"},
                "timeout_sec": {"type": "number"},
            }
        ),
        "prompt": '`e2e_run` — 用 Playwright 跑正式脚本（需已安装 playwright）。arguments: `{"script":"...","timeout_sec":120}` 或 `{"path":"output/e2e/smoke.py"}`；产物目录 `output/e2e`（`E2E_OUTPUT_DIR`）；脚本可用注入的 `e2e_shot(page, name)` 截图。',
        "ask_blocked": True,
    },
    {
        "name": "e2e_status",
        "description": "检查 Playwright 是否已安装可用",
        "parameters": _params(),
        "prompt": "`e2e_status` — 检查 Playwright 是否可用。",
        "readonly_parallel": True,
    },
    {
        "name": "e2e_from_trace",
        "description": "将 browser_* 步骤（或本会话近期轨迹）生成 Playwright 脚本到 output/e2e/generated_*.py",
        "parameters": _params(
            {
                "steps": {
                    "type": "array",
                    "description": "[{name, arguments}, ...]；省略时宿主可从时间线注入近期 browser_* 调用",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "arguments": {"type": "object"},
                        },
                    },
                },
            }
        ),
        "prompt": '`e2e_from_trace` — 将 browser_* 步骤生成可回归 Playwright 脚本到 `output/e2e/generated_*.py`。arguments: `{"steps":[{"name":"browser_navigate","arguments":{"url":"https://example.com"}}]}`；省略 steps 时宿主可从本会话时间线自动填充近期 browser_* 调用。',
        "ask_blocked": True,
    },
    {
        "name": "task",
        "description": "子任务 Agent（尚未启用）",
        "parameters": _params({"prompt": {"type": "string"}}, ["prompt"]),
        "prompt": None,
        "openai": False,
    },
]


def _specs_by_flag(flag: str) -> frozenset[str]:
    return frozenset(str(s["name"]) for s in TOOL_SPECS if s.get(flag))


TOOL_NAME_ALIASES: dict[str, str] = {
    str(s["name"]): str(s["alias_of"])
    for s in TOOL_SPECS
    if s.get("alias_of")
}

ASK_BLOCKED_TOOLS = _specs_by_flag("ask_blocked")
READONLY_PARALLEL_TOOLS = _specs_by_flag("readonly_parallel")
BROWSER_UI_TOOLS = _specs_by_flag("browser_ui")
BROWSER_TRACE_ACTION_TOOLS = _specs_by_flag("e2e_trace_action")
BROWSER_TRACE_COMMENT_TOOLS = _specs_by_flag("e2e_trace_comment")
IMPLEMENTED_TOOL_NAMES = frozenset(str(s["name"]) for s in TOOL_SPECS)


def _build_openai_tools() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for spec in TOOL_SPECS:
        if spec.get("openai", True) is False:
            continue
        if spec.get("alias_of"):
            continue
        out.append(
            {
                "type": "function",
                "function": {
                    "name": str(spec["name"]),
                    "description": str(spec.get("description") or ""),
                    "parameters": spec.get("parameters") or _params(),
                },
            }
        )
    return out


def _build_tools_system_extra() -> str:
    bullets: list[str] = []
    n = 0
    for spec in TOOL_SPECS:
        prompt = spec.get("prompt")
        if not prompt:
            continue
        n += 1
        bullets.append(f"{n}. {prompt}")
    tools_block = "\n".join(bullets)
    return f"""# Agent Tools（宿主执行）

你可以通过在回复末尾输出一个或多个 `<tool_call>` 块调用工具；宿主会执行并把结果回传。最终给用户的可见正文不要包含 `<tool_call>`。

可用工具：
{tools_block}

规则：
- 写文件必须落在项目根下；推荐 `output/` 目录。
- **定位内容**：先 `grep`，再 `read_file`（可用 offset/limit）；**局部修改优先 `search_replace`**；仅新建或大改用 `write_file`。
- **大 Markdown / 长用例表必须分片写入**：单次 `write_file` 的 `content` 建议 ≤6000 字。先写标题+表头+少量行并闭合 `</tool_call>`，再多次 `{{"append":true}}` 追加剩余行。**禁止**一次塞入整份大表（会导致 tool_call 被截断、文件未写入）。
- 改完 Python 后可用 `read_lints` 检查语法。
- **禁止**用 `type`/`cat`/`echo >`/`Get-Content`/`sed` 代替读写与替换工具。
- `shell` 工作目录固定为当前项目根；不要试图 `cd` 到项目根之外。
- **只读调研网页**：用 `web_search` + `fetch_url`。
- **需要登录态 / 交互 / 肉眼可见操作**：用 `browser_*`（右侧内嵌浏览器）；交互类与 `fetch_url` 不要混用同一流程目标。
- **浏览器输入/点击**：必须调用 `browser_type` / `browser_click` / `browser_fill` / `browser_press_key` / `browser_select_option` / `browser_scroll` / `browser_hover` / `browser_navigate_history`（可用 snapshot 的 `ref`）；**在收到工具返回且 `ok:true`（输入/填充还须校验 `value_after`/`value_matches`/`hit_ok`）之前，禁止声称已成功**。若 `ok:false`，如实报告 `error`、`value_after` 与 `hitTarget`/`overlays`，不要编造操作结果表。
- **多浏览器页签**：`tab` 可为索引（0 起）、标题（精确/包含）、或 `"new"`；省略则用当前活跃浏览器页签。浏览器最多 2 个页签——优先复用现有页签，`"new"` 在已满时会复用而非再开 Chromium。
- **iframe**：同域可用 `frame_selector`；跨域会返回「跨域 iframe 不可访问」。
- **正式回归 E2E**：先 `browser_*` 探索 → `e2e_from_trace` 固化 → `e2e_run`；产物写入 `output/e2e/`。
- 联网工具已由宿主内置；失败时如实说明，禁止让用户去「启用联网搜索插件」。
- **执行 Approved Plan 时**：用 `todo_write` 跟踪进度；最多一个 `in_progress`。宿主会拒绝无证据的 `done`（执行类须先有成功 `case_run`/`case_run_suite`/`e2e_run`；写盘类须先有成功写盘）。收到拒绝后先跑真实工具再 `todo_write`。
- **勿调用 `task`**：子任务 Agent 尚未启用。
- **必须**输出完整闭合的 `</tool_call>`。
- `write_workbook` 单次 rows 建议不超过 40 行。
- 写成功后用反引号写出宿主返回的绝对路径；禁止未收到成功结果前声称已生成。
- 一轮可多个 tool_call；最终正文：最多 1 句过程说明 → 空行 → `##` 结果标题 → 列表/表格。

格式示例：
<tool_call>
{{"name":"search_replace","arguments":{{"path":"output/a.md","old_string":"旧句","new_string":"新句"}}}}
</tool_call>
"""


AGENT_OPENAI_TOOLS: list[dict[str, Any]] = _build_openai_tools()
AGENT_TOOLS_SYSTEM_EXTRA = _build_tools_system_extra()



def tool_calls_from_openai_message(message: Any) -> list[dict[str, Any]]:
    """从 OpenAI/DeepSeek 原生 message 提取 tool_calls，形状同 parse_tool_calls。"""
    if message is None:
        return []
    raw_calls = getattr(message, "tool_calls", None)
    if raw_calls is None and isinstance(message, dict):
        raw_calls = message.get("tool_calls")
    if not raw_calls:
        return []

    out: list[dict[str, Any]] = []
    for item in raw_calls:
        fn = getattr(item, "function", None)
        if fn is None and isinstance(item, dict):
            fn = item.get("function")
        if fn is None:
            continue
        name = ""
        args_raw = ""
        if isinstance(fn, dict):
            name = str(fn.get("name") or "").strip()
            args_raw = str(fn.get("arguments") or "")
        else:
            name = str(getattr(fn, "name", "") or "").strip()
            args_raw = str(getattr(fn, "arguments", "") or "")
        if not name:
            continue
        args: dict[str, Any] = {}
        if args_raw.strip():
            try:
                parsed = json.loads(args_raw)
                if isinstance(parsed, dict):
                    args = parsed
            except json.JSONDecodeError:
                args = {}
        out.append({"name": name, "arguments": args})
    return out


def has_incomplete_tool_call(text: str) -> bool:
    """存在未闭合的 <tool_call>（常见于超长 JSON 被截断）。"""
    body = str(text or "")
    opens = len(TOOL_CALL_OPEN_RE.findall(body))
    closes = len(TOOL_CALL_CLOSE_RE.findall(body))
    return opens > closes


def strip_incomplete_tool_call_tail(text: str) -> str:
    """去掉最后一个未闭合的 <tool_call> 及其后内容，便于展示。"""
    body = str(text or "")
    if not has_incomplete_tool_call(body):
        return body.strip()
    matches = list(TOOL_CALL_OPEN_RE.finditer(body))
    if not matches:
        return body.strip()
    return body[: matches[-1].start()].rstrip()


def parse_tool_calls(text: str) -> list[dict[str, Any]]:
    """从助手文本解析 tool_call 列表。"""
    out: list[dict[str, Any]] = []
    for match in TOOL_CALL_RE.finditer(str(text or "")):
        raw = match.group(1).strip()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict):
            continue
        name = str(data.get("name") or "").strip()
        if not name:
            continue
        args = data.get("arguments")
        if args is None:
            args = data.get("args")
        if not isinstance(args, dict):
            args = {}
        out.append({"name": name, "arguments": args})
    return out


def count_raw_tool_call_blocks(text: str) -> int:
    """完整开闭的 <tool_call> 块数量（不论 JSON 是否可解析）。"""
    return len(list(TOOL_CALL_RE.finditer(str(text or ""))))


def has_unexecutable_tool_call_markup(text: str) -> bool:
    """有 tool_call 标记但解析不出可执行调用（非法 JSON / 空块等）。

    典型症状：回合看似「说完就停」、气泡只剩一句「现在执行」，
    因为非法 JSON 块被 strip 掉却从未进工具环。
    """
    body = str(text or "")
    if has_incomplete_tool_call(body):
        return False
    if parse_tool_calls(body):
        return False
    if count_raw_tool_call_blocks(body) > 0:
        return True
    return bool(TOOL_CALL_OPEN_RE.search(body))


def strip_tool_calls(text: str) -> str:
    """去掉完整 tool_call 块，并去掉未闭合尾巴。"""
    cleaned = TOOL_CALL_RE.sub("", str(text or ""))
    cleaned = strip_incomplete_tool_call_tail(cleaned)
    return cleaned.strip()


def visible_assistant_text(text: str) -> str:
    """用户可见正文：剥离 tool_call，绝不把原始 JSON/表格回退进气泡。"""
    return strip_tool_calls(text)


def format_truncated_tool_call_feedback() -> str:
    return (
        "【系统】上一轮 `<tool_call>` 未正确闭合（内容很可能被截断），**完整写入未完成**。"
        "请分片重试：`write_file` 单次 content 建议 ≤6000 字；"
        "已有部分内容时用 `{\"append\":true}` 追加剩余 Markdown/表格行；"
        f"`write_workbook` 单次 rows 建议 ≤{MAX_RECOMMENDED_SHEET_ROWS}（含表头）。"
        "必须输出完整的 `</tool_call>`。"
        "在收到工具成功结果前，不要声称文件已生成。"
    )


def format_malformed_tool_call_feedback() -> str:
    return (
        "【系统】上一轮出现了 `<tool_call>`，但内部 JSON **无法解析**（常见：单元格未转义双引号、"
        "内容过长被截断却仍写了闭合标签、或 JSON 残缺），**工具未执行**。"
        "请重新输出合法 JSON 的完整 `tool_call`；"
        f"`write_workbook` 单次 rows ≤{MAX_RECOMMENDED_SHEET_ROWS}（含表头）；"
        "单元格字符串内的双引号必须写成 `\\\"`。"
        "在收到工具成功结果前，不要声称文件已生成。"
    )


def format_salvaged_write_feedback(path: str, *, chars: int) -> str:
    return (
        f"【系统】检测到上一轮 `write_file` 因过长被截断；宿主已**抢救写入部分内容**"
        f"（约 {chars} 字）到 `{path}`（待审阅暂存）。"
        "请继续用 `write_file` 且 `append:true`，每次追加剩余行（建议 ≤6000 字），"
        "并确保每次都有完整 `</tool_call>`。不要从头整文件重写已抢救部分。"
    )


_COMPLETE_JSON_STRING_ROW_RE = re.compile(
    r'\[\s*"(?:\\.|[^"\\])*"\s*(?:,\s*"(?:\\.|[^"\\])*"\s*)*\]'
)


def salvage_truncated_write_workbook(text: str) -> dict[str, Any] | None:
    """从截断/残缺的 write_workbook tool_call 抢救已完整闭合的 rows。"""
    body = str(text or "")
    opens = list(TOOL_CALL_OPEN_RE.finditer(body))
    raw = body[opens[-1].end() :] if opens else body
    if not re.search(r'"name"\s*:\s*"write_workbook"', raw, re.IGNORECASE):
        if not re.search(r'"name"\s*:\s*"write_workbook"', body, re.IGNORECASE):
            return None
        raw = body
    path_m = re.search(r'"path"\s*:\s*"((?:\\.|[^"\\])*)"', raw)
    if not path_m:
        return None
    try:
        path = json.loads(f'"{path_m.group(1)}"')
    except json.JSONDecodeError:
        path = path_m.group(1).replace("\\/", "/")
    path = str(path or "").strip()
    if not path:
        return None
    sheet_name = "Sheet1"
    sheets_m = re.search(r'"sheets"\s*:', raw)
    if sheets_m:
        name_m = re.search(
            r'"name"\s*:\s*"((?:\\.|[^"\\])*)"',
            raw[sheets_m.end() :],
        )
        if name_m:
            try:
                sheet_name = str(json.loads(f'"{name_m.group(1)}"') or sheet_name)
            except json.JSONDecodeError:
                sheet_name = name_m.group(1) or sheet_name
    rows: list[list[Any]] = []
    for m in _COMPLETE_JSON_STRING_ROW_RE.finditer(raw):
        try:
            row = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        if isinstance(row, list) and len(row) >= 2:
            rows.append([str(c) if c is not None else "" for c in row])
    if len(rows) < 2:
        return None
    rows = rows[:MAX_RECOMMENDED_SHEET_ROWS]
    return {
        "name": "write_workbook",
        "arguments": {
            "path": path,
            "sheets": [{"name": str(sheet_name)[:31] or "Sheet1", "rows": rows}],
            "overwrite": True,
        },
        "salvaged": True,
        "rows": len(rows),
    }


def format_salvaged_workbook_feedback(path: str, *, rows: int) -> str:
    return (
        f"【系统】检测到上一轮 `write_workbook` 因过长/超时被截断；宿主已**抢救写入**"
        f"约 {rows} 行（含表头）到 `{path}`。"
        f"请用更小分片继续：每次 rows ≤{MAX_RECOMMENDED_SHEET_ROWS}，"
        "或改写剩余行到新文件（如 `*_part2.xlsx`）。"
        "在工具成功前不要声称已写完全部用例。"
    )


def is_retryable_stream_error(message: str) -> bool:
    """流式读超时等可自动续写的错误。"""
    text = str(message or "").lower()
    keys = (
        "timed out",
        "timeout",
        "read operation",
        "connection reset",
        "temporarily unavailable",
        "remote protocol",
        "server disconnected",
    )
    return any(k in text for k in keys)


_JSON_STR_ESCAPE = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
}


def _looks_complete_salvage_line(line: str) -> bool:
    """粗判截断抢救时末行是否已完整（表行以 | 收尾等）。"""
    stripped = str(line or "").rstrip("\r").strip()
    if not stripped:
        return True
    if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2:
        return True
    if stripped.startswith("#"):
        return True
    if stripped.endswith(
        (".", "。", ":", "：", ")", "）", "]", "】", "`", "*", "-", "—")
    ):
        return True
    return len(stripped) >= 80


def _decode_json_string_prefix(raw: str, start: int) -> str:
    """从 JSON 字符串内容起点解码，直到闭合引号或截断处。"""
    out: list[str] = []
    i = start
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == '"':
            break
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in _JSON_STR_ESCAPE:
                out.append(_JSON_STR_ESCAPE[nxt])
                i += 2
                continue
            if nxt == "u" and i + 5 < n:
                hex_part = raw[i + 2 : i + 6]
                try:
                    out.append(chr(int(hex_part, 16)))
                    i += 6
                    continue
                except ValueError:
                    break
            break
        out.append(ch)
        i += 1
    return "".join(out)


def salvage_truncated_write_file(text: str) -> dict[str, Any] | None:
    """从末尾未闭合的 <tool_call> 抢救 write_file（path + 部分 content）。"""
    body = str(text or "")
    if not has_incomplete_tool_call(body):
        return None
    opens = list(TOOL_CALL_OPEN_RE.finditer(body))
    if not opens:
        return None
    raw = body[opens[-1].end() :]
    name_m = re.search(
        r'"name"\s*:\s*"(write_file)"',
        raw,
        re.IGNORECASE,
    )
    if not name_m:
        return None
    path_m = re.search(r'"path"\s*:\s*"((?:\\.|[^"\\])*)"', raw)
    if not path_m:
        return None
    try:
        path = json.loads(f'"{path_m.group(1)}"')
    except json.JSONDecodeError:
        path = path_m.group(1).replace("\\/", "/")
    path = str(path or "").strip()
    if not path:
        return None
    content_m = re.search(r'"(?:content|text)"\s*:\s*"', raw)
    if not content_m:
        return None
    content = _decode_json_string_prefix(raw, content_m.end())
    # 截断常落在半行：无尾换行且末行不像完整行时丢弃末行
    if content and not content.endswith("\n") and "\n" in content:
        head, last = content.rsplit("\n", 1)
        if not _looks_complete_salvage_line(last):
            content = head + "\n"
        else:
            content = content + "\n"
    if len(content.strip()) < 40:
        return None
    return {
        "name": "write_file",
        "arguments": {
            "path": path,
            "content": content,
            "overwrite": True,
            "append": False,
        },
        "salvaged": True,
        "chars": len(content),
    }


def _path_key(path: Path | str) -> str:
    try:
        return str(Path(path).resolve()).casefold()
    except OSError:
        return str(path).replace("/", "\\").casefold()


def _path_has_staged_overlay(abs_path: Path, project_root: Path | str | None) -> bool:
    base = normalize_root(project_root) if project_root else None
    if base is None:
        return False
    try:
        rel = abs_path.resolve().relative_to(base.resolve())
    except (ValueError, OSError):
        return False
    return get_staged_overlay_text(base, rel.as_posix()) is not None


def claimed_missing_paths(
    text: str,
    *,
    project_root: Path | str | None = None,
    known_paths: list[str] | None = None,
) -> list[str]:
    """从正文提取看起来像本机路径、但磁盘与暂存均不存在的文件。"""
    body = str(text or "")
    found: list[str] = []
    known = {_path_key(p) for p in (known_paths or []) if str(p or "").strip()}
    patterns = [
        re.compile(r"`([^`\n]+\.(?:xlsx|xlsm|docx|md|csv|json|txt))`", re.I),
        re.compile(
            r"([A-Za-z]:\\[^\s`\"'<>|]+\.(?:xlsx|xlsm|docx|md|csv|json|txt))",
            re.I,
        ),
    ]
    seen: set[str] = set()
    for cre in patterns:
        for m in cre.finditer(body):
            raw = str(m.group(1) or "").strip().strip("`\"'")
            if not raw or raw in seen:
                continue
            seen.add(raw)
            try:
                p = Path(raw)
                if not p.is_absolute():
                    continue
                if p.is_file():
                    continue
                if _path_key(p) in known:
                    continue
                if _path_has_staged_overlay(p, project_root):
                    continue
                found.append(raw)
            except OSError:
                continue
    return found


def warn_missing_artifacts(
    text: str,
    *,
    project_root: Path | str | None = None,
    known_paths: list[str] | None = None,
) -> str:
    """若正文声称的路径既未落盘也无待审阅暂存，返回警示文案。"""
    missing = claimed_missing_paths(
        text, project_root=project_root, known_paths=known_paths
    )
    if not missing:
        return ""
    lines = "\n".join(f"- `{p}`" for p in missing[:8])
    return (
        "\n\n---\n"
        "⚠️ **文件未落盘**：正文提到的下列路径在磁盘上不存在"
        "（常见原因：`<tool_call>` 被截断未执行，或模型臆造了路径）。"
        "请分片重试：`write_file` 用 `append:true` 续写；"
        f"`write_workbook` 单次 rows ≤{MAX_RECOMMENDED_SHEET_ROWS}。\n"
        f"{lines}"
    )


_MODEL_TOOL_RESULT_LIMIT = 12_000
_MODEL_FIELD_LIMITS = {
    "stdout": 2_000,
    "stderr": 1_500,
    "text": 2_500,
    "content": 2_000,
}
_BASE64_LIKE_RE = re.compile(
    r"^(?:data:[^;]+;base64,)?[A-Za-z0-9+/=\s]{400,}$",
    re.DOTALL,
)


def _truncate_model_field(value: Any, *, limit: int) -> Any:
    if not isinstance(value, str):
        return value
    if len(value) > 200 and (
        value.startswith("data:image")
        or (len(value) > 800 and _BASE64_LIKE_RE.match(value[:1200] or ""))
    ):
        return f"[omitted binary/base64 · {len(value)} chars]"
    if len(value) <= limit:
        return value
    return value[:limit].rstrip() + "…（已截断）"


def _slim_tool_result_for_model(result: dict[str, Any]) -> dict[str, Any]:
    """截断回灌模型的工具结果：去掉 staged 全文 / 巨大 stdout / base64。"""
    out: dict[str, Any] = {}
    for key, value in result.items():
        if key == "meta" and isinstance(value, dict):
            meta = {
                k: v
                for k, v in value.items()
                if k not in {"prev_text", "new_text"}
            }
            # 保留路径/stage 标识即可
            for heavy in ("content", "stdout", "stderr", "text"):
                if heavy in meta and isinstance(meta[heavy], str):
                    meta[heavy] = _truncate_model_field(
                        meta[heavy], limit=_MODEL_FIELD_LIMITS.get(heavy, 800)
                    )
            out["meta"] = meta
            continue
        if key in _MODEL_FIELD_LIMITS:
            out[key] = _truncate_model_field(
                value, limit=_MODEL_FIELD_LIMITS[key]
            )
            continue
        if key in {"cookies"} and isinstance(value, list):
            out[key] = f"[omitted {len(value)} cookies]"
            continue
        if isinstance(value, str):
            out[key] = _truncate_model_field(value, limit=2_500)
        else:
            out[key] = value
    return out


def format_tool_results_for_model(results: list[dict[str, Any]]) -> str:
    """回灌给下一轮模型的工具结果（已截断，避免撑爆上下文）。"""
    slim = [
        _slim_tool_result_for_model(r) if isinstance(r, dict) else r
        for r in (results or [])
    ]
    payload = json.dumps(slim, ensure_ascii=False, indent=2)
    if len(payload) > _MODEL_TOOL_RESULT_LIMIT:
        payload = payload[:_MODEL_TOOL_RESULT_LIMIT].rstrip() + "\n…（已截断）"
    return (
        "【工具执行结果】请根据下列 JSON 继续："
        "若仍需写文件请再输出 tool_call；否则给出面向用户的最终 Markdown 回复"
        "（最多 1 句过程说明 + 空行 + `##` 结果标题；写成功时请在正文用反引号给出绝对路径）。\n"
        f"```json\n{payload}\n```"
    )


def _truncate_stream(text: str, *, limit: int = SHELL_STREAM_LIMIT) -> tuple[str, bool]:
    body = str(text or "")
    if len(body) <= limit:
        return body, False
    return body[:limit].rstrip() + "\n…（已截断）", True


def _shell_command_blocked(command: str) -> str | None:
    """明显危险命令黑名单；命中则返回错误文案。"""
    cmd = str(command or "").strip()
    if not cmd:
        return "缺少 command"
    if SHELL_DANGEROUS_RE.search(cmd):
        return "命令被安全策略拒绝（疑似破坏性操作）"
    return None


def shell_needs_confirm(command: str) -> bool:
    """是否建议弹轻确认（软危险模式）。"""
    cmd = str(command or "").strip()
    if not cmd:
        return False
    return bool(SHELL_CONFIRM_RE.search(cmd))


_SHELL_LOCK = threading.Lock()
_SHELL_PROCS: list[subprocess.Popen] = []
_SHELL_KILL_REQUESTED = threading.Event()


def request_shell_kill() -> None:
    """请求终止当前 shell（对话 Stop / 终端 Stop）。"""
    _SHELL_KILL_REQUESTED.set()
    kill_active_shells()


def clear_shell_kill_request() -> None:
    _SHELL_KILL_REQUESTED.clear()


def kill_active_shells() -> int:
    """强制结束登记中的 shell 子进程。返回尝试终止的数量。"""
    with _SHELL_LOCK:
        procs = list(_SHELL_PROCS)
    killed = 0
    for proc in procs:
        if _terminate_shell_proc(proc):
            killed += 1
    return killed


def _register_shell_proc(proc: subprocess.Popen) -> None:
    with _SHELL_LOCK:
        _SHELL_PROCS.append(proc)


def _unregister_shell_proc(proc: subprocess.Popen) -> None:
    with _SHELL_LOCK:
        if proc in _SHELL_PROCS:
            _SHELL_PROCS.remove(proc)


def _terminate_shell_proc(proc: subprocess.Popen) -> bool:
    if proc.poll() is not None:
        return False
    try:
        if os.name == "nt":
            # Windows：杀进程树，避免 shell=True 留下子进程
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
        else:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
        return True
    except OSError:
        try:
            proc.kill()
            return True
        except OSError:
            return False


def _run_shell(
    command: str,
    *,
    project_root: str | Path,
    timeout_sec: float,
    on_output: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    """在项目根用 Popen 执行命令；支持 Stop 杀进程与可选实时输出回调。"""
    root = normalize_root(project_root)
    cmd = str(command or "").strip()
    blocked = _shell_command_blocked(cmd)
    if blocked:
        return {
            "ok": False,
            "tool": "shell",
            "error": blocked,
            "command": cmd,
            "cwd": str(root) if root else "",
            "exit_code": None,
            "stdout": "",
            "stderr": "",
        }
    if root is None:
        return {
            "ok": False,
            "tool": "shell",
            "error": "未选择项目文件夹，无法使用项目工具",
            "command": cmd,
            "cwd": "",
            "exit_code": None,
            "stdout": "",
            "stderr": "",
        }

    timeout = max(1.0, min(float(timeout_sec), float(SHELL_MAX_TIMEOUT_SEC)))
    cwd = str(root)
    clear_shell_kill_request()
    try:
        proc = subprocess.Popen(
            cmd,
            shell=True,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except OSError as exc:
        return {
            "ok": False,
            "tool": "shell",
            "error": f"无法启动进程：{exc}",
            "command": cmd,
            "cwd": cwd,
            "exit_code": None,
            "stdout": "",
            "stderr": "",
        }

    _register_shell_proc(proc)
    stdout_chunks: list[str] = []
    stderr_chunks: list[str] = []
    timed_out = False
    killed = False
    deadline = time.monotonic() + timeout

    def _reader(stream, bucket: list[str], kind: str) -> None:
        try:
            while True:
                line = stream.readline()
                if line == "":
                    break
                bucket.append(line)
                if on_output is not None:
                    try:
                        if kind == "stdout":
                            on_output(line, "")
                        else:
                            on_output("", line)
                    except Exception:
                        pass
        except OSError:
            pass

    t_out = threading.Thread(
        target=_reader, args=(proc.stdout, stdout_chunks, "stdout"), daemon=True
    )
    t_err = threading.Thread(
        target=_reader, args=(proc.stderr, stderr_chunks, "stderr"), daemon=True
    )
    t_out.start()
    t_err.start()

    try:
        while True:
            if _SHELL_KILL_REQUESTED.is_set():
                _terminate_shell_proc(proc)
                killed = True
                break
            if time.monotonic() >= deadline:
                _terminate_shell_proc(proc)
                timed_out = True
                break
            if proc.poll() is not None:
                break
            time.sleep(0.05)
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            _terminate_shell_proc(proc)
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        t_out.join(timeout=1)
        t_err.join(timeout=1)
    finally:
        _unregister_shell_proc(proc)
        clear_shell_kill_request()

    stdout, out_cut = _truncate_stream("".join(stdout_chunks))
    stderr, err_cut = _truncate_stream("".join(stderr_chunks))
    code = proc.returncode
    if timed_out:
        return {
            "ok": False,
            "tool": "shell",
            "error": f"命令超时（>{int(timeout)}s）",
            "command": cmd,
            "cwd": cwd,
            "exit_code": code,
            "stdout": stdout,
            "stderr": stderr,
            "meta": {
                "timeout_sec": timeout,
                "truncated": out_cut or err_cut,
                "killed": True,
            },
        }
    if killed:
        return {
            "ok": False,
            "tool": "shell",
            "error": "命令已被用户停止",
            "command": cmd,
            "cwd": cwd,
            "exit_code": code if code is not None else -1,
            "stdout": stdout,
            "stderr": stderr,
            "text": "命令已被用户停止",
            "meta": {
                "timeout_sec": timeout,
                "truncated": out_cut or err_cut,
                "killed": True,
            },
        }
    if code is None:
        code = -1
    code = int(code)
    ok = code == 0
    text_parts: list[str] = []
    if stdout.strip():
        text_parts.append(stdout)
    if stderr.strip():
        text_parts.append(stderr if not stdout.strip() else f"[stderr]\n{stderr}")
    return {
        "ok": ok,
        "tool": "shell",
        "command": cmd,
        "cwd": cwd,
        "exit_code": code,
        "stdout": stdout,
        "stderr": stderr,
        "text": "\n".join(text_parts).strip()
        or (f"退出码 {code}" if ok else f"失败 · exit {code}"),
        "error": None if ok else f"失败 · exit {code}",
        "meta": {
            "timeout_sec": timeout,
            "truncated": out_cut or err_cut,
        },
    }


def execute_tool(
    name: str,
    arguments: dict[str, Any] | None,
    *,
    project_root: str | None,
    ask_mode: bool = False,
    shell_on_output: Callable[[str, str], None] | None = None,
    browser_runner: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    browser_trace: Callable[[], list[dict[str, Any]]] | list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """执行单个工具，返回统一结果字典。"""
    tool = str(name or "").strip()
    args = arguments if isinstance(arguments, dict) else {}
    # 旧别名（如 glob → list_files）
    if tool in TOOL_NAME_ALIASES:
        tool = TOOL_NAME_ALIASES[tool]
    if ask_mode and tool in ASK_BLOCKED_TOOLS:
        return {
            "ok": False,
            "tool": tool,
            "error": f"Ask 模式禁止调用 `{tool}`（只读）。请切换到 Agent 模式后再修改。",
        }
    root = normalize_root(project_root)
    project_tools = {
        "list_files",
        "grep",
        "read_file",
        "write_file",
        "write_workbook",
        "search_replace",
        "delete_file",
        "move_file",
        "copy_file",
        "shell",
        "read_lints",
        "e2e_run",
        "e2e_from_trace",
    }
    if tool in project_tools and root is None and tool not in {"web_search", "fetch_url"}:
        if tool in {"e2e_run", "e2e_from_trace"}:
            return {
                "ok": False,
                "tool": tool,
                "error": "未绑定项目根，无法运行/生成 E2E",
            }
        # keep existing behavior for others below
        pass
    if root is None and tool in project_tools:
        return {
            "ok": False,
            "tool": tool,
            "error": "未选择项目文件夹，无法使用项目工具",
        }

    if tool == "list_files":
        pattern = str(args.get("pattern") or args.get("glob") or "**/*").strip() or "**/*"
        try:
            limit = int(args.get("limit") or 100)
        except (TypeError, ValueError):
            limit = 100
        files = list_files(root, pattern=pattern, max_files=max(1, min(limit, 500)))
        return {
            "ok": True,
            "tool": tool,
            "meta": {"count": len(files), "pattern": pattern},
            "text": "\n".join(files) if files else "（无匹配文件）",
        }

    if tool == "grep":
        pattern = str(args.get("pattern") or args.get("query") or "").strip()
        glob = args.get("glob") or args.get("include")
        path = args.get("path") or args.get("dir")
        case_insensitive = bool(
            args.get("case_insensitive")
            or args.get("ignore_case")
            or args.get("i")
        )
        try:
            max_matches = int(args.get("max_matches") or args.get("limit") or 50)
        except (TypeError, ValueError):
            max_matches = 50
        matches, err = grep_project(
            root,
            pattern,
            glob=str(glob) if glob else None,
            path=str(path) if path else None,
            case_insensitive=case_insensitive,
            max_matches=max_matches,
        )
        if err:
            return {"ok": False, "tool": tool, "error": err}
        lines = [f"{m['path']}:{m['line']}: {m['text']}" for m in matches]
        return {
            "ok": True,
            "tool": tool,
            "matches": matches,
            "meta": {"count": len(matches), "pattern": pattern},
            "text": "\n".join(lines) if lines else "（无匹配）",
        }

    if tool == "read_file":
        path = str(args.get("path") or args.get("rel") or "").strip()
        if not path:
            return {"ok": False, "tool": tool, "error": "缺少 path"}
        offset = args.get("offset")
        limit = args.get("limit")
        try:
            offset_i = int(offset) if offset is not None else None
        except (TypeError, ValueError):
            offset_i = None
        try:
            limit_i = int(limit) if limit is not None else None
        except (TypeError, ValueError):
            limit_i = None
        result = read_project_file(
            root, path, offset=offset_i, limit=limit_i
        )
        if not result.ok:
            return {
                "ok": False,
                "tool": tool,
                "error": result.error or "读取失败",
                "path": result.rel_path,
            }
        return {
            "ok": True,
            "tool": tool,
            "path": str((root / result.rel_path).resolve())
            if not Path(result.rel_path).is_absolute()
            else result.rel_path,
            "text": result.text,
            "meta": {
                "rel_path": result.rel_path,
                "truncated": result.truncated,
                "kind": result.kind,
                "total_lines": result.total_lines,
                "offset": result.offset,
                "limit": result.limit,
            },
        }

    if tool == "search_replace":
        path = str(args.get("path") or args.get("rel") or "").strip()
        if not path:
            return {"ok": False, "tool": tool, "error": "缺少 path"}
        old_string = args.get("old_string")
        if old_string is None:
            old_string = args.get("old")
        new_string = args.get("new_string")
        if new_string is None:
            new_string = args.get("new")
        replace_all = bool(args.get("replace_all", False))
        abs_path, err, meta = search_replace_project(
            root,
            path,
            str(old_string if old_string is not None else ""),
            str(new_string if new_string is not None else ""),
            replace_all=replace_all,
        )
        if abs_path is None:
            return {"ok": False, "tool": tool, "error": err or "替换失败", "path": path}
        return {
            "ok": True,
            "tool": tool,
            "path": abs_path,
            "text": f"已暂存替换 {meta.get('replacements', 0)} 处 · 待接受 · {abs_path}",
            "meta": meta,
        }

    if tool == "write_file":
        path = str(args.get("path") or "").strip()
        if not path:
            path = f"{DEFAULT_OUTPUT_DIR}/note.md"
        content = args.get("content")
        if content is None:
            content = args.get("text")
        overwrite = bool(args.get("overwrite", True))
        append = bool(args.get("append", False))
        new_text = str(content if content is not None else "")
        abs_path, err, meta = stage_project_text(
            root,
            path,
            new_text,
            overwrite=overwrite,
            append=append,
        )
        if abs_path is None:
            return {"ok": False, "tool": tool, "error": err or "写入失败", "path": path}
        verb = "已暂存追加" if append else "已暂存写入"
        return {
            "ok": True,
            "tool": tool,
            "path": abs_path,
            "text": f"{verb} · 待接受 · {abs_path}",
            "meta": meta,
        }

    if tool == "write_workbook":
        path = str(args.get("path") or "").strip()
        if not path:
            path = f"{DEFAULT_OUTPUT_DIR}/workbook.xlsx"
        sheets = args.get("sheets")
        if not isinstance(sheets, list):
            return {"ok": False, "tool": tool, "error": "缺少 sheets 数组"}
        overwrite = bool(args.get("overwrite", True))
        row_count = 0
        for sh in sheets:
            if isinstance(sh, dict) and isinstance(sh.get("rows"), list):
                row_count += len(sh.get("rows") or [])
        abs_path, err = write_project_workbook(
            root, path, sheets, overwrite=overwrite
        )
        if abs_path is None:
            return {"ok": False, "tool": tool, "error": err or "写入失败", "path": path}
        return {
            "ok": True,
            "tool": tool,
            "path": abs_path,
            "text": f"已生成表格 {abs_path}",
            "meta": {"sheets": len(sheets)},
        }

    if tool == "delete_file":
        path = str(args.get("path") or args.get("rel") or "").strip()
        if not path:
            return {"ok": False, "tool": tool, "error": "缺少 path"}
        abs_path, err = delete_project_file(root, path)
        if abs_path is None:
            return {"ok": False, "tool": tool, "error": err or "删除失败", "path": path}
        return {
            "ok": True,
            "tool": tool,
            "path": abs_path,
            "text": f"已删除 {abs_path}",
        }

    if tool == "move_file":
        src = str(args.get("src") or args.get("from") or args.get("path") or "").strip()
        dest = str(args.get("dest") or args.get("to") or "").strip()
        if not src or not dest:
            return {"ok": False, "tool": tool, "error": "需要 src 与 dest"}
        abs_path, err = move_project_file(root, src, dest)
        if abs_path is None:
            return {"ok": False, "tool": tool, "error": err or "移动失败"}
        return {
            "ok": True,
            "tool": tool,
            "path": abs_path,
            "text": f"已移动到 {abs_path}",
        }

    if tool == "copy_file":
        src = str(args.get("src") or args.get("from") or args.get("path") or "").strip()
        dest = str(args.get("dest") or args.get("to") or "").strip()
        if not src or not dest:
            return {"ok": False, "tool": tool, "error": "需要 src 与 dest"}
        abs_path, err = copy_project_file(root, src, dest)
        if abs_path is None:
            return {"ok": False, "tool": tool, "error": err or "复制失败"}
        return {
            "ok": True,
            "tool": tool,
            "path": abs_path,
            "text": f"已复制到 {abs_path}",
        }

    if tool == "shell":
        command = str(args.get("command") or args.get("cmd") or "").strip()
        raw_timeout = args.get("timeout_sec", args.get("timeout", SHELL_DEFAULT_TIMEOUT_SEC))
        try:
            timeout_sec = float(raw_timeout)
        except (TypeError, ValueError):
            timeout_sec = float(SHELL_DEFAULT_TIMEOUT_SEC)
        return _run_shell(
            command,
            project_root=root,
            timeout_sec=timeout_sec,
            on_output=shell_on_output,
        )

    if tool == "fetch_url":
        url = str(args.get("url") or args.get("href") or "").strip()
        max_chars = args.get("max_chars", args.get("limit", FETCH_DEFAULT_MAX_CHARS))
        return fetch_url(url, max_chars=max_chars)

    if tool == "web_search":
        query = str(args.get("query") or args.get("q") or "").strip()
        max_results = args.get(
            "max_results", args.get("limit", WEB_SEARCH_DEFAULT_RESULTS)
        )
        return web_search(query, max_results=max_results)

    if tool in BROWSER_UI_TOOLS:
        if browser_runner is None:
            return {
                "ok": False,
                "tool": tool,
                "error": "浏览器宿主未接线（请在测试管理工作区使用）",
            }
        try:
            result = browser_runner(tool, args)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "tool": tool, "error": f"浏览器动作失败：{exc}"}
        if not isinstance(result, dict):
            return {"ok": False, "tool": tool, "error": "浏览器宿主返回异常"}
        out = dict(result)
        out.setdefault("tool", tool)
        return out

    if tool == "e2e_status":
        from components.test_mgmt.test_mgmt_playwright import playwright_status

        return playwright_status()

    if tool == "e2e_run":
        from components.test_mgmt.test_mgmt_playwright import run_playwright_e2e

        return run_playwright_e2e(args, project_root=root)

    if tool == "e2e_from_trace":
        from components.test_mgmt.test_mgmt_e2e_trace import e2e_from_trace as _e2e_from_trace

        return _e2e_from_trace(args, project_root=root, browser_trace=browser_trace)

    if tool.startswith("mcp__"):
        from components.test_mgmt.test_mgmt_mcp_registry import execute_mcp_tool

        return execute_mcp_tool(tool, args)

    if tool == "todo_write":
        # 实际合并由 ChatController.apply_todo_write；此处避免 registry 幽灵工具。
        return {
            "ok": False,
            "tool": tool,
            "error": "todo_write 须由宿主会话在 plan 执行期应用",
        }

    if tool == "task":
        prompt = str(args.get("prompt") or args.get("task") or "").strip()
        if not prompt:
            return {"ok": False, "tool": tool, "error": "缺少 prompt"}
        return {
            "ok": False,
            "tool": tool,
            "error": "子任务 Agent 尚未启用，请勿调用 task；请在当前对话内直接使用其它工具完成任务",
            "text": "",
            "meta": {"prompt": prompt[:500], "unimplemented": True},
        }

    if tool == "read_lints":
        return _run_read_lints(args, project_root=root)

    return {"ok": False, "tool": tool or "unknown", "error": f"未知工具: {tool}"}


def _run_read_lints(
    args: dict[str, Any],
    *,
    project_root: Path | None,
) -> dict[str, Any]:
    """对指定 .py 跑 py_compile 诊断。"""
    import py_compile
    import traceback

    raw_paths: list[str] = []
    if isinstance(args.get("paths"), list):
        raw_paths.extend(str(p).strip() for p in args["paths"] if str(p).strip())
    single = str(args.get("path") or args.get("rel") or "").strip()
    if single:
        raw_paths.append(single)
    if not raw_paths:
        return {"ok": False, "tool": "read_lints", "error": "缺少 path/paths"}
    if project_root is None:
        return {
            "ok": False,
            "tool": "read_lints",
            "error": "未选择项目文件夹，无法使用项目工具",
        }

    diagnostics: list[dict[str, Any]] = []
    checked = 0
    for raw in raw_paths[:40]:
        target = resolve_under_root(project_root, raw)
        if target is None:
            diagnostics.append(
                {
                    "path": raw,
                    "severity": "error",
                    "message": "路径非法或越出项目根",
                    "line": 0,
                }
            )
            continue
        if not target.is_file():
            diagnostics.append(
                {
                    "path": raw,
                    "severity": "error",
                    "message": "文件不存在",
                    "line": 0,
                }
            )
            continue
        if target.suffix.lower() != ".py":
            diagnostics.append(
                {
                    "path": _rel_or_name(project_root, target),
                    "severity": "info",
                    "message": "跳过非 Python 文件（当前仅支持 .py）",
                    "line": 0,
                }
            )
            continue
        checked += 1
        try:
            py_compile.compile(str(target), doraise=True)
        except py_compile.PyCompileError as exc:
            msg = str(exc)
            line = 0
            # 常见格式: File "x.py", line N
            m = re.search(r"line\s+(\d+)", msg, re.IGNORECASE)
            if m:
                try:
                    line = int(m.group(1))
                except ValueError:
                    line = 0
            diagnostics.append(
                {
                    "path": _rel_or_name(project_root, target),
                    "severity": "error",
                    "message": msg[:500],
                    "line": line,
                }
            )
        except Exception as exc:  # noqa: BLE001
            diagnostics.append(
                {
                    "path": _rel_or_name(project_root, target),
                    "severity": "error",
                    "message": f"{exc}\n{traceback.format_exc()[-400:]}",
                    "line": 0,
                }
            )

    errors = [d for d in diagnostics if d.get("severity") == "error"]
    ok = len(errors) == 0
    if checked == 0 and not diagnostics:
        text = "未检查任何文件"
    elif ok:
        text = f"通过 · 已检查 {checked} 个 .py"
    else:
        lines = [
            f"{d.get('path')}:{d.get('line') or '?'} {d.get('message')}"
            for d in errors[:20]
        ]
        text = f"发现 {len(errors)} 个问题\n" + "\n".join(lines)
    return {
        "ok": ok,
        "tool": "read_lints",
        "text": text,
        "error": None if ok else f"{len(errors)} 个诊断问题",
        "meta": {
            "diagnostics": diagnostics,
            "checked": checked,
            "error_count": len(errors),
        },
    }


def _rel_or_name(root: Path, target: Path) -> str:
    try:
        return target.relative_to(root).as_posix()
    except ValueError:
        return target.name


def execute_tool_calls(
    calls: list[dict[str, Any]],
    *,
    project_root: str | None,
    ask_mode: bool = False,
) -> list[dict[str, Any]]:
    """执行工具调用列表。

    策略：只读工具（read_file/grep/list_files/glob/web_search/fetch_url/read_lints）
    可并行；写工具、shell、task、MCP 等仍顺序执行。同批混合时先并行只读，再顺序写。
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    normalized: list[tuple[str, dict[str, Any]]] = []
    for call in calls or []:
        if not isinstance(call, dict):
            continue
        name = str(call.get("name") or "").strip()
        args = (
            call.get("arguments")
            if isinstance(call.get("arguments"), dict)
            else {}
        )
        normalized.append((name, args))

    if not normalized:
        return []

    n = len(normalized)
    results: list[dict[str, Any] | None] = [None] * n
    readonly_jobs: list[tuple[int, str, dict[str, Any]]] = []
    ordered_rest: list[tuple[int, str, dict[str, Any]]] = []
    for slot, (name, args) in enumerate(normalized):
        if name in READONLY_PARALLEL_TOOLS:
            readonly_jobs.append((slot, name, args))
        else:
            ordered_rest.append((slot, name, args))

    def _run_one(name: str, args: dict[str, Any]) -> dict[str, Any]:
        return execute_tool(
            name,
            args,
            project_root=project_root,
            ask_mode=ask_mode,
        )

    if readonly_jobs:
        workers = min(6, max(1, len(readonly_jobs)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            future_map = {
                pool.submit(_run_one, name, args): (slot, name)
                for slot, name, args in readonly_jobs
            }
            for fut in as_completed(future_map):
                slot, name = future_map[fut]
                try:
                    results[slot] = fut.result()
                except Exception as exc:  # noqa: BLE001
                    results[slot] = {
                        "ok": False,
                        "tool": name,
                        "error": str(exc),
                    }

    for slot, name, args in ordered_rest:
        results[slot] = _run_one(name, args)

    return [
        r if isinstance(r, dict) else {"ok": False, "tool": "unknown", "error": "空结果"}
        for r in results
    ]


def written_paths_from_results(results: list[dict[str, Any]]) -> list[str]:
    paths: list[str] = []
    write_tools = {
        "write_file",
        "write_workbook",
        "search_replace",
        "move_file",
        "copy_file",
    }
    for item in results or []:
        if not isinstance(item, dict) or not item.get("ok"):
            continue
        if str(item.get("tool") or "") not in write_tools:
            continue
        path = str(item.get("path") or "").strip()
        if path:
            paths.append(path)
    return paths


def diff_plus_minus(prev: str, new: str) -> tuple[int, int]:
    """粗算 unified diff 的 +/− 行数（不含头）。"""
    import difflib

    plus = minus = 0
    for line in difflib.unified_diff(
        (prev or "").splitlines(),
        (new or "").splitlines(),
        lineterm="",
        n=0,
    ):
        if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
            continue
        if line.startswith("+"):
            plus += 1
        elif line.startswith("-"):
            minus += 1
    return plus, minus
