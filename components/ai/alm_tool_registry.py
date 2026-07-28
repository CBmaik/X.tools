from __future__ import annotations

"""
小泰 ALM 工具路由（规则规划，无 LLM 选工具）。

优先保留的问法场景（按 infer_tool_plan_from_prompt 匹配顺序）：
  1. 当前页筛选 —「当前筛选/当前列表有多少」
  2. 测试面 — 步骤填写、实际结果/词频、失败计划排行、用例/计划列表
  3. 缺陷专项 — 严重等级占比、标题词频、维度 TOP、缺陷深度分析
  4. 全项目 — 综合分析/风险/解决方案/周报 → get_analysis_context(deep)
  5. 工作项与缺陷 — 数量、列表、搜索、状态/项目/负责人/负荷/优先级
  6. 库概览与字段说明 —「本地库有多少」「有哪些字段」
兜底：resolve_tool_plan → get_analysis_context(deep) 或按槽位列表查询。

对外查询工具仅暴露 query_work_items / query_defects / search_items，不暴露 query_snapshots。
"""

import json
import re
from typing import Any

from components.alm.http.alm_filter_store import STATUS_DONE, STATUS_IN_PROGRESS, STATUS_TO_DO

from .alm_query_intent import (
    AGGREGATE_DIMENSIONS,
    extract_assignee_name,
    extract_case_identifier,
    extract_case_result_values,
    extract_defect_level_values,
    extract_implicit_keyword,
    extract_priority_values,
    extract_search_keyword,
    extract_test_plan_name,
    infer_dataset_from_prompt,
    is_defect_focused_analysis,
    infer_defect_person_role,
    infer_aggregate_dimension,
    list_tool_for_dataset,
    merge_snapshot_tool_args,
    merge_test_plan_tool_args,
    mentions_actual_result,
    mentions_test_plan,
    mentions_test_plan_case,
    mentions_test_step,
    wants_actual_result_analysis,
    wants_actual_result_term_analysis,
    extract_actual_result_mode,
    extract_defect_level_values,
    resolve_query_context,
    resolve_query_dataset,
    wants_dimension_analysis,
    wants_dimension_rank_query,
    wants_count_only,
    wants_list_samples,
    wants_ratio_query,
    wants_title_term_analysis,
    wants_project_wide_analysis,
    wants_solution_recommendations,
)
from .alm_query_slots import (
    AlmQuerySlots,
    empty_slots,
    is_slot_followup,
    merge_prompt_with_slots,
    update_slots_after_tool_run,
)
from .alm_data_tools import (
    aggregate_by_assignee,
    aggregate_by_dimension,
    aggregate_by_priority,
    aggregate_by_project,
    aggregate_by_status,
    aggregate_by_title_terms,
    count_defect_filter_share,
    get_analysis_context,
    get_db_overview,
    get_member_workload,
    get_snapshot_schema,
    query_defects,
    query_scope_snapshot,
    query_work_items,
    search_items,
)

from .alm_test_plan_data_tools import (
    aggregate_test_plan_cases_by_result,
    aggregate_test_plans_by_metric,
    aggregate_test_plans_by_status,
    analyze_actual_results,
    aggregate_actual_result_terms,
    query_actual_results,
    query_test_plan_cases,
    query_test_plan_steps,
    query_test_plans,
    search_test_plan_cases,
)
# --- 自然语言路由（原 alm_nl_query，合并以减少模块碎片） ---
_DATA_QUERY_PATTERN = re.compile(
    r"工作项|缺陷|工单|待办|任务|bug|BUG|问题单|数据库|本地库|本地数据|读取|ALM|"
    r"统计|多少|几个|数量|总数|共有|一共|列表|有哪些|列出|"
    r"项目|分布|概览|汇总|同步|数据|查询|"
    r"周报|工作报告|工作汇报|本周总结|"
    r"分析|总结|报告|洞察|怎么看|帮我看|解读|评估|建议|对比|趋势|风险|优先|"
    r"深度|瓶颈|质量|负荷|工作量|忙不忙|"
    r"积压|backlog|未完成|没做完|手头|负责|负责人|指派|"
    r"搜索|包含|关于|情况|整体|总体|概况|"
    r"编号|工时|子任务|截止|父项|字段|schema|有哪些列|"
    r"迭代|冲刺|优先级|逾期|项目|"
    r"标题|词语|词频|高频词|"
    r"测试计划|计划详情|计划用例|测试用例|用例步骤|执行结果|步骤|弹窗|"
    r"实际结果|预期结果|步骤描述|"
    r"失败用例|通过用例|阻塞用例|未执行用例|"
    r"几条|还剩|快照|刷新了|更新了吗|我的|我负责|相关|涉及|有关",
    re.IGNORECASE,
)
_ANALYSIS_SUMMARY_PATTERN = re.compile(
    r"分析|总结|报告|洞察|怎么看|帮我看|解读|评估|建议|对比|趋势|"
    r"风险|优先|概况|整体|总体|总结一下|说说看|讲讲|归纳|共同点|共性|"
    r"深度分析|数据发现|为什么|怎么办",
    re.IGNORECASE,
)
_FOLLOWUP_DATA_PATTERN = re.compile(
    r"那|那么|继续|还有|呢|呢\?|缺陷呢|工作项呢|任务呢|详细|具体|同上|"
    r"为什么|进一步|展开|多说|还有呢",
)


def wants_analytics_summary(prompt: str) -> bool:
    return bool(_ANALYSIS_SUMMARY_PATTERN.search(prompt.strip()))


def is_weekly_report_query(prompt: str) -> bool:
    from components.ai.alm_ui_context import is_weekly_report_query as _weekly

    return _weekly(prompt)


def is_data_related_query(prompt: str) -> bool:
    text = prompt.strip()
    if not text:
        return False
    if _DATA_QUERY_PATTERN.search(text):
        return True
    return bool(
        re.search(r"查|看|搜|找", text)
        and re.search(r"任务|缺陷|工作|项目|库|数据|计划|用例|步骤", text)
    )


_STATUS_IN_QUERY = r"(?:未开始|进行中|已完成|待办|待处理|处理中)"
_ITEM_KIND = r"(?:工作项|任务|缺陷|工单|待办|事项)"


def _focused_member_from_scope(scope: dict[str, Any] | None) -> str:
    if not scope:
        return ""
    focused = str(scope.get("focused_member_name") or "").strip()
    if focused:
        return focused
    names = scope.get("assign_names") or []
    if isinstance(names, list) and len(names) == 1:
        return str(names[0]).strip()
    return ""


