from __future__ import annotations

import re
from typing import Any

from components.ai.alm_analysis_brief import synthesize_offline_analysis
from components.ai.alm_data_tools import (
    _member_name_matches,
    _short_member_name,
    check_alm_db_has_records,
    format_timestamp_label,
    format_overview_report,
)
from components.ai.alm_query_intent import (
    assignee_field_label,
    defect_person_distribution_label,
    infer_aggregate_dimension,
    infer_defect_person_role,
    infer_sample_table_columns,
    wants_dimension_rank_query,
)
from components.ai.alm_query_slots import AlmQuerySlots, empty_slots, merge_prompt_with_slots
from components.ai.alm_tool_registry import (
    apply_tool_runs_to_slots,
    execute_tool_plan,
    is_weekly_report_query,
    needs_llm_summary,
    resolve_tool_plan,
)
from components.ai.alm_ui_context import format_time_range_label
from components.ai.alm_ui_context import (
    effective_scope_for_prompt,
    extract_time_range_from_prompt,
    format_time_range_label,
)
from components.ai.xiaotai_markdown import markdown_table
from components.alm.http.alm_filter_store import STATUS_IN_PROGRESS, STATUS_LABEL_BY_CATEGORY

HELP_TEXT = """我可以用自然语言查询并分析本地 ALM 数据库（data/alm_tasks.db），例如：

· 数据库里有多少数据？ / 本地库概览
· 有多少进行中的工作项？ / 进行中的缺陷有哪些？
· 工作项按项目分布 / 谁负责的缺陷最多？
· 最近一个月谁的任务最多？ / 本周工作周报
· 帮我写一份周报 / 生成本周工作报告
· 数据分析：「BUG什么类型的最多」「哪种优先级最高」「按类型/项目/状态分布」
· 在 ALM「缺陷」页签可直接问「有多少进行中」「按项目分布」（默认查缺陷库）
· 配电项目进行中的工作项，要带截止和工时 / 本周会逾期的任务
· XX 迭代里的高优任务 / 项目 XX 的缺陷
· 帮我分析一下当前数据 / 请深度分析本地数据的风险与瓶颈
· 当前筛选有多少？ / 按当前筛选统计（与列表一致）

· 测试计划：「有多少进行中的测试计划？」「XX计划里有哪些失败用例？」
· 计划详情：「哪个计划失败用例最多？」「用例结果分布」
· 弹窗步骤：「用例 TC-123 的步骤实际结果填完了吗？」（在计划详情页可直接问）
· 实际结果：「T67009 的实际结果是什么？」「哪些步骤实际结果未填？」
· 实际结果分析：「分析当前计划实际结果填写情况」「失败步骤的实际结果有哪些？」
· 实际结果搜索：「实际结果包含总控的步骤有哪些？」

· 支持多轮追问（如先问「配电项目进行中任务」，再说「只要逾期的」「缺陷呢」）；点「新对话」可清空上下文
· 口语化问法：「登录相关的问题」「我负责的进行中有多少」「快到期的工作项」
· 输入「帮助」查看说明
· 未配置 API 时，周报与分析类问题会返回本地数据报告
· 配置 API 后，「写周报」等可在此基础上智能润色
· 查询会使用库内全部结构化字段（编号、工时、子任务、截止时间、重要字段等）

请先确保已在 ALM 页完成同步。"""


def _format_rank_table(title: str, items: list[dict[str, Any]], *, name_key: str = "name") -> list[str]:
    """将 TOP 排行格式化为 Markdown 表格（由小泰渲染为 UI 表格）。"""
    if not items:
        return []
    rows = [
        [str(index), str(item.get(name_key) or "（未填）"), str(item.get("count", ""))]
        for index, item in enumerate(items, start=1)
    ]
    return ["", title, markdown_table(["排名", "名称", "数量"], rows)]


def _format_workload_table(
    items: list[dict[str, Any]],
    *,
    highlight_name: str = "",
) -> str:
    if not items:
        return ""
    highlight_rows: list[int] = []
    rows: list[list[str]] = []
    for index, item in enumerate(items):
        display_name = _short_member_name(str(item.get("name") or ""))
        row_rank = int(item.get("rank") or index + 1)
        if highlight_name and _member_name_matches(str(item.get("name") or ""), highlight_name):
            highlight_rows.append(index)
            display_name = f"**{display_name}**"
        rows.append(
            [
                str(row_rank),
                display_name,
                str(item.get("work_count", 0)),
                str(item.get("defect_count", 0)),
                str(item.get("total", 0)),
            ]
        )
    return markdown_table(
        ["排名", "成员", "工作项", "提交缺陷", "合计"],
        rows,
        table_class="xm-table-workload",
        highlight_rows=highlight_rows,
        numeric_cols=[2, 3, 4],
    )


def _format_workload_focus_conclusion(focused: dict[str, Any], *, total_members: int) -> str:
    name = str(focused.get("short_name") or focused.get("name") or "").strip()
    rank = int(focused.get("rank") or 0)
    total = int(focused.get("total") or 0)
    work = int(focused.get("work_count") or 0)
    defect = int(focused.get("defect_count") or 0)
    level = str(focused.get("level") or "").strip()
    avg = float(focused.get("avg_total") or 0)
    line = (
        f"**{name}** 当前合计 **{total}** 条（工作项 {work}、提交缺陷 {defect}），"
        f"在 {total_members} 人中排名第 **{rank}**"
    )
    if avg > 0 and level and level != "—":
        line += f"，团队人均约 {avg:.1f} 条，负荷 **{level}**"
    return line + "。"


def _cell_value_for_sample(row: dict[str, Any], field_key: str) -> str:
    if field_key == "assignee":
        return str(row.get("assignee") or row.get("owner") or "")
    if field_key == "name":
        return str(row.get("name") or "（无标题）")
    if field_key == "important_fields":
        items = row.get("important_fields")
        if isinstance(items, list) and items:
            parts = [
                f"{item.get('name', '')}:{item.get('value', '')}"
                for item in items[:3]
                if isinstance(item, dict)
            ]
            return "；".join(parts) if parts else ""
        return ""
    return str(row.get(field_key) or "")


