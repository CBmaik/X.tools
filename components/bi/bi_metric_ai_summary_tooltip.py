"""BI 小泰解读气泡：分段排版与关键信息富文本高亮。"""

from __future__ import annotations

import html
import re

from utils.color_utils import qss_color
from components.alm.theme_bridge import global_theme_manager

_PERCENT_RE = re.compile(r"\d+(?:\.\d+)?%")
_COUNT_RE = re.compile(r"\d+(?:\.\d+)?(?=[个条项次天])")
_WARN_RE = re.compile(r"未达标|需关注|风险|偏低|低于|下降|偏高|逾期|不足|未闭环")
_GOOD_RE = re.compile(r"整体达标|表现良好|闭环率")


def _split_paragraphs(text: str) -> list[str]:
    normalized = str(text or "").strip()
    if not normalized:
        return []
    if "\n\n" in normalized:
        blocks = [b.strip() for b in normalized.split("\n\n") if b.strip()]
        if blocks:
            return blocks
    if "\n" in normalized:
        lines = [line.strip() for line in normalized.split("\n") if line.strip()]
        if lines:
            return lines

    parts: list[str] = []
    chunk = ""
    for char in normalized:
        chunk += char
        if char in "。；":
            piece = chunk.strip()
            if piece:
                parts.append(piece)
            chunk = ""
    if chunk.strip():
        parts.append(chunk.strip())
    return parts or [normalized]


def _emphasize_segment(
    text: str,
    *,
    accent: str,
    error: str,
    good: str,
) -> str:
    escaped = html.escape(text)

    def wrap_warn(match: re.Match[str]) -> str:
        return f'<span style="color:{error};font-weight:600">{match.group(0)}</span>'

    def wrap_good(match: re.Match[str]) -> str:
        return f'<span style="color:{good};font-weight:600">{match.group(0)}</span>'

    def wrap_percent(match: re.Match[str]) -> str:
        return f'<strong style="color:{accent}">{match.group(0)}</strong>'

    def wrap_count(match: re.Match[str]) -> str:
        return f'<strong style="color:{accent}">{match.group(0)}</strong>'

    escaped = _GOOD_RE.sub(wrap_good, escaped)
    escaped = _WARN_RE.sub(wrap_warn, escaped)
    escaped = _PERCENT_RE.sub(wrap_percent, escaped)
    escaped = _COUNT_RE.sub(wrap_count, escaped)
    return escaped


def format_summary_tooltip_html(text: str) -> str:
    """将解读纯文本转为带分段与高亮的 HTML，供 pointed_tooltip 渲染。"""
    paragraphs = _split_paragraphs(text)
    if not paragraphs:
        return ""

    t = global_theme_manager.tokens
    fg = qss_color(t.tooltip_text)
    accent = qss_color(t.accent)
    error = qss_color(t.error_text)
    good = qss_color(t.status_online_text)

    blocks: list[str] = []
    for index, paragraph in enumerate(paragraphs):
        body = _emphasize_segment(
            paragraph,
            accent=accent,
            error=error,
            good=good,
        )
        margin = "0" if index == len(paragraphs) - 1 else "0 0 10px 0"
        blocks.append(
            f'<p style="margin:{margin};line-height:1.55;">{body}</p>',
        )

    return (
        f'<div style="color:{fg};font-size:12px;">'
        f'{"".join(blocks)}'
        "</div>"
    )
