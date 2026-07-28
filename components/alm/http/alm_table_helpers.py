from __future__ import annotations

import html as html_module
import json
import re
from datetime import date, datetime
from typing import Any


from utils.design_tokens import color


def rgba_from_hex(color: str, alpha: float) -> str:
    normalized = str(color or "").strip()
    if not normalized.startswith("#"):
        return normalized
    hex_value = normalized.lstrip("#")
    if len(hex_value) == 3:
        hex_value = "".join(ch * 2 for ch in hex_value)
    if len(hex_value) != 6:
        return normalized
    try:
        red = int(hex_value[0:2], 16)
        green = int(hex_value[2:4], 16)
        blue = int(hex_value[4:6], 16)
    except ValueError:
        return normalized
    clamped_alpha = max(0.0, min(1.0, alpha))
    return f"rgba({red}, {green}, {blue}, {clamped_alpha:.2f})"


def format_alm_task_status(value) -> str:
    if isinstance(value, dict):
        name = str(value.get("name", "")).strip()
        if name:
            return name
        return json.dumps(value, ensure_ascii=False)
    if value is None:
        return ""
    return str(value).strip()


def _priority_fallback_fg() -> dict[str, str]:
    """每次解析时读当前主题色，避免 import 冻结。"""
    return {
        "普通": color("status-info"),
        "较高": color("status-warning"),
        "较低": color("status-secondary"),
        "高": color("accent"),
        "最高": color("status-danger"),
    }


def _alm_status_theme(
    bg_alpha: float,
    fg_hex: str,
    border_alpha: float = 0.55,
) -> tuple[str, str, str]:
    fg = str(fg_hex).strip()
    border = rgba_from_hex(fg, border_alpha) if fg.startswith("#") else fg
    bg = rgba_from_hex(fg, bg_alpha) if fg.startswith("#") else f"rgba(158, 166, 178, {bg_alpha:.2f})"
    return bg, fg, border


def _alm_status_themes() -> dict[str, tuple[str, str, str]]:
    """状态 pill 色板：调用时解析 design_tokens，跟随深/浅色切换。"""
    return {
        # 工作项（Teal 语义色）
        "未开始": _alm_status_theme(0.14, color("status-info")),
        "进行中": _alm_status_theme(0.14, color("status-warning")),
        "已完成": _alm_status_theme(0.14, color("status-success")),
        # 缺陷
        "测试提交": _alm_status_theme(0.14, color("status-info")),
        "回归通过": _alm_status_theme(0.14, color("status-success")),
        "关闭": _alm_status_theme(0.14, color("status-success")),
        "待回归": _alm_status_theme(0.14, color("status-warning")),
        "修复中": _alm_status_theme(0.14, color("status-warning")),
        "待修复": _alm_status_theme(0.14, color("status-warning")),
        "已修复": _alm_status_theme(0.14, color("status-success")),
        "新建": _alm_status_theme(0.14, color("status-info")),
        "重新打开": _alm_status_theme(0.14, color("status-warning")),
    }


def resolve_alm_status_colors(status: str) -> tuple[str, str, str]:
    """状态描边标签：浅色底 + 彩色文字/边框（缺陷与工作项统一）。"""
    normalized = str(status or "").strip()
    theme = _alm_status_themes().get(normalized)
    if theme is not None:
        return theme
    return _alm_status_theme(0.12, color("status-muted"), border_alpha=0.4)


def normalize_test_plan_case_result_key(value: Any) -> str:
    token = str(value or "").strip().lower()
    if token in {"", "todo", "to_do", "none", "null"}:
        return "todo"
    return token


def format_test_plan_case_result_label(value: Any) -> str:
    token = normalize_test_plan_case_result_key(value)
    labels = {
        "passed": "通过",
        "failed": "失败",
        "blocked": "阻塞",
        "skipped": "跳过",
        "todo": "未执行",
    }
    return labels.get(token, str(value or "").strip() or "未执行")


def resolve_test_plan_case_result_colors(value: Any) -> tuple[str, str, str]:
    """计划用例执行结果标签色（Teal 语义色）。"""
    token = normalize_test_plan_case_result_key(value)
    themes = {
        "passed": _alm_status_theme(0.16, color("status-success")),
        "failed": _alm_status_theme(0.16, color("status-danger")),
        "blocked": _alm_status_theme(0.16, color("status-warning")),
        "skipped": _alm_status_theme(0.14, color("status-muted")),
        "todo": _alm_status_theme(0.14, color("status-info")),
    }
    return themes.get(token, _alm_status_theme(0.12, color("status-muted"), border_alpha=0.4))


