"""共享日志 body QTextLayout 构建（paint / sizeHint / hitTest / 选区绘制复用）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QTextCharFormat, QTextLayout, QTextLine, QTextOption


def parse_log_text(text: str) -> tuple[str, str, str]:
    """解析 format_log_entry 输出 "[ts] KIND  body" 为 (ts, kind, body)。"""
    ts_end = text.find("] ")
    if ts_end > 0 and text.startswith("["):
        ts_seg = text[: ts_end + 1]
        rest = text[ts_end + 2:]
    else:
        return "", "", text
    kind_end = rest.find("  ")
    if kind_end > 0:
        return ts_seg, rest[:kind_end], rest[kind_end + 2:]
    return ts_seg, "", rest


def prefix_char_length(ts_seg: str, kind_seg: str) -> int:
    """展示文本中前缀（时间戳+类型+分隔）占用的字符数。"""
    if not ts_seg and not kind_seg:
        return 0
    if kind_seg:
        return len(ts_seg) + 1 + len(kind_seg) + 2
    return len(ts_seg) + 1


@dataclass(frozen=True)
class BodyLayoutResult:
    layout: QTextLayout
    height: int
    line_count: int


def _build_formats(
    body: str,
    base_color: QColor,
    keyword: str,
) -> list[QTextLayout.FormatRange]:
    """构建 FormatRange 列表：默认前景 + 搜索高亮（选中背景在绘制时单独处理）。"""
    formats: list[QTextLayout.FormatRange] = []

    default_fmt = QTextCharFormat()
    default_fmt.setForeground(base_color)
    base_range = QTextLayout.FormatRange()
    base_range.start = 0
    base_range.length = len(body)
    base_range.format = default_fmt
    formats.append(base_range)

    kw = (keyword or "").lower()
    if kw:
        hl_fmt = QTextCharFormat()
        hl_fmt.setBackground(QColor("#FFD54F"))
        hl_fmt.setForeground(QColor("#000000"))
        body_lower = body.lower()
        pos = 0
        while True:
            hit = body_lower.find(kw, pos)
            if hit < 0:
                break
            fmt_range = QTextLayout.FormatRange()
            fmt_range.start = hit
            fmt_range.length = len(kw)
            fmt_range.format = hl_fmt
            formats.append(fmt_range)
            pos = hit + len(kw)

    return formats


def build_body_layout(
    body: str,
    font: QFont,
    wrap_width: int,
    *,
    keyword: str = "",
    base_color: QColor,
) -> BodyLayoutResult:
    """构建并完成换行的 body QTextLayout（行位置为相对坐标，draw 时传 rect 左上角）。"""
    if not body:
        return BodyLayoutResult(QTextLayout("", font), 0, 0)

    layout = QTextLayout(body, font)
    opt = layout.textOption()
    opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    opt.setAlignment(Qt.AlignmentFlag.AlignLeft)
    layout.setTextOption(opt)

    formats = _build_formats(
        body,
        base_color,
        keyword,
    )
    # setFormats 须在 beginLayout 之前，否则 draw 时正文不可见（PyQt6）
    layout.setFormats(formats)

    fm = QFontMetrics(font)
    line_spacing = fm.lineSpacing()
    wrap_w = max(80, int(wrap_width))

    layout.beginLayout()
    line_y = 0
    line_count = 0
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(float(wrap_w))
        line.setPosition(QPointF(0.0, float(line_y)))
        line_y += line_spacing
        line_count += 1
    layout.endLayout()

    height = line_y if line_count > 0 else 0
    return BodyLayoutResult(layout, height, line_count)


def body_height(body: str, font: QFont, wrap_width: int) -> int:
    """仅计算 body 换行高度（与 build_body_layout 一致）。"""
    if not body:
        return 0
    result = build_body_layout(
        body,
        font,
        wrap_width,
        keyword="",
        base_color=QColor("#ffffff"),
    )
    return result.height


def draw_body_layout(
    painter,
    layout_result: BodyLayoutResult,
    top_left: QPointF,
    clip_rect=None,
    *,
    selection_ranges: Optional[list[tuple[int, int]]] = None,
    selection_bg: Optional[QColor] = None,
) -> None:
    """在 painter 上绘制 body layout；top_left 为 body 区域左上角。"""
    if layout_result.line_count <= 0:
        return
    painter.save()
    if clip_rect is not None:
        painter.setClipRect(clip_rect)

    if selection_ranges and selection_bg is not None:
        layout = layout_result.layout
        fm = QFontMetrics(layout.font())
        line_spacing = fm.lineSpacing()
        for start, length in selection_ranges:
            if length <= 0:
                continue
            end = start + length
            for i in range(layout_result.line_count):
                line = layout.lineAt(i)
                if not line.isValid():
                    continue
                line_start = line.textStart()
                line_end = line_start + line.textLength()
                if end <= line_start or start >= line_end:
                    continue
                seg_start_in_line = max(start, line_start) - line_start
                seg_end_in_line = min(end, line_end) - line_start
                x1, _ = line.cursorToX(seg_start_in_line)
                x2, _ = line.cursorToX(seg_end_in_line)
                ly = line.position().y()
                painter.fillRect(
                    int(x1 + top_left.x()),
                    int(ly + top_left.y()),
                    int(x2 - x1),
                    int(line_spacing),
                    selection_bg,
                )

    layout_result.layout.draw(painter, top_left)
    painter.restore()


def hit_test_body(
    body: str,
    font: QFont,
    wrap_width: int,
    local_x: float,
    local_y: float,
    *,
    keyword: str = "",
    base_color: QColor,
) -> int:
    """将 body 区域内局部坐标映射为字符偏移；失败返回 -1。"""
    if not body:
        return 0
    result = build_body_layout(body, font, wrap_width, keyword=keyword, base_color=base_color)
    layout = result.layout
    for i in range(result.line_count):
        line = layout.lineAt(i)
        if not line.isValid():
            continue
        rect = line.naturalTextRect().translated(line.position())
        if local_y < rect.top() - 1:
            continue
        if local_y > rect.bottom() + 1:
            continue
        x_in_line = local_x - rect.left()
        pos = line.xToCursor(x_in_line, QTextLine.CursorPosition.CursorBetweenCharacters)
        if pos >= 0:
            return pos
    if result.line_count > 0:
        last = layout.lineAt(result.line_count - 1)
        if last.isValid():
            return last.textStart() + last.textLength()
    return len(body)
