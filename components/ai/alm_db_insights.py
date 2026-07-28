from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from components.alm.http.alm_filter_store import (
    STATUS_DONE,
    STATUS_IN_PROGRESS,
    STATUS_LABEL_BY_CATEGORY,
    STATUS_TO_DO,
)


def _parse_sync_age_hours(raw: str) -> float | None:
    text = str(raw or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            synced = datetime.strptime(text[:19], fmt)
            delta = datetime.now() - synced
            return max(0.0, delta.total_seconds() / 3600.0)
        except ValueError:
            continue
    return None


def build_analysis_insights(data: dict[str, Any]) -> list[str]:
    """基于查库结果生成可引用的规则洞察（供 LLM 深化解读）。"""
    insights: list[str] = []
    metrics = data.get("metrics") or {}
    overview = data.get("overview") or {}

    work_total = int(overview.get("work_item_total") or 0)
    defect_total = int(overview.get("defect_total") or 0)
    work_ip = float(metrics.get("work_in_progress_ratio") or 0)
    defect_ip = float(metrics.get("defect_in_progress_ratio") or 0)
    defect_work = float(metrics.get("defect_to_work_ratio") or 0)

    if work_total <= 0 and defect_total <= 0:
        insights.append("本地库暂无快照数据，需先在 ALM 页完成同步。")
        return insights

    if work_total > 0:
        if work_ip >= 0.55:
            insights.append(
                f"工作项进行中占比约 {int(work_ip * 100)}%，交付压力或并行任务较多。"
            )
        elif work_ip <= 0.15 and int(metrics.get("work_in_progress") or 0) >= 0:
            done = int((overview.get("work_status") or {}).get(STATUS_DONE, 0))
            if done > work_total * 0.5:
                insights.append("工作项以已完成为主，当前积压相对较少。")

    if defect_total > 0:
        if defect_ip >= 0.5:
            insights.append(
                f"缺陷进行中占比约 {int(defect_ip * 100)}%，质量闭环需关注。"
            )
        if work_total > 0 and defect_work >= 1.0:
            insights.append(
                f"缺陷总量/工作项总量约 {defect_work:.2f}，缺陷密度偏高。"
            )
        elif work_total > 0 and defect_work <= 0.3:
            insights.append("相对工作项，缺陷总量较低，质量面相对可控。")

    for label, hours in (
        ("工作项", _parse_sync_age_hours(str(overview.get("work_sync_at", "")))),
        ("缺陷", _parse_sync_age_hours(str(overview.get("defect_sync_at", "")))),
    ):
        if hours is None:
            continue
        if hours >= 72:
            insights.append(f"{label}快照已超过 3 天未同步，分析结论可能滞后。")
        elif hours >= 24:
            insights.append(f"{label}快照已超过 24 小时，建议重新同步后再决策。")

    workload = data.get("member_workload") or []
    if workload:
        top = workload[0]
        total_items = int(top.get("work_count", 0)) + int(top.get("defect_count", 0))
        combined = work_total + defect_total
        if combined > 0 and total_items / combined >= 0.25:
            insights.append(
                f"「{top.get('name')}」手头工作项+缺陷合计 {total_items} 条，负荷最高。"
            )

    work_projects = data.get("work_projects") or []
    defect_projects = data.get("defect_projects") or []
    if work_projects and defect_projects:
        wp = {str(p.get("name", "")): int(p.get("count", 0)) for p in work_projects}
        dp = {str(p.get("name", "")): int(p.get("count", 0)) for p in defect_projects}
        overlap = set(wp) & set(dp)
        if overlap:
            hot = max(overlap, key=lambda name: wp.get(name, 0) + dp.get(name, 0))
            insights.append(f"项目「{hot}」同时出现在工作项与缺陷 TOP，需重点跟进。")

    scope_snap = data.get("ui_scope_snapshot")
    if isinstance(scope_snap, dict) and scope_snap.get("total", 0) > 0:
        tab = scope_snap.get("tab_label") or "当前页"
        insights.append(
            f"当前界面（{tab}）筛选范围内约 {scope_snap.get('total')} 条，"
            "以下全局指标供对照参考。"
        )

    field_metrics = data.get("field_metrics") or {}
    if isinstance(field_metrics, dict) and field_metrics.get("ok"):
        work_fm = field_metrics.get("work_items") or {}
        if int(work_fm.get("total") or 0) > 0:
            open_sub = int(work_fm.get("open_subtasks") or 0)
            if open_sub >= max(3, int(work_fm["total"]) * 0.2):
                insights.append(
                    f"约 {open_sub} 条工作项仍有未完成子任务，拆解交付需关注。"
                )
            remain = int(work_fm.get("with_remaining_hours") or 0)
            if remain >= max(5, int(work_fm["total"]) * 0.25):
                insights.append(
                    f"约 {remain} 条工作项登记了剩余工时，排期与人力占用需核对。"
                )
            deadlines = int(work_fm.get("with_deadline") or 0)
            work_total_fm = int(work_fm.get("total") or 0)
            if (
                work_total_fm > 0
                and deadlines > 0
                and deadlines >= work_total_fm * 0.4
            ):
                pct = int(deadlines * 100 / work_total_fm)
                insights.append(
                    f"约 {pct}% 工作项设置了截止时间，可结合进行中项排查临期风险。"
                )

    if not insights:
        insights.append("整体分布较均衡，可结合 TOP 项目/负责人样例进一步排查。")
    return insights[:8]


def build_defect_analysis_insights(data: dict[str, Any]) -> list[str]:
    """缺陷专项规则洞察（focus_dataset=defects 时使用）。"""
    insights: list[str] = []
    overview = data.get("overview") or {}
    metrics = data.get("metrics") or {}
    defect_total = int(overview.get("defect_total") or 0)
    defect_in_progress = int(metrics.get("defect_in_progress") or 0)
    defect_ip = float(metrics.get("defect_in_progress_ratio") or 0)

    if defect_total <= 0:
        insights.append("本地库暂无缺陷快照，请先在 ALM 页同步缺陷数据。")
        return insights

    insights.append(
        f"缺陷快照共 {defect_total} 条，进行中 {defect_in_progress} 条"
        f"（占比约 {int(defect_ip * 100)}%）。"
    )

    if defect_ip >= 0.5:
        insights.append("未关闭缺陷占比较高，建议按项目或研发负责人排查积压与阻塞项。")
    elif defect_ip <= 0.2:
        done = int((overview.get("defect_status") or {}).get(STATUS_DONE, 0))
        if done > defect_total * 0.5:
            insights.append("缺陷以已完成为主，当前质量闭环压力相对可控。")

    defect_projects = data.get("defect_projects") or []
    if defect_projects:
        top = defect_projects[0]
        insights.append(
            f"缺陷集中在项目「{top.get('name')}」（{top.get('count', 0)} 条），可优先复盘。"
        )

    defect_creators = data.get("defect_creators") or data.get("defect_assignees") or []
    if defect_creators:
        top = defect_creators[0]
        insights.append(
            f"缺陷创建人 TOP 为「{top.get('name')}」（{top.get('count', 0)} 条，测试提交）。"
        )

    priority = (data.get("priority_breakdown") or {}).get("defects") or []
    if priority:
        urgent = next(
            (item for item in priority if re.search(r"紧急|高|P0|P1", str(item.get("name", "")), re.I)),
            None,
        )
        if urgent and int(urgent.get("count") or 0) > 0:
            insights.append(
                f"高优/紧急缺陷约 {urgent.get('count')} 条（{urgent.get('name')}），需优先处理。"
            )

    age = _parse_sync_age_hours(str(overview.get("defect_sync_at", "")))
    if age is not None and age >= 24:
        insights.append("缺陷快照已超过 24 小时未同步，分析结论可能滞后。")

    field_metrics = data.get("field_metrics") or {}
    defect_fm = (field_metrics.get("defects") or {}) if isinstance(field_metrics, dict) else {}
    if int(defect_fm.get("total") or 0) > 0:
        deadlines = int(defect_fm.get("with_deadline") or 0)
        total_fm = int(defect_fm.get("total") or 0)
        if deadlines > 0 and deadlines >= total_fm * 0.3:
            insights.append(
                f"约 {int(deadlines * 100 / total_fm)}% 缺陷设置了截止时间，可关注临期与逾期项。"
            )

    if not insights:
        insights.append("缺陷分布较分散，可结合项目分布与创建人 TOP 进一步定位。")
    return insights[:8]


def build_test_plan_insights(data: dict[str, Any]) -> list[str]:
    """测试计划 / 用例维度规则洞察。"""
    insights: list[str] = []
    overview = data.get("overview") or {}
    summary = data.get("test_plan_summary") or {}
    plan_total = int(overview.get("test_plan_total") or summary.get("total") or 0)
    case_total = int(overview.get("test_plan_case_total") or summary.get("case_total") or 0)

    if plan_total <= 0 and case_total <= 0:
        return insights

    insights.append(
        f"测试计划 {plan_total} 个，关联用例 {case_total} 条"
        + (f"，步骤 {int(overview.get('test_plan_step_total') or 0)} 条" if overview.get("test_plan_step_total") else "")
        + "。"
    )

    failed_plans = summary.get("top_failed_plans") or []
    if failed_plans:
        top = failed_plans[0]
        failed_count = int(top.get("count") or 0)
        if failed_count > 0:
            insights.append(
                f"失败用例最多的计划为「{top.get('name')}」（{failed_count} 条失败），需优先回归。"
            )

    status_items = summary.get("status_breakdown") or []
    in_progress = next(
        (item for item in status_items if str(item.get("category") or "") == "in_progress"),
        None,
    )
    if in_progress and int(in_progress.get("count") or 0) > 0:
        insights.append(
            f"进行中测试计划 {int(in_progress.get('count') or 0)} 个，需关注执行进度与阻塞项。"
        )

    age = _parse_sync_age_hours(str(overview.get("test_plan_sync_at", "")))
    if age is not None and age >= 24:
        insights.append("测试计划快照已超过 24 小时未同步，测试面分析可能滞后。")

    return insights[:5]


def build_recommended_actions(data: dict[str, Any]) -> list[dict[str, str]]:
    """基于多维度数据生成可执行建议（供 LLM 引用，须与 insights 一致）。"""
    actions: list[dict[str, str]] = []
    metrics = data.get("metrics") or {}
    overview = data.get("overview") or {}
    summary = data.get("test_plan_summary") or {}

    work_total = int(overview.get("work_item_total") or 0)
    defect_total = int(overview.get("defect_total") or 0)
    defect_ip = float(metrics.get("defect_in_progress_ratio") or 0)
    work_ip = float(metrics.get("work_in_progress_ratio") or 0)
    defect_work = float(metrics.get("defect_to_work_ratio") or 0)

    if defect_total > 0 and defect_ip >= 0.45:
        actions.append(
            {
                "priority": "高",
                "area": "缺陷闭环",
                "action": "按项目与研发负责人梳理未关闭缺陷，优先处理高优/阻塞项并设定关闭目标",
                "basis": f"缺陷进行中占比约 {int(defect_ip * 100)}%",
            }
        )

    if work_total > 0 and work_ip >= 0.55:
        actions.append(
            {
                "priority": "中",
                "area": "交付节奏",
                "action": "审查进行中工作项的截止时间与子任务完成度，识别临期与并行过多的人员",
                "basis": f"工作项进行中占比约 {int(work_ip * 100)}%",
            }
        )

    if work_total > 0 and defect_work >= 1.0:
        actions.append(
            {
                "priority": "高",
                "area": "质量密度",
                "action": "对缺陷密度最高的项目做根因复盘，加强提测前自检与回归覆盖",
                "basis": f"缺陷/工作项比约 {defect_work:.2f}",
            }
        )

    workload = data.get("member_workload") or []
    if workload:
        top = workload[0]
        combined = int(top.get("work_count") or 0) + int(top.get("defect_count") or 0)
        if combined >= 8:
            actions.append(
                {
                    "priority": "中",
                    "area": "人力负荷",
                    "action": f"与「{top.get('name')}」对齐手头 {combined} 项工作项+缺陷，必要时重新分配或延期低优任务",
                    "basis": "成员负荷 TOP1",
                }
            )

    failed_plans = summary.get("top_failed_plans") or []
    if failed_plans and int(failed_plans[0].get("count") or 0) > 0:
        top = failed_plans[0]
        actions.append(
            {
                "priority": "高",
                "area": "测试回归",
                "action": f"优先回归计划「{top.get('name')}」中 {top.get('count')} 条失败用例，确认是否阻塞发布",
                "basis": "失败用例计划 TOP1",
            }
        )

    for label, hours in (
        ("工作项", _parse_sync_age_hours(str(overview.get("work_sync_at", "")))),
        ("缺陷", _parse_sync_age_hours(str(overview.get("defect_sync_at", "")))),
        ("测试计划", _parse_sync_age_hours(str(overview.get("test_plan_sync_at", "")))),
    ):
        if hours is not None and hours >= 24:
            actions.append(
                {
                    "priority": "中",
                    "area": "数据 freshness",
                    "action": f"在 ALM 页重新同步{label}数据后再做决策",
                    "basis": f"{label}快照超过 24 小时",
                }
            )
            break

    if not actions and (work_total > 0 or defect_total > 0):
        actions.append(
            {
                "priority": "低",
                "area": "持续改进",
                "action": "维持当前节奏，定期查看 TOP 项目/负责人与进行中样例，关注异常波动",
                "basis": "整体指标未见明显风险",
            }
        )
    return actions[:6]