def _format_sample_table(
    title: str,
    samples: list[dict[str, Any]],
    *,
    prompt: str = "",
    select_fields: list[str] | None = None,
) -> list[str]:
    if not samples:
        return []
    columns = infer_sample_table_columns(prompt, select_fields)
    headers = [header for header, _ in columns]
    rows = [
        [_cell_value_for_sample(row, field_key) for _, field_key in columns]
        for row in samples
    ]
    return ["", title, markdown_table(headers, rows)]


def _snapshot_filter_summary(result: dict[str, Any], args: dict[str, Any] | None = None) -> list[str]:
    """在报告中标明 NL/SQL 解析到的筛选条件。"""
    lines: list[str] = []
    payload = args if isinstance(args, dict) else {}
    for label, key in (
        ("项目", "project_names"),
        ("迭代", "sprint_names"),
        ("优先级", "priority_values"),
    ):
        names = result.get(key) or payload.get(key) or []
        if names:
            lines.append(f"{label}筛选：{'、'.join(str(n) for n in names)}")
    deadline_mode = str(result.get("deadline_mode") or payload.get("deadline_mode") or "").strip()
    deadline_labels = {
        "overdue": "已逾期",
        "due_this_week": "本周到期",
        "no_deadline": "未设截止时间",
        "has_deadline": "已设截止时间",
    }
    if deadline_mode in deadline_labels:
        lines.append(f"截止：{deadline_labels[deadline_mode]}")
    search_fields = result.get("search_fields") or payload.get("search_fields") or []
    if search_fields:
        lines.append(f"搜索范围：{'、'.join(str(f) for f in search_fields)}")
    return lines


def _dataset_label(dataset: str) -> str:
    labels = {
        "defects": "缺陷",
        "work_items": "工作项",
        "test_plans": "测试计划",
        "test_plan_cases": "计划用例",
        "test_cases": "计划用例",
        "test_plan_steps": "用例步骤",
        "actual_results": "实际结果",
    }
    return labels.get(str(dataset or "").strip(), "工作项")


def _wants_ranking_conclusion(prompt: str) -> bool:
    text = str(prompt or "").strip()
    if wants_dimension_rank_query(text) or infer_aggregate_dimension(text):
        return False
    return bool(
        re.search(
            r"谁|哪[个位]?人|哪位|哪个项目|最忙|负荷",
            text,
        )
        and re.search(r"最多|最大|排行|第一", text)
    )


def _format_dimension_rank_conclusion(
    dataset: str,
    dimension_label: str,
    total: int,
    top_items: list[dict[str, Any]],
    *,
    time_range_label: str = "全库",
) -> str:
    scope_desc = str(time_range_label or "全库").strip() or "全库"
    kind = _dataset_label(dataset)
    if not top_items:
        return f"结论：在 {kind}（{scope_desc}，共 {total} 条）中未找到{dimension_label}分布数据。"
    top = top_items[0]
    name = str(top.get("name") or "（未填）").strip()
    count = int(top.get("count") or 0)
    lines = [
        f"结论：{kind} 中 {dimension_label} 最多的是「{name}」，共 {count} 条"
        f"（{scope_desc} 共 {total} 条）。",
    ]
    if len(top_items) > 1:
        others = "、".join(
            f"{item.get('name')} {item.get('count')}条"
            for item in top_items[1:4]
        )
        lines.append(f"其次：{others}。")
    return "\n".join(lines)


def _format_assignee_rank_conclusion(
    dataset: str,
    total: int,
    top_assignees: list[dict[str, Any]],
    *,
    time_range_label: str = "全库",
    person_role: str = "creator",
) -> str:
    scope_desc = str(time_range_label or "全库").strip() or "全库"
    person_label = assignee_field_label(dataset, person_role)
    if not top_assignees:
        return f"结论：在 {_dataset_label(dataset)}（{scope_desc}，共 {total} 条）中未找到{person_label}信息。"
    top = top_assignees[0]
    name = str(top.get("name") or "（未指定）").strip()
    count = int(top.get("count") or 0)
    kind = _dataset_label(dataset)
    if dataset == "defects" and person_role == "creator":
        lead = f"结论：提交/创建 {kind} 最多的是「{name}」，共 {count} 条"
    elif dataset == "defects" and person_role == "assignee":
        lead = f"结论：负责 {kind} 最多的是「{name}」，共 {count} 条"
    else:
        lead = f"结论：{kind}数量最多的是「{name}」，共 {count} 条"
    lines = [f"{lead}（{scope_desc} 共 {total} 条）。"]
    if len(top_assignees) > 1:
        others = "、".join(
            f"{item.get('name')} {item.get('count')}条"
            for item in top_assignees[1:4]
        )
        lines.append(f"其次：{others}。")
    return "\n".join(lines)


def _in_progress_samples(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        row
        for row in samples
        if str(row.get("status_category") or "") == STATUS_IN_PROGRESS
    ]


