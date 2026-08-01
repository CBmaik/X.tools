"""测试管理对话区文件卡片：类型徽章 HTML + 助手产物路径解析。"""

from __future__ import annotations

import html
import os
import re
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
_PDF_EXTS = {".pdf"}
_WORD_EXTS = {".docx"}
_LEGACY_WORD_EXTS = {".doc"}
_EXCEL_BOOK_EXTS = {".xlsx", ".xls"}
_CSV_EXTS = {".csv"}
_MARKDOWN_EXTS = {".md", ".markdown"}
_PLAIN_TEXT_EXTS = {".txt", ".md", ".csv", ".markdown"}
# UI 卡片：csv 归 excel；.doc 与 .docx 均显示为 word
_EXCEL_EXTS = _EXCEL_BOOK_EXTS | _CSV_EXTS

_EXT_ALT = r"docx?|xlsx?|xls|pdf|csv|png|jpe?g|gif|webp|bmp|md|markdown"

# file:///...、Windows 盘符路径、反引号路径、[文件] 标记
_RE_MD_FILE_LINK = re.compile(
    rf"\[([^\]]*)\]\((file:///[^)\s]+|/[^\s)]+\.(?:{_EXT_ALT})|[A-Za-z]:\\[^)\s]+)\)",
    re.IGNORECASE,
)
_RE_FILE_URI = re.compile(r"file:///([^\s\)\]\"'`<>]+)", re.IGNORECASE)
_RE_WIN_PATH = re.compile(
    rf"(?<![\w/])([A-Za-z]:\\(?:[^\s\"'`<>|]+\\)*[^\s\"'`<>|]+\.(?:{_EXT_ALT}))",
    re.IGNORECASE,
)
_RE_BACKTICK_PATH = re.compile(
    rf"`([^`\n]+\.(?:{_EXT_ALT}))`",
    re.IGNORECASE,
)
_RE_FILE_MARK = re.compile(
    r"\[文件\]\s*([^\n]+)",
    re.IGNORECASE,
)
_RE_GENERATED = re.compile(
    rf"(?:已生成|导出为|输出文件|保存到|写入|更新|覆盖)\s*[「『\"]?([^\s「」『』\"']+\.(?:{_EXT_ALT}))",
    re.IGNORECASE,
)


def kind_for_ext(ext: str, *, for_extract: bool = False) -> str:
    """按扩展名归类。for_extract=True 时区分 word_legacy，并把 csv/md 归为 text。"""
    e = str(ext or "").strip().lower()
    if e and not e.startswith("."):
        e = f".{e}"
    if e in _IMAGE_EXTS:
        return "image"
    if e in _PDF_EXTS:
        return "pdf"
    if e in _WORD_EXTS:
        return "word"
    if e in _LEGACY_WORD_EXTS:
        return "word_legacy" if for_extract else "word"
    if for_extract:
        if e in _EXCEL_BOOK_EXTS:
            return "excel"
        if e in _PLAIN_TEXT_EXTS:
            return "text"
        return "unknown"
    if e in _EXCEL_EXTS:
        return "excel"
    if e in _MARKDOWN_EXTS:
        return "markdown"
    return "file"


def kind_for_path(path: str, *, for_extract: bool = False) -> str:
    return kind_for_ext(Path(path).suffix.lower(), for_extract=for_extract)


def badge_label(kind: str) -> str:
    return {
        "pdf": "PDF",
        "word": "W",
        "word_legacy": "W",
        "excel": "XLS",
        "image": "IMG",
        "markdown": "MD",
        "text": "TXT",
        "file": "FILE",
    }.get(kind, "FILE")


def format_size(nbytes: int | None) -> str:
    if nbytes is None or nbytes < 0:
        return ""
    if nbytes < 1024:
        return f"{nbytes} B"
    if nbytes < 1024 * 1024:
        return f"{nbytes / 1024:.1f} KB"
    return f"{nbytes / (1024 * 1024):.1f} MB"


def elide_name(name: str, max_chars: int = 22) -> str:
    text = str(name or "")
    if len(text) <= max_chars:
        return text
    stem, ext = os.path.splitext(text)
    keep = max(4, max_chars - len(ext) - 1)
    return f"{stem[:keep]}…{ext}"


def safe_file_size(path: str) -> int | None:
    """返回普通文件字节数；不可读或不存在时为 None。"""
    try:
        p = Path(path)
        if p.is_file():
            return int(p.stat().st_size)
    except OSError:
        pass
    return None


# 兼容旧私有名
_file_size = safe_file_size


def normalize_local_path(raw: str) -> str:
    text = str(raw or "").strip().strip("\"'`")
    if not text:
        return ""
    if text.lower().startswith("file:"):
        parsed = urlparse(text)
        path = unquote(parsed.path or "")
        # Windows: /C:/Users/... → C:/Users/...
        if re.match(r"^/[A-Za-z]:/", path):
            path = path[1:]
        path = path.replace("/", "\\") if os.name == "nt" else path
        return path
    return text


def open_href_for_path(path: str) -> str:
    """自定义协议，供 QTextBrowser.anchorClicked 打开本地文件。"""
    return "tm-open://" + quote(path.replace("\\", "/"), safe="/:")


