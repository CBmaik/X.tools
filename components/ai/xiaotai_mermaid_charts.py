from __future__ import annotations

import base64
import html
import math
import re
from components.alm.theme_bridge import global_theme_manager

_PIE_SLICE_RE = re.compile(
    r'^["\']?([^"\':]+)["\']?\s*:\s*(\d+(?:\.\d+)?)\s*$'
)
_CHART_CAPTION_RE = re.compile(r"(分布图|占比图|饼图|状态图|chart)", re.IGNORECASE)


def _slice_color(label: str, index: int) -> str:
    text = str(label or "")
    lower = text.lower()
    if "done" in lower or "完成" in text:
        return "#34c759"
    if "progress" in lower or "进行" in text:
        return "#ff9500"
    if "to_do" in lower or "未开始" in text or "待办" in text:
        return "#007aff"
    palette = ("#007aff", "#ff9500", "#34c759", "#ff6723", "#5856d6", "#5ac8fa")
    return palette[index % len(palette)]


def parse_mermaid_pie_block(text: str) -> dict[str, object] | None:
    """解析 Mermaid pie 块（含或不含首行 pie）。"""
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return None
    start = 0
    if lines[0].lower() == "pie":
        start = 1
    title = ""
    slices: list[tuple[str, float]] = []
    for line in lines[start:]:
        if line.lower().startswith("title "):
            title = line[6:].strip()
            continue
        match = _PIE_SLICE_RE.match(line)
        if match:
            slices.append((match.group(1).strip(), float(match.group(2))))
    if not slices:
        return None
    return {"title": title, "slices": slices}


def _arc_path(cx: float, cy: float, radius: float, start_deg: float, end_deg: float) -> str:
    if end_deg - start_deg >= 359.99:
        return (
            f"M {cx - radius},{cy} "
            f"A {radius},{radius} 0 1,1 {cx + radius},{cy} "
            f"A {radius},{radius} 0 1,1 {cx - radius},{cy} Z"
        )

    def polar(deg: float) -> tuple[float, float]:
        rad = math.radians(deg - 90)
        return cx + radius * math.cos(rad), cy + radius * math.sin(rad)

    x1, y1 = polar(start_deg)
    x2, y2 = polar(end_deg)
    large = 1 if end_deg - start_deg > 180 else 0
    return (
        f"M {cx:.2f},{cy:.2f} L {x1:.2f},{y1:.2f} "
        f"A {radius},{radius} 0 {large},1 {x2:.2f},{y2:.2f} Z"
    )


def build_pie_chart_svg(title: str, slices: list[tuple[str, float]]) -> str:
    positive = [(label, value) for label, value in slices if value > 0]
    total = sum(value for _, value in positive)
    if total <= 0:
        return ""

    tokens = global_theme_manager.tokens
    width, height = 380, 268
    cx, cy, radius = 108, 142, 78
    start_deg = 0.0
    paths: list[str] = []
    legend_rows: list[str] = []

    for index, (label, value) in enumerate(positive):
        sweep = 360.0 * value / total
        color = _slice_color(label, index)
        if sweep >= 359.99:
            paths.append(
                f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="{color}" '
                f'stroke="{tokens.popup_bg}" stroke-width="1"/>'
            )
        else:
            paths.append(
                f'<path d="{_arc_path(cx, cy, radius, start_deg, start_deg + sweep)}" '
                f'fill="{color}" stroke="{tokens.popup_bg}" stroke-width="1"/>'
            )
        start_deg += sweep
        pct = int(round(100 * value / total))
        legend_y = 52 + index * 26
        legend_rows.append(
            f'<rect x="220" y="{legend_y - 10}" width="12" height="12" rx="2" fill="{color}"/>'
            f'<text x="240" y="{legend_y}" font-size="12" fill="{tokens.text_primary}">'
            f"{html.escape(label)} — {int(value)} ({pct}%)</text>"
        )

    title_text = html.escape(title or "状态分布")
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" rx="8" fill="{tokens.popup_bg}" '
        f'stroke="{tokens.alm_table_border}" stroke-width="1"/>'
        f'<text x="{width / 2:.0f}" y="28" text-anchor="middle" font-size="13" '
        f'font-weight="600" fill="{tokens.text_primary}">{title_text}</text>'
        f"{''.join(paths)}{''.join(legend_rows)}"
        f"</svg>"
    )


def mermaid_pie_block_to_html(block_text: str) -> str:
    spec = parse_mermaid_pie_block(block_text)
    if not spec:
        escaped = html.escape(block_text)
        return f'<pre class="xm-code-block">{escaped}</pre>'
    svg = build_pie_chart_svg(
        str(spec.get("title", "")),
        list(spec.get("slices") or []),
    )
    if not svg:
        escaped = html.escape(block_text)
        return f'<pre class="xm-code-block">{escaped}</pre>'
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return (
        '<div class="xm-chart-wrap">'
        f'<img class="xm-chart-img" src="data:image/svg+xml;base64,{encoded}" '
        f'width="380" height="268" alt="{html.escape(str(spec.get("title", "图表")))}" />'
        "</div>"
    )


def is_chart_section_caption(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 48:
        return False
    return bool(_CHART_CAPTION_RE.search(stripped))


def collect_mermaid_pie_block(lines: list[str], start: int) -> tuple[str, int]:
    """从 lines[start] 的 pie 行起收集 Mermaid pie 块，返回 (块文本, 下一行索引)。"""
    if start >= len(lines) or lines[start].strip().lower() != "pie":
        return "", start
    collected = [lines[start].rstrip()]
    index = start + 1
    while index < len(lines):
        candidate = lines[index].rstrip()
        stripped = candidate.strip()
        if not stripped:
            break
        if stripped.startswith("```"):
            break
        if stripped.lower() == "pie":
            break
        if stripped.lower().startswith("title ") or _PIE_SLICE_RE.match(stripped):
            collected.append(candidate)
            index += 1
            continue
        break
    return "\n".join(collected), index


def is_mermaid_pie_fence_open(line: str) -> bool:
    stripped = line.strip().lower()
    return stripped.startswith("```") and "mermaid" in stripped


def collect_mermaid_fence_block(lines: list[str], start: int) -> tuple[str, int]:
    """读取 ```mermaid ... ``` 代码块内容。"""
    index = start + 1
    collected: list[str] = []
    while index < len(lines):
        if lines[index].strip().startswith("```"):
            return "\n".join(collected), index + 1
        collected.append(lines[index].rstrip())
        index += 1
    return "\n".join(collected), index