def format_weekly_report(
    data: dict[str, Any],
    *,
    time_range_label: str = "本周",
    member_hint: str = "",
) -> str:
    """基于 get_analysis_context 结果生成本地周报骨架（无需 LLM）。"""
    overview = data.get("overview") or {}
    metrics = data.get("metrics") or {}
    scope_snap = data.get("ui_scope_snapshot") or {}
    scope_total = int(scope_snap.get("total") or 0) if scope_snap.get("ok") else None

    lines = [
        f"【ALM 工作周报】{time_range_label}",
        f"统计范围：{time_range_label}内创建的工作项与缺陷（本地快照）",
    ]
    if member_hint:
        lines.append(f"关注成员：{member_hint}")
    lines.append("")

    lines.append("## 一、整体概览")
    work_total = int(overview.get("work_item_total") or 0)
    defect_total = int(overview.get("defect_total") or 0)
    lines.append(
        f"- 工作项快照 **{work_total}** 条（同步 {format_timestamp_label(overview.get('work_sync_at', ''))}）"
    )
    lines.append(
        f"- 缺陷快照 **{defect_total}** 条（同步 {format_timestamp_label(overview.get('defect_sync_at', ''))}）"
    )
    lines.append(
        f"- 进行中：工作项 **{metrics.get('work_in_progress', 0)}** 条"
        f"（{int(float(metrics.get('work_in_progress_ratio', 0)) * 100)}%），"
        f"缺陷 **{metrics.get('defect_in_progress', 0)}** 条"
        f"（{int(float(metrics.get('defect_in_progress_ratio', 0)) * 100)}%）"
    )
    if scope_total is not None:
        tab = data.get("ui_scope_hint") or scope_snap.get("tab_label") or "当前筛选"
        lines.append(f"- 当前界面筛选（{tab}）：**{scope_total}** 条")
    lines.append("")

    lines.append("## 二、分布与负荷")
    lines.extend(
        _format_rank_table(f"{time_range_label} · 工作项项目 TOP", data.get("work_projects") or [])
    )
    lines.extend(
        _format_rank_table(f"{time_range_label} · 缺陷项目 TOP", data.get("defect_projects") or [])
    )
    lines.extend(
        _format_rank_table(
            f"{time_range_label} · 工作项负责人 TOP",
            data.get("work_assignees") or [],
            name_key="name",
        )
    )
    lines.extend(
        _format_rank_table(
            f"{time_range_label} · 缺陷创建人 TOP",
            data.get("defect_creators") or data.get("defect_assignees") or [],
            name_key="name",
        )
    )
    workload = data.get("member_workload") or []
    if workload:
        lines.extend(["", "## 三、成员负荷 TOP", _format_workload_table(workload)])

    work_samples = _in_progress_samples(data.get("work_samples") or [])
    defect_samples = _in_progress_samples(data.get("defect_samples") or [])
    if work_samples or defect_samples:
        lines.append("")
        lines.append("## 四、进行中事项样例")
        if work_samples:
            lines.extend(_format_sample_table("工作项", work_samples[:6])[1:])
        if defect_samples:
            lines.extend(_format_sample_table("缺陷", defect_samples[:6])[1:])

    insights = data.get("insights") or []
    if insights:
        lines.append("")
        lines.append("## 五、数据发现")
        for index, item in enumerate(insights, start=1):
            lines.append(f"{index}. {item}")

    compare = data.get("work_defect_compare") or {}
    notes = compare.get("comparison_notes") or []
    if notes:
        lines.append("")
        lines.append("## 六、工作项与缺陷对比")
        for note in notes:
            lines.append(f"- {note}")

    lines.extend(
        [
            "",
            "## 七、下周建议（待补充）",
            "- 根据上方进行中占比与负荷分布，优先推进高负荷成员手头事项；",
            "- 关注缺陷与工作项比例异常的项目；",
            "- 配置 API Key 后，可让小泰基于本报告自动润色为正式周报正文。",
        ]
    )
    return "\n".join(lines)


def format_defect_analysis_context_report(data: dict[str, Any]) -> str:
    """缺陷专项分析快照（focus_dataset=defects）。"""
    overview = data.get("overview") or {}
    metrics = data.get("metrics") or {}
    lines = [
        "【本地 ALM 缺陷分析快照】",
        f"缺陷：{overview.get('defect_total', 0)} 条（同步 {format_timestamp_label(overview.get('defect_sync_at', ''))}）",
        "",
        "进行中："
        f"缺陷 {metrics.get('defect_in_progress', 0)} 条"
        f"（占比 {int(float(metrics.get('defect_in_progress_ratio', 0)) * 100)}%）",
    ]
    lines.extend(
        _format_rank_table("缺陷 · 项目 TOP", data.get("defect_projects") or [])
    )
    lines.extend(
        _format_rank_table(
            "缺陷 · 创建人 TOP",
            data.get("defect_creators") or data.get("defect_assignees") or [],
            name_key="name",
        )
    )
    defect_active = _in_progress_samples(data.get("defect_samples") or [])
    if defect_active:
        lines.extend(_format_sample_table("进行中缺陷样例", defect_active))

    status_detail = (data.get("status_detail") or {}).get("defects") or []
    if status_detail:
        lines.extend(["", "状态分布："])
        for item in status_detail:
            lines.append(f"  · {item.get('label', item.get('category'))}: {item.get('count', 0)} 条")

    priority = (data.get("priority_breakdown") or {}).get("defects") or []
    if priority:
        lines.extend(["", "优先级 TOP："])
        for item in priority[:6]:
            lines.append(f"  · {item.get('name')}: {item.get('count', 0)} 条")

    insights = data.get("insights") or []
    if insights:
        lines.extend(["", "缺陷数据发现："])
        for index, item in enumerate(insights, start=1):
            lines.append(f"  {index}. {item}")

    scope_snap = data.get("ui_scope_snapshot") or {}
    if isinstance(scope_snap, dict) and scope_snap.get("dataset") == "defects":
        lines.append(
            f"\n当前界面（{scope_snap.get('tab_label') or '缺陷'}）筛选："
            f"{scope_snap.get('total', 0)} 条"
        )
    return "\n".join(lines)