def resolve_alm_priority_colors(value: str, bg_color: str = "", fg_color: str = "") -> tuple[str, str, str]:
    """优先级描边标签：透明底 + 彩色文字/边框（与工作项列表一致）。"""
    normalized = str(value or "").strip()
    fallback_fg = _priority_fallback_fg().get(normalized)
    if fallback_fg:
        fg = fallback_fg
    else:
        fg = str(fg_color or "").strip()
        if not fg:
            api_bg = str(bg_color or "").strip()
            if api_bg.startswith("#"):
                fg = api_bg
            else:
                fg = color("status-muted")
    border = rgba_from_hex(fg, 0.72) if fg.startswith("#") else fg
    return "transparent", fg, border


def _option_field_fallback_accent() -> dict[str, str]:
    """选项字段强调色：调用时读当前主题。"""
    return {
        "功能问题": color("status-secondary"),
        "界面问题": color("status-info"),
        "UI界面问题": color("status-danger"),
        "接口问题": color("status-warning"),
        "性能问题": color("accent"),
        "兼容性问题": color("primary-hover"),
        "易用性问题": color("status-success"),
        "安全问题": color("status-danger"),
        "数据问题": color("status-info"),
        "文档问题": color("status-muted"),
        "严重": color("status-danger"),
        "一般": color("status-warning"),
        "轻微": color("status-success"),
        "高": color("accent"),
        "中": color("status-warning"),
        "低": color("status-success"),
    }



def _coerce_hex_color(color: str) -> str:
    token = str(color or "").strip()
    if not token.startswith("#"):
        return ""
    hex_value = token.lstrip("#")
    if len(hex_value) == 3:
        hex_value = "".join(ch * 2 for ch in hex_value)
    if len(hex_value) != 6:
        return ""
    try:
        int(hex_value, 16)
    except ValueError:
        return ""
    return f"#{hex_value.lower()}"


def _fg_is_solid_badge_text(color_hex: str) -> bool:
    """ALM 选项常在实心块上用白字，此类前景色不适合作描边标签主色。"""
    from components.alm.support.color_utils import qcolor_from_css

    normalized = _coerce_hex_color(color_hex)
    if not normalized:
        return False
    color = qcolor_from_css(normalized)
    if not color.isValid():
        return False
    return color.valueF() >= 0.92


def _resolve_option_accent_hex(
    value: str,
    bg_color: str,
    fg_color: str,
    *,
    is_dark: bool,
) -> str:
    normalized = str(value or "").strip()
    fallback = _option_field_fallback_accent().get(normalized)
    if fallback:
        return fallback

    fg_hex = _coerce_hex_color(fg_color)
    bg_hex = _coerce_hex_color(bg_color)
    if fg_hex and not _fg_is_solid_badge_text(fg_hex):
        return fg_hex
    if bg_hex:
        return bg_hex
    if fg_hex:
        return fg_hex
    return "#b0b8c4" if is_dark else "#8c8c8c"


def _pick_readable_accent(color_hex: str, *, is_dark: bool) -> str:
    """将 ALM 选项色调整为在表格背景上可读的描边标签主色。"""
    from PyQt6.QtGui import QColor

    from components.alm.support.color_utils import qcolor_from_css

    normalized = _coerce_hex_color(color_hex)
    if not normalized:
        return "#b0b8c4" if is_dark else "#8c8c8c"
    color = qcolor_from_css(normalized)
    if not color.isValid():
        return "#b0b8c4" if is_dark else "#8c8c8c"

    hue_f = color.hsvHueF()
    sat_f = color.hsvSaturationF()
    val_f = color.valueF()
    if hue_f < 0:
        if is_dark:
            val_f = max(val_f, 0.72)
        else:
            val_f = min(max(val_f, 0.35), 0.55)
    elif is_dark:
        val_f = max(val_f, 0.72)
        sat_f = max(sat_f, 0.42)
    else:
        val_f = min(max(val_f, 0.38), 0.62)
        sat_f = max(sat_f, 0.50)

    adjusted = QColor.fromHsvF(0.0 if hue_f < 0 else hue_f, sat_f, val_f)
    return adjusted.name()