def path_from_open_href(href: str) -> str:
    """从 tm-open / file 链接还原本地路径。"""
    text = str(href or "").strip()
    if not text:
        return ""
    low = text.lower()
    if low.startswith("tm-open:"):
        rest = unquote(text.split(":", 1)[1])
        rest = rest.lstrip("/")
        if os.name == "nt":
            rest = rest.replace("/", "\\")
        return rest
    if low.startswith("file:"):
        return normalize_local_path(text)
    return normalize_local_path(text)


def file_card_html(
    *,
    name: str,
    path: str = "",
    kind: str | None = None,
    size_label: str = "",
    clickable: bool = True,
) -> str:
    resolved_kind = kind or kind_for_path(path or name)
    badge = html.escape(badge_label(resolved_kind))
    title = html.escape(elide_name(name))
    meta = html.escape(size_label or resolved_kind.upper())
    tip = html.escape(path or name)
    inner = (
        f'<span class="tm-fcard-badge" data-kind="{html.escape(resolved_kind)}">{badge}</span>'
        f'<span class="tm-fcard-meta">'
        f'<span class="tm-fcard-name">{title}</span>'
        f'<span class="tm-fcard-sub">{meta}</span>'
        f"</span>"
    )
    if clickable and path:
        href = open_href_for_path(path)
        return (
            f'<a class="tm-fcard" href="{href}" title="{tip}">{inner}</a>'
        )
    return f'<span class="tm-fcard tm-fcard-static" title="{tip}">{inner}</span>'


def file_cards_grid_html(
    items: list[dict[str, str]],
    *,
    clickable: bool = True,
) -> str:
    if not items:
        return ""
    cards: list[str] = []
    for item in items:
        name = str(item.get("name") or "").strip()
        path = str(item.get("path") or "").strip()
        if not name and not path:
            continue
        if not name:
            name = Path(path).name
        kind = str(item.get("kind") or "") or None
        size = str(item.get("size") or "")
        if not size and path:
            size = format_size(safe_file_size(path))
        cards.append(
            file_card_html(
                name=name,
                path=path,
                kind=kind,
                size_label=size,
                clickable=clickable and bool(path),
            )
        )
    if not cards:
        return ""
    return f'<div class="tm-fcard-grid">{"".join(cards)}</div>'


def cards_from_attachment_paths(paths: list[str]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for raw in paths:
        path = normalize_local_path(raw)
        if not path:
            continue
        items.append(
            {
                "name": Path(path).name,
                "path": path,
                "kind": kind_for_path(path),
                "size": format_size(safe_file_size(path)),
            }
        )
    return items


def extract_artifact_paths(text: str) -> list[str]:
    """从助手正文抽取本地/可打开文件路径（去重保序）。"""
    body = str(text or "")
    found: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        path = normalize_local_path(raw)
        if not path:
            return
        key = path.lower()
        if key in seen:
            return
        if not Path(path).suffix:
            return
        seen.add(key)
        found.append(path)

    for m in _RE_MD_FILE_LINK.finditer(body):
        _add(m.group(2))
    for m in _RE_FILE_URI.finditer(body):
        _add("file:///" + m.group(1))
    for m in _RE_WIN_PATH.finditer(body):
        _add(m.group(1))
    for m in _RE_BACKTICK_PATH.finditer(body):
        _add(m.group(1))
    for m in _RE_FILE_MARK.finditer(body):
        _add(m.group(1).strip())
    for m in _RE_GENERATED.finditer(body):
        _add(m.group(1).strip())

    return found


def merge_artifact_cards(
    text: str,
    extra_paths: list[str] | None = None,
) -> list[dict[str, str]]:
    """正文解析 ∪ 宿主写入路径，去重保序。"""
    seen: set[str] = set()
    items: list[dict[str, str]] = []

    def _add(path: str) -> None:
        raw = str(path or "").strip()
        if not raw:
            return
        key = raw.lower()
        if key in seen:
            return
        name = Path(raw).name
        is_abs = os.path.isabs(raw) or raw.lower().startswith("\\\\")
        if is_abs and not Path(raw).is_file():
            return
        seen.add(key)
        size = format_size(safe_file_size(raw)) if is_abs else kind_for_path(raw).upper()
        items.append(
            {
                "name": name,
                "path": raw if is_abs else "",
                "kind": kind_for_path(raw),
                "size": size or kind_for_path(raw).upper(),
            }
        )

    for card in artifact_cards_from_text(text):
        p = str(card.get("path") or "").strip()
        if p:
            _add(p)
        else:
            # 相对名无 path 的保留
            name = str(card.get("name") or "").strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                items.append(card)
    for raw in extra_paths or []:
        _add(str(raw))
    return items


def artifact_cards_from_text(text: str) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for path in extract_artifact_paths(text):
        name = Path(path).name
        is_abs = os.path.isabs(path) or path.lower().startswith("\\\\")
        # 绝对路径必须真实存在，避免模型臆造路径时出现可点假卡片
        if is_abs and not Path(path).is_file():
            continue
        size = format_size(safe_file_size(path)) if is_abs else kind_for_path(path).upper()
        items.append(
            {
                "name": name,
                "path": path if is_abs else "",
                "kind": kind_for_path(path),
                "size": size or kind_for_path(path).upper(),
            }
        )
    return items