def format_analysis_context_report(data: dict[str, Any]) -> str:
    overview = data.get("overview") or {}
    metrics = data.get("metrics") or {}
    lines = [
        "【本地 ALM 数据快照】",
        f"工作项：{overview.get('work_item_total', 0)} 条（同步 {format_timestamp_label(overview.get('work_sync_at', ''))}）",
        f"缺陷：{overview.get('defect_total', 0)} 条（同步 {format_timestamp_label(overview.get('defect_sync_at', ''))}）",
    ]
    if int(overview.get("test_plan_total") or 0) > 0 or int(overview.get("test_plan_case_total") or 0) > 0:
        lines.append(
            f"测试计划：{overview.get('test_plan_total', 0)} 个，"
            f"用例 {overview.get('test_plan_case_total', 0)} 条"
            f"（同步 {format_timestamp_label(overview.get('test_plan_sync_at', ''))}）"
        )
    lines.extend(
        [
            "",
            "进行中："
            f"工作项 {metrics.get('work_in_progress', 0)} 条"
            f"（占比 {int(float(metrics.get('work_in_progress_ratio', 0)) * 100)}%），"
            f"缺陷 {metrics.get('defect_in_progress', 0)} 条"
            f"（占比 {int(float(metrics.get('defect_in_progress_ratio', 0)) * 100)}%）",
        ]
    )

    lines.extend(
        _format_rank_table("全量统计 · 工作项项目 TOP", data.get("work_projects") or [])
    )
    lines.extend(
        _format_rank_table("全量统计 · 缺陷项目 TOP", data.get("defect_projects") or [])
    )
    lines.extend(
        _format_rank_table("全量统计 · 工作项负责人 TOP", data.get("work_assignees") or [])
    )
    lines.extend(
        _format_rank_table(
            "全量统计 · 缺陷创建人 TOP",
            data.get("defect_creators") or data.get("defect_assignees") or [],
        )
    )

    work_active = _in_progress_samples(data.get("work_samples") or [])
    defect_active = _in_progress_samples(data.get("defect_samples") or [])
    if work_active:
        lines.extend(_format_sample_table("进行中工作项样例", work_active))
    if defect_active:
        lines.extend(_format_sample_table("进行中缺陷样例", defect_active))

    insights = data.get("insights") or []
    if insights:
        lines.extend(["", "数据发现（规则洞察）："])
        for index, item in enumerate(insights, start=1):
            lines.append(f"  {index}. {item}")

    actions = data.get("recommended_actions") or []
    if actions:
        lines.extend(["", "建议措施（规则引擎，供 AI 引用）："])
        for index, item in enumerate(actions, start=1):
            if not isinstance(item, dict):
                continue
            lines.append(
                f"  {index}. [{item.get('priority', '中')}] {item.get('area', '')}："
                f"{item.get('action', '')}（依据：{item.get('basis', '')}）"
            )

    summary = data.get("test_plan_summary") or {}
    failed_plans = summary.get("top_failed_plans") or []
    if failed_plans:
        lines.extend(["", "失败用例 TOP 测试计划："])
        for index, item in enumerate(failed_plans[:5], start=1):
            lines.append(
                f"  {index}. {item.get('name', '')}：{item.get('count', 0)} 条失败"
            )

    workload = data.get("member_workload") or []
    if workload:
        lines.extend(["", "成员负荷 TOP", _format_workload_table(workload)])

    compare = data.get("work_defect_compare") or {}
    notes = compare.get("comparison_notes") or []
    if notes:
        lines.extend(["", "工作项 vs 缺陷："])
        for note in notes:
            lines.append(f"  · {note}")

    field_metrics = data.get("field_metrics") or {}
    work_fm = field_metrics.get("work_items") or {}
    if int(work_fm.get("total") or 0) > 0:
        lines.extend(
            [
                "",
                "工作项字段覆盖：",
                f"  · 设截止时间 {work_fm.get('with_deadline', 0)} 条，"
                f"有子任务 {work_fm.get('with_subtasks', 0)} 条，"
                f"未完成子任务 {work_fm.get('open_subtasks', 0)} 条",
                f"  · 登记工时 {work_fm.get('with_logged_hours', 0)} 条，"
                f"有剩余工时 {work_fm.get('with_remaining_hours', 0)} 条",
            ]
        )

    return "\n".join(lines)


def _format_status_breakdown(result: dict[str, Any]) -> str:
    kind = _dataset_label(str(result.get("dataset", "")))
    items = result.get("status_breakdown") or []
    lines = [f"【{kind} · 状态分布】合计 {result.get('total', 0)} 条"]
    if not items:
        lines.append("暂无数据。")
        return "\n".join(lines)
    rows = [
        [
            str(index),
            str(
                item.get("label")
                or STATUS_LABEL_BY_CATEGORY.get(str(item.get("category", "")), item.get("category"))
            ),
            str(item.get("count", 0)),
        ]
        for index, item in enumerate(items, start=1)
    ]
    lines.append(markdown_table(["序号", "状态", "数量"], rows))
    return "\n".join(lines)


def _format_priority_breakdown(result: dict[str, Any]) -> str:
    kind = _dataset_label(str(result.get("dataset", "")))
    items = result.get("top_priorities") or []
    lines = [f"【{kind} · 优先级分布】合计 {result.get('total', 0)} 条"]
    if not items:
        lines.append("暂无数据。")
        return "\n".join(lines)
    rows = [
        [str(index), str(item.get("name") or ""), str(item.get("count", 0))]
        for index, item in enumerate(items, start=1)
    ]
    lines.append(markdown_table(["排名", "优先级", "数量"], rows))
    return "\n".join(lines)


def _format_snapshot_list_section(
    *,
    title: str,
    prompt: str,
    result: dict[str, Any],
    run_args: dict[str, Any] | None,
    sample_title: str,
) -> str:
    samples = result.get("samples") or []
    select_fields = None
    if isinstance(run_args, dict):
        raw = run_args.get("select_fields")
        if isinstance(raw, list):
            select_fields = [str(item) for item in raw if str(item).strip()]
    lines = [title, *_snapshot_filter_summary(result, run_args)]
    assignees = result.get("assignee_names") or result.get("assign_names") or result.get("owner_names")
    dataset = str(result.get("dataset") or "")
    if not dataset and isinstance(run_args, dict):
        dataset = str(run_args.get("dataset") or "")
    assignee_label = assignee_field_label(dataset, infer_defect_person_role(prompt) if dataset == "defects" else "assignee")
    if assignees:
        lines.append(f"{assignee_label}筛选：{'、'.join(str(n) for n in assignees)}")
    if result.get("keyword"):
        lines.append(f"关键词：{result.get('keyword')}")
    if samples:
        lines.extend(
            _format_sample_table(
                sample_title,
                samples,
                prompt=prompt,
                select_fields=select_fields,
            )[1:]
        )
    if result.get("truncated"):
        lines.append("（仅展示部分结果）")
    count_only = isinstance(run_args, dict) and int(run_args.get("limit") or -1) == 0
    if not samples and int(result.get("total") or 0) > 0 and not count_only:
        lines.append("（未展开明细，仅返回数量）")
    if not samples and int(result.get("total") or 0) == 0:
        lines.append("未找到匹配项，可尝试放宽项目名/关键词或先同步 ALM 数据。")
    return "\n".join(lines)


