"""BI 看板上下文：供小泰 AI 解读当前指标与趋势。"""

from __future__ import annotations

import re
from typing import Any

from components.alm.app_page_constants import APP_PAGE_BI
from components.bi.bi_formula_catalog import bi_formula_lines_for_catalog, formula_line_for_metric_key
from components.bi.bi_metric_catalog import load_bi_escape_rate_metric_catalog, load_bi_metric_catalog
from components.bi.bi_metric_trend_data import BiMetricTrendSeries, resolve_bi_metric_trends
from components.bi.bi_metric_types import BiMetricDefinition, BiMetricValue, evaluate_percent_threshold_status
from components.bi.bi_metric_visibility import BI_METRIC_VISIBILITY_SCOPES
from components.bi.bi_metrics_resolver import resolve_bi_metrics
from components.alm.http.bi_filter_store import (
    load_bi_metric_display_order,
    load_bi_visible_metric_keys,
)

BI_ASSISTANT_SYSTEM_PROMPT = """你是「小泰」，本应用中的 BI 质量看板解读助手。
用户当前在 BI 工作区查看测试质量指标。请基于系统附带的「当前 BI 看板快照」解读指标含义、达标情况、趋势变化与计算公式。
不要编造快照中未出现的数字；若某项为「—」或标注待接入，请如实说明。
回答请用清晰中文：先给 2～4 句整体结论，再按指标分项说明；对未达标项给出简短、可执行的改进建议。
百分比类指标请对照阈值判断（如严重缺陷率 < 5%、回归不通过率 < 15%、及时修复率 > 80%、低质量缺陷率 < 15%）。"""

BI_SUMMARY_SYSTEM_PROMPT = """你是「小泰」，资深测试质量 BI 分析顾问，负责为研发与测试管理者解读看板。
工作流程（对用户不可见，必须执行）：
1. 通读「看板快照」「深度分析」「计算公式」全部内容；
2. 交叉验证缺陷规模、闭环进度、质量率指标及迭代趋势之间的关联与矛盾；
3. 对照阈值评估差距，识别最高风险项、恶化趋势与潜在根因线索；
4. 再提炼为一段面向管理者的专业解读。

输出硬性要求：
- 用 2～4 句完整中文连贯表达，必须把核心洞察说完整，句意不得中途截断；
- 单段输出，禁止列表或编号；语气专业、克制、有判断力；
- 优先输出洞察（风险优先级、趋势拐点、指标矛盾）而非机械报数；
- 仅使用附件中已有数字与结论，禁止编造；无数据项如实略过。"""

_BI_SUBPAGE_TITLES = (
    "系统测试反馈邮件",
    "缺陷可视化数据",
    "工作项可视化数据",
    "线上BUG逃逸率",
)


def _ordered_visible_metrics(
    catalog: Any,
    *,
    scope: str,
    visible_keys: set[str] | None = None,
) -> tuple[set[str], list[BiMetricDefinition]]:
    catalog_keys = [metric.key for metric in catalog.metrics]
    catalog_key_set = set(catalog_keys)
    visible = set(visible_keys or load_bi_visible_metric_keys(scope=scope, catalog_keys=catalog_keys))
    visible = {key for key in visible if key in catalog_key_set}
    if catalog_key_set and not visible:
        visible = set(catalog_keys)
    order = load_bi_metric_display_order(scope=scope, catalog_keys=catalog_keys)
    metrics_by_key = {metric.key: metric for metric in catalog.metrics}
    ordered = [metrics_by_key[key] for key in order if key in visible and key in metrics_by_key]
    return visible, ordered


def _order_series_list(
    series_list: list[BiMetricTrendSeries],
    ordered_keys: list[str],
) -> list[BiMetricTrendSeries]:
    rank = {key: index for index, key in enumerate(ordered_keys)}
    return sorted(
        series_list,
        key=lambda series: rank.get(series.definition.key, len(rank)),
    )


_BI_DASHBOARD_QUERY_PATTERN = re.compile(
    r"解读|看板|仪表盘|当前页|这页|本页|当前指标|指标情况|达标|未达标|趋势|公式|怎么算|什么意思|概况|总结|概览|分析一下|帮我看"
)

_STATUS_LABELS = {
    "good": "达标",
    "bad": "未达标",
    "warning": "需关注",
    "neutral": "",
}


def is_on_bi_page(host: object | None) -> bool:
    if host is None:
        return False
    stack = getattr(host, "right_stack", None)
    if stack is None:
        return False
    try:
        return int(stack.currentIndex()) == APP_PAGE_BI
    except (TypeError, ValueError, AttributeError):
        return False


def should_use_bi_dashboard_chat(host: object | None, prompt: str) -> bool:
    """在 BI 页且问法偏向看板解读时，走对话而非 ALM 查库管道。"""
    if not is_on_bi_page(host):
        return False
    text = str(prompt or "").strip()
    if not text:
        return False
    return bool(_BI_DASHBOARD_QUERY_PATTERN.search(text))


