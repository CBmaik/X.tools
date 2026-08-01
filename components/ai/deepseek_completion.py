from __future__ import annotations

from typing import Any, Callable

from .deepseek_stream import (
    consume_chat_completion_stream,
    is_stream_enabled,
    is_thinking_enabled,
    thinking_extra_body,
)


def extract_message_parts(message: Any) -> tuple[str, str]:
    """非流式 completion.message → (content, reasoning_content)。"""
    if message is None:
        return "", ""
    reasoning = getattr(message, "reasoning_content", None)
    content = getattr(message, "content", None)
    if reasoning is None:
        reasoning = getattr(message, "reasoning", None)
    if isinstance(message, dict):
        reasoning = reasoning or message.get("reasoning_content") or message.get("reasoning")
        content = content or message.get("content")
    if reasoning is None:
        extra = getattr(message, "model_extra", None)
        if isinstance(extra, dict):
            reasoning = extra.get("reasoning_content") or extra.get("reasoning")
    return str(content or ""), str(reasoning or "")


def build_chat_create_kwargs(
    *,
    model: str,
    messages: list[dict[str, Any]],
    config: dict[str, Any] | None,
    stream: bool,
    temperature: float | None = None,
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": stream,
    }
    if temperature is not None:
        kwargs["temperature"] = temperature
    if tools:
        kwargs["tools"] = tools
    extra_body = thinking_extra_body(config)
    if extra_body is not None:
        kwargs["extra_body"] = extra_body
    return kwargs


def run_chat_completion(
    client: Any,
    model: str,
    messages: list[dict[str, Any]],
    config: dict[str, Any] | None,
    *,
    stream: bool | None = None,
    cancelled: Callable[[], bool],
    on_reasoning: Callable[[str], None] | None = None,
    on_content: Callable[[str], None] | None = None,
    temperature: float | None = None,
    tools: list[dict[str, Any]] | None = None,
) -> tuple[str, str, list[dict[str, Any]]]:
    """
    执行 chat.completions.create，支持流式与一次性文本生成。
    返回 (content, reasoning_content, native_tool_calls)。
    """
    use_stream = is_stream_enabled(config) if stream is None else stream
    kwargs = build_chat_create_kwargs(
        model=model,
        messages=messages,
        config=config,
        stream=use_stream,
        temperature=temperature,
        tools=tools,
    )
    completion = client.chat.completions.create(**kwargs)

    if use_stream:
        content, reasoning, native_calls = consume_chat_completion_stream(
            completion,
            cancelled=cancelled,
            on_reasoning=on_reasoning,
            on_content=on_content,
        )
        return content, reasoning, native_calls

    if cancelled():
        return "", "", []

    choices = getattr(completion, "choices", None) or []
    if not choices:
        return "", "", []

    message = choices[0].message
    content, reasoning = extract_message_parts(message)
    native_calls: list[dict[str, Any]] = []
    try:
        from components.test_mgmt.test_mgmt_agent_tools import tool_calls_from_openai_message

        native_calls = tool_calls_from_openai_message(message)
    except Exception:
        native_calls = []
    if reasoning and on_reasoning is not None:
        on_reasoning(reasoning)
    if content and on_content is not None:
        on_content(content)
    return content, reasoning, native_calls