def _snapshot_list_args(
    prompt: str,
    dataset: str,
    base: dict[str, Any] | None = None,
    *,
    slot_base: dict[str, Any] | None = None,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """列表/搜索类查询：合并会话槽位 + NL 解析条件。"""
    payload = dict(slot_base or {})
    payload.update(base or {})
    payload["dataset"] = dataset
    return merge_snapshot_tool_args(
        prompt,
        payload,
        focused_member_name=_focused_member_from_scope(scope),
    )


def _wants_project_distribution(text: str) -> bool:
    return bool(
        re.search(
            r"哪些项目|哪个项目|哪(?:一)?些项目|按项目|各项目|项目分布|"
            r"在(?:哪|什么|哪些)项目|项目.*?(?:上面|分布|集中|主要|有哪些)",
            text,
        )
    )


def is_followup_data_query(prompt: str, history: list[dict[str, str]]) -> bool:
    text = prompt.strip()
    if not text or len(history) < 2:
        return False
    if not _FOLLOWUP_DATA_PATTERN.search(text):
        return False
    for item in reversed(history[-4:]):
        if str(item.get("role", "")) != "assistant":
            continue
        if re.search(
            r"【本地|数据库|工作项|缺陷|ALM|快照|统计|匹配|深度分析|数据发现|insights】",
            str(item.get("content", "")),
        ):
            return True
    return False


def should_handle_as_data_query(
    prompt: str,
    history: list[dict[str, str]] | None = None,
) -> bool:
    if is_data_related_query(prompt):
        return True
    if is_slot_followup(prompt):
        return True
    return bool(history and is_followup_data_query(prompt, history))


_SNAPSHOT_TOOL_NAMES = frozenset(
    {"query_work_items", "query_defects", "search_items"}
)

_SLOT_TRACKING_TOOL_NAMES = _SNAPSHOT_TOOL_NAMES | frozenset(
    {
        "query_test_plans",
        "query_test_plan_cases",
        "query_test_plan_steps",
        "search_test_plan_cases",
        "query_actual_results",
        "analyze_actual_results",
        "aggregate_actual_result_terms",
        "aggregate_test_plan_cases_by_result",
        "aggregate_test_plans_by_status",
        "aggregate_test_plans_by_metric",
    }
)

VALID_STATUS = frozenset({STATUS_TO_DO, STATUS_IN_PROGRESS, STATUS_DONE})
VALID_DATASETS = frozenset(
    {
        "work_items",
        "defects",
        "test_plans",
        "test_plan_cases",
        "test_plan_steps",
        "test_cases",
        "actual_results",
    }
)
MAX_TOOLS_PER_PLAN = 3
MAX_LIMIT = 20
MAX_SAMPLES_IN_PROMPT = 6
MAX_PROMPT_CHARS = 16000

TOOL_LABELS = {
    "get_db_overview": "库概览",
    "get_analysis_context": "综合分析",
    "query_work_items": "工作项",
    "query_defects": "缺陷",
    "aggregate_by_project": "项目分布",
    "aggregate_by_assignee": "负责人分布",
    "search_items": "关键词搜索",
    "query_scope_snapshot": "当前筛选",
    "aggregate_by_status": "状态分布",
    "aggregate_by_priority": "优先级分布",
    "get_member_workload": "成员负荷",
    "aggregate_by_dimension": "维度分析",
    "aggregate_by_title_terms": "标题词频",
    "count_defect_filter_share": "缺陷筛选占比",
    "get_snapshot_schema": "库字段说明",
    "query_test_plans": "测试计划",
    "query_test_plan_cases": "计划用例",
    "query_test_plan_steps": "用例步骤",
    "search_test_plan_cases": "计划用例搜索",
    "aggregate_test_plans_by_status": "计划状态分布",
    "aggregate_test_plan_cases_by_result": "用例结果分布",
    "aggregate_test_plans_by_metric": "计划指标排行",
    "query_actual_results": "实际结果查询",
    "analyze_actual_results": "实际结果分析",
    "aggregate_actual_result_terms": "实际结果词频",
}


def _analysis_context_plan(
    status_args: dict[str, Any],
    *,
    deep: bool = True,
    include_test_plans: bool = False,
    focus_dataset: str | None = None,
) -> dict[str, Any]:
    args = dict(status_args)
    if deep:
        args["deep"] = True
    if include_test_plans:
        args["include_test_plans"] = True
    if focus_dataset in {"work_items", "defects"}:
        args["focus_dataset"] = focus_dataset
    return _plan([{"name": "get_analysis_context", "args": args}], source="heuristic")


def _deep_analysis_plan(
    status_args: dict[str, Any],
    *,
    include_test_plans: bool = False,
    focus_dataset: str | None = None,
) -> dict[str, Any]:
    return _analysis_context_plan(
        status_args,
        deep=True,
        include_test_plans=include_test_plans,
        focus_dataset=focus_dataset,
    )


def _is_assignee_rank_query(text: str) -> bool:
    """谁/哪个人 + 最多/排行 → 应按负责人聚合，而非罗列任务列表。"""
    if not re.search(r"谁|哪[个位]?人|哪位", text):
        return False
    return bool(re.search(r"最多|最大|最少|排行|排名前|第一", text))


def _is_project_rank_query(text: str) -> bool:
    return bool(
        re.search(
            r"哪个项目|哪一?个项目|项目.*?(最多|最大|最少)|最多.*?项目",
            text,
        )
    )


def _parse_status_from_text(text: str) -> list[str] | None:
    categories: list[str] = []
    if re.search(r"未开始|待办|待处理", text):
        categories.append(STATUS_TO_DO)
    if re.search(r"进行中|处理中", text):
        categories.append(STATUS_IN_PROGRESS)
    if re.search(r"已完成|完成(?!的)", text):
        categories.append(STATUS_DONE)
    return categories or None


def _sample_limit(limit: int, *, count_only: bool, default: int = 8) -> int:
    if count_only:
        return 0
    return limit if limit > 0 else default


def _test_plan_tool_args(
    prompt: str,
    base: dict[str, Any] | None = None,
    *,
    slot_base: dict[str, Any] | None = None,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = dict(slot_base or {})
    payload.update(base or {})
    if scope:
        if not payload.get("plan_uuid") and scope.get("detail_plan_uuid"):
            payload["plan_uuid"] = scope["detail_plan_uuid"]
        if not payload.get("plan_name") and scope.get("detail_plan_name"):
            payload["plan_name"] = scope["detail_plan_name"]
        if not payload.get("case_identifier") and scope.get("detail_case_id"):
            payload["case_identifier"] = scope["detail_case_id"]
        if not payload.get("plan_case_key") and scope.get("detail_plan_case_key"):
            payload["plan_case_key"] = scope["detail_plan_case_key"]
    return merge_test_plan_tool_args(
        prompt,
        payload,
        focused_member_name=_focused_member_from_scope(scope),
    )


def _dataset_for_query(
    is_defect: bool,
    is_work: bool,
    primary_dataset: str,
) -> str | None:
    """单一数据集目标；双提及时返回 None 由调用方拆成 dual plan。"""
    if is_defect and is_work:
        return None
    if is_defect:
        return "defects"
    if is_work:
        return "work_items"
    if primary_dataset in VALID_DATASETS:
        return primary_dataset
    return "work_items"


def _dimension_aggregate_plan(
    prompt: str,
    primary_dataset: str,
    status_args: dict[str, Any],
    *,
    top_n: int = 8,
) -> dict[str, Any] | None:
    dim = infer_aggregate_dimension(prompt)
    if not dim and primary_dataset == "defects" and re.search(r"类型|种类", prompt, re.I):
        dim = "defect_type"
    if not dim:
        return None
    spec = AGGREGATE_DIMENSIONS.get(dim)
    if not spec:
        return None
    dataset = primary_dataset
    if spec.get("datasets") == "defects":
        dataset = "defects"
    return _plan(
        [
            {
                "name": "aggregate_by_dimension",
                "args": {
                    "dataset": dataset,
                    "dimension": dim,
                    **status_args,
                    "top_n": top_n,
                },
            }
        ],
        source="heuristic",
    )


def _assignee_aggregate_args(
    dataset: str,
    prompt: str,
    status_args: dict[str, Any],
    *,
    top_n: int,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    args: dict[str, Any] = {"dataset": dataset, **status_args, "top_n": top_n}
    if extra:
        args.update(extra)
    if dataset == "defects":
        args["person_role"] = infer_defect_person_role(prompt)
    return args


def _list_query_plan(
    prompt: str,
    dataset: str,
    *,
    status_args: dict[str, Any],
    limit: int,
    count_only: bool,
    slot_base: dict[str, Any] | None,
    scope: dict[str, Any] | None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = dict(status_args)
    payload["limit"] = _sample_limit(limit, count_only=count_only)
    if extra:
        payload.update(extra)
    return _plan(
        [
            {
                "name": list_tool_for_dataset(dataset),
                "args": _snapshot_list_args(
                    prompt,
                    dataset,
                    payload,
                    slot_base=slot_base,
                    scope=scope,
                ),
            }
        ],
        source="heuristic",
    )


def infer_tool_plan_from_prompt(
    prompt: str,
    scope: dict[str, Any] | None = None,
    *,
    slot_base: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """规则推断工具计划，跳过规划 LLM（更快、更稳）。"""
    text = prompt.strip()
    if not text:
        return None

    if scope and re.search(r"当前筛选|按筛选|筛选条件|当前列表|当前页面|当前页", text):
        return _plan([{"name": "query_scope_snapshot", "args": {}}], source="heuristic")

    status = _parse_status_from_text(text)
    status_args: dict[str, Any] = {}
    if status:
        status_args["status_categories"] = status

    count_only_early = wants_count_only(text)
    list_limit_early = 8 if wants_list_samples(text) else (0 if count_only_early else 8)

    if re.search(r"填完|有没有填|是否.*填|填了吗", text) and (
        extract_case_identifier(text)
        or (scope or {}).get("detail_case_id")
        or (scope or {}).get("detail_plan_case_key")
    ):
        args = _test_plan_tool_args(
            text,
            {"limit": _sample_limit(list_limit_early, count_only=count_only_early)},
            slot_base=slot_base,
            scope=scope,
        )
        return _plan([{"name": "query_test_plan_steps", "args": args}], source="heuristic")

    if wants_actual_result_term_analysis(text):
        args = _test_plan_tool_args(
            text,
            {"top_n": 15},
            slot_base=slot_base,
            scope=scope,
        )
        return _plan(
            [{"name": "aggregate_actual_result_terms", "args": args}],
            source="heuristic",
        )

    if mentions_actual_result(text) or (
        re.search(r"实际结果|预期结果|步骤描述", text)
        and ((scope or {}).get("detail_plan_uuid") or extract_test_plan_name(text))
    ):
        args = _test_plan_tool_args(
            text,
            {"limit": _sample_limit(list_limit_early, count_only=count_only_early)},
            slot_base=slot_base,
            scope=scope,
        )
        tool_name = (
            "analyze_actual_results"
            if wants_actual_result_analysis(text)
            else "query_actual_results"
        )
        return _plan([{"name": tool_name, "args": args}], source="heuristic")

    if mentions_test_step(text) or (
        re.search(r"步骤|实际结果.*填|弹窗步骤|用例步骤", text)
        and (
            extract_case_identifier(text)
            or (scope or {}).get("detail_plan_uuid")
            or extract_test_plan_name(text)
        )
    ):
        args = _test_plan_tool_args(
            text,
            {"limit": _sample_limit(list_limit_early, count_only=count_only_early)},
            slot_base=slot_base,
            scope=scope,
        )
        return _plan([{"name": "query_test_plan_steps", "args": args}], source="heuristic")

    if re.search(
        r"哪个.*计划.*失败|失败.*最多的.*计划|计划.*失败.*(最多|最高|最大)|"
        r"失败用例.*最多的.*计划",
        text,
    ):
        return _plan(
            [
                {
                    "name": "aggregate_test_plans_by_metric",
                    "args": {"metric": "failed", "top_n": 10, **status_args},
                }
            ],
            source="heuristic",
        )

    if re.search(r"测试计划.*状态|计划.*状态.*分布|计划状态", text):
        return _plan(
            [{"name": "aggregate_test_plans_by_status", "args": dict(status_args)}],
            source="heuristic",
        )

    if re.search(r"用例.*结果.*分布|执行结果.*分布|结果分布", text) and (
        mentions_test_plan(text)
        or mentions_test_plan_case(text)
        or (scope or {}).get("dataset") in {"test_plans", "test_plan_cases", "test_cases"}
    ):
        args = _test_plan_tool_args(text, dict(status_args), slot_base=slot_base, scope=scope)
        return _plan(
            [{"name": "aggregate_test_plan_cases_by_result", "args": args}],
            source="heuristic",
        )

    primary_early, is_defect_early, is_work_early = resolve_query_context(
        text, scope, slot_base
    )
    if wants_dimension_rank_query(text) or (
        wants_dimension_analysis(text) and infer_aggregate_dimension(text)
    ):
        plan = _dimension_aggregate_plan(
            text, primary_early, status_args, top_n=10 if wants_dimension_rank_query(text) else 8
        )
        if plan is not None:
            return plan

    if wants_title_term_analysis(text):
        dataset = (
            _dataset_for_query(is_defect_early, is_work_early, primary_early)
            or primary_early
            or "defects"
        )
        return _plan(
            [
                {
                    "name": "aggregate_by_title_terms",
                    "args": {"dataset": dataset, **status_args, "top_n": 15},
                }
            ],
            source="heuristic",
        )

    defect_levels = extract_defect_level_values(text)
    priorities = extract_priority_values(text)
    if (defect_levels or priorities) and (
        is_defect_early
        or primary_early == "defects"
        or infer_dataset_from_prompt(text) == "defects"
    ):
        if (
            wants_count_only(text)
            or wants_ratio_query(text)
            or re.search(r"多少|几个|数量|共有|一共", text)
        ):
            args: dict[str, Any] = dict(status_args)
            if defect_levels:
                args["defect_level_values"] = defect_levels
            if priorities:
                args["priority_values"] = priorities
            return _plan(
                [{"name": "count_defect_filter_share", "args": args}],
                source="heuristic",
            )

    if is_slot_followup(text) and slot_base and not wants_dimension_rank_query(text):
        dataset = resolve_query_dataset(text, scope, slot_base)
        follow_limit = 8 if wants_list_samples(text) else (0 if wants_count_only(text) else 8)
        list_tool = list_tool_for_dataset(dataset)
        if dataset in {
            "test_plans",
            "test_plan_cases",
            "test_plan_steps",
            "test_cases",
            "actual_results",
        }:
            if wants_actual_result_term_analysis(text):
                list_tool = "aggregate_actual_result_terms"
            elif wants_actual_result_analysis(text):
                list_tool = "analyze_actual_results"
            args = _test_plan_tool_args(
                text,
                {"limit": follow_limit, "top_n": 15},
                slot_base=slot_base,
                scope=scope,
            )
        else:
            args = _snapshot_list_args(
                text,
                dataset,
                {"limit": follow_limit},
                slot_base=slot_base,
                scope=scope,
            )
        return _plan([{"name": list_tool, "args": args}], source="heuristic")

    short = re.match(r"^(缺陷|工作项|任务|工单|测试计划|计划|用例)(呢|吗|？|\?)?$", text)
    if short:
        kind = short.group(1)
        if kind in {"测试计划", "计划"}:
            dataset = "test_plans"
        elif kind == "用例":
            dataset = "test_plan_cases"
        else:
            dataset = "defects" if kind in {"缺陷"} else "work_items"
        list_tool = list_tool_for_dataset(dataset)
        if dataset in {"test_plans", "test_plan_cases", "test_plan_steps"}:
            args = _test_plan_tool_args(
                text,
                {"limit": 8},
                slot_base=slot_base,
                scope=scope,
            )
            return _plan([{"name": list_tool, "args": args}], source="heuristic")
        return _plan(
            [
                {
                    "name": list_tool,
                    "args": _snapshot_list_args(
                        text, dataset, {"limit": 8}, slot_base=slot_base, scope=scope
                    ),
                }
            ],
            source="heuristic",
        )

    if is_weekly_report_query(text):
        return _deep_analysis_plan(status_args, include_test_plans=True)

    wants_samples = wants_list_samples(text)
    count_only = wants_count_only(text)
    limit = 8 if wants_samples else (0 if count_only else 8)

    primary_dataset, is_defect, is_work = resolve_query_context(text, scope, slot_base)
    is_compare = bool(re.search(r"对比|比较|差异", text))
    is_project = _wants_project_distribution(text) or _is_project_rank_query(text)
    is_assignee = bool(
        re.search(r"负责人|指派|担当|分配给|谁负责|谁是负责人|提出人|创建人", text)
    )
    keyword = extract_search_keyword(text) or extract_implicit_keyword(text)

    wants_deep = bool(
        re.search(
            r"深度|瓶颈|风险|积压|洞察|为什么|怎么办|评估|解读|质量|"
            r"深度分析|解决方案|如何改善",
            text,
        )
        or wants_solution_recommendations(text)
        or wants_project_wide_analysis(text)
    )

    if wants_project_wide_analysis(text) or (
        wants_solution_recommendations(text) and not count_only
    ):
        focus = (
            "defects"
            if is_defect_focused_analysis(text) or (primary_dataset == "defects" and not is_work)
            else None
        )
        return _deep_analysis_plan(status_args, include_test_plans=True, focus_dataset=focus)
    if is_defect_focused_analysis(text):
        return _deep_analysis_plan(status_args, focus_dataset="defects")
    if wants_analytics_summary(text) or re.search(
        r"整体|总体|概况|数据情况|同步情况|最近情况|数据库.*情况",
        text,
    ):
        focus = "defects" if primary_dataset == "defects" and not is_work else None
        if wants_deep:
            return _deep_analysis_plan(
                status_args,
                include_test_plans=bool(
                    re.search(r"测试|用例|计划", text) or wants_project_wide_analysis(text)
                ),
                focus_dataset=focus,
            )
        return _analysis_context_plan(status_args, deep=False, focus_dataset=focus)

    if re.search(r"优先级|紧急|高优", text) and (is_work or is_defect):
        dataset = primary_dataset if not (is_defect and is_work) else (
            "defects" if is_defect and not is_work else "work_items"
        )
        return _plan(
            [
                {
                    "name": "aggregate_by_priority",
                    "args": {"dataset": dataset, **status_args, "top_n": 6},
                }
            ],
            source="heuristic",
        )

    if re.search(r"状态分布|各状态|未开始.*进行中|完成情况", text):
        if is_defect and is_work:
            return _deep_analysis_plan(status_args)
        tools: list[dict[str, Any]] = []
        if is_defect or not is_work:
            tools.append(
                {
                    "name": "aggregate_by_status",
                    "args": {"dataset": "defects", **status_args},
                }
            )
        if is_work or not is_defect:
            tools.append(
                {
                    "name": "aggregate_by_status",
                    "args": {"dataset": "work_items", **status_args},
                }
            )
        if tools:
            return _plan(tools[:MAX_TOOLS_PER_PLAN], source="heuristic")

    if re.search(
        r"负荷|工作量|谁最忙|忙不忙|手头最多|工作负荷|负荷最高",
        text,
    ):
        args: dict[str, Any] = {**status_args, "top_n": 8}
        focus = extract_assignee_name(text)
        if focus:
            args["focus_name"] = focus
        return _plan(
            [{"name": "get_member_workload", "args": args}],
            source="heuristic",
        )

    if _is_assignee_rank_query(text):
        dataset = _dataset_for_query(is_defect, is_work, primary_dataset) or "work_items"
        if is_defect and is_work:
            return _deep_analysis_plan(status_args)
        return _plan(
            [
                {
                    "name": "aggregate_by_assignee",
                    "args": _assignee_aggregate_args(
                        dataset, text, status_args, top_n=10
                    ),
                }
            ],
            source="heuristic",
        )

    if _is_project_rank_query(text):
        dataset = _dataset_for_query(is_defect, is_work, primary_dataset) or "work_items"
        return _plan(
            [
                {
                    "name": "aggregate_by_project",
                    "args": {"dataset": dataset, **status_args, "top_n": 8},
                }
            ],
            source="heuristic",
        )

    assignee_name = extract_assignee_name(text)
    if assignee_name and is_project:
        dataset = _dataset_for_query(is_defect, is_work, primary_dataset) or "work_items"
        return _plan(
            [
                {
                    "name": "aggregate_by_project",
                    "args": {
                        "dataset": dataset,
                        **status_args,
                        "assignee_names": [assignee_name],
                        "top_n": 8,
                    },
                }
            ],
            source="heuristic",
        )

    if assignee_name and (is_work or is_defect or is_assignee):
        dataset = _dataset_for_query(is_defect, is_work, primary_dataset) or "work_items"
        return _list_query_plan(
            text,
            dataset,
            status_args={**status_args, "assignee_names": [assignee_name]},
            limit=limit,
            count_only=count_only,
            slot_base=slot_base,
            scope=scope,
        )

    if keyword:
        if mentions_test_plan_case(text) or (
            (scope or {}).get("dataset") in {"test_plans", "test_plan_cases", "test_cases"}
            and not is_defect
            and not is_work
        ):
            args = _test_plan_tool_args(
                text,
                {
                    "keyword": keyword,
                    **status_args,
                    "limit": _sample_limit(limit, count_only=count_only),
                },
                slot_base=slot_base,
                scope=scope,
            )
            tool_name = (
                "search_test_plan_cases"
                if extract_test_plan_name(text) or (scope or {}).get("detail_plan_uuid")
                else "query_test_plans"
            )
            return _plan([{"name": tool_name, "args": args}], source="heuristic")
        dataset = _dataset_for_query(is_defect, is_work, primary_dataset) or "work_items"
        return _plan(
            [
                {
                    "name": "search_items",
                    "args": _snapshot_list_args(
                        text,
                        dataset,
                        {
                            "keyword": keyword,
                            **status_args,
                            "limit": _sample_limit(limit, count_only=count_only),
                        },
                        slot_base=slot_base,
                        scope=scope,
                    ),
                }
            ],
            source="heuristic",
        )

    if is_assignee and not is_project:
        dataset = _dataset_for_query(is_defect, is_work, primary_dataset) or "work_items"
        return _plan(
            [
                {
                    "name": "aggregate_by_assignee",
                    "args": _assignee_aggregate_args(
                        dataset, text, status_args, top_n=5
                    ),
                }
            ],
            source="heuristic",
        )

    if is_compare and (is_defect or is_work):
        return _deep_analysis_plan(status_args)

    if is_project:
        dataset = _dataset_for_query(is_defect, is_work, primary_dataset) or "work_items"
        return _plan(
            [
                {
                    "name": "aggregate_by_project",
                    "args": {"dataset": dataset, **status_args, "top_n": 5},
                }
            ],
            source="heuristic",
        )

    dataset = _dataset_for_query(is_defect, is_work, primary_dataset)
    is_test_plan = mentions_test_plan(text) or primary_dataset == "test_plans"
    is_test_case = (
        mentions_test_plan_case(text)
        or primary_dataset in {"test_plan_cases", "test_plan_steps", "test_cases"}
        or bool(extract_case_result_values(text))
    )

    if is_test_case and (
        extract_case_result_values(text)
        or extract_case_identifier(text)
        or (scope or {}).get("detail_plan_uuid")
        or extract_test_plan_name(text)
    ):
        args = _test_plan_tool_args(
            text,
            {**status_args, "limit": _sample_limit(limit, count_only=count_only)},
            slot_base=slot_base,
            scope=scope,
        )
        return _plan([{"name": "query_test_plan_cases", "args": args}], source="heuristic")

    if is_test_plan or (
        (scope or {}).get("dataset") == "test_plans" and not is_defect and not is_work
    ):
        args = _test_plan_tool_args(
            text,
            {**status_args, "limit": _sample_limit(limit, count_only=count_only)},
            slot_base=slot_base,
            scope=scope,
        )
        return _plan([{"name": "query_test_plans", "args": args}], source="heuristic")

    if dataset == "defects":
        return _list_query_plan(
            text,
            "defects",
            status_args=status_args,
            limit=limit,
            count_only=count_only,
            slot_base=slot_base,
            scope=scope,
        )

    if is_work or dataset == "work_items":
        if (
            count_only
            and not assignee_name
            and not keyword
            and primary_dataset == "work_items"
            and not is_defect
        ):
            return _plan([{"name": "get_db_overview", "args": {}}], source="heuristic")
        return _list_query_plan(
            text,
            "work_items",
            status_args=status_args,
            limit=limit,
            count_only=count_only,
            slot_base=slot_base,
            scope=scope,
        )

    if re.search(r"概览|汇总|数据库|本地库", text):
        return _plan([{"name": "get_db_overview", "args": {}}], source="heuristic")

    if re.search(r"有哪些字段|什么字段|列名|schema|数据结构|能查哪些", text, re.IGNORECASE):
        return _plan([{"name": "get_snapshot_schema", "args": {}}], source="heuristic")

    return None


def resolve_tool_plan(
    prompt: str,
    scope: dict[str, Any] | None = None,
    *,
    slot_base: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """规则规划工具链；无 LLM 规划器时的唯一入口。"""
    plan = infer_tool_plan_from_prompt(prompt, scope, slot_base=slot_base)
    if plan is not None:
        return plan
    text = prompt.strip()
    if is_data_related_query(text):
        status = _parse_status_from_text(text)
        args: dict[str, Any] = {}
        if status:
            args["status_categories"] = status
        if wants_analytics_summary(text) or re.search(
            r"深度|瓶颈|风险|洞察|建议|评估",
            text,
        ):
            return _deep_analysis_plan(args)
        if slot_base:
            dataset = resolve_query_dataset(text, scope, slot_base)
            return _list_query_plan(
                text,
                dataset,
                status_args=args,
                limit=8,
                count_only=wants_count_only(text),
                slot_base=slot_base,
                scope=scope,
            )
        return _analysis_context_plan(args, deep=False)
    return {"ok": True, "mode": "chat", "tools": [], "source": "fallback"}


def _plan(tools: list[dict[str, Any]], *, source: str) -> dict[str, Any]:
    return {"ok": True, "mode": "tools", "tools": tools, "source": source}


def tool_plan_status_label(tools: list[dict[str, Any]]) -> str:
    names = [
        TOOL_LABELS.get(str(item.get("name", "")).strip(), str(item.get("name", "")))
        for item in tools[:MAX_TOOLS_PER_PLAN]
    ]
    names = [name for name in names if name]
    if not names:
        return "正在查询本地库…"
    return f"正在查询：{'、'.join(names)}…"


def _normalize_status_list(raw: Any) -> list[str] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        return None
    result: list[str] = []
    for item in raw:
        value = str(item or "").strip()
        if value in VALID_STATUS and value not in result:
            result.append(value)
    return result or None


def _normalize_limit(raw: Any, *, default: int = 8) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = default
    return max(0, min(MAX_LIMIT, value))


def _normalize_bool(raw: Any, *, default: bool = False) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    if raw is None:
        return default
    return bool(raw)


def _normalize_search_fields(raw: Any) -> list[str] | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        return [text] if text else None
    if not isinstance(raw, list):
        return None
    fields = [str(item or "").strip() for item in raw]
    fields = [item for item in fields if item]
    return fields or None


def _normalize_deadline_mode(raw: Any) -> str | None:
    from .alm_query_intent import VALID_DEADLINE_MODES

    value = str(raw or "").strip()
    return value if value in VALID_DEADLINE_MODES else None


def _snapshot_kwargs_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "status_categories": _normalize_status_list(payload.get("status_categories")),
        "assignee_names": _normalize_name_list(payload.get("assignee_names")),
        "project_names": _normalize_name_list(payload.get("project_names")),
        "sprint_names": _normalize_name_list(payload.get("sprint_names")),
        "project_match_fuzzy": _normalize_bool(payload.get("project_match_fuzzy")),
        "sprint_match_fuzzy": _normalize_bool(payload.get("sprint_match_fuzzy")),
        "priority_values": _normalize_name_list(payload.get("priority_values")),
        "deadline_mode": _normalize_deadline_mode(payload.get("deadline_mode")),
        "keyword": str(payload.get("keyword", "")).strip(),
        "search_fields": _normalize_search_fields(payload.get("search_fields")),
        "select_fields": _normalize_name_list(payload.get("select_fields")),
        "limit": _normalize_limit(payload.get("limit"), default=8),
    }


def _normalize_name_list(raw: Any) -> list[str] | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        return [text] if text else None
    if not isinstance(raw, list):
        return None
    names = [str(item or "").strip() for item in raw]
    names = [name for name in names if name]
    return names or None


def _normalize_dataset(raw: Any, default: str = "work_items") -> str:
    value = str(raw or default).strip()
    return value if value in VALID_DATASETS else default


def execute_tool(
    name: str,
    args: dict[str, Any] | None = None,
    *,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from .alm_ui_context import build_query_scope, merge_tool_args_with_scope

    tool = str(name or "").strip()
    payload = merge_tool_args_with_scope(
        args if isinstance(args, dict) else {},
        scope,
        default_dataset=scope.get("dataset") if scope else None,
    )
    query_scope = build_query_scope(scope, payload)

    try:
        if tool == "get_db_overview":
            return get_db_overview()
        if tool == "get_snapshot_schema":
            return get_snapshot_schema()
        if tool == "query_scope_snapshot":
            return query_scope_snapshot(query_scope)
        if tool == "query_work_items":
            snap = _snapshot_kwargs_from_payload(payload)
            return query_work_items(
                status_categories=snap["status_categories"],
                assignee_names=snap["assignee_names"],
                project_names=snap["project_names"],
                sprint_names=snap["sprint_names"],
                project_match_fuzzy=snap["project_match_fuzzy"],
                sprint_match_fuzzy=snap["sprint_match_fuzzy"],
                priority_values=snap["priority_values"],
                deadline_mode=snap["deadline_mode"],
                keyword=snap["keyword"],
                search_fields=snap["search_fields"],
                select_fields=snap["select_fields"],
                limit=snap["limit"],
                scope=query_scope,
            )
        if tool == "query_defects":
            snap = _snapshot_kwargs_from_payload(payload)
            return query_defects(
                status_categories=snap["status_categories"],
                assignee_names=snap["assignee_names"],
                project_names=snap["project_names"],
                sprint_names=snap["sprint_names"],
                project_match_fuzzy=snap["project_match_fuzzy"],
                sprint_match_fuzzy=snap["sprint_match_fuzzy"],
                priority_values=snap["priority_values"],
                deadline_mode=snap["deadline_mode"],
                keyword=snap["keyword"],
                search_fields=snap["search_fields"],
                select_fields=snap["select_fields"],
                limit=snap["limit"],
                scope=query_scope,
            )
        if tool == "aggregate_by_project":
            top_n = _normalize_limit(payload.get("top_n"), default=5)
            top_n = max(1, min(10, top_n))
            return aggregate_by_project(
                _normalize_dataset(payload.get("dataset")),
                status_categories=_normalize_status_list(payload.get("status_categories")),
                top_n=top_n,
                scope=query_scope,
            )
        if tool == "aggregate_by_assignee":
            top_n = _normalize_limit(payload.get("top_n"), default=5)
            top_n = max(1, min(10, top_n))
            dataset = _normalize_dataset(payload.get("dataset"))
            person_role = str(payload.get("person_role") or "creator").strip()
            if person_role not in {"creator", "assignee"}:
                person_role = "creator"
            return aggregate_by_assignee(
                dataset,
                status_categories=_normalize_status_list(payload.get("status_categories")),
                top_n=top_n,
                scope=query_scope,
                person_role=person_role if dataset == "defects" else "creator",
            )
        if tool == "search_items":
            snap = _snapshot_kwargs_from_payload(payload)
            keyword = snap["keyword"] or str(payload.get("keyword", "")).strip()
            return search_items(
                _normalize_dataset(payload.get("dataset")),
                keyword,
                status_categories=snap["status_categories"],
                project_names=snap["project_names"],
                sprint_names=snap["sprint_names"],
                project_match_fuzzy=snap["project_match_fuzzy"],
                sprint_match_fuzzy=snap["sprint_match_fuzzy"],
                priority_values=snap["priority_values"],
                deadline_mode=snap["deadline_mode"],
                search_fields=snap["search_fields"],
                select_fields=snap["select_fields"],
                limit=snap["limit"],
                scope=query_scope,
            )
        if tool == "get_analysis_context":
            deep = bool(payload.get("deep"))
            focus_dataset = str(payload.get("focus_dataset") or "").strip() or None
            if focus_dataset not in {"work_items", "defects"}:
                focus_dataset = None
            return get_analysis_context(
                status_categories=_normalize_status_list(
                    payload.get("status_categories")
                ),
                sample_limit=max(4, min(10, _normalize_limit(payload.get("sample_limit"), default=6))),
                scope=query_scope,
                deep=deep,
                focus_dataset=focus_dataset,
                include_test_plans=_normalize_bool(payload.get("include_test_plans")),
            )
        if tool == "aggregate_by_status":
            return aggregate_by_status(
                _normalize_dataset(payload.get("dataset")),
                status_categories=_normalize_status_list(payload.get("status_categories")),
                scope=query_scope,
            )
        if tool == "aggregate_by_dimension":
            top_n = _normalize_limit(payload.get("top_n"), default=8)
            top_n = max(1, min(15, top_n))
            dimension = str(payload.get("dimension") or "").strip()
            return aggregate_by_dimension(
                _normalize_dataset(payload.get("dataset")),
                dimension,
                status_categories=_normalize_status_list(payload.get("status_categories")),
                top_n=top_n,
                scope=query_scope,
            )
        if tool == "aggregate_by_title_terms":
            top_n = _normalize_limit(payload.get("top_n"), default=15)
            top_n = max(1, min(20, top_n))
            return aggregate_by_title_terms(
                _normalize_dataset(payload.get("dataset")),
                status_categories=_normalize_status_list(payload.get("status_categories")),
                top_n=top_n,
                scope=query_scope,
            )
        if tool == "count_defect_filter_share":
            return count_defect_filter_share(
                defect_level_values=_normalize_name_list(payload.get("defect_level_values")),
                priority_values=_normalize_name_list(payload.get("priority_values")),
                status_categories=_normalize_status_list(payload.get("status_categories")),
                scope=query_scope,
            )
        if tool == "aggregate_by_priority":
            top_n = _normalize_limit(payload.get("top_n"), default=6)
            top_n = max(1, min(10, top_n))
            return aggregate_by_priority(
                _normalize_dataset(payload.get("dataset")),
                status_categories=_normalize_status_list(payload.get("status_categories")),
                top_n=top_n,
                scope=query_scope,
            )
        if tool == "get_member_workload":
            top_n = _normalize_limit(payload.get("top_n"), default=8)
            top_n = max(1, min(15, top_n))
            focus_name = str(payload.get("focus_name") or "").strip() or None
            return get_member_workload(
                status_categories=_normalize_status_list(payload.get("status_categories")),
                top_n=top_n,
                focus_name=focus_name,
                scope=query_scope,
            )
        if tool == "query_test_plans":
            return query_test_plans(
                status_categories=_normalize_status_list(payload.get("status_categories")),
                owner_names=_normalize_name_list(payload.get("owner_names") or payload.get("assignee_names")),
                keyword=str(payload.get("keyword") or "").strip(),
                limit=_normalize_limit(payload.get("limit"), default=10),
                scope=query_scope,
            )
        if tool == "query_test_plan_cases":
            return query_test_plan_cases(
                plan_uuid=str(payload.get("plan_uuid") or "").strip(),
                plan_name=str(payload.get("plan_name") or "").strip(),
                result_values=_normalize_name_list(payload.get("result_values")),
                executor_names=_normalize_name_list(payload.get("executor_names")),
                case_identifier=str(payload.get("case_identifier") or "").strip(),
                keyword=str(payload.get("keyword") or "").strip(),
                limit=_normalize_limit(payload.get("limit"), default=10),
                scope=query_scope,
            )
        if tool == "query_test_plan_steps":
            return query_test_plan_steps(
                plan_uuid=str(payload.get("plan_uuid") or "").strip(),
                plan_name=str(payload.get("plan_name") or "").strip(),
                case_identifier=str(payload.get("case_identifier") or "").strip(),
                limit=_normalize_limit(payload.get("limit"), default=20),
                scope=query_scope,
            )
        if tool == "search_test_plan_cases":
            return search_test_plan_cases(
                keyword=str(payload.get("keyword") or "").strip(),
                plan_uuid=str(payload.get("plan_uuid") or "").strip(),
                plan_name=str(payload.get("plan_name") or "").strip(),
                result_values=_normalize_name_list(payload.get("result_values")),
                limit=_normalize_limit(payload.get("limit"), default=10),
                scope=query_scope,
            )
        if tool == "aggregate_test_plans_by_status":
            return aggregate_test_plans_by_status(
                status_categories=_normalize_status_list(payload.get("status_categories")),
                scope=query_scope,
            )
        if tool == "aggregate_test_plan_cases_by_result":
            return aggregate_test_plan_cases_by_result(
                plan_uuid=str(payload.get("plan_uuid") or "").strip(),
                plan_name=str(payload.get("plan_name") or "").strip(),
                scope=query_scope,
            )
        if tool == "aggregate_test_plans_by_metric":
            top_n = _normalize_limit(payload.get("top_n"), default=8)
            top_n = max(1, min(15, top_n))
            return aggregate_test_plans_by_metric(
                metric=str(payload.get("metric") or "failed").strip(),
                top_n=top_n,
                status_categories=_normalize_status_list(payload.get("status_categories")),
                scope=query_scope,
            )
        if tool == "query_actual_results":
            return query_actual_results(
                plan_uuid=str(payload.get("plan_uuid") or "").strip(),
                plan_name=str(payload.get("plan_name") or "").strip(),
                case_identifier=str(payload.get("case_identifier") or "").strip(),
                plan_case_key=str(payload.get("plan_case_key") or "").strip(),
                actual_mode=str(payload.get("actual_mode") or "all").strip(),
                keyword=str(payload.get("keyword") or "").strip(),
                search_fields=_normalize_name_list(payload.get("search_fields")) or None,
                limit=_normalize_limit(payload.get("limit"), default=12),
                scope=query_scope,
            )
        if tool == "analyze_actual_results":
            return analyze_actual_results(
                plan_uuid=str(payload.get("plan_uuid") or "").strip(),
                plan_name=str(payload.get("plan_name") or "").strip(),
                case_identifier=str(payload.get("case_identifier") or "").strip(),
                scope=query_scope,
            )
        if tool == "aggregate_actual_result_terms":
            top_n = _normalize_limit(payload.get("top_n"), default=15)
            top_n = max(1, min(20, top_n))
            return aggregate_actual_result_terms(
                plan_uuid=str(payload.get("plan_uuid") or "").strip(),
                plan_name=str(payload.get("plan_name") or "").strip(),
                case_identifier=str(payload.get("case_identifier") or "").strip(),
                top_n=top_n,
                scope=query_scope,
            )
        return {"ok": False, "error": f"未知工具: {tool}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def execute_tool_plan(
    tools: list[dict[str, Any]],
    *,
    scope: dict[str, Any] | None = None,
    slot_base: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for index, item in enumerate(tools[:MAX_TOOLS_PER_PLAN], start=1):
        name = str(item.get("name", "")).strip()
        args = item.get("args") if isinstance(item.get("args"), dict) else {}
        if slot_base and name in _SLOT_TRACKING_TOOL_NAMES:
            merged_args = dict(slot_base)
            merged_args.update(args)
            args = merged_args
        outcome = execute_tool(name, args, scope=scope)
        results.append({"index": index, "name": name, "args": args, "result": outcome})
    return results


def apply_tool_runs_to_slots(
    slots: AlmQuerySlots | None,
    *,
    prompt: str,
    tool_runs: list[dict[str, Any]],
) -> AlmQuerySlots:
    """根据本轮工具执行结果更新会话槽位。"""
    current = slots if slots is not None else empty_slots()
    for run in tool_runs:
        name = str(run.get("name", "")).strip()
        if name not in _SLOT_TRACKING_TOOL_NAMES:
            continue
        result = run.get("result") if isinstance(run.get("result"), dict) else {}
        args = run.get("args") if isinstance(run.get("args"), dict) else {}
        current = update_slots_after_tool_run(
            current,
            prompt=prompt,
            tool_name=name,
            tool_args=args,
            result=result,
        )
    return current


def _shrink_tool_result(name: str, result: dict[str, Any]) -> dict[str, Any]:
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "查询失败")}

    if name == "get_db_overview":
        return {
            "ok": True,
            "work_item_total": result.get("work_item_total"),
            "defect_total": result.get("defect_total"),
            "work_status": result.get("work_status"),
            "defect_status": result.get("defect_status"),
            "work_sync_at": result.get("work_sync_at"),
            "defect_sync_at": result.get("defect_sync_at"),
        }

    if name in {"query_work_items", "query_defects"}:
        samples = result.get("samples") or []
        compact: dict[str, Any] = {
            "ok": True,
            "dataset": result.get("dataset"),
            "total": result.get("total"),
            "status_categories": result.get("status_categories"),
            "truncated": result.get("truncated"),
            "samples": samples[:MAX_SAMPLES_IN_PROMPT],
            "assignee_names": result.get("assignee_names"),
        }
        if result.get("keyword"):
            compact["keyword"] = result.get("keyword")
        return compact

    if name == "get_snapshot_schema":
        return {"ok": True, "schema": result.get("schema")}

    if name == "aggregate_by_project":
        return {
            "ok": True,
            "dataset": result.get("dataset"),
            "total": result.get("total"),
            "top_projects": result.get("top_projects"),
        }

    if name == "aggregate_by_assignee":
        return {
            "ok": True,
            "dataset": result.get("dataset"),
            "total": result.get("total"),
            "top_assignees": result.get("top_assignees"),
            "person_role": result.get("person_role"),
        }

    if name == "search_items":
        samples = result.get("samples") or []
        return {
            "ok": True,
            "dataset": result.get("dataset"),
            "keyword": result.get("keyword"),
            "total": result.get("total"),
            "truncated": result.get("truncated"),
            "samples": samples[:MAX_SAMPLES_IN_PROMPT],
        }

    if name == "get_analysis_context":
        creators = (result.get("defect_creators") or result.get("defect_assignees") or [])[:5]
        compact = {
            "ok": True,
            "overview": result.get("overview"),
            "metrics": result.get("metrics"),
            "work_projects": (result.get("work_projects") or [])[:5],
            "defect_projects": (result.get("defect_projects") or [])[:5],
            "work_assignees": (result.get("work_assignees") or [])[:5],
            "defect_creators": creators,
            "defect_person_role": result.get("defect_person_role") or "creator",
            "focus_dataset": result.get("focus_dataset"),
            "status_filter": result.get("status_filter"),
            "ui_scope_snapshot": result.get("ui_scope_snapshot"),
            "member_workload_note": (
                "member_workload.defect_count 为创建人(测试)提交的缺陷数，非研发负责人"
            ),
        }
        if result.get("analysis_depth") == "deep":
            compact.update(
                {
                    "status_detail": result.get("status_detail"),
                    "priority_breakdown": result.get("priority_breakdown"),
                    "member_workload": (result.get("member_workload") or [])[:6],
                    "member_workload_defect_role": result.get(
                        "member_workload_defect_role", "creator"
                    ),
                    "work_defect_compare": result.get("work_defect_compare"),
                    "test_plan_summary": result.get("test_plan_summary"),
                    "insights": result.get("insights") or [],
                    "recommended_actions": result.get("recommended_actions") or [],
                    "field_metrics": result.get("field_metrics"),
                    "schema_hint": result.get("schema_hint"),
                }
            )
        return compact

    if name == "aggregate_by_status":
        return {
            "ok": True,
            "dataset": result.get("dataset"),
            "total": result.get("total"),
            "status_breakdown": result.get("status_breakdown"),
        }

    if name == "aggregate_by_dimension":
        return {
            "ok": True,
            "dataset": result.get("dataset"),
            "dimension": result.get("dimension"),
            "dimension_label": result.get("dimension_label"),
            "total": result.get("total"),
            "top_items": result.get("top_items"),
        }

    if name == "aggregate_by_title_terms":
        return {
            "ok": True,
            "dataset": result.get("dataset"),
            "total": result.get("total"),
            "titles_analyzed": result.get("titles_analyzed"),
            "top_terms": result.get("top_terms"),
            "truncated": result.get("truncated"),
            "time_range_label": result.get("time_range_label"),
        }

    if name == "count_defect_filter_share":
        return {
            "ok": True,
            "dataset": result.get("dataset"),
            "filter_label": result.get("filter_label"),
            "defect_level_values": result.get("defect_level_values"),
            "priority_values": result.get("priority_values"),
            "matched_count": result.get("matched_count"),
            "total": result.get("total"),
            "ratio": result.get("ratio"),
            "ratio_percent": result.get("ratio_percent"),
            "time_range_label": result.get("time_range_label"),
        }

    if name == "aggregate_by_priority":
        return {
            "ok": True,
            "dataset": result.get("dataset"),
            "total": result.get("total"),
            "top_priorities": result.get("top_priorities"),
        }

    if name == "get_member_workload":
        return {
            "ok": True,
            "total_members": result.get("total_members"),
            "top_members": result.get("top_members"),
        }

    return result


def compact_results_for_prompt(tool_runs: list[dict[str, Any]]) -> str:
    compact_runs: list[dict[str, Any]] = []
    for run in tool_runs:
        name = str(run.get("name", "")).strip()
        result = run.get("result") if isinstance(run.get("result"), dict) else {}
        compact_runs.append(
            {
                "name": name,
                "args": run.get("args") or {},
                "result": _shrink_tool_result(name, result),
            }
        )
    text = json.dumps(compact_runs, ensure_ascii=False, indent=2)
    if len(text) > MAX_PROMPT_CHARS:
        text = text[:MAX_PROMPT_CHARS] + "\n…（上下文已截断）"
    return text


def needs_llm_summary(user_prompt: str, tool_runs: list[dict[str, Any]]) -> bool:
    """数据查询成功后统一进入 LLM 清洗与归纳（无 API Key 时走离线 fallback）。"""
    del user_prompt
    if not tool_runs:
        return False
    return any((run.get("result") or {}).get("ok") for run in tool_runs)