def resolve_bi_dashboard_context(host: object | None) -> dict[str, Any]:
    if not is_on_bi_page(host):
        return {"on_bi_page": False}

    shell = getattr(host, "_bi_workspace_shell", None)
    if shell is None:
        return {"on_bi_page": True, "ready": False, "reason": "BI 工作区未初始化"}

    stack = getattr(shell, "_stack", None)
    subpage_index = int(stack.currentIndex()) if stack is not None else 0
    subpage_title = _subpage_title(subpage_index)
    visibility_scope = _visibility_scope_for_subpage(subpage_index)

    controller = getattr(shell, "filter_controller", None)
    catalog = load_bi_metric_catalog()
    visible_keys, visible_metrics = _ordered_visible_metrics(
        catalog,
        scope=visibility_scope,
    )

    filters = controller.selected_filters() if controller is not None else {}
    project_name = str(filters.get("project_name", "") or "").strip() or "全部项目"
    sprint_name = str(filters.get("sprint_name", "") or "").strip() or "全部迭代"
    created_start = str(filters.get("created_start", "") or "").strip()
    created_end = str(filters.get("created_end", "") or "").strip()

    context: dict[str, Any] = {
        "on_bi_page": True,
        "ready": True,
        "subpage_index": subpage_index,
        "subpage_title": subpage_title,
        "visibility_scope": visibility_scope,
        "project_name": project_name,
        "sprint_name": sprint_name,
        "created_start": created_start,
        "created_end": created_end,
        "visible_metric_keys": [metric.key for metric in visible_metrics],
        "metrics": [],
        "trends": [],
        "formulas": [],
    }

    if subpage_index == 0:
        values = resolve_bi_metrics(filters, catalog)
        context["metrics"] = [
            _metric_snapshot(definition, values.get(definition.key))
            for definition in visible_metrics
        ]
        context["formulas"] = _formula_lines_for_metrics(visible_metrics)
        context["analysis"] = _build_email_analysis(visible_metrics, values)
        context["analysis_mode"] = "email"
    elif subpage_index == 1 and controller is not None:
        preview_project = controller.selected_preview_project()
        preview_sprints = controller.selected_preview_sprints()
        context["project_name"] = str(preview_project.get("project_name", "") or "").strip() or "全部项目"
        context["sprint_name"] = _format_sprint_list(preview_sprints)
        series_list = resolve_bi_metric_trends(
            project_uuid=preview_project.get("project_uuid", ""),
            project_name=preview_project.get("project_name", ""),
            sprints=preview_sprints,
            created_start=created_start,
            created_end=created_end,
            catalog=catalog,
        )
        visible_key_set = set(visible_keys)
        visible_series = _order_series_list(
            [series for series in series_list if series.definition.key in visible_key_set],
            [metric.key for metric in visible_metrics],
        )
        context["trends"] = [
            _trend_snapshot(series.definition, series.points) for series in visible_series
        ]
        context["trend_series"] = visible_series
        context["formulas"] = _formula_lines_for_metrics(visible_metrics)
        context["analysis"] = _build_trend_analysis(visible_series)
        context["analysis_mode"] = "trend"
    elif subpage_index == 2 and controller is not None:
        work_item_page = getattr(shell, "work_item_preview_page", None)
        visible_keys_work_item: set[str] = set()
        if work_item_page is not None and hasattr(work_item_page, "_trend_panel"):
            trend_panel = work_item_page._trend_panel
            if trend_panel is not None:
                visible_keys_work_item = set(trend_panel.visible_metric_keys)
        work_item_context = build_work_item_summary_context(
            filter_controller=controller,
            visible_keys=visible_keys_work_item,
        )
        context.update(work_item_context)
        context["visibility_scope"] = "params"
    elif subpage_index == 3 and controller is not None:
        escape_page = getattr(shell, "escape_rate_page", None)
        visible_keys_escape: set[str] = set()
        series_list: list[BiMetricTrendSeries] = []
        if escape_page is not None and hasattr(escape_page, "_chart_panel"):
            visible_keys_escape = set(escape_page._chart_panel.visible_metric_keys)
            series_list = list(escape_page._chart_panel.latest_series)
        escape_context = build_escape_rate_summary_context(
            filter_controller=controller,
            visible_keys=visible_keys_escape,
            series_list=series_list,
        )
        context.update(escape_context)
        context["visibility_scope"] = "escape"
    else:
        context["ready"] = False
        context["reason"] = f"未知 BI 子页：{subpage_title}"

    return context