def _format_test_plan_list_section(result: dict[str, Any]) -> str:
    lines = [
        f"【测试计划】合计 {result.get('total', 0)} 条"
        f"（{result.get('time_range_label') or '全库'}）"
    ]
    samples = result.get("samples") or []
    if not samples:
        lines.append("暂无数据。")
        return "\n".join(lines)
    rows = [
        [
            str(index),
            str(item.get("plan_name") or ""),
            str(item.get("owner_name") or ""),
            str(item.get("status") or ""),
            f"通过 {item.get('passed', '0')} / 失败 {item.get('failed', '0')}",
        ]
        for index, item in enumerate(samples, start=1)
    ]
    lines.append(markdown_table(["序号", "计划名称", "负责人", "状态", "通过/失败"], rows))
    if result.get("truncated"):
        lines.append("（仅展示部分结果）")
    return "\n".join(lines)


def _format_test_plan_case_list_section(result: dict[str, Any]) -> str:
    plan_name = str(result.get("plan_name") or "").strip()
    title = f"【计划用例 · {plan_name}】" if plan_name else "【计划用例】"
    lines = [f"{title}合计 {result.get('total', 0)} 条"]
    samples = result.get("samples") or []
    if not samples:
        lines.append("暂无数据。")
        return "\n".join(lines)
    rows = [
        [
            str(index),
            str(item.get("case_id") or item.get("case_name") or ""),
            str(item.get("result") or ""),
            str(item.get("executor_name") or ""),
            str(item.get("module_path") or ""),
        ]
        for index, item in enumerate(samples, start=1)
    ]
    lines.append(markdown_table(["序号", "用例", "结果", "执行人", "模块"], rows))
    if result.get("truncated"):
        lines.append("（仅展示部分结果）")
    return "\n".join(lines)


def _format_test_plan_step_section(result: dict[str, Any]) -> str:
    case_label = str(result.get("case_id") or result.get("case_name") or "").strip()
    plan_name = str(result.get("plan_name") or "").strip()
    stats = str(result.get("actual_stats") or "").strip()
    lines = [
        f"【用例步骤 · {plan_name} · {case_label}】共 {result.get('total', 0)} 步",
    ]
    if stats:
        lines.append(f"实际结果填写：{stats}")
    if result.get("all_actual_filled"):
        lines.append("结论：全部步骤的实际结果均已填写。")
    elif int(result.get("total") or 0) > 0:
        lines.append(
            f"结论：尚有 {int(result.get('total') or 0) - int(result.get('actual_filled') or 0)} 步未填写实际结果。"
        )
    samples = result.get("samples") or []
    if samples:
        rows = [
            [
                str(item.get("step_index") or index),
                str(item.get("step_desc") or "")[:36],
                str(item.get("actual_result") or "")[:48] or "（未填）",
                str(item.get("step_result") or ""),
            ]
            for index, item in enumerate(samples, start=1)
        ]
        lines.append(markdown_table(["步骤", "描述", "实际结果", "步骤结果"], rows))
    if result.get("truncated"):
        lines.append("（仅展示部分步骤）")
    return "\n".join(lines)


def _format_test_plan_metric_rank(result: dict[str, Any]) -> str:
    metric_label = str(result.get("metric_label") or "指标").strip()
    items = result.get("items") or []
    lines = [f"【测试计划 · {metric_label}排行】"]
    if not items:
        lines.append("暂无数据。")
        return "\n".join(lines)
    rows = [
        [str(index), str(item.get("name") or ""), str(item.get("count", 0))]
        for index, item in enumerate(items, start=1)
    ]
    lines.append(markdown_table(["排名", "计划名称", metric_label], rows))
    return "\n".join(lines)


def _format_test_plan_case_result_breakdown(result: dict[str, Any]) -> str:
    plan_name = str(result.get("plan_name") or "").strip()
    scope = f" · {plan_name}" if plan_name else ""
    items = result.get("items") or []
    lines = [f"【计划用例 · 执行结果分布{scope}】合计 {result.get('total', 0)} 条"]
    if not items:
        lines.append("暂无数据。")
        return "\n".join(lines)
    rows = [
        [str(index), str(item.get("name") or ""), str(item.get("count", 0))]
        for index, item in enumerate(items, start=1)
    ]
    lines.append(markdown_table(["序号", "结果", "数量"], rows))
    return "\n".join(lines)


def _format_actual_results_query_section(result: dict[str, Any]) -> str:
    plan_name = str(result.get("plan_name") or "").strip()
    case_id = str(result.get("case_identifier") or "").strip()
    scope_label = plan_name or "当前计划"
    if case_id:
        scope_label = f"{scope_label} · {case_id}"
    mode = str(result.get("actual_mode") or "all").strip()
    mode_labels = {
        "all": "全部",
        "empty": "未填写",
        "filled": "已填写",
        "failed_step": "失败步骤",
        "non_trivial": "非「显示正确」",
    }
    mode_label = mode_labels.get(mode, mode)
    keyword = str(result.get("keyword") or "").strip()
    lines = [
        f"【实际结果 · {scope_label}】筛选：{mode_label} · 匹配 {result.get('total', 0)} 条",
    ]
    if result.get("plan_actual_stats"):
        lines.append(f"计划整体填写：{result['plan_actual_stats']}")
    if keyword:
        lines.append(f"关键词：{keyword}")
    samples = result.get("samples") or []
    if not samples:
        lines.append("暂无匹配的实际结果。")
        return "\n".join(lines)
    rows = [
        [
            str(index),
            str(item.get("case_id") or item.get("case_name") or ""),
            str(item.get("step_index") or ""),
            str(item.get("actual_result") or "")[:56] or "（未填）",
            str(item.get("step_result") or ""),
        ]
        for index, item in enumerate(samples, start=1)
    ]
    lines.append(markdown_table(["序号", "用例", "步骤", "实际结果", "步骤结果"], rows))
    if result.get("truncated"):
        lines.append("（仅展示部分结果）")
    return "\n".join(lines)


