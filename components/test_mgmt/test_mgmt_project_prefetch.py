"""项目文件预读：启发式路径匹配 + 可选非流式 JSON 规划。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from components.test_mgmt.test_mgmt_project_fs import (
    DEFAULT_MAX_READ_FILES,
    build_tree_summary,
    find_by_name,
    normalize_root,
    pack_project_context,
    resolve_under_root,
)

# 反引号路径、常见文档扩展名、Windows/Unix 相对路径片段
_BACKTICK_RE = re.compile(r"`([^`\n]{1,240})`")
_QUOTED_RE = re.compile(r'["\']([^"\'\n]{1,240}\.[A-Za-z0-9]{1,8})["\']')
_FILE_TOKEN_RE = re.compile(
    r"(?<![@\w/\\])((?:[\w.\-]+[/\\])+[\w.\-]+\.[A-Za-z0-9]{1,8}|[\w.\-]+\.(?:md|txt|csv|json|docx|pdf|xlsx|xls|doc|py|yml|yaml))(?![\w/])",
    re.IGNORECASE,
)

_PLANNER_SYSTEM = """你是项目文件规划助手。根据用户问题与目录树，选出需要预读的相对路径。
只输出 JSON，不要 Markdown，不要解释。格式：{"files":["相对路径", ...]}
规则：
- files 最多 6 个；优先需求文档、用例、README、配置。
- 路径必须来自目录树中已有文件；不要编造。
- 若无需读文件（例如仅问目录有什么），返回 {"files":[]}。"""


def extract_path_hints(user_prompt: str) -> list[str]:
    """从用户消息提取可能的文件路径/文件名。"""
    text = str(user_prompt or "")
    hints: list[str] = []
    seen: set[str] = set()

    def add(raw: str) -> None:
        value = str(raw or "").strip().strip("`\"'").replace("\\", "/")
        if not value or value in seen:
            return
        if ".." in Path(value).parts:
            return
        seen.add(value)
        hints.append(value)

    for match in _BACKTICK_RE.finditer(text):
        add(match.group(1))
    for match in _QUOTED_RE.finditer(text):
        add(match.group(1))
    for match in _FILE_TOKEN_RE.finditer(text):
        add(match.group(1))
    return hints


def heuristic_prefetch_paths(
    root: Path | str,
    user_prompt: str,
    *,
    max_files: int = DEFAULT_MAX_READ_FILES,
) -> list[str]:
    """启发式：消息中的路径/文件名 → 项目内相对路径。"""
    base = normalize_root(root)
    if base is None:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for hint in extract_path_hints(user_prompt):
        # 直接相对路径
        resolved = resolve_under_root(base, hint)
        if resolved is not None and resolved.is_file():
            rel = resolved.relative_to(base).as_posix()
            if rel not in seen:
                seen.add(rel)
                out.append(rel)
            if len(out) >= max_files:
                return out
            continue
        # 按文件名查找
        for rel in find_by_name(base, hint, max_hits=3):
            if rel not in seen:
                seen.add(rel)
                out.append(rel)
            if len(out) >= max_files:
                return out
    return out


def parse_planner_files_json(raw: str, *, max_files: int = DEFAULT_MAX_READ_FILES) -> list[str]:
    """解析规划模型输出的 JSON。"""
    text = str(raw or "").strip()
    if not text:
        return []
    # 容忍 ```json 包裹
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []
    files = data.get("files")
    if not isinstance(files, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in files:
        rel = str(item or "").strip().replace("\\", "/")
        if not rel or rel in seen:
            continue
        if ".." in Path(rel).parts:
            continue
        seen.add(rel)
        out.append(rel)
        if len(out) >= max_files:
            break
    return out


def plan_files_via_llm(
    *,
    user_prompt: str,
    tree_summary: str,
    history: list[dict[str, str]] | None = None,
    config: dict[str, Any] | None = None,
    max_files: int = DEFAULT_MAX_READ_FILES,
    cancelled: Callable[[], bool] | None = None,
) -> list[str]:
    """非流式规划调用；失败返回 []。"""
    try:
        from openai import OpenAI

        from components.ai.deepseek_completion import run_chat_completion
        from components.ai.deepseek_config_store import (
            API_KEY_KEY,
            BASE_URL_KEY,
            MODEL_KEY,
            load_deepseek_config,
        )
        from components.ai.deepseek_stream import THINKING_ENABLED_KEY
    except Exception:
        return []

    cfg = dict(config or load_deepseek_config())
    api_key = str(cfg.get(API_KEY_KEY, "")).strip()
    if not api_key:
        return []
    # 规划关闭深度思考，加快且输出更干净
    cfg[THINKING_ENABLED_KEY] = False

    hist_bits: list[str] = []
    for msg in (history or [])[-4:]:
        role = str(msg.get("role") or "")
        content = str(msg.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            hist_bits.append(f"{role}: {content[:500]}")
    user_block = (
        f"用户问题:\n{user_prompt}\n\n"
        f"目录树:\n{tree_summary}\n\n"
        + (f"最近对话:\n" + "\n".join(hist_bits) if hist_bits else "")
    )
    messages = [
        {"role": "system", "content": _PLANNER_SYSTEM},
        {"role": "user", "content": user_block},
    ]
    try:
        client = OpenAI(
            api_key=api_key,
            base_url=str(cfg.get(BASE_URL_KEY, "")).strip(),
            timeout=60.0,
        )
        model = str(cfg.get(MODEL_KEY, "")).strip()
        content, _reasoning, _native = run_chat_completion(
            client,
            model,
            messages,
            cfg,
            stream=False,
            cancelled=cancelled or (lambda: False),
            temperature=0.0,
        )
    except Exception:
        return []
    return parse_planner_files_json(content, max_files=max_files)


def prefetch_project_files(
    root: Path | str,
    user_prompt: str,
    *,
    history: list[dict[str, str]] | None = None,
    config: dict[str, Any] | None = None,
    max_files: int = DEFAULT_MAX_READ_FILES,
    use_llm_planner: bool = True,
    cancelled: Callable[[], bool] | None = None,
    exclude_paths: list[str] | None = None,
) -> tuple[list[str], str]:
    """
    预读路径选择 + 打包上下文。
    返回 (relative_paths, project_workspace_block)。
    exclude_paths: 相对或绝对路径，与 @ 上下文 / 「下次排除」去重。
    """
    base = normalize_root(root)
    if base is None:
        return [], ""

    excluded = _normalize_exclude_set(base, exclude_paths)
    # 持久化排除
    excluded |= load_prefetch_excludes(base)

    tree = build_tree_summary(base)
    paths = heuristic_prefetch_paths(base, user_prompt, max_files=max_files)
    if not paths and use_llm_planner:
        planned = plan_files_via_llm(
            user_prompt=user_prompt,
            tree_summary=tree,
            history=history,
            config=config,
            max_files=max_files,
            cancelled=cancelled,
        )
        valid: list[str] = []
        for rel in planned:
            resolved = resolve_under_root(base, rel)
            if resolved is not None and resolved.is_file():
                valid.append(resolved.relative_to(base).as_posix())
        paths = valid[:max_files]

    filtered: list[str] = []
    for rel in paths:
        if rel in excluded:
            continue
        filtered.append(rel)
    paths = filtered[:max_files]

    block = pack_project_context(
        base,
        paths,
        max_files=max_files,
        include_tree=True,
    )
    return paths, block


def _normalize_exclude_set(base: Path, paths: list[str] | None) -> set[str]:
    out: set[str] = set()
    for raw in paths or []:
        text = str(raw or "").strip()
        if not text:
            continue
        resolved = resolve_under_root(base, text)
        if resolved is not None and resolved.is_file():
            out.add(resolved.relative_to(base).as_posix())
            continue
        try:
            p = Path(text).expanduser().resolve()
            out.add(p.relative_to(base).as_posix())
        except (OSError, ValueError):
            out.add(text.replace("\\", "/"))
    return out


def prefetch_exclude_path(root: Path | str) -> Path | None:
    base = normalize_root(root)
    if base is None:
        return None
    return base / ".test_mgmt" / "prefetch_exclude.json"


def load_prefetch_excludes(root: Path | str) -> set[str]:
    path = prefetch_exclude_path(root)
    if path is None or not path.is_file():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    if isinstance(data, dict):
        items = data.get("exclude") or data.get("files") or []
    elif isinstance(data, list):
        items = data
    else:
        return set()
    base = normalize_root(root)
    if base is None:
        return set()
    return _normalize_exclude_set(base, [str(x) for x in items])


def add_prefetch_exclude(root: Path | str, rel: str) -> list[str]:
    """追加「下次排除」并持久化。返回当前排除列表。"""
    base = normalize_root(root)
    if base is None:
        return []
    current = load_prefetch_excludes(base)
    current |= _normalize_exclude_set(base, [rel])
    path = prefetch_exclude_path(base)
    assert path is not None
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(current)
    path.write_text(
        json.dumps({"exclude": ordered}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return ordered