def resolve_alm_option_field_colors(
    value: str,
    bg_color: str = "",
    fg_color: str = "",
) -> tuple[str, str, str]:
    """缺陷自定义选项列：浅色底 + 彩色描边/文字，深/浅主题自适应（对齐状态列）。"""
    from components.alm.theme_bridge import global_theme_manager

    is_dark = global_theme_manager.is_dark
    accent_hex = _resolve_option_accent_hex(value, bg_color, fg_color, is_dark=is_dark)
    accent_hex = _pick_readable_accent(accent_hex, is_dark=is_dark)
    if is_dark:
        return _alm_status_theme(0.22, accent_hex, border_alpha=0.72)
    return _alm_status_theme(0.14, accent_hex, border_alpha=0.55)


ALM_MANHOUR_MICRO_DIVISOR = 100_000


def format_alm_manhour_micro(value) -> str:
    """ALM 工时字段以 100000 为 1 小时（如 2800000 → 28h）。"""
    text = str(value or "").strip()
    if not text or text == "0":
        return ""
    try:
        micro = int(text)
    except ValueError:
        return text
    hours = micro / ALM_MANHOUR_MICRO_DIVISOR
    if abs(hours - round(hours)) < 0.05:
        return f"{int(round(hours))}h"
    return f"{hours:.1f}h"


def format_alm_sub_task_progress(done_count, total_count) -> str:
    done_text = str(done_count or "").strip()
    total_text = str(total_count or "").strip()
    if not total_text or total_text == "0":
        return ""
    if not done_text:
        done_text = "0"
    return f"{done_text}/{total_text}"


def format_test_plan_case_progress(
    *,
    passed: str | int = "",
    failed: str | int = "",
    blocked: str | int = "",
    skipped: str | int = "",
    todo: str | int = "",
) -> str:
    """测试计划用例统计摘要，用于表格「用例进度」列。"""
    segments: list[str] = []

    def _append(label: str, value: str | int) -> None:
        text = str(value or "").strip()
        if not text or text == "0":
            return
        segments.append(f"{label}{text}")

    _append("通过", passed)
    _append("失败", failed)
    _append("阻塞", blocked)
    _append("跳过", skipped)
    _append("待办", todo)
    return " ".join(segments)


def format_alm_parent_uuid_display(parent_uuid: str) -> str:
    token = str(parent_uuid or "").strip()
    if not token:
        return ""
    if len(token) <= 10:
        return token
    return f"{token[:8]}…"


def format_alm_task_manhour_summary(
    *,
    estimated_hours: str = "",
    remaining_manhour: str = "",
    total_manhour: str = "",
) -> str:
    parts: list[str] = []
    for label, raw in (
        ("估", estimated_hours),
        ("剩", remaining_manhour),
        ("录", total_manhour),
    ):
        text = format_alm_manhour_micro(raw)
        if text:
            parts.append(f"{label}{text}")
    return " ".join(parts)


def format_alm_timestamp(value: str) -> str:
    normalized = str(value).strip()
    if not normalized:
        return ""

    try:
        timestamp = int(normalized)
    except ValueError:
        return normalized

    if timestamp >= 10_000_000_000_000_000:
        timestamp = timestamp // 1_000_000_000
    elif timestamp >= 10_000_000_000_000:
        timestamp = timestamp // 1_000_000
    elif timestamp >= 10_000_000_000:
        timestamp = timestamp // 1000

    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, OverflowError, ValueError):
        return normalized


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_COLLAPSE_WS_RE = re.compile(r"\s+")


def _looks_like_html(text: str) -> bool:
    token = str(text or "").strip()
    if not token:
        return False
    return bool(re.search(r"<[a-zA-Z][^>]*>", token))