def _format_actual_results_analysis_section(result: dict[str, Any]) -> str:
    plan_name = str(result.get("plan_name") or "").strip() or "当前计划"
    case_id = str(result.get("case_identifier") or "").strip()
    title = f"【实际结果分析 · {plan_name}】"
    if case_id:
        title = f"【实际结果分析 · {plan_name} · {case_id}】"
    lines = [title]
    if result.get("actual_stats"):
        lines.append(f"填写进度：{result['actual_stats']}")
    for item in result.get("insights") or []:
        lines.append(f"· {item}")

    failed_samples = result.get("failed_samples") or []
    if failed_samples:
        lines.append("")
        lines.append("失败步骤实际结果：")
        rows = [
            [
                str(index),
                str(item.get("case_id") or ""),
                str(item.get("step_index") or ""),
                str(item.get("actual_result") or "")[:56] or "（未填）",
            ]
            for index, item in enumerate(failed_samples, start=1)
        ]
        lines.append(markdown_table(["序号", "用例", "步骤", "实际结果"], rows))

    notable = result.get("notable_actuals") or []
    if notable:
        lines.append("")
        lines.append("非「显示正确」类实际结果 TOP：")
        rows = [
            [str(index), str(item.get("text") or "")[:60], str(item.get("count", 0))]
            for index, item in enumerate(notable, start=1)
        ]
        lines.append(markdown_table(["排名", "实际结果摘要", "次数"], rows))

    incomplete = result.get("incomplete_cases") or []
    if incomplete:
        lines.append("")
        lines.append("未填完实际结果的用例：")
        rows = [
            [
                str(index),
                str(item.get("case_id") or item.get("case_name") or ""),
                str(item.get("empty_steps", 0)),
                str(item.get("total_steps", 0)),
            ]
            for index, item in enumerate(incomplete, start=1)
        ]
        lines.append(markdown_table(["序号", "用例", "未填步骤", "总步骤"], rows))
    return "\n".join(lines)


def _format_actual_result_terms_section(result: dict[str, Any]) -> str:
    plan_name = str(result.get("plan_name") or "").strip() or "当前计划"
    case_id = str(result.get("case_identifier") or "").strip()
    title = f"【实际结果词频 · {plan_name}】"
    if case_id:
        title = f"【实际结果词频 · {plan_name} · {case_id}】"
    lines = [
        title,
        f"有效实际结果文本 {result.get('total_steps_with_text', 0)} 条"
        f"（已排除「显示正确」等无信息短语）",
    ]
    top_terms = result.get("top_terms") or []
    if not top_terms:
        lines.append("暂无可统计的实际结果词语。")
        return "\n".join(lines)
    top = top_terms[0]
    lines.append(
        f"结论：出现最多的是「{top.get('term', '')}」，共 {top.get('count', 0)} 次。"
    )
    rows = [
        [str(item.get("rank", index)), str(item.get("term") or ""), str(item.get("count", 0))]
        for index, item in enumerate(top_terms, start=1)
    ]
    lines.append("")
    lines.append(markdown_table(["排名", "词语", "出现次数"], rows))
    return "\n".join(lines)


