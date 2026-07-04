from __future__ import annotations

from typing import Any

from components.ai.alm_query_intent import wants_solution_recommendations
from components.ai.alm_tool_registry import compact_results_for_prompt


def _collect_tool_insights(tool_runs: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for run in tool_runs:
        result = run.get("result") if isinstance(run.get("result"), dict) else {}
        if not result.get("ok"):
            continue
        name = str(run.get("name") or "").strip()
        for item in result.get("insights") or []:
            text = str(item or "").strip()
            if text:
                lines.append(text)
        methodology = str(result.get("methodology") or "").strip()
        if methodology:
            lines.append(f"（{name} 评分方法：{methodology}）")
        for item in result.get("recommended_actions") or []:
            if not isinstance(item, dict):
                continue
            action = str(item.get("action") or "").strip()
            if action:
                lines.append(f"建议[{item.get('priority', '中')}] {action}")
    return lines


def _solution_instruction(prompt: str) -> str:
    if not wants_solution_recommendations(prompt):
        return ""
    return (
        "\n\n=== 回答要求（用户需要解决方案） ===\n"
        "必须在回复中包含「建议措施」小节：从 recommended_actions 与 insights 推导 "
        "2～4 条可执行步骤（优先级、负责方向、具体动作），"
        "并与上文数据发现一一对应；禁止空泛套话。"
    )


def build_analysis_brief(
    prompt: str,
    tool_runs: list[dict[str, Any]],
    report: str | None,
) -> str:
    """合并本地预分析与结构化 JSON，供 LLM 二次思考与归纳。"""
    parts: list[str] = [
        f"用户原始问题：{prompt.strip()}",
        "",
        "说明：以下数据已由本地规则引擎完成查询与预分析（填写率、排行、insights 等）。"
        "请基于这些事实先思考用户真正想问什么，再用自然语言归纳回答；"
        "不要原样粘贴整段表格或 JSON。",
    ]
    if report and report.strip():
        parts.extend(
            [
                "",
                "=== 本地预分析报告（事实依据，数字不得篡改） ===",
                report.strip(),
            ]
        )
    insight_lines = _collect_tool_insights(tool_runs)
    if insight_lines:
        parts.extend(["", "=== 规则引擎 insights 摘要 ===", *[f"· {line}" for line in insight_lines]])
    parts.extend(
        [
            "",
            "=== 结构化查询结果 JSON（交叉核对用，勿整段输出） ===",
            compact_results_for_prompt(tool_runs),
        ]
    )
    solution_hint = _solution_instruction(prompt)
    if solution_hint:
        parts.append(solution_hint)
    return "\n".join(parts)


def _offline_section_for_tool(name: str, result: dict[str, Any], prompt: str) -> str:
    if name == "get_db_overview":
        lines = ["【库概览】"]
        for key, label in (
            ("work_item_total", "工作项"),
            ("defect_total", "缺陷"),
            ("test_plan_total", "测试计划"),
        ):
            if key in result:
                lines.append(f"· {label}：{result.get(key)}")
        return "\n".join(lines)

    if name == "get_analysis_context":
        insights = result.get("insights") or []
        if insights:
            lines = ["【综合分析】", *[f"· {i}" for i in insights]]
            actions = result.get("recommended_actions") or []
            for item in actions[:4]:
                if isinstance(item, dict) and item.get("action"):
                    lines.append(f"→ [{item.get('priority', '中')}] {item['action']}")
            return "\n".join(lines)

    if name.startswith("aggregate_") or name.startswith("count_"):
        total = result.get("total")
        items = (
            result.get("top_items")
            or result.get("top_projects")
            or result.get("top_assignees")
            or result.get("top_priorities")
            or result.get("items")
            or []
        )
        lines = [f"【{name}】"]
        if total is not None:
            lines.append(f"合计：{total}")
        for index, item in enumerate(items[:5], start=1):
            if not isinstance(item, dict):
                continue
            label = item.get("name") or item.get("term") or item.get("label") or ""
            count = item.get("count") or item.get("quality_score") or ""
            if label:
                lines.append(f"{index}. {label}：{count}")
        for item in result.get("insights") or []:
            lines.append(f"· {item}")
        return "\n".join(lines) if len(lines) > 1 else ""

    if name in {"analyze_actual_results", "aggregate_actual_result_terms"}:
        if result.get("insights"):
            title = {
                "analyze_actual_results": "实际结果分析",
                "aggregate_actual_result_terms": "实际结果词频",
            }.get(name, "数据分析")
            lines = [f"【{title}】", *[f"· {i}" for i in result.get("insights") or []]]
            top = (result.get("top_items") or result.get("top_terms") or [])[:3]
            for index, item in enumerate(top, start=1):
                if not isinstance(item, dict):
                    continue
                label = item.get("name") or item.get("term") or ""
                score = item.get("quality_score") or item.get("count") or ""
                if label:
                    lines.append(f"  {index}. {label}（{score}）")
            return "\n".join(lines)

    if name in {"query_work_items", "query_defects", "search_items"}:
        total = int(result.get("total") or 0)
        if total == 0:
            return "【查询结果】当前筛选条件下暂无匹配数据。"
        samples = result.get("samples") or []
        lines = [f"【查询结果】共 {total} 条", f"（展示前 {len(samples)} 条样例，完整列表见下方表格）"]
        return "\n".join(lines)

    insights = result.get("insights") or []
    if insights:
        return "\n".join(["【分析要点】", *[f"· {i}" for i in insights]])
    return ""


def synthesize_offline_analysis(
    prompt: str,
    tool_runs: list[dict[str, Any]],
    report: str | None,
) -> str | None:
    """无 API Key 时的规则化归纳（非 LLM，但避免裸表格直出）。"""
    sections: list[str] = []
    for run in tool_runs:
        name = str(run.get("name") or "").strip()
        result = run.get("result") if isinstance(run.get("result"), dict) else {}
        if not result.get("ok"):
            continue
        section = _offline_section_for_tool(name, result, prompt)
        if section.strip():
            sections.append(section.strip())

    if report and report.strip():
        sections.append(report.strip())

    if not sections:
        return None

    body = "\n\n".join(sections)
    return (
        f"{body}\n\n---\n"
        "以上为本地数据预分析。配置 API Key 后，小泰将**先思考再回答**，"
        "对数据进行深度清洗、对比与建议，而非直接展示原始查询结果。"
    )