def _html_to_plain_text(value: str) -> str:
    """将 ALM 富文本描述转为可读纯文本（去标签、解实体、保留段落换行）。"""
    text = html_module.unescape(str(value or ""))
    text = re.sub(r"(?i)<br\s*/?\s*>", "\n", text)
    text = re.sub(r"(?i)</(?:p|div|li|tr|h[1-6])\s*>", "\n", text)
    text = _HTML_TAG_RE.sub("", text)
    lines = [_COLLAPSE_WS_RE.sub(" ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _collapse_compare_text(text: str) -> str:
    token = html_module.unescape(str(text or ""))
    token = _COLLAPSE_WS_RE.sub("", token.lower())
    for ch in "“”\"'「」《》&nbsp;":
        token = token.replace(ch, "")
    return token


def _descriptions_are_similar(left: str, right: str) -> bool:
    """判断两段描述是否为同一内容的纯文本 / HTML 重复。"""
    a = _collapse_compare_text(left)
    b = _collapse_compare_text(right)
    if not a or not b:
        return False
    if a == b:
        return True
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if shorter not in longer:
        return False
    return len(shorter) >= min(40, int(len(longer) * 0.6))


def normalize_description_display(text: str) -> str:
    """表格/悬停展示用：修复历史落库中「纯文本 + 原始 HTML」拼接的情况。"""
    raw = str(text or "").strip()
    if not raw:
        return ""
    if not _looks_like_html(raw):
        head, sep, tail = raw.partition("\n")
        if sep and _looks_like_html(tail):
            plain_tail = _html_to_plain_text(tail)
            if _descriptions_are_similar(head, plain_tail):
                return head.strip()
        return raw

    parts = re.split(r"\n(?=<)", raw, maxsplit=1)
    if len(parts) == 2:
        head, tail = parts[0].strip(), parts[1].strip()
        if head and _looks_like_html(tail):
            plain_tail = _html_to_plain_text(tail)
            if _descriptions_are_similar(head, plain_tail):
                return head
    return _html_to_plain_text(raw)


def parse_alm_deadline_date(value: str) -> date | None:
    """解析 ALM 截止时间（毫秒戳或已格式化的日期时间字符串）为本地日期。"""
    normalized = str(value or "").strip()
    if not normalized:
        return None

    try:
        timestamp = int(normalized)
    except ValueError:
        timestamp = None

    if timestamp is not None:
        if timestamp >= 10_000_000_000_000_000:
            timestamp = timestamp // 1_000_000_000
        elif timestamp >= 10_000_000_000_000:
            timestamp = timestamp // 1_000_000
        elif timestamp >= 10_000_000_000:
            timestamp = timestamp // 1000
        try:
            return datetime.fromtimestamp(timestamp).date()
        except (OSError, OverflowError, ValueError):
            return None

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(normalized, fmt).date()
        except ValueError:
            continue
    if len(normalized) >= 10:
        try:
            return datetime.strptime(normalized[:10], "%Y-%m-%d").date()
        except ValueError:
            return None
    return None


def work_item_deadline_label(deadline_raw: str, *, today: date | None = None) -> str:
    """工作项标题旁过期标签：N 天后过期 / 今日过期 / 过期 X 天。"""
    deadline_date = parse_alm_deadline_date(deadline_raw)
    if deadline_date is None:
        return ""
    current = today or datetime.now().date()
    days_until = (deadline_date - current).days
    if 1 <= days_until <= 3:
        return f"{days_until}天后过期"
    if days_until == 0:
        return "今日过期"
    if days_until < 0:
        return f"过期 {-days_until} 天"
    return ""


def resolve_work_item_deadline_label_colors(label: str = "") -> tuple[str, str, str]:
    """工作项截止日期标签配色：已过期更醒目，即将过期更淡。"""
    token = str(label or "").strip()
    accent = color("status-danger")
    if token.startswith("过期 "):
        return _alm_status_theme(0.32, accent, border_alpha=0.88)
    if token:
        return (
            rgba_from_hex(accent, 0.08),
            rgba_from_hex(accent, 0.58),
            rgba_from_hex(accent, 0.24),
        )
    return _alm_status_theme(0.16, accent, border_alpha=0.45)


WORK_ITEM_RDM_PROJECT_MIN_LENGTH = 9


def work_item_rdm_project_needs_warning(rdm_project_number: str, project_name: str) -> bool:
    """RDM 编号为空/不足 9 位，或项目名未包含该编号时需警示。"""
    rdm = str(rdm_project_number or "").strip()
    if len(rdm) < WORK_ITEM_RDM_PROJECT_MIN_LENGTH:
        return True
    project = str(project_name or "").strip()
    return rdm not in project


def format_work_item_rdm_warning_tooltip(
    task_name: str,
    project_name: str,
    rdm_project_number: str,
) -> str:
    """RDM 警示行悬停：列名 + 工作项 / 项目 / RDM 编号，三行展示。"""
    rows = (
        ("工作项", str(task_name or "").strip() or "—"),
        ("项目", str(project_name or "").strip() or "—"),
        ("RDM项目编号(工时)", str(rdm_project_number or "").strip() or "—"),
    )
    return "\n".join(f"{label}：{value}" for label, value in rows)
