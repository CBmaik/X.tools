from __future__ import annotations

from typing import Any, Callable

THINKING_ENABLED_KEY = "thinking_enabled"
STREAM_ENABLED_KEY = "stream_enabled"
THINKING_EXTRA_BODY: dict[str, Any] = {"thinking": {"type": "enabled"}}


def parse_bool_config(raw: object, *, default: bool = False) -> bool:
    if isinstance(raw, bool):
        return raw
    text = str(raw or "").strip().lower()
    if not text:
        return default
    return text in {"1", "true", "yes", "on", "enabled"}


def parse_thinking_enabled(raw: object) -> bool:
    return parse_bool_config(raw, default=False)


def parse_stream_enabled(raw: object) -> bool:
    return parse_bool_config(raw, default=True)


def is_thinking_enabled(config: dict[str, Any] | None) -> bool:
    if not config:
        return False
    return parse_thinking_enabled(config.get(THINKING_ENABLED_KEY))


def is_stream_enabled(config: dict[str, Any] | None) -> bool:
    if not config:
        return True
    return parse_stream_enabled(config.get(STREAM_ENABLED_KEY, True))


def thinking_extra_body(config: dict[str, Any] | None) -> dict[str, Any] | None:
    if is_thinking_enabled(config):
        return dict(THINKING_EXTRA_BODY)
    return None


def strip_duplicated_reasoning(
    content: str,
    reasoning: str,
    *,
    min_chars: int = 16,
) -> str:
    """去掉正文里重复的深度思考前缀（部分模型会把 reasoning 再写进 content）。"""
    text = str(content or "")
    think = str(reasoning or "").strip()
    if not text.strip() or len(think) < min_chars:
        return text

    body = text.lstrip(" \t")

    def _fold(s: str) -> str:
        return "".join(s.split())

    fold_think = _fold(think)
    fold_body = _fold(body)

    # 0) 正文与思考实质相同 → 正文清空（只留思考块）
    if fold_body and fold_body == fold_think:
        return ""

    # 1) 精确前缀
    if body.startswith(think):
        return body[len(think) :].lstrip("\n\r")

    # 2) 最长公共前缀（重合过半即剥）
    lcp = 0
    limit = min(len(think), len(body))
    while lcp < limit and think[lcp] == body[lcp]:
        lcp += 1
    if lcp >= min_chars and lcp >= int(len(think) * 0.5):
        return body[lcp:].lstrip("\n\r")

    # 3) 空白归一化前缀
    if fold_body.startswith(fold_think) and len(fold_think) >= min_chars:
        need = len(fold_think)
        seen = 0
        idx = 0
        while idx < len(body) and seen < need:
            if not body[idx].isspace():
                seen += 1
            idx += 1
        return body[idx:].lstrip("\n\r")

    # 4) 流式：正文仍完全落在思考前缀内 → 先不展示
    stripped_body = body.lstrip("\n\r")
    if (
        stripped_body
        and think.startswith(stripped_body)
        and len(stripped_body) >= min(8, len(think))
    ):
        return ""
    fold_stripped = _fold(stripped_body)
    if (
        fold_stripped
        and fold_think.startswith(fold_stripped)
        and len(fold_stripped) >= min(8, len(fold_think))
    ):
        return ""

    # 5) 思考片段出现在正文开头附近 → 对齐剥离
    probe = think[: min(64, len(think))]
    if len(probe) >= min_chars:
        pos = body.find(probe)
        if 0 <= pos <= 80:
            end = pos
            ti = 0
            while end < len(body) and ti < len(think):
                if body[end].isspace() and think[ti].isspace():
                    while end < len(body) and body[end].isspace():
                        end += 1
                    while ti < len(think) and think[ti].isspace():
                        ti += 1
                    continue
                if not body[end].isspace() and not think[ti].isspace():
                    if body[end] == think[ti]:
                        end += 1
                        ti += 1
                        continue
                    break
                if body[end].isspace():
                    end += 1
                    continue
                if think[ti].isspace():
                    ti += 1
                    continue
                break
            if ti >= int(len(think) * 0.5):
                return body[end:].lstrip("\n\r")

    # 6) 正文前 60% 与思考高度重合（折行/标点差异）→ 从重合处切开
    if len(fold_think) >= min_chars and len(fold_body) > len(fold_think):
        # 在原文中按折叠前缀推进
        need = len(fold_think)
        seen = 0
        idx = 0
        matched = True
        fi = 0
        while idx < len(body) and fi < need:
            ch = body[idx]
            if ch.isspace():
                idx += 1
                continue
            if ch != fold_think[fi]:
                matched = False
                break
            seen += 1
            fi += 1
            idx += 1
        if matched and seen >= int(len(fold_think) * 0.85):
            return body[idx:].lstrip("\n\r")

    return text


