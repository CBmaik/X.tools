from __future__ import annotations

# 多轮对话保留的消息条数（user + assistant 合计）
MAX_CHAT_MESSAGES = 16


def normalize_chat_message(item: dict[str, str]) -> dict[str, str] | None:
    role = str(item.get("role", "")).strip()
    content = str(item.get("content", "")).strip()
    if role not in {"user", "assistant", "system"} or not content:
        return None
    return {"role": role, "content": content}


def trim_messages(
    messages: list[dict[str, str]],
    *,
    max_messages: int = MAX_CHAT_MESSAGES,
) -> list[dict[str, str]]:
    """保留最近若干条对话消息（不含 system）。"""
    cleaned: list[dict[str, str]] = []
    for item in messages:
        normalized = normalize_chat_message(item)
        if normalized is None or normalized["role"] == "system":
            continue
        cleaned.append(normalized)
    if len(cleaned) <= max_messages:
        return cleaned
    return cleaned[-max_messages:]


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