def format_bi_dashboard_hint(context: dict[str, Any] | None) -> str:
    if not context or not context.get("on_bi_page"):
        return ""

    lines = [f"子页：{context.get('subpage_title', '')}"]

    project = str(context.get("project_name", "") or "").strip()
    lines.append(f"项目：{project or '全部项目'}")
    analysis_mode = str(context.get("analysis_mode", "") or "").strip()
    if analysis_mode == "work_item":
        member_filter = str(context.get("member_filter", "") or "").strip()
        created_period = str(context.get("created_period", "") or "").strip()
        if member_filter:
            lines.append(f"负责人：{member_filter}")
        if created_period:
            lines.append(f"创建时间：{created_period}")
    elif analysis_mode == "escape":
        sprint = str(context.get("sprint_name", "") or "").strip()
        lines.append(f"迭代：{sprint or '全部迭代'}")
        created_period = str(context.get("created_period", "") or "").strip()
        if created_period:
            lines.append(f"创建时间：{created_period}")
        categories = context.get("software_problem_categories") or []
        if categories:
            lines.append(f"软件问题分类：{'、'.join(str(item) for item in categories)}")
        stages = context.get("defect_stage_values") or []
        if stages:
            lines.append(f"缺陷所属阶段：{'、'.join(str(item) for item in stages)}")
        levels = context.get("defect_level_values") or []
        if levels:
            lines.append(f"缺陷等级：{'、'.join(str(item) for item in levels)}")
    else:
        sprint = str(context.get("sprint_name", "") or "").strip()
        lines.append(f"迭代：{sprint or '全部迭代'}")

        start = str(context.get("created_start", "") or "").strip()
        end = str(context.get("created_end", "") or "").strip()
        if start or end:
            lines.append(f"创建日期：{start or '不限'} ~ {end or '不限'}")

    visible_keys = context.get("visible_metric_keys") or []
    if visible_keys:
        lines.append(f"当前展示指标数：{len(visible_keys)}")

    metrics = context.get("metrics") or []
    if metrics:
        lines.append("指标快照：")
        for item in metrics:
            lines.append(f"  - {item}")

    trends = context.get("trends") or []
    if trends:
        trend_heading = (
            "工作项数量分布："
            if analysis_mode == "work_item"
            else "趋势对比（按所选迭代）："
        )
        lines.append(trend_heading)
        for block in trends:
            lines.append(block)

    formulas = context.get("formulas") or []
    if formulas:
        lines.append("计算公式：")
        for line in formulas:
            lines.append(f"  - {line}")

    analysis = context.get("analysis") or []
    if analysis:
        lines.append("深度分析：")
        for line in analysis:
            lines.append(f"  - {line}")

    if not context.get("ready", True):
        reason = str(context.get("reason", "") or "").strip()
        if reason:
            lines.append(reason)

    return "\n".join(lines)


def format_bi_summary_prompt_packet(context: dict[str, Any] | None) -> str:
    """组装发给模型的完整解读素材（快照 + 深度分析）。"""
    hint = format_bi_dashboard_hint(context)
    if not hint:
        return ""
    mode = str(context.get("analysis_mode", "") or "").strip() if context else ""
    if mode == "trend":
        guide = (
            "请重点审阅多迭代趋势：识别恶化/改善方向、最新迭代达标情况、"
            "波动最大指标及需优先治理的质量风险，再输出解读。"
        )
    elif mode == "work_item":
        guide = (
            "请重点审阅工作项数量分布：识别峰值与低谷时段、负责人与项目筛选下的负载集中度，"
            "以及创建时间维度上的波动，再输出解读。"
        )
    elif mode == "escape":
        guide = (
            "请重点审阅线上 BUG 逃逸率（筛选出来的缺陷数 / 季度中缺陷数）："
            "对照阈值评估是否达标，并结合分类/阶段等筛选说明口径，再输出解读。"
        )
    else:
        guide = (
            "请重点审阅单迭代快照：识别未达标项与阈值差距、闭环与质量率矛盾、"
            "缺陷结构风险，再输出解读。"
        )
    return f"{hint}\n\n【分析指引】{guide}"


def _percent_number(value: BiMetricValue | None) -> float | None:
    if value is None or value.pending or value.raw is None:
        return None
    try:
        number = float(value.raw)
    except (TypeError, ValueError):
        return None
    if 0 <= number <= 1:
        return number * 100.0
    return number


def _integer_number(value: BiMetricValue | None) -> int | None:
    if value is None or value.pending or value.raw is None:
        return None
    try:
        return int(value.raw)
    except (TypeError, ValueError):
        return None


def _threshold_gap_text(definition: BiMetricDefinition, value: BiMetricValue | None) -> str | None:
    percent = _percent_number(value)
    if percent is None:
        return None
    hint = str(definition.threshold_hint or "").strip()
    match = re.search(r"([<>])\s*([\d.]+)\s*%", hint)
    if not match:
        return None
    threshold = float(match.group(2))
    if match.group(1) == "<":
        if percent >= threshold:
            gap = percent - threshold
            return f"超目标{gap:.1f}个百分点"
        margin = threshold - percent
        return f"优于目标{margin:.1f}个百分点"
    if percent <= threshold:
        gap = threshold - percent
        return f"低目标{gap:.1f}个百分点"
    margin = percent - threshold
    return f"高于目标{margin:.1f}个百分点"


def _higher_is_better(definition: BiMetricDefinition) -> bool:
    hint = str(definition.threshold_hint or "").strip()
    return hint.startswith(">")


def _format_trend_delta(definition: BiMetricDefinition, delta: float) -> str:
    if definition.format == "percent":
        if abs(delta) < 0.05:
            return "基本持平"
        direction = "上升" if delta > 0 else "下降"
        return f"{direction}{abs(delta):.1f}个百分点"
    if abs(delta) < 0.5:
        return "基本持平"
    direction = "增加" if delta > 0 else "减少"
    return f"{direction}{abs(delta):.0f}"