def format_tool_runs_report(_prompt: str, tool_runs: list[dict[str, Any]]) -> str | None:
    sections: list[str] = []
    for run in tool_runs:
        name = str(run.get("name", "")).strip()
        run_args = run.get("args") if isinstance(run.get("args"), dict) else {}
        result = run.get("result") if isinstance(run.get("result"), dict) else {}
        if not result.get("ok"):
            sections.append(f"【{name}】查询失败：{result.get('error', '未知错误')}")
            continue

        if name == "get_db_overview":
            sections.append(format_overview_report(result))
        elif name == "get_analysis_context":
            if is_weekly_report_query(_prompt):
                prompt_range = extract_time_range_from_prompt(_prompt)
                time_label = (
                    format_time_range_label(*prompt_range)
                    if prompt_range
                    else "本周"
                )
                member = str(result.get("focused_member") or "").strip()
                sections.append(
                    format_weekly_report(
                        result,
                        time_range_label=time_label,
                        member_hint=member,
                    )
                )
            else:
                deep = result.get("analysis_depth") == "deep"
                if str(result.get("focus_dataset") or "") == "defects":
                    title = "【本地 ALM 缺陷深度分析快照】" if deep else "【本地 ALM 缺陷分析快照】"
                    body = format_defect_analysis_context_report(result)
                    sections.append(body.replace("【本地 ALM 缺陷分析快照】", title, 1))
                else:
                    title = "【本地 ALM 深度分析快照】" if deep else "【本地 ALM 数据快照】"
                    body = format_analysis_context_report(result)
                    sections.append(body.replace("【本地 ALM 数据快照】", title, 1))
        elif name in {"query_work_items", "query_defects"}:
            kind = _dataset_label(
                str(
                    result.get("dataset")
                    or ("defects" if name == "query_defects" else "work_items")
                )
            )
            if _wants_ranking_conclusion(_prompt):
                sections.append(
                    f"【{kind}】该问题需要按负责人/项目聚合统计。"
                    f"请改问「谁的任务最多」或使用分析类提问；"
                    f"当前列表查询无法直接得出排行结论（全库 {result.get('total', 0)} 条）。"
                )
                continue
            title = f"【{kind}】合计 {result.get('total', 0)} 条"
            sections.append(
                _format_snapshot_list_section(
                    title=title,
                    prompt=_prompt,
                    result=result,
                    run_args=run_args,
                    sample_title="明细样例",
                )
            )
        elif name == "aggregate_by_dimension":
            kind = _dataset_label(str(result.get("dataset", "")))
            dim_label = str(result.get("dimension_label") or "维度").strip()
            top_items = result.get("top_items") or []
            time_label = str(result.get("time_range_label") or "全库").strip() or "全库"
            lines: list[str] = []
            if wants_dimension_rank_query(_prompt) or _wants_ranking_conclusion(_prompt):
                lines.append(
                    _format_dimension_rank_conclusion(
                        str(result.get("dataset", "")),
                        dim_label,
                        int(result.get("total") or 0),
                        top_items,
                        time_range_label=time_label,
                    )
                )
                lines.append("")
            lines.append(
                f"【{kind} · {dim_label}分布】{time_label} · 合计 {result.get('total', 0)} 条"
            )
            if top_items:
                rows = [
                    [str(index), str(item.get("name") or ""), str(item.get("count", 0))]
                    for index, item in enumerate(top_items, start=1)
                ]
                lines.append(markdown_table(["排名", dim_label, "数量"], rows))
            else:
                lines.append("暂无数据。")
            sections.append("\n".join(lines))
        elif name == "aggregate_by_title_terms":
            kind = _dataset_label(str(result.get("dataset", "")))
            top_terms = result.get("top_terms") or []
            time_label = str(result.get("time_range_label") or "全库").strip() or "全库"
            analyzed = int(result.get("titles_analyzed") or 0)
            lines: list[str] = []
            if top_terms and _wants_ranking_conclusion(_prompt):
                top = top_terms[0]
                lines.append(
                    f"结论：{kind}标题中出现最多的是「{top.get('term')}」，"
                    f"共 {top.get('count')} 次（{time_label}，共 {result.get('total', 0)} 条）。"
                )
                lines.append("")
            header = f"【{kind} · 标题高频词】{time_label} · 共 {result.get('total', 0)} 条"
            if result.get("truncated"):
                header += f"（抽样 {analyzed} 条有效标题）"
            lines.append(header)
            if top_terms:
                rows = [
                    [str(item.get("rank", index)), str(item.get("term") or ""), str(item.get("count", 0))]
                    for index, item in enumerate(top_terms, start=1)
                ]
                lines.append(markdown_table(["排名", "词语", "出现次数"], rows))
            else:
                lines.append("暂无可用标题数据。")
            sections.append("\n".join(lines))
        elif name == "count_defect_filter_share":
            filter_label = str(result.get("filter_label") or "筛选").strip()
            matched = int(result.get("matched_count") or 0)
            total = int(result.get("total") or 0)
            ratio_percent = float(result.get("ratio_percent") or 0)
            time_label = str(result.get("time_range_label") or "全库").strip() or "全库"
            level_values = result.get("defect_level_values") or []
            kind_label = "缺陷"
            if level_values:
                kind_label = f"{'、'.join(str(v) for v in level_values)}缺陷"
            lines = [
                (
                    f"结论：{kind_label} **{matched}** 条，"
                    f"占全部缺陷 **{total}** 条的 **{ratio_percent:g}%**（{time_label}）。"
                ),
                "",
                f"【缺陷 · {filter_label}】{time_label}",
                f"- 匹配数量：**{matched}** 条",
                f"- 缺陷总数：**{total}** 条",
                f"- 占比：**{ratio_percent:g}%**",
            ]
            if total <= 0:
                lines = ["【缺陷】当前筛选下暂无缺陷快照，请先在 ALM 页同步。"]
            elif matched <= 0:
                lines.append("- 未找到匹配项，请确认等级字段已同步。")
            sections.append("\n".join(lines))
        elif name == "aggregate_by_project":
            kind = _dataset_label(str(result.get("dataset", "")))
            top_projects = result.get("top_projects") or []
            assignees = run.get("args", {}).get("assignee_names") if isinstance(run.get("args"), dict) else None
            scope_hint = ""
            if isinstance(assignees, list) and assignees:
                scope_hint = f"（{ '、'.join(str(n) for n in assignees if str(n).strip()) }）"
            lines = [f"【{kind} · 项目分布{scope_hint}】合计 {result.get('total', 0)} 条"]
            if top_projects:
                rows = [
                    [str(index), str(item.get("name") or ""), str(item.get("count", 0))]
                    for index, item in enumerate(top_projects, start=1)
                ]
                lines.append(markdown_table(["排名", "项目", "数量"], rows))
            else:
                lines.append("暂无数据。")
            sections.append("\n".join(lines))
        elif name == "aggregate_by_assignee":
            kind = _dataset_label(str(result.get("dataset", "")))
            person_role = str(result.get("person_role") or "creator").strip()
            if person_role not in {"creator", "assignee"}:
                person_role = "creator"
            person_label = assignee_field_label(str(result.get("dataset", "")), person_role)
            dist_label = defect_person_distribution_label(person_role) if kind == "缺陷" else "负责人分布"
            top_list = result.get("top_assignees") or []
            top_label = f" TOP{len(top_list)}" if top_list else ""
            time_label = str(result.get("time_range_label") or "全库").strip() or "全库"
            lines: list[str] = []
            if _wants_ranking_conclusion(_prompt):
                lines.append(
                    _format_assignee_rank_conclusion(
                        str(result.get("dataset", "")),
                        int(result.get("total") or 0),
                        top_list,
                        time_range_label=time_label,
                        person_role=person_role,
                    )
                )
                lines.append("")
            lines.append(
                f"【{kind} · {dist_label}{top_label}】{time_label} · 合计 {result.get('total', 0)} 条"
            )
            if result.get("scope_relaxed"):
                lines.append("（已忽略成员筛选，按全库统计）")
            if top_list:
                rows = [
                    [str(index), str(item.get("name") or ""), str(item.get("count", 0))]
                    for index, item in enumerate(top_list, start=1)
                ]
                lines.append(markdown_table(["排名", person_label, "数量"], rows))
            else:
                lines.append("暂无数据。")
            sections.append("\n".join(lines))
        elif name == "get_member_workload":
            from components.ai.alm_query_intent import extract_assignee_name

            focus_name = str(result.get("focus_name") or "").strip()
            if not focus_name:
                focus_name = extract_assignee_name(_prompt) or ""
            focused = result.get("focused_member") if isinstance(result.get("focused_member"), dict) else None
            lines: list[str] = []
            if focused:
                lines.append(_format_workload_focus_conclusion(focused, total_members=int(result.get("total_members") or 0)))
                lines.append("")
            lines.append(f"【成员工作负荷】统计 {result.get('total_members', 0)} 人")
            if result.get("scope_relaxed"):
                lines.append("（已按全库统计）")
            top_members = result.get("top_members") or []
            if _wants_ranking_conclusion(_prompt) and top_members and not focused:
                top = top_members[0]
                lines.insert(
                    0,
                    "\n".join(
                        [
                            (
                                f"结论：手头事项合计最多的是「{_short_member_name(str(top.get('name') or ''))}」，"
                                f"工作项 {top.get('work_count', 0)} 条、"
                                f"提交缺陷 {top.get('defect_count', 0)} 条，"
                                f"合计 {top.get('total', 0)} 条。"
                            ),
                            "",
                        ]
                    ),
                )
            if top_members:
                lines.append(_format_workload_table(top_members, highlight_name=focus_name))
            else:
                lines.append("暂无数据。")
            sections.append("\n".join(lines))
        elif name == "get_snapshot_schema":
            sections.append(f"【数据库字段说明】\n{result.get('schema', '')}")
        elif name == "search_items":
            kind = _dataset_label(str(result.get("dataset", "")))
            sections.append(
                _format_snapshot_list_section(
                    title=f"【{kind} · 搜索「{result.get('keyword', '')}」】匹配 {result.get('total', 0)} 条",
                    prompt=_prompt,
                    result=result,
                    run_args=run_args,
                    sample_title="搜索结果",
                )
            )
        elif name == "query_scope_snapshot":
            tab = result.get("tab_label") or _dataset_label(str(result.get("dataset", "")))
            lines = [f"【当前筛选 · {tab}】合计 {result.get('total', 0)} 条"]
            samples = result.get("samples") or []
            if samples:
                lines.extend(
                    _format_sample_table(
                        "筛选样例",
                        samples,
                        prompt=_prompt,
                        select_fields=run_args.get("select_fields")
                        if isinstance(run_args.get("select_fields"), list)
                        else None,
                    )[1:]
                )
            if result.get("truncated"):
                lines.append("（仅展示部分结果）")
            if int(result.get("total") or 0) == 0:
                lines.append("当前筛选条件下暂无数据。")
            sections.append("\n".join(lines))
        elif name == "aggregate_by_status":
            sections.append(_format_status_breakdown(result))
        elif name == "aggregate_by_priority":
            sections.append(_format_priority_breakdown(result))
        elif name == "query_test_plans":
            sections.append(_format_test_plan_list_section(result))
        elif name in {"query_test_plan_cases", "search_test_plan_cases"}:
            sections.append(_format_test_plan_case_list_section(result))
        elif name == "query_test_plan_steps":
            sections.append(_format_test_plan_step_section(result))
        elif name == "aggregate_test_plans_by_status":
            items = result.get("items") or []
            lines = [f"【测试计划 · 状态分布】合计 {result.get('total', 0)} 条"]
            if items:
                rows = [
                    [str(i), str(item.get("name") or ""), str(item.get("count", 0))]
                    for i, item in enumerate(items, start=1)
                ]
                lines.append(markdown_table(["序号", "状态", "数量"], rows))
            else:
                lines.append("暂无数据。")
            sections.append("\n".join(lines))
        elif name == "aggregate_test_plan_cases_by_result":
            sections.append(_format_test_plan_case_result_breakdown(result))
        elif name == "aggregate_test_plans_by_metric":
            sections.append(_format_test_plan_metric_rank(result))
        elif name == "query_actual_results":
            sections.append(_format_actual_results_query_section(result))
        elif name == "analyze_actual_results":
            sections.append(_format_actual_results_analysis_section(result))
        elif name == "aggregate_actual_result_terms":
            sections.append(_format_actual_result_terms_section(result))

    text = "\n\n".join(section for section in sections if section.strip())
    return text.strip() or None


