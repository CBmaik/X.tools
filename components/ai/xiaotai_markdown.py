from __future__ import annotations

import html
import re
from typing import Any

from components.ai.xiaotai_mermaid_charts import (
    collect_mermaid_fence_block,
    collect_mermaid_pie_block,
    is_chart_section_caption,
    is_mermaid_pie_fence_open,
    mermaid_pie_block_to_html,
)
from components.alm.theme_bridge import global_theme_manager
from utils.design_tokens import CHAT_BODY_PX, CHAT_CODE_PX, font_stack


def _escape_table_cell(text: str) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ").strip()


def markdown_table(
    headers: list[str],
    rows: list[list[str]],
    *,
    table_class: str = "",
    highlight_rows: list[int] | None = None,
    numeric_cols: list[int] | None = None,
) -> str:
    """生成 GFM 表格文本，供小泰气泡渲染为 HTML 表格。"""
    if not headers:
        return ""
    meta_parts: list[str] = []
    if table_class:
        meta_parts.append(f"class={table_class}")
    if highlight_rows:
        meta_parts.append(f"hl={','.join(str(i) for i in highlight_rows)}")
    if numeric_cols:
        meta_parts.append(f"num={','.join(str(i) for i in numeric_cols)}")
    prefix = ""
    if meta_parts:
        prefix = f"<!-- xm-table {' '.join(meta_parts)} -->\n"
    header_line = "| " + " | ".join(_escape_table_cell(h) for h in headers) + " |"
    sep_line = "| " + " | ".join("---" for _ in headers) + " |"
    body_lines = [
        "| " + " | ".join(_escape_table_cell(c) for c in _pad_row(row, len(headers))) + " |"
        for row in rows
    ]
    return prefix + "\n".join([header_line, sep_line, *body_lines])


def _pad_row(row: list[str], width: int) -> list[str]:
    cells = [str(c) for c in row]
    if len(cells) < width:
        cells.extend([""] * (width - len(cells)))
    return cells[:width]


def _inline_markdown(text: str) -> str:
    """行内 Markdown：代码 → 链接 → 粗体 → 删除线 → 斜体 → 裸 URL；支持 <br>。"""
    normalized = re.sub(
        r"<br\s*/?>",
        "\n",
        str(text or ""),
        flags=re.IGNORECASE,
    )
    escaped = html.escape(normalized)
    # 显式链接（http/https/file/tm-open）
    escaped = re.sub(
        r"\[([^\]]+)\]\(((?:https?|file|tm-open)://[^)]+)\)",
        r'<a href="\2">\1</a>',
        escaped,
    )
    escaped = re.sub(
        r"`([^`]+)`",
        r'<code class="xm-code">\1</code>',
        escaped,
    )
    escaped = re.sub(
        r"\*\*(.+?)\*\*",
        r"<strong>\1</strong>",
        escaped,
    )
    escaped = re.sub(
        r"~~(.+?)~~",
        r'<del class="xm-del">\1</del>',
        escaped,
    )
    escaped = re.sub(
        r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)",
        r"<em>\1</em>",
        escaped,
    )
    escaped = re.sub(
        r"(?<![A-Za-z0-9_])_(?!_)(.+?)(?<!_)_(?![A-Za-z0-9_])",
        r"<em>\1</em>",
        escaped,
    )
    # 裸 URL（避开已在 href/标签内的）
    escaped = re.sub(
        r'(?<![="\'>])(https?://[^\s<>"\']+)',
        r'<a href="\1">\1</a>',
        escaped,
    )
    return escaped.replace("\n", "<br/>")


def _notice_html(line: str) -> str | None:
    stripped = line.strip()
    if stripped.startswith("[错误]"):
        return f'<div class="xm-notice xm-notice-error">{_inline_markdown(stripped)}</div>'
    if stripped.startswith("[提示]"):
        return f'<div class="xm-notice xm-notice-info">{_inline_markdown(stripped)}</div>'
    if stripped.startswith("【") and "】" in stripped:
        return f'<div class="xm-kicker">{_inline_markdown(stripped)}</div>'
    return None


def _is_hr_line(line: str) -> bool:
    return bool(re.match(r"^(---|\*\*\*|___)\s*$", line.strip()))