def _trend_quality_direction(definition: BiMetricDefinition, delta: float) -> str:
    if abs(delta) < 0.05 if definition.format == "percent" else abs(delta) < 0.5:
        return "持平"
    higher_better = _higher_is_better(definition)
    improved = delta > 0 if higher_better else delta < 0
    return "改善" if improved else "恶化"


def _build_email_analysis(
    visible_metrics: list[BiMetricDefinition],
    metric_values: dict[str, BiMetricValue],
) -> list[str]:
    insights: list[str] = []
    if not visible_metrics:
        return insights

    statuses = {"good": 0, "bad": 0, "warning": 0, "neutral": 0, "pending": 0}
    bad_metrics: list[tuple[int, str, BiMetricDefinition, BiMetricValue]] = []
    for definition in visible_metrics:
        value = metric_values.get(definition.key) or BiMetricValue(
            display=definition.placeholder,
            pending=True,
        )
        if value.pending:
            statuses["pending"] += 1
            continue
        status = str(value.status or "neutral")
        if status in statuses:
            statuses[status] += 1
        if status == "bad":
            priority = 0 if definition.format == "percent" else 1
            bad_metrics.append((priority, definition.label_text, definition, value))

    total_visible = len(visible_metrics)
    insights.append(
        f"可见指标{total_visible}项：达标{statuses['good']}项、未达标{statuses['bad']}项、"
        f"需关注{statuses['warning']}项"
        + (f"、待接入{statuses['pending']}项" if statuses["pending"] else "")
    )

    total = _integer_number(metric_values.get("bug_count"))
    closed = _integer_number(metric_values.get("defect_closed_loop_count"))
    unclosed = _integer_number(metric_values.get("defect_unclosed_count"))
    if total is not None:
        closure = f"缺陷共{total}个"
        if closed is not None:
            closure += f"，已闭环{closed}个"
        if unclosed is not None:
            closure += f"，未闭环{unclosed}个"
            if total > 0 and closed is not None:
                closure += f"（闭环率{closed / total * 100:.0f}%）"
        insights.append(closure)
        if total > 0 and unclosed == 0 and statuses["bad"] > 0:
            insights.append("缺陷已全部闭环，但质量率类指标仍有未达标项，需关注过程质量而非仅看闭环数")
        if unclosed is not None and unclosed > 0 and total > 0 and unclosed / total >= 0.2:
            insights.append("未闭环占比偏高，交付风险集中在遗留缺陷消化")

    bad_metrics.sort(key=lambda item: item[0])
    for _, title, definition, value in bad_metrics[:4]:
        gap = _threshold_gap_text(definition, value)
        detail = str(value.tooltip or "").strip()
        line = f"风险项「{title}」当前{value.display}"
        if gap:
            line += f"，{gap}"
        if detail:
            line += f"（{detail}）"
        insights.append(line)

    rate_keys = (
        "severe_defect_rate",
        "regression_fail_rate",
        "timely_fix_rate",
        "low_quality_defect_rate",
    )
    bad_rates = [
        metric_values[key].display
        for key in rate_keys
        if key in metric_values and str(metric_values[key].status or "") == "bad"
    ]
    if len(bad_rates) >= 2:
        insights.append("多项质量率同时承压，建议从缺陷分级、回归验证与修复时效联合治理")

    return insights


def _format_work_item_member_list(members: list[dict[str, str]]) -> str:
    if not members:
        return "全部负责人"
    names = [
        str(item.get("name", "") or "").strip()
        for item in members
        if str(item.get("name", "") or "").strip()
    ]
    if not names:
        return f"已选{len(members)}项"
    if len(names) <= 3:
        return "、".join(names)
    return f"{'、'.join(names[:3])} 等 {len(names)} 人"


def _format_work_item_period_label(years: list[int], months: list[int]) -> str:
    if not years:
        return "全部年份"
    year_text = "、".join(f"{year}年" for year in sorted(years, reverse=True))
    if len(years) > 1:
        return year_text
    if not months:
        return year_text
    month_text = "、".join(f"{month}月" for month in sorted(months))
    return f"{year_text} {month_text}"