def extract_delta_parts(delta: Any) -> tuple[str, str]:
    """从流式 delta 提取 reasoning_content 与 content。"""
    if delta is None:
        return "", ""

    reasoning = getattr(delta, "reasoning_content", None)
    content = getattr(delta, "content", None)

    if reasoning is None:
        reasoning = getattr(delta, "reasoning", None)
    if isinstance(delta, dict):
        if reasoning is None:
            reasoning = delta.get("reasoning_content") or delta.get("reasoning")
        if content is None:
            content = delta.get("content")

    # openai SDK 偶发把扩展字段放进 model_extra
    if reasoning is None:
        extra = getattr(delta, "model_extra", None)
        if isinstance(extra, dict):
            reasoning = extra.get("reasoning_content") or extra.get("reasoning")

    return str(reasoning or ""), str(content or "")


def extract_delta_tool_call_fragments(delta: Any) -> list[dict[str, Any]]:
    """从流式 delta 提取 tool_calls 片段（按 index 累积用）。"""
    if delta is None:
        return []
    raw = getattr(delta, "tool_calls", None)
    if raw is None and isinstance(delta, dict):
        raw = delta.get("tool_calls")
    if not raw:
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if item is None:
            continue
        if isinstance(item, dict):
            idx = item.get("index", 0)
            call_id = item.get("id")
            fn = item.get("function") or {}
            if not isinstance(fn, dict):
                fn = {}
            name = fn.get("name")
            arguments = fn.get("arguments")
        else:
            idx = getattr(item, "index", 0)
            call_id = getattr(item, "id", None)
            fn = getattr(item, "function", None)
            if isinstance(fn, dict):
                name = fn.get("name")
                arguments = fn.get("arguments")
            else:
                name = getattr(fn, "name", None) if fn is not None else None
                arguments = getattr(fn, "arguments", None) if fn is not None else None
        try:
            index = int(idx) if idx is not None else 0
        except (TypeError, ValueError):
            index = 0
        out.append(
            {
                "index": index,
                "id": str(call_id) if call_id else None,
                "name": str(name) if name else None,
                "arguments": str(arguments) if arguments is not None else None,
            }
        )
    return out


def accumulate_stream_tool_calls(
    buckets: dict[int, dict[str, Any]],
    fragments: list[dict[str, Any]],
) -> None:
    """按 index 累积 id / name / arguments 片段到 buckets。"""
    for frag in fragments or []:
        if not isinstance(frag, dict):
            continue
        try:
            index = int(frag.get("index", 0))
        except (TypeError, ValueError):
            index = 0
        slot = buckets.setdefault(
            index, {"id": "", "name": "", "arguments": ""}
        )
        if frag.get("id"):
            slot["id"] = str(frag["id"])
        if frag.get("name"):
            slot["name"] = str(frag["name"])
        arg_piece = frag.get("arguments")
        if arg_piece is not None:
            slot["arguments"] = str(slot.get("arguments") or "") + str(arg_piece)


def finalize_stream_tool_calls(
    buckets: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    """将累积桶转为与 parse_tool_calls / tool_calls_from_openai_message 同形列表。

    缺 name 或 arguments 非法 JSON 时跳过该条（安全降级）。
    """
    import json

    out: list[dict[str, Any]] = []
    for index in sorted(buckets.keys()):
        slot = buckets[index]
        name = str(slot.get("name") or "").strip()
        if not name:
            continue
        args_raw = str(slot.get("arguments") or "").strip()
        args: dict[str, Any] = {}
        if args_raw:
            try:
                parsed = json.loads(args_raw)
                if isinstance(parsed, dict):
                    args = parsed
                else:
                    continue
            except json.JSONDecodeError:
                continue
        item: dict[str, Any] = {"name": name, "arguments": args}
        call_id = str(slot.get("id") or "").strip()
        if call_id:
            item["id"] = call_id
        out.append(item)
    return out


def consume_chat_completion_stream(
    completion: Any,
    *,
    cancelled: Callable[[], bool],
    on_reasoning: Callable[[str], None] | None = None,
    on_content: Callable[[str], None] | None = None,
) -> tuple[str, str, list[dict[str, Any]]]:
    """消费流式 completion，返回 (answer_text, reasoning_text, native_tool_calls)。"""
    reasoning_parts: list[str] = []
    content_parts: list[str] = []
    tool_buckets: dict[int, dict[str, Any]] = {}

    for chunk in completion:
        if cancelled():
            break
        if not getattr(chunk, "choices", None):
            continue
        delta = chunk.choices[0].delta
        reasoning, content = extract_delta_parts(delta)
        if reasoning:
            reasoning_parts.append(reasoning)
            if on_reasoning is not None:
                on_reasoning(reasoning)
        if content:
            content_parts.append(content)
            if on_content is not None:
                on_content(content)
        frags = extract_delta_tool_call_fragments(delta)
        if frags:
            accumulate_stream_tool_calls(tool_buckets, frags)

    return (
        "".join(content_parts),
        "".join(reasoning_parts),
        finalize_stream_tool_calls(tool_buckets),
    )
