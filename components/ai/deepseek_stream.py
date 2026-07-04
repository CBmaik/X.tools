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


def extract_delta_parts(delta: Any) -> tuple[str, str]:
    """从流式 delta 提取 reasoning_content 与 content。"""
    if delta is None:
        return "", ""

    reasoning = getattr(delta, "reasoning_content", None)
    content = getattr(delta, "content", None)

    if reasoning is None and isinstance(delta, dict):
        reasoning = delta.get("reasoning_content")
    if content is None and isinstance(delta, dict):
        content = delta.get("content")

    return str(reasoning or ""), str(content or "")


def consume_chat_completion_stream(
    completion: Any,
    *,
    cancelled: Callable[[], bool],
    on_reasoning: Callable[[str], None] | None = None,
    on_content: Callable[[str], None] | None = None,
) -> tuple[str, str]:
    """消费流式 completion，返回 (answer_text, reasoning_text)。"""
    reasoning_parts: list[str] = []
    content_parts: list[str] = []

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

    return "".join(content_parts), "".join(reasoning_parts)