def _build_work_item_analysis(
    series_list: list[BiMetricTrendSeries],
    *,
    years: list[int] | None = None,
    months: list[int] | None = None,
) -> list[str]:
    insights: list[str] = []
    if not series_list:
        return insights

    for series in series_list:
        points = [
            (str(point.sprint_name or "").strip(), float(point.value))
            for point in series.points
            if point.value is not None
        ]
        if not points:
            insights.append("当前筛选条件下暂无工作项数据")
            continue

        total = sum(value for _, value in points)
        if len(points) == 1:
            label, value = points[0]
            insights.append(f"「{series.definition.title}」在{label}下共{int(value)}个")
            continue

        peak_label, peak_value = max(points, key=lambda item: item[1])
        low_label, low_value = min(points, key=lambda item: item[1])
        insights.append(
            f"共{int(total)}个工作项，分布在{len(points)}个时间段"
        )
        insights.append(
            f"峰值出现在{peak_label}（{int(peak_value)}个），低谷为{low_label}（{int(low_value)}个）"
        )

        first_label, first_value = points[0]
        last_label, last_value = points[-1]
        delta = last_value - first_value
        if abs(delta) >= 1:
            direction = "上升" if delta > 0 else "下降"
            insights.append(
                f"从{first_label}到{last_label}数量{direction}{abs(int(delta))}个"
            )

        if len(years or []) > 1:
            insights.append("当前按多个创建年份对比，可观察年度工作量差异")
        elif len(years or []) == 1 and len(months or []) >= 2:
            insights.append("当前按创建月份对比，可关注月度负载波动")

    return insights


def _build_trend_analysis(series_list: list[BiMetricTrendSeries]) -> list[str]:
    insights: list[str] = []
    if not series_list:
        return insights

    sprint_names = {
        str(point.sprint_name or "").strip()
        for series in series_list
        for point in series.points
        if str(point.sprint_name or "").strip()
    }
    insights.append(f"共对比{len(sprint_names) or len(series_list)}个迭代、{len(series_list)}项可见指标")

    improved = 0
    worsened = 0
    latest_bad: list[str] = []
    volatile: list[str] = []

    for series in series_list:
        definition = series.definition
        values = [point.value for point in series.points if point.value is not None]
        if not values:
            continue
        first = float(values[0])
        last = float(values[-1])
        delta = last - first
        direction = _trend_quality_direction(definition, delta)
        if direction == "改善":
            improved += 1
        elif direction == "恶化":
            worsened += 1

        if len(values) >= 2:
            value_range = max(values) - min(values)
            if definition.format == "percent" and value_range >= 8:
                volatile.append(definition.label_text)
            elif definition.format == "integer" and value_range >= max(3, max(values) * 0.25):
                volatile.append(definition.label_text)

        latest_status = _threshold_status(definition, last)
        if latest_status == "bad":
            raw = last / 100.0 if definition.format == "percent" else last
            gap = _threshold_gap_text(definition, BiMetricValue(display="", raw=raw))
            latest_bad.append(
                f"「{definition.label_text}」最新{_format_metric_value(definition, last)}"
                + (f"，{gap}" if gap else "")
                + f"，较前序{_format_trend_delta(definition, delta)}，态势{direction}"
            )

    insights.append(f"趋势研判：{improved}项改善、{worsened}项恶化、{len(series_list) - improved - worsened}项基本持平")
    insights.extend(latest_bad[:3])
    if volatile:
        insights.append(f"波动较大指标：{'、'.join(volatile[:3])}，需排查迭代间质量稳定性")

    if worsened > improved and worsened >= 2:
        insights.append("恶化指标多于改善项，整体质量走势偏弱，建议复盘最近迭代共性原因")

    return insights


def _format_metric_value(definition: BiMetricDefinition, value: float) -> str:
    if definition.format == "percent":
        return f"{value:.1f}%"
    if definition.format in {"integer", "days"}:
        return str(int(round(value)))
    return str(value)


def _subpage_title(index: int) -> str:
    if 0 <= index < len(_BI_SUBPAGE_TITLES):
        return _BI_SUBPAGE_TITLES[index]
    return f"子页 {index}"


def _visibility_scope_for_subpage(index: int) -> str:
    if 0 <= index < len(BI_METRIC_VISIBILITY_SCOPES):
        return BI_METRIC_VISIBILITY_SCOPES[index]
    return BI_METRIC_VISIBILITY_SCOPES[0]


def _format_sprint_list(sprints: list[dict[str, str]]) -> str:
    names = [str(item.get("sprint_name", "") or "").strip() for item in sprints or []]
    names = [name for name in names if name]
    if not names:
        return "未选择迭代"
    if len(names) <= 4:
        return "、".join(names)
    return f"{'、'.join(names[:4])} 等 {len(names)} 个迭代"


def _metric_snapshot(definition: BiMetricDefinition, value: BiMetricValue | None) -> str:
    metric_value = value or BiMetricValue(display=definition.placeholder, pending=True)
    title = definition.label_text
    display = str(metric_value.display or definition.placeholder)
    parts = [f"{title}：{display}"]

    status = _STATUS_LABELS.get(str(metric_value.status or ""), "")
    threshold = str(definition.threshold_hint or "").strip()
    if metric_value.pending:
        parts.append("待接入")
    elif status:
        parts.append(status)
    if threshold and definition.format == "percent":
        parts.append(f"目标 {threshold}")

    tooltip = str(metric_value.tooltip or "").strip()
    if tooltip and not metric_value.pending:
        parts.append(f"（{tooltip}）")
    return "，".join(parts)


