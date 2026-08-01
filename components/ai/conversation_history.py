from __future__ import annotations

from typing import Any

# 多轮对话保留的消息条数（user + assistant 合计）
MAX_CHAT_MESSAGES = 32

# 超过上限时保留的最近消息条数（其余压缩为摘要）
RECENT_MESSAGES_KEEP = 24

# UI 估算用的 agent 上下文字符预算（非真实 tokenizer；与单轮缓冲量级同阶）
AGENT_CONTEXT_CHAR_BUDGET = 100_000


def normalize_chat_message(item: dict[str, str]) -> dict[str, str] | None:
    role = str(item.get("role", "")).strip()
    content = str(item.get("content", "")).strip()
    if role not in {"user", "assistant", "system"} or not content:
        return None
    return {"role": role, "content": content}


def summarize_old_messages(
    messages: list[dict[str, str]],
    *,
    recent_keep: int = RECENT_MESSAGES_KEEP,
) -> list[dict[str, str]]:
    """消息过多时：保留首条 user + 摘要 assistant + 最近若干条。"""
    cleaned: list[dict[str, str]] = []
    for item in messages:
        normalized = normalize_chat_message(item)
        if normalized is None or normalized["role"] == "system":
            continue
        cleaned.append(normalized)
    if len(cleaned) <= MAX_CHAT_MESSAGES:
        return cleaned

    keep = max(1, min(int(recent_keep), MAX_CHAT_MESSAGES - 2))
    recent = cleaned[-keep:]
    older = cleaned[:-keep]
    first: list[dict[str, str]] = []
    rest = older
    if older and older[0]["role"] == "user":
        first = [older[0]]
        rest = older[1:]

    lines: list[str] = []
    for msg in rest:
        role = msg["role"]
        snippet = str(msg.get("content") or "").strip().replace("\n", " ")
        if len(snippet) > 160:
            snippet = snippet[:160].rstrip() + "…"
        lines.append(f"- {role}: {snippet}")
    summary_body = "\n".join(lines[:24])
    if len(lines) > 24:
        summary_body += f"\n… 另有 {len(lines) - 24} 条"
    notice = {
        "role": "assistant",
        "content": (
            f"【对话摘要】已压缩更早 {len(rest)} 条消息，供后续轮次参考：\n"
            f"{summary_body}"
        ),
    }
    return first + [notice] + recent


def trim_messages(
    messages: list[dict[str, str]],
    *,
    max_messages: int = MAX_CHAT_MESSAGES,
) -> list[dict[str, str]]:
    """保留最近若干条对话消息（不含 system）；超出则压缩旧消息。"""
    cleaned: list[dict[str, str]] = []
    for item in messages:
        normalized = normalize_chat_message(item)
        if normalized is None or normalized["role"] == "system":
            continue
        cleaned.append(normalized)
    if len(cleaned) <= max_messages:
        return cleaned
    return summarize_old_messages(cleaned, recent_keep=RECENT_MESSAGES_KEEP)


def estimate_agent_context_usage(
    messages: list[dict[str, str]] | None,
    draft: str = "",
    *,
    max_messages: int = MAX_CHAT_MESSAGES,
    char_budget: int = AGENT_CONTEXT_CHAR_BUDGET,
    system_extra_chars: int = 0,
    prefetch_chars: int = 0,
    attachment_chars: int = 0,
    skill_chars: int = 0,
    tool_result_chars: int = 0,
    context_file_chars: int = 0,
) -> dict[str, Any]:
    """估算 agent 对话窗口占用（历史 trim 后字符 + 草稿 / 字符预算）。

    分项计入 system/skill/prefetch/附件/@上下文/工具结果，供 Tooltip 诚实展示。
    """
    trimmed = trim_messages(messages or [], max_messages=max_messages)
    history_chars = sum(len(str(m.get("content") or "")) for m in trimmed)
    draft_chars = len(str(draft or ""))
    system_extra = max(0, int(system_extra_chars))
    prefetch = max(0, int(prefetch_chars))
    attachment = max(0, int(attachment_chars))
    skill = max(0, int(skill_chars))
    tool_results = max(0, int(tool_result_chars))
    context_files = max(0, int(context_file_chars))
    extra = system_extra + prefetch + attachment + skill + tool_results + context_files
    used = history_chars + draft_chars + extra
    limit = max(1, int(char_budget))
    ratio = min(1.0, float(used) / float(limit))
    return {
        "used": used,
        "limit": limit,
        "ratio": ratio,
        "message_count": len(trimmed),
        "max_messages": int(max_messages),
        "history_chars": history_chars,
        "draft_chars": draft_chars,
        "extra_chars": extra,
        "system_extra_chars": system_extra,
        "prefetch_chars": prefetch,
        "attachment_chars": attachment,
        "skill_chars": skill,
        "tool_result_chars": tool_results,
        "context_file_chars": context_files,
    }


def prior_messages(
    history: list[dict[str, str]],
    current_user: str | None = None,
    *,
    max_messages: int = MAX_CHAT_MESSAGES,
) -> list[dict[str, str]]:
    """历史轮次（不含当前用户句，避免与末尾 user_prompt 重复）。"""
    trimmed = trim_messages(history, max_messages=max_messages + 1)
    if not trimmed:
        return []

    current = str(current_user or "").strip()
    if current and trimmed[-1]["role"] == "user":
        if trimmed[-1]["content"].strip() == current:
            trimmed = trimmed[:-1]
    return trim_messages(trimmed, max_messages=max_messages)


def build_openai_messages(
    *,
    system_prompt: str | None = None,
    history: list[dict[str, str]] | None = None,
    user_prompt: str | None = None,
    max_messages: int = MAX_CHAT_MESSAGES,
) -> list[dict[str, str]]:
    """组装 OpenAI messages：system + 历史 + 当前 user。"""
    messages: list[dict[str, str]] = []
    system = str(system_prompt or "").strip()
    if system:
        messages.append({"role": "system", "content": system})

    prior = prior_messages(history or [], user_prompt, max_messages=max_messages)
    messages.extend(prior)

    user = str(user_prompt or "").strip()
    if user:
        messages.append({"role": "user", "content": user})
    return messages


def conversation_turn_count(messages: list[dict[str, str]]) -> int:
    return sum(1 for item in messages if str(item.get("role", "")) == "user")