_TABLE_SEPARATOR_RE = re.compile(
    r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$"
)


def _is_table_separator_row(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if not _TABLE_SEPARATOR_RE.match(stripped):
        return False
    return "|" in stripped


def _is_table_row(line: str) -> bool:
    stripped = line.strip()
    if not stripped or _is_table_separator_row(stripped):
        return False
    if "|" not in stripped:
        return False
    return len(_split_table_cells(stripped)) >= 2


def _split_table_cells(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _split_aligned_cells(line: str) -> list[str]:
    stripped = line.strip()
    if "\t" in stripped:
        return [cell.strip() for cell in stripped.split("\t") if cell.strip()]
    return [cell.strip() for cell in re.split(r"\s{2,}", stripped) if cell.strip()]


def _is_columnar_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 200:
        return False
    if _is_table_separator_row(stripped) or _is_table_row(line):
        return False
    if re.match(r"^(\d+)[.)]\s+", stripped):
        return False
    if re.match(r"^[-*•#]", stripped):
        return False
    cells = _split_aligned_cells(line)
    return len(cells) >= 2


def _is_section_caption(line: str) -> bool:
    """短标题行，常出现在空格对齐表格上方（如「整体负载情况」）。"""
    stripped = line.strip()
    if not stripped or len(stripped) > 40:
        return False
    if _is_columnar_line(line) or _is_table_row(line):
        return False
    if re.match(r"^(\d+)[.)]\s+", stripped):
        return False
    if stripped.endswith(("。", "；", "！", "？", ".", ";", ":", "：")):
        return False
    return True


def _normalize_table_rows(rows: list[list[str]]) -> list[list[str]]:
    if not rows:
        return []
    width = max(len(row) for row in rows)
    return [_pad_row(row, width) for row in rows]


_TABLE_META_RE = re.compile(
    r"^<!--\s*xm-table\s+(?P<meta>.+?)\s*-->\s*$"
)


def _parse_table_meta(line: str) -> dict[str, Any]:
    match = _TABLE_META_RE.match(line.strip())
    if not match:
        return {}
    result: dict[str, Any] = {}
    for token in match.group("meta").split():
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        if key == "class":
            result["table_class"] = value
        elif key == "hl" and value:
            result["highlight_rows"] = {int(part) for part in value.split(",") if part.isdigit()}
        elif key == "num" and value:
            result["numeric_cols"] = {int(part) for part in value.split(",") if part.isdigit()}
    return result


def _cell_align_attr(index: int, numeric_cols: set[int] | None) -> str:
    if not numeric_cols or index not in numeric_cols:
        return ""
    return ' style="text-align:right;"'


def _cell_class_attr(index: int, table_class: str) -> str:
    """用 class 代替 :first-child 等伪类，避免 Qt 整表样式失效。"""
    classes: list[str] = []
    if "workload" in (table_class or ""):
        if index == 0:
            classes.append("xm-col-idx")
        elif index == 1:
            classes.append("xm-col-name")
    if not classes:
        return ""
    return f' class="{" ".join(classes)}"'


def _rows_to_table_html(
    rows: list[list[str]],
    *,
    first_row_header: bool = True,
    table_class: str = "",
    highlight_rows: set[int] | None = None,
    numeric_cols: set[int] | None = None,
) -> str:
    rows = _normalize_table_rows(rows)
    if not rows:
        return ""
    if first_row_header and len(rows) >= 2:
        header = rows[0]
        body = rows[1:]
    else:
        header = []
        body = rows
    width = len(header) if header else len(rows[0])
    table_classes = "xm-table"
    if table_class:
        table_classes += f" {table_class}"
    wrap_classes = "xm-table-wrap"
    if table_class:
        wrap_classes += f" {table_class}-wrap"
    head_html = ""
    if header:
        head_html = (
            "<thead><tr>"
            + "".join(
                f"<th{_cell_class_attr(i, table_class)}{_cell_align_attr(i, numeric_cols)}>"
                f"{_inline_markdown(cell)}</th>"
                for i, cell in enumerate(header)
            )
            + "</tr></thead>"
        )
    body_html = ""
    last_index = len(body) - 1
    for row_index, row in enumerate(body):
        cells = _pad_row(row, width)
        classes = ["xm-tr"]
        if highlight_rows and row_index in highlight_rows:
            classes.append("xm-row-focus")
        if row_index == last_index:
            classes.append("xm-tr-last")
        row_class = " ".join(classes)
        body_html += (
            f'<tr class="{row_class}">'
            + "".join(
                f"<td{_cell_class_attr(i, table_class)}{_cell_align_attr(i, numeric_cols)}>"
                f"{_inline_markdown(cell)}</td>"
                for i, cell in enumerate(cells)
            )
            + "</tr>"
        )
    tbody = f"<tbody>{body_html}</tbody>" if body_html else ""
    return (
        f'<div class="{wrap_classes}">'
        f'<table class="{table_classes}">{head_html}{tbody}</table></div>'
    )


def _collect_aligned_table_lines(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    collected: list[list[str]] = []
    index = start
    while index < len(lines):
        candidate = lines[index].rstrip()
        if not candidate.strip():
            break
        if not _is_columnar_line(candidate):
            break
        collected.append(_split_aligned_cells(candidate))
        index += 1
    if len(collected) < 2:
        return [], start
    widths = [len(row) for row in collected]
    if min(widths) < 2 or max(widths) - min(widths) > 1:
        return [], start
    return collected, index


def _markdown_table_to_html(lines: list[str], *, table_meta: dict[str, Any] | None = None) -> str:
    rows: list[list[str]] = []
    for line in lines:
        if _is_table_separator_row(line):
            continue
        if not _is_table_row(line):
            continue
        rows.append(_split_table_cells(line))
    meta = table_meta or {}
    return _rows_to_table_html(
        rows,
        first_row_header=True,
        table_class=str(meta.get("table_class") or ""),
        highlight_rows=meta.get("highlight_rows"),
        numeric_cols=meta.get("numeric_cols"),
    )


def _leading_indent_level(raw_line: str) -> int:
    spaces = 0
    for ch in str(raw_line or ""):
        if ch == " ":
            spaces += 1
        elif ch == "\t":
            spaces += 2
        else:
            break
    return min(spaces // 2, 3)


def _render_nested_list(items: list[tuple[int, str, str]]) -> str:
    """items: (level, 'ul'|'ol', inner_html) → 嵌套 ul/ol HTML。"""
    if not items:
        return ""

    def build(start: int, level: int) -> tuple[str, int]:
        kind = items[start][1]
        tag = "ol" if kind == "ol" else "ul"
        cls = "xm-list xm-list-ol" if kind == "ol" else "xm-list xm-list-ul"
        if level > 0:
            cls += f" xm-list-nest-{min(level, 3)}"
        chunks: list[str] = []
        i = start
        while i < len(items) and items[i][0] == level:
            if items[i][1] != kind:
                break
            inner = items[i][2]
            i += 1
            if i < len(items) and items[i][0] > level:
                child_html, i = build(i, level + 1)
                inner = f"{inner}{child_html}"
            chunks.append(f"<li class='xm-li'>{inner}</li>")
        return f'<{tag} class="{cls}">{"".join(chunks)}</{tag}>', i

    out: list[str] = []
    idx = 0
    while idx < len(items):
        # 跳过异常更深层，按当前项层级起步
        html, idx = build(idx, items[idx][0])
        out.append(html)
    return "".join(out)


def _parse_list_item(stripped: str) -> tuple[str, str] | None:
    """返回 (kind, inner_html)；非列表项返回 None。"""
    task = re.match(r"^[-*•]\s+\[([ xX])\]\s+(.+)$", stripped)
    if task:
        checked = task.group(1).lower() == "x"
        mark = "☑" if checked else "☐"
        inner = (
            f'<span class="xm-task">{mark}</span> '
            f"{_inline_markdown(task.group(2))}"
        )
        return "ul", inner
    ordered = re.match(r"^(\d+)[.)]\s+(.+)$", stripped)
    if ordered:
        return "ol", _inline_markdown(ordered.group(2))
    bullet = re.match(r"^[-*•]\s+(.+)$", stripped)
    if bullet:
        return "ul", _inline_markdown(bullet.group(1))
    return None


def prepare_streaming_markdown_source(text: str) -> str:
    """流式未闭合 fence 时临时补闭合，避免半截代码块弄乱 HTML。"""
    body = str(text or "")
    if len(re.findall(r"^```", body, re.MULTILINE)) % 2 == 1:
        body = body.rstrip() + "\n```"
    return body


def plain_or_markdown_html(text: str, *, streaming: bool = False) -> str:
    """按 gate 渲染 Markdown，否则转义纯文本；供用户/思考/助手共用。"""
    body = str(text or "")
    if text_needs_markdown_render(body):
        src = prepare_streaming_markdown_source(body) if streaming else body
        inner = _markdown_block_to_html(src)
        if inner:
            return inner
    escaped = html.escape(body).replace("\n", "<br/>")
    return f'<div class="xm-plain-stream">{escaped}</div>'


def _markdown_block_to_html(block: str) -> str:
    lines = block.split("\n")
    parts: list[str] = []
    list_items: list[tuple[int, str, str]] = []
    index = 0

    def flush_list() -> None:
        nonlocal list_items
        if not list_items:
            return
        parts.append(_render_nested_list(list_items))
        list_items = []

    while index < len(lines):
        raw = lines[index]
        line = raw.rstrip()
        stripped = line.strip()

        if _is_table_row(line) or (
            stripped and index + 1 < len(lines) and _is_table_separator_row(lines[index + 1])
        ):
            flush_list()
            table_meta: dict[str, Any] = {}
            if index > 0:
                table_meta = _parse_table_meta(lines[index - 1])
            table_lines: list[str] = []
            while index < len(lines):
                candidate = lines[index].rstrip()
                if not candidate.strip():
                    break
                if _is_table_row(candidate) or _is_table_separator_row(candidate):
                    table_lines.append(candidate)
                    index += 1
                    continue
                break
            table_html = _markdown_table_to_html(table_lines, table_meta=table_meta)
            if table_html:
                parts.append(table_html)
            continue

        if _TABLE_META_RE.match(stripped):
            index += 1
            continue

        if stripped.startswith("```"):
            flush_list()
            fence_lang = stripped[3:].strip().lower()
            content_lines: list[str] = []
            index += 1
            while index < len(lines):
                if lines[index].strip().startswith("```"):
                    index += 1
                    break
                content_lines.append(lines[index])
                index += 1
            content = "\n".join(content_lines)
            if fence_lang == "mermaid" or content.strip().lower().startswith("pie"):
                parts.append(
                    mermaid_pie_block_to_html(
                        content if fence_lang == "mermaid" else f"pie\n{content}"
                    )
                )
            else:
                escaped = html.escape(content)
                parts.append(f'<pre class="xm-code-block">{escaped}</pre>')
            continue

        if is_mermaid_pie_fence_open(line):
            flush_list()
            content, next_index = collect_mermaid_fence_block(lines, index)
            parts.append(mermaid_pie_block_to_html(content))
            index = next_index
            continue

        if stripped.lower() == "pie":
            flush_list()
            block_text, next_index = collect_mermaid_pie_block(lines, index)
            parts.append(mermaid_pie_block_to_html(block_text))
            index = next_index
            continue

        if (
            is_chart_section_caption(line)
            and index + 1 < len(lines)
            and lines[index + 1].strip().lower() == "pie"
        ):
            flush_list()
            parts.append(
                f'<h3 class="xm-h3 xm-section">{_inline_markdown(stripped)}</h3>'
            )
            block_text, next_index = collect_mermaid_pie_block(lines, index + 1)
            parts.append(mermaid_pie_block_to_html(block_text))
            index = next_index
            continue

        if (
            _is_section_caption(line)
            and index + 1 < len(lines)
            and _is_columnar_line(lines[index + 1])
        ):
            flush_list()
            parts.append(
                f'<h3 class="xm-h3 xm-section">{_inline_markdown(stripped)}</h3>'
            )
            index += 1
            continue

        if _is_columnar_line(line):
            flush_list()
            aligned_rows, next_index = _collect_aligned_table_lines(lines, index)
            if aligned_rows:
                parts.append(_rows_to_table_html(aligned_rows, first_row_header=True))
                index = next_index
                continue

        if not stripped:
            flush_list()
            index += 1
            continue

        if _is_hr_line(line):
            flush_list()
            parts.append('<hr class="xm-hr" />')
            index += 1
            continue

        notice = _notice_html(stripped)
        if notice:
            flush_list()
            parts.append(notice)
            index += 1
            continue

        if stripped.startswith(">"):
            flush_list()
            quote_bits: list[str] = []
            while index < len(lines):
                q = lines[index].rstrip()
                qs = q.strip()
                if not qs.startswith(">"):
                    break
                body = re.sub(r"^>\s?", "", qs)
                quote_bits.append(_inline_markdown(body) if body else "")
                index += 1
            inner = "<br/>".join(quote_bits)
            parts.append(f'<blockquote class="xm-quote">{inner}</blockquote>')
            continue

        heading = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if heading:
            flush_list()
            level = min(len(heading.group(1)), 6)
            tag = f"h{level}"
            parts.append(
                f'<{tag} class="xm-h{level}">{_inline_markdown(heading.group(2))}</{tag}>'
            )
            index += 1
            continue

        parsed = _parse_list_item(stripped)
        if parsed is not None:
            kind, inner = parsed
            level = _leading_indent_level(raw)
            list_items.append((level, kind, inner))
            index += 1
            continue

        flush_list()
        parts.append(f'<p class="xm-p">{_inline_markdown(stripped)}</p>')
        index += 1

    flush_list()
    return "".join(parts) if parts else ""


def chat_plain_to_html(plain: str) -> str:
    """将对话纯文本（含「你 / 小泰」分段）转为 HTML。"""
    text = str(plain or "").strip()
    if not text:
        return ""
    if re.match(r"^(你|小泰|思考)\n", text):
        text = "\n" + text

    sections: list[str] = []
    pattern = re.compile(r"\n(你|小泰|思考)\n")
    pos = 0
    label_class = {"你": "xm-user", "小泰": "xm-assistant", "思考": "xm-thinking"}

    for match in pattern.finditer(text):
        before = text[pos : match.start()].strip()
        if before:
            sections.append(_markdown_block_to_html(before))

        label = match.group(1)
        pos = match.end()

        next_match = pattern.search(text, pos)
        end = next_match.start() if next_match else len(text)
        body = text[pos:end].strip()
        pos = end

        if label == "你":
            sections.append('<div class="xm-user-row">')
            sections.append(f'<div class="xm-user-label">{label}</div>')
            if body:
                sections.append(
                    f'<div class="xm-user-bubble">{_markdown_block_to_html(body)}</div>'
                )
            sections.append("</div>")
        elif label == "思考":
            sections.append('<div class="xm-thinking-wrap">')
            sections.append(f'<div class="{label_class[label]}">{label}</div>')
            if body:
                sections.append(
                    f'<div class="xm-thinking-body">{_markdown_block_to_html(body)}</div>'
                )
            sections.append("</div>")
        else:
            sections.append('<div class="xm-assistant-row">')
            sections.append(f'<div class="{label_class[label]}">{label}</div>')
            if body:
                sections.append(
                    '<div class="xm-assistant-card">'
                    f'<div class="xm-assistant-body">{_markdown_block_to_html(body)}</div>'
                    "</div>"
                )
            sections.append("</div>")

    tail = text[pos:].strip()
    if tail:
        sections.append(_markdown_block_to_html(tail))

    body_html = "".join(sections)
    return f'<div class="xm-chat">{body_html}</div>'


def text_needs_markdown_render(text: str) -> bool:
    body = str(text or "")
    if not body:
        return False
    if any(
        marker in body
        for marker in (
            "|",
            "```",
            "【",
            "**",
            "~~",
            "---",
            "<!--",
            "](",
            "![",
            "`",
        )
    ):
        return True
    if re.search(r"^#{1,6}\s", body, re.MULTILINE):
        return True
    if re.search(
        r"^(\s*[-*•]\s+(\[[ xX]\]\s+)?|\s*\d+[.)]\s+|\s*>\s?)",
        body,
        re.MULTILINE,
    ):
        return True
    if re.search(r"(?<![A-Za-z0-9_])_[^_\s].+?_(?![A-Za-z0-9_])", body):
        return True
    if re.search(r"https?://\S+", body):
        return True
    return False


def _unwrap_xm_chat_inner(full_html: str) -> str:
    text = str(full_html or "").strip()
    prefix = '<div class="xm-chat">'
    if text.startswith(prefix) and text.endswith("</div>"):
        return text[len(prefix) : -len("</div>")]
    return text


def chat_prefix_to_html(
    prefix_plain: str,
    *,
    collapse_thinking: bool = False,
) -> str:
    """渲染助手段之前的用户/思考区（HTML 片段，不含 xm-chat 外壳与助手正文）。"""
    text = str(prefix_plain or "").rstrip()
    if not text:
        return ""
    normalized = text if text.startswith("\n") else "\n" + text
    probe = chat_plain_to_html(normalized + "\n小泰\n")
    inner = _unwrap_xm_chat_inner(probe)
    marker = '<div class="xm-assistant-row">'
    pos = inner.rfind(marker)
    if pos >= 0:
        inner = inner[:pos]
    if collapse_thinking:
        inner = inner.replace(
            'class="xm-thinking-wrap"',
            'class="xm-thinking-wrap xm-thinking-collapsed"',
            1,
        )
    return inner


def build_assistant_message_html(
    body_plain: str,
    *,
    cursor: bool = False,
    markdown: bool | None = None,
) -> str:
    """助手单条消息 HTML（含标签与卡片）。"""
    body = str(body_plain or "")
    use_markdown = text_needs_markdown_render(body) if markdown is None else markdown
    caret = '<span class="xm-cursor">▍</span>' if cursor else ""
    if use_markdown:
        src = prepare_streaming_markdown_source(body) if cursor else body
        inner = _markdown_block_to_html(src) + caret
    else:
        escaped = html.escape(body).replace("\n", "<br/>")
        inner = f'<div class="xm-plain-stream">{escaped}{caret}</div>'
    return (
        '<div class="xm-assistant-row">'
        '<div class="xm-assistant">小泰</div>'
        f'<div class="xm-assistant-card"><div class="xm-assistant-body">{inner}</div></div>'
        "</div>"
    )


def compose_chat_html(prefix_html: str, assistant_html: str) -> str:
    return f'<div class="xm-chat">{prefix_html}{assistant_html}</div>'


def xiaotai_markdown_document_style(*, variant: str = "chat") -> str:
    t = global_theme_manager.tokens
    ui = font_stack("ui")
    mono = font_stack("mono")
    base = f"""
    body {{
        color: {t.text_primary};
        font-size: {CHAT_BODY_PX}px;
        line-height: 1.7;
        font-family: {ui};
        margin: 0;
        padding: 0;
    }}
    .xm-chat {{ margin: 0; padding: 0; }}
    .xm-user-row {{
        margin: 8px 0 12px 0;
        text-align: right;
    }}
    .xm-user-label {{
        color: {t.text_muted};
        font-size: 11px;
        font-weight: 500;
        margin: 0 0 3px 0;
        letter-spacing: 0.02em;
    }}
    .xm-user-bubble {{
        display: inline-block;
        max-width: 88%;
        text-align: left;
        background: {t.accent_soft};
        border: none;
        border-radius: 12px 12px 2px 12px;
        padding: 8px 12px;
        color: {t.text_primary};
        font-size: {CHAT_BODY_PX}px;
        line-height: 1.7;
        font-family: {ui};
    }}
    .xm-assistant-row {{
        margin: 6px 0 10px 0;
    }}
    .xm-assistant {{
        color: {t.text_muted};
        font-size: 11px;
        font-weight: 500;
        margin: 0 0 4px 2px;
        letter-spacing: 0.02em;
    }}
    .xm-assistant-card {{
        background: transparent;
        border: none;
        border-radius: 0;
        padding: 0 2px 4px 2px;
        max-width: 100%;
    }}
    .xm-assistant-body {{
        margin: 0;
        font-family: {ui};
        font-size: {CHAT_BODY_PX}px;
        line-height: 1.7;
    }}
    .xm-thinking-wrap {{
        margin: 10px 0;
        padding: 8px 10px;
        border-radius: 8px;
        background: {t.code_bg};
        border: 1px dashed {t.code_border};
    }}
    .xm-thinking-collapsed {{
        max-height: 72px;
        overflow: hidden;
        opacity: 0.72;
    }}
    .xm-plain-stream {{
        line-height: 1.7;
        word-break: break-word;
        white-space: normal;
        font-family: {ui};
        font-size: {CHAT_BODY_PX}px;
    }}
    .xm-cursor {{
        color: {t.accent};
        font-weight: 700;
        margin-left: 1px;
    }}
    .xm-thinking {{
        color: {t.text_secondary};
        font-size: 11px;
        font-weight: 600;
        margin: 0 0 4px 0;
        letter-spacing: 0.02em;
    }}
    .xm-thinking-body {{
        color: {t.text_secondary};
        font-size: 13px;
        line-height: 1.65;
        font-family: {ui};
    }}
    .xm-notice {{
        margin: 8px 0;
        padding: 8px 12px;
        border-radius: 8px;
        font-size: 13px;
        line-height: 1.55;
        font-family: {ui};
    }}
    .xm-notice-info {{
        background: {t.accent_soft};
        border: none;
        border-radius: 6px;
        color: {t.text_primary};
    }}
    .xm-notice-error {{
        background: rgba(240, 62, 62, 0.08);
        border: none;
        border-radius: 6px;
        color: {t.error_text};
    }}
    .xm-kicker {{
        color: {t.text_secondary};
        font-size: 13px;
        font-weight: 600;
        margin: 10px 0 4px 0;
        padding: 0;
        background: transparent;
        border: none;
    }}
    .xm-notice-title {{
        color: {t.text_secondary};
        font-weight: 600;
        background: transparent;
        border: none;
        padding: 0;
    }}
    .xm-quote {{
        margin: 6px 0 10px 0;
        padding: 4px 0 4px 12px;
        border-left: 2px solid {t.alm_table_border};
        color: {t.text_secondary};
        line-height: 1.65;
        background: transparent;
    }}
    .xm-hr {{
        border: none;
        border-top: 1px solid {t.alm_table_border};
        margin: 12px 0;
    }}
    a {{
        color: {t.link_accent};
        text-decoration: none;
    }}
    .xm-p {{
        margin: 0 0 10px 0;
        line-height: 1.7;
        font-size: {CHAT_BODY_PX}px;
    }}
    .xm-h1 {{
        color: {t.text_primary};
        font-size: 17px;
        font-weight: 700;
        margin: 4px 0 10px 0;
        line-height: 1.4;
        padding: 0;
        border: none;
        letter-spacing: -0.01em;
    }}
    .xm-h2 {{
        color: {t.text_primary};
        font-size: 15px;
        font-weight: 700;
        margin: 14px 0 8px 0;
        line-height: 1.45;
        padding: 0;
        border: none;
    }}
    .xm-h3 {{
        color: {t.text_primary};
        font-size: 14px;
        font-weight: 650;
        margin: 12px 0 6px 0;
        line-height: 1.45;
        padding: 0;
        border: none;
    }}
    .xm-h4 {{
        color: {t.text_primary};
        font-size: 14px;
        font-weight: 600;
        margin: 12px 0 6px 0;
        line-height: 1.45;
    }}
    .xm-h5 {{
        color: {t.text_secondary};
        font-size: 13px;
        font-weight: 600;
        margin: 10px 0 6px 0;
    }}
    .xm-h6 {{
        color: {t.text_secondary};
        font-size: 13px;
        font-weight: 600;
        margin: 8px 0 4px 0;
    }}
    .xm-section {{
        color: {t.text_secondary};
        font-size: 13px;
        font-weight: 600;
        margin: 12px 0 6px 0;
    }}
    .xm-section-num {{
        margin: 0;
    }}
    .xm-section-badge {{
        display: inline-block;
        min-width: 1.4em;
        text-align: center;
        font-size: 12px;
        font-weight: 700;
        color: {t.accent};
        background: {t.accent_soft};
        border: 1px solid {t.accent_border};
        border-radius: 4px;
        padding: 1px 6px;
        margin-right: 8px;
        line-height: 1.3;
    }}
    .xm-list {{
        margin: 2px 0 12px 0;
        padding-left: 1.35em;
        color: {t.text_primary};
    }}
    .xm-list-ul {{
        list-style-type: disc;
    }}
    .xm-list-ol {{
        list-style-type: decimal;
        padding-left: 1.6em;
    }}
    .xm-list-nest-1, .xm-list-nest-2, .xm-list-nest-3 {{
        margin: 4px 0 4px 0;
    }}
    .xm-li {{
        margin: 5px 0;
        line-height: 1.7;
        padding-left: 2px;
    }}
    .xm-task {{
        color: {t.text_secondary};
        font-size: 13px;
    }}
    .xm-del {{
        color: {t.text_secondary};
        text-decoration: line-through;
    }}
    .xm-table-wrap {{
        margin: 8px 0 12px 0;
        overflow-x: auto;
        -qt-block-indent: 0;
        border-radius: 8px;
        border: 1px solid {t.alm_table_border};
        max-width: 100%;
    }}
    table.xm-table {{
        border-collapse: collapse;
        width: max-content;
        min-width: 100%;
        font-size: 13px;
        font-family: {ui};
        background: {t.popup_bg};
    }}
    table.xm-table th {{
        background: {t.alm_table_header_bg};
        color: {t.text_primary};
        font-weight: 600;
        text-align: left;
        padding: 8px 10px;
        border-bottom: 1px solid {t.alm_table_header_border};
        white-space: nowrap;
        max-width: 280px;
    }}
    table.xm-table td {{
        color: {t.text_primary};
        padding: 7px 10px;
        border-bottom: 1px solid {t.row_divider};
        vertical-align: top;
        max-width: 320px;
        white-space: normal;
        line-height: 1.5;
    }}
    /* Qt 不支持 nth-child / 不可靠 last-child；用 class 代替 */
    table.xm-table tbody tr.xm-tr-last td {{
        border-bottom: none;
    }}
    table.xm-table tbody tr.xm-row-focus td {{
        background: {t.accent_soft} !important;
        border-bottom-color: {t.accent_border};
    }}
    table.xm-table-workload th.xm-col-idx,
    table.xm-table-workload td.xm-col-idx {{
        text-align: center;
        width: 3.2em;
    }}
    table.xm-table-workload th.xm-col-name,
    table.xm-table-workload td.xm-col-name {{
        text-align: left;
        min-width: 5.5em;
    }}
    .xm-chart-wrap {{
        margin: 10px 0 14px 0;
        text-align: center;
    }}
    img.xm-chart-img {{
        max-width: 100%;
        height: auto;
        border-radius: 8px;
        border: 1px solid {t.alm_table_border};
        background: {t.popup_bg};
    }}
    pre.xm-code-block {{
        margin: 8px 0;
        padding: 10px 12px;
        border-radius: 6px;
        background: {t.code_bg};
        color: {t.code_text};
        border: 1px solid {t.code_border};
        font-family: {mono};
        font-size: {CHAT_CODE_PX}px;
        line-height: 1.55;
        white-space: pre-wrap;
    }}
    code.xm-code {{
        background: {t.code_bg};
        color: {t.code_text};
        border: 1px solid {t.code_border};
        border-radius: 4px;
        padding: 1px 5px;
        font-family: {mono};
        font-size: {CHAT_CODE_PX}px;
    }}
    strong {{ color: {t.text_primary}; font-weight: 700; }}
    em {{ color: {t.text_secondary}; font-style: italic; }}
    """
    if str(variant or "").strip().lower() != "document":
        return base
    return (
        base
        + f"""
    .xm-doc {{
        padding: 0;
        max-width: 100%;
    }}
    .xm-doc .xm-h1 {{
        font-size: 20px;
        margin: 0 0 14px 0;
        padding: 0;
        border: none;
    }}
    .xm-doc .xm-h2 {{
        font-size: 16px;
        margin: 18px 0 10px 0;
    }}
    .xm-doc .xm-h3 {{
        font-size: 15px;
        margin: 16px 0 8px 0;
    }}
    .xm-doc .xm-table-wrap {{
        margin: 12px 0 16px 0;
        overflow-x: auto;
    }}
    .xm-doc table.xm-table {{
        width: max-content;
        min-width: 100%;
        font-size: 12px;
    }}
    .xm-doc table.xm-table th,
    .xm-doc table.xm-table td {{
        padding: 8px 12px;
    }}
    .xm-doc .xm-p {{
        margin: 0 0 12px 0;
    }}
    """
    )