def _trend_snapshot(definition: BiMetricDefinition, points: list[Any]) -> str:
    lines = [f"  【{definition.label_text}】"]
    if not points:
        lines.append("    - 无数据")
        return "\n".join(lines)
    for point in points:
        sprint_name = str(getattr(point, "sprint_name", "") or "").strip() or "—"
        value = getattr(point, "value", None)
        if value is None:
            display = "—"
        elif definition.format == "percent":
            display = f"{value:.1f}%"
        elif definition.format in {"integer", "days"}:
            display = str(int(round(float(value))))
        else:
            display = str(value)
        lines.append(f"    - {sprint_name}：{display}")
    return "\n".join(lines)


def _formula_lines_for_metrics(metrics: list[BiMetricDefinition]) -> list[str]:
    lines: list[str] = []
    seen: set[str] = set()
    for definition in metrics:
        raw = formula_line_for_metric_key(definition.key)
        if not raw:
            continue
        for part in str(raw).splitlines():
            line = part.strip()
            if not line or line in seen:
                continue
            seen.add(line)
            lines.append(line)
    if lines:
        return lines
    return bi_formula_lines_for_catalog(load_bi_metric_catalog())


def _threshold_status(definition: BiMetricDefinition, value: float | None) -> str | None:
    if value is None:
        return None
    status = evaluate_percent_threshold_status(definition, float(value))
    return None if status == "neutral" else status


def _latest_trend_value(series: Any) -> float | None:
    points = list(getattr(series, "points", None) or [])
    for point in reversed(points):
        value = getattr(point, "value", None)
        if value is not None:
            return float(value)
    return None


def build_trend_summary_context(
    *,
    filter_controller: object | None,
    visible_keys: set[str],
    source_bar: object | None = None,
) -> dict[str, Any]:
    catalog = load_bi_metric_catalog()
    normalized_visible, visible_metrics = _ordered_visible_metrics(
        catalog,
        scope="headers",
        visible_keys=visible_keys,
    )

    preview_project: dict[str, str] = {}
    preview_sprints: list[dict[str, str]] = []
    created_start = ""
    created_end = ""
    owner_uuids: list[str] = []
    owner_names: list[str] = []
    if filter_controller is not None:
        if hasattr(filter_controller, "selected_preview_project"):
            preview_project = dict(filter_controller.selected_preview_project() or {})
        if hasattr(filter_controller, "selected_preview_sprints"):
            preview_sprints = list(filter_controller.selected_preview_sprints() or [])
        if hasattr(filter_controller, "selected_filters"):
            if source_bar is not None:
                filters = dict(filter_controller.selected_filters(source_bar=source_bar) or {})
            else:
                filters = dict(filter_controller.selected_filters() or {})
            created_start = str(filters.get("created_start", "") or "").strip()
            created_end = str(filters.get("created_end", "") or "").strip()
            owner_uuids = [str(v).strip() for v in (filters.get("owner_uuids") or []) if str(v).strip()]
            owner_names = [str(v).strip() for v in (filters.get("owner_names") or []) if str(v).strip()]

    project_name = str(preview_project.get("project_name", "") or "").strip() or "全部项目"
    project_uuid = str(preview_project.get("project_uuid", "") or "").strip()
    sprint_name = _format_sprint_list(preview_sprints)

    context: dict[str, Any] = {
        "on_bi_page": True,
        "ready": True,
        "subpage_title": _BI_SUBPAGE_TITLES[1],
        "project_name": project_name,
        "sprint_name": sprint_name,
        "created_start": created_start,
        "created_end": created_end,
        "visible_metric_keys": [metric.key for metric in visible_metrics],
        "metrics": [],
        "trends": [],
        "formulas": _formula_lines_for_metrics(visible_metrics),
    }

    if not project_uuid and not project_name:
        context["ready"] = False
        context["reason"] = "请先选择项目，再选择要对比的迭代。"
        return context

    if not preview_sprints:
        context["ready"] = False
        context["reason"] = "请选择一个或多个迭代。"
        return context

    series_list = resolve_bi_metric_trends(
        project_uuid=project_uuid,
        project_name=project_name,
        sprints=preview_sprints,
        created_start=created_start,
        created_end=created_end,
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        catalog=catalog,
    )
    visible_key_set = set(normalized_visible)
    visible_series = _order_series_list(
        [series for series in series_list if series.definition.key in visible_key_set],
        [metric.key for metric in visible_metrics],
    )
    context["trends"] = [_trend_snapshot(series.definition, series.points) for series in visible_series]
    context["trend_series"] = visible_series
    context["analysis"] = _build_trend_analysis(visible_series)
    context["analysis_mode"] = "trend"
    return context


