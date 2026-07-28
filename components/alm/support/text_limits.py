from __future__ import annotations


def truncate_text(value: str, max_chars: int, *, suffix: str = "\n…（内容已截断）") -> str:
    text = str(value or "")
    limit = max(0, int(max_chars))
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    return text[:limit] + suffix


def append_bounded(existing: str, chunk: str, max_chars: int) -> str:
    """追加文本并限制总长度，保留最新内容。"""
    combined = f"{existing or ''}{chunk or ''}"
    limit = max(0, int(max_chars))
    if limit <= 0:
        return ""
    if len(combined) <= limit:
        return combined
    return combined[-limit:]