def run_data_query(
    prompt: str,
    scope: dict[str, Any] | None = None,
    *,
    alm_scope: dict[str, Any] | None = None,
    slots: AlmQuerySlots | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], str | None, bool, AlmQuerySlots]:
    """规划 → 执行 → 报告；scope 为已生效筛选，alm_scope 为 UI 原始范围。"""
    focused = ""
    if alm_scope:
        focused = str(alm_scope.get("focused_member_name") or "").strip()
        if not focused:
            names = alm_scope.get("assign_names") or []
            if isinstance(names, list) and len(names) == 1:
                focused = str(names[0]).strip()

    slot_base, working_slots = merge_prompt_with_slots(
        prompt,
        slots,
        focused_member_name=focused,
    )
    plan = resolve_tool_plan(prompt, alm_scope or scope, slot_base=slot_base)
    if plan.get("mode") == "chat":
        return plan, [], None, False, working_slots

    query_scope = scope
    if alm_scope is not None:
        query_scope = effective_scope_for_prompt(prompt, alm_scope)

    tool_runs = execute_tool_plan(
        plan.get("tools", []),
        scope=query_scope,
        slot_base=slot_base,
    )
    updated_slots = apply_tool_runs_to_slots(
        working_slots,
        prompt=prompt,
        tool_runs=tool_runs,
    )
    report = format_tool_runs_report(prompt, tool_runs)
    return plan, tool_runs, report, needs_llm_summary(prompt, tool_runs), updated_slots


def try_local_tool_answer(
    prompt: str,
    *,
    allow_analysis_snapshot: bool = False,
    scope: dict[str, Any] | None = None,
    alm_scope: dict[str, Any] | None = None,
    slots: AlmQuerySlots | None = None,
) -> tuple[str | None, AlmQuerySlots]:
    text = prompt.strip()
    if re.search(r"帮助|能查什么|可以查|怎么用|能做什么", text):
        return HELP_TEXT, slots or empty_slots()

    has_records, hint = check_alm_db_has_records()
    if not has_records:
        return hint, slots or empty_slots()

    plan, tool_runs, report, _need_llm, updated_slots = run_data_query(
        prompt,
        scope,
        alm_scope=alm_scope,
        slots=slots,
    )
    if plan.get("mode") == "chat" or not tool_runs:
        return None, updated_slots

    offline = synthesize_offline_analysis(prompt, tool_runs, report)
    if offline:
        return offline, updated_slots
    return None, updated_slots