def build_work_item_summary_context(
    *,
    filter_controller: object | None,
    visible_keys: set[str],
    source_bar: object | None = None,
) -> dict[str, Any]:
    _ = source_bar
    from components.bi.bi_metric_catalog import load_bi_work_item_metric_catalog
    from components.bi.bi_work_item_trend_data import resolve_bi_work_item_trends

    catalog = load_bi_work_item_metric_catalog()
    normalized_visible, visible_metrics = _ordered_visible_metrics(
        catalog,
        scope="params",
        visible_keys=visible_keys,
    )

    project: dict[str, str] = {}
    assign_uuids: list[str] = []
    assign_names: list[str] = []
    years: list[int] = []
    months: list[int] = []
    members: list[dict[str, str]] = []
    if filter_controller is not None:
        if hasattr(filter_controller, "selected_work_item_project"):
            project = dict(filter_controller.selected_work_item_project() or {})
        if hasattr(filter_controller, "resolved_work_item_assignee_filters"):
            assign_uuids, assign_names = filter_controller.resolved_work_item_assignee_filters()
        if hasattr(filter_controller, "selected_work_item_years"):
            years = list(filter_controller.selected_work_item_years())
        if hasattr(filter_controller, "selected_work_item_months"):
            months = list(filter_controller.selected_work_item_months())
        if hasattr(filter_controller, "selected_work_item_members"):
            members = list(filter_controller.selected_work_item_members())

    project_name = str(project.get("project_name", "") or "").strip() or "全部项目"
    context: dict[str, Any] = {
        "on_bi_page": True,
        "ready": True,
        "subpage_title": _BI_SUBPAGE_TITLES[2],
        "project_name": project_name,
        "member_filter": _format_work_item_member_list(members),
        "created_period": _format_work_item_period_label(years, months),
        "work_item_years": years,
        "work_item_months": months,
        "visible_metric_keys": [metric.key for metric in visible_metrics],
        "metrics": [],
        "trends": [],
        "formulas": _formula_lines_for_metrics(visible_metrics),
        "analysis_mode": "work_item",
    }

    series_list = resolve_bi_work_item_trends(
        project_uuid=project.get("project_uuid", ""),
        project_name=project.get("project_name", ""),
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        years=years,
        months=months,
    )
    visible_key_set = set(normalized_visible)
    visible_series = _order_series_list(
        [series for series in series_list if series.definition.key in visible_key_set],
        [metric.key for metric in visible_metrics],
    )
    context["trends"] = [
        _trend_snapshot(series.definition, series.points) for series in visible_series
    ]
    context["trend_series"] = visible_series
    context["analysis"] = _build_work_item_analysis(
        visible_series,
        years=years,
        months=months,
    )
    return context


def build_email_summary_context(
    *,
    filters: dict[str, str],
    visible_keys: set[str],
    values: dict[str, BiMetricValue] | None = None,
) -> dict[str, Any]:
    catalog = load_bi_metric_catalog()
    normalized_visible, visible_metrics = _ordered_visible_metrics(
        catalog,
        scope="email",
        visible_keys=visible_keys,
    )

    metric_values = values or resolve_bi_metrics(filters, catalog)
    project_name = str(filters.get("project_name", "") or "").strip() or "全部项目"
    sprint_name = str(filters.get("sprint_name", "") or "").strip() or "全部迭代"

    return {
        "on_bi_page": True,
        "ready": True,
        "subpage_title": _BI_SUBPAGE_TITLES[0],
        "project_name": project_name,
        "sprint_name": sprint_name,
        "created_start": str(filters.get("created_start", "") or "").strip(),
        "created_end": str(filters.get("created_end", "") or "").strip(),
        "visible_metric_keys": [metric.key for metric in visible_metrics],
        "metrics": [
            _metric_snapshot(definition, metric_values.get(definition.key))
            for definition in visible_metrics
        ],
        "trends": [],
        "formulas": _formula_lines_for_metrics(visible_metrics),
        "analysis": _build_email_analysis(visible_metrics, metric_values),
        "analysis_mode": "email",
    }


def build_escape_rate_summary_context(
    *,
    filter_controller: object | None,
    visible_keys: set[str],
    series_list: list[BiMetricTrendSeries] | None = None,
    source_bar: object | None = None,
) -> dict[str, Any]:
    from components.bi.bi_metric_trend_data import resolve_bi_escape_rate_quarter_trends

    catalog = load_bi_escape_rate_metric_catalog()
    normalized_visible, visible_metrics = _ordered_visible_metrics(
        catalog,
        scope="escape",
        visible_keys=visible_keys,
    )

    if filter_controller is not None and hasattr(filter_controller, "selected_filters"):
        if source_bar is not None:
            filters = dict(filter_controller.selected_filters(source_bar=source_bar))
        else:
            filters = dict(filter_controller.selected_filters())
    else:
        filters = {}
    project_name = str(filters.get("project_name", "") or "").strip() or "全部项目"
    sprint_name = str(filters.get("sprint_name", "") or "").strip() or "全部迭代"
    years = [
        int(value)
        for value in (filters.get("escape_years") or [])
        if str(value).strip().isdigit()
    ]
    if not years and filter_controller is not None and hasattr(filter_controller, "selected_escape_years"):
        years = list(filter_controller.selected_escape_years())
    quarters = [
        int(value)
        for value in (filters.get("escape_quarters") or [])
        if str(value).strip().isdigit() and 1 <= int(value) <= 4
    ]
    software_problem_categories = list(filters.get("software_problem_category_values", []) or [])
    defect_stage_values = list(filters.get("defect_stage_values", []) or [])
    defect_level_values = list(filters.get("defect_level_values", []) or [])
    created_period = _format_escape_created_period(years, quarters)

    context: dict[str, Any] = {
        "on_bi_page": True,
        "ready": True,
        "subpage_title": _BI_SUBPAGE_TITLES[3],
        "project_name": project_name,
        "sprint_name": sprint_name,
        "created_period": created_period,
        "escape_years": years,
        "escape_quarters": quarters,
        "software_problem_categories": software_problem_categories,
        "defect_stage_values": defect_stage_values,
        "defect_level_values": defect_level_values,
        "visible_metric_keys": [metric.key for metric in visible_metrics],
        "metrics": [],
        "trends": [],
        "formulas": _formula_lines_for_metrics(visible_metrics),
        "analysis_mode": "escape",
    }

    visible_key_set = set(normalized_visible)
    loaded_series = list(series_list or [])
    # 有年份即可按筛选重算（空项目=全部项目）
    if not loaded_series and years:
        loaded_series = resolve_bi_escape_rate_quarter_trends(
            project_uuid=str(filters.get("project_uuid", "") or ""),
            project_name=str(filters.get("project_name", "") or ""),
            sprint_uuid=str(filters.get("sprint_uuid", "") or ""),
            sprint_name=str(filters.get("sprint_name", "") or ""),
            years=years,
            quarters=quarters,
            owner_uuids=list(filters.get("owner_uuids", []) or []),
            owner_names=list(filters.get("owner_names", []) or []),
            software_problem_category_values=software_problem_categories,
            defect_stage_values=defect_stage_values,
            defect_level_values=defect_level_values,
            catalog=catalog,
        )

    visible_series = _order_series_list(
        [series for series in loaded_series if series.definition.key in visible_key_set],
        [metric.key for metric in visible_metrics],
    )
    context["trends"] = [
        _trend_snapshot(series.definition, series.points) for series in visible_series
    ]
    context["trend_series"] = visible_series
    context["analysis"] = _build_trend_analysis(visible_series)
    return context


def _format_escape_created_period(years: list[int], quarters: list[int]) -> str:
    if not years:
        return ""
    year_text = "、".join(f"{year}年" for year in sorted(years))
    if not quarters:
        return year_text
    quarter_text = "、".join(f"Q{quarter}" for quarter in sorted(quarters))
    return f"{year_text} · {quarter_text}"


def _finalize_summary_text(text: str, *, max_chars: int | None = None) -> str:
    normalized = str(text or "").strip()
    if not normalized:
        return ""
    if max_chars is None:
        return normalized
    return truncate_chinese_text(normalized, max_chars=max_chars)


def build_local_summary_text(context: dict[str, Any], *, max_chars: int | None = None) -> str:
    if not context.get("ready", True):
        reason = str(context.get("reason", "") or "").strip()
        if reason:
            return _finalize_summary_text(reason, max_chars=max_chars)

    analysis = [str(line).strip() for line in (context.get("analysis") or []) if str(line).strip()]
    if analysis:
        body = "。".join(analysis)
        return _finalize_summary_text(body, max_chars=max_chars)

    metrics = list(context.get("metrics") or [])
    if metrics:
        bad_items: list[str] = []
        warn_items: list[str] = []
        for line in metrics:
            text = str(line)
            title = text.split("：", 1)[0]
            if "未达标" in text:
                bad_items.append(title)
            elif "需关注" in text:
                warn_items.append(title)

        if bad_items:
            focus = "、".join(bad_items[:2])
            body = f"当前{len(metrics)}项指标中，{focus}未达标，建议优先跟进整改。"
        elif warn_items:
            focus = "、".join(warn_items[:2])
            body = f"当前{len(metrics)}项指标整体平稳，{focus}需持续关注。"
        else:
            body = f"当前{len(metrics)}项指标整体达标，质量表现良好，可保持现有节奏。"
        return _finalize_summary_text(body, max_chars=max_chars)

    trend_series = list(context.get("trend_series") or [])
    if trend_series:
        bad_items: list[str] = []
        for series in trend_series:
            definition = series.definition
            status = _threshold_status(definition, _latest_trend_value(series))
            if status == "bad":
                bad_items.append(definition.label_text)

        sprint_names = {
            str(getattr(point, "sprint_name", "") or "").strip()
            for series in trend_series
            for point in series.points
        }
        sprint_names.discard("")
        sprint_count = len(sprint_names) or 1
        if bad_items:
            focus = "、".join(bad_items[:2])
            body = (
                f"对比{sprint_count}个迭代，{len(trend_series)}项指标中"
                f"{focus}最新值未达标，建议重点跟进。"
            )
        else:
            body = f"对比{sprint_count}个迭代，{len(trend_series)}项指标整体达标，趋势表现良好。"
        return _finalize_summary_text(body, max_chars=max_chars)

    return _finalize_summary_text("当前无可见指标，请先选择项目与迭代。", max_chars=max_chars)


def truncate_chinese_text(text: str, *, max_chars: int = 100) -> str:
    normalized = str(text or "").strip()
    if len(normalized) <= max_chars:
        return normalized
    clipped = normalized[: max(1, max_chars - 1)].rstrip()
    return f"{clipped}…"
