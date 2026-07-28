from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from components.alm.http.alm_filter_store import (
    FILTER_CREATED_DATES_BY_TAB_KEY,
    FILTER_CREATED_END_KEY,
    FILTER_CREATED_START_KEY,
    FILTER_MEMBERS_KEY,
    FILTER_STATUSES_BY_TAB_KEY,
    STATUS_LABEL_BY_CATEGORY,
    STATUS_TAB_DEFECTS,
    STATUS_TAB_TEST_CASES,
    STATUS_TAB_TEST_PLANS,
    STATUS_TAB_WORK_ITEMS,
    created_date_range_for_tab,
    load_alm_filter_state,
    member_record_identity,
    normalize_member_record,
)
from components.alm.http.alm_ui_constants import (
    ALM_TAB_DEFECTS,
    ALM_TAB_LABELS,
    ALM_TAB_TEST_CASE,
    ALM_TAB_TEST_PLAN,
    ALM_TAB_WORK_ITEMS,
)


def _status_labels(categories: list[str]) -> str:
    if not categories:
        return "全部状态"
    return "、".join(STATUS_LABEL_BY_CATEGORY.get(item, item) for item in categories)


def resolve_alm_host(host: Any | None) -> Any | None:
    """MainWindow 挂载小泰时，ALM 状态在 alm_workspace 上。"""
    if host is None:
        return None
    alm = getattr(host, "alm_workspace", None)
    if alm is not None:
        return alm
    return host


def _is_on_alm_page(root_host: Any | None, alm_host: Any | None) -> bool:
    if root_host is not None:
        stack = getattr(root_host, "content_stack", None)
        if stack is not None:
            # MainWindow: 0 MQTT / 1 Perf / 2 ALM / 3 BI
            return int(stack.currentIndex()) == 2
    probe = alm_host if alm_host is not None else root_host
    left = getattr(probe, "left_stack", None) if probe is not None else None
    return left is not None and int(left.currentIndex()) == 0


def resolve_alm_query_scope(host: Any | None) -> dict[str, Any]:
    """从主窗口 ALM 状态解析与列表一致的查询范围（复用 data_mixin 读库条件）。"""
    root_host = host
    host = resolve_alm_host(host)
    tab_index = int(getattr(host, "_alm_current_tab_index", ALM_TAB_WORK_ITEMS) or 0)
    tab_label = (
        ALM_TAB_LABELS[tab_index]
        if 0 <= tab_index < len(ALM_TAB_LABELS)
        else "工作项"
    )

    filter_state = load_alm_filter_state()
    statuses_by_tab = filter_state.get(FILTER_STATUSES_BY_TAB_KEY) or {}

    created_dates_by_tab = filter_state.get(FILTER_CREATED_DATES_BY_TAB_KEY) or {}
    created_start, created_end = created_date_range_for_tab(
        created_dates_by_tab,
        STATUS_TAB_WORK_ITEMS,
    )
    assign_uuids: list[str] = []
    assign_names: list[str] = []
    status_categories: list[str] = []
    focused_name = ""

    panel = getattr(host, "_alm_filter_panel", None)
    if host is not None and hasattr(host, "_alm_created_dates_for_tab"):
        created_start, created_end = host._alm_created_dates_for_tab(tab_index)
    elif panel is not None and tab_index in {
        ALM_TAB_WORK_ITEMS,
        ALM_TAB_DEFECTS,
        ALM_TAB_TEST_PLAN,
        ALM_TAB_TEST_CASE,
    }:
        try:
            created_start, created_end = panel.selected_created_date_range()
        except Exception:
            pass

    focused = getattr(host, "_alm_focused_member_record", None)
    if isinstance(focused, dict) and focused:
        focused_name = str(focused.get("name", "")).strip()

    if tab_index == ALM_TAB_DEFECTS:
        dataset = "defects"
        status_key = STATUS_TAB_DEFECTS
        if host is not None and hasattr(host, "_defect_tab_db_filter_kwargs"):
            db_kwargs = host._defect_tab_db_filter_kwargs()
            assign_uuids = list(db_kwargs.get("owner_uuids") or [])
            assign_names = list(db_kwargs.get("owner_names") or [])
            status_categories = list(db_kwargs.get("status_categories") or [])
            created_start = str(db_kwargs.get("create_time_start", created_start)).strip()
            created_end = str(db_kwargs.get("create_time_end", created_end)).strip()
        else:
            status_categories = list(statuses_by_tab.get(status_key, []))
            if panel is not None and tab_index == ALM_TAB_DEFECTS:
                status_categories = panel.selected_status_categories()
            assign_names = _filter_member_names(filter_state)
    elif tab_index == ALM_TAB_TEST_PLAN:
        dataset = "test_plans"
        status_key = STATUS_TAB_TEST_PLANS
        status_categories = list(statuses_by_tab.get(status_key, []))
        if panel is not None and tab_index == ALM_TAB_TEST_PLAN:
            status_categories = panel.selected_status_categories()
        if host is not None and hasattr(host, "_test_plan_tab_db_filter_kwargs"):
            db_kwargs = host._test_plan_tab_db_filter_kwargs()
            assign_uuids = list(db_kwargs.get("owner_uuids") or db_kwargs.get("assign_uuids") or [])
            assign_names = list(db_kwargs.get("owner_names") or db_kwargs.get("assign_names") or [])
            status_categories = list(db_kwargs.get("status_categories") or status_categories)
        if host is not None and hasattr(host, "_alm_created_dates_for_tab"):
            created_start, created_end = host._alm_created_dates_for_tab(ALM_TAB_TEST_PLAN)
        else:
            created_start, created_end = created_date_range_for_tab(
                created_dates_by_tab,
                STATUS_TAB_TEST_PLANS,
            )
    elif tab_index == ALM_TAB_TEST_CASE:
        dataset = "test_cases"
        status_key = STATUS_TAB_TEST_CASES
        if host is not None and hasattr(host, "_test_case_tab_db_filter_kwargs"):
            db_kwargs = host._test_case_tab_db_filter_kwargs()
            assign_uuids = list(db_kwargs.get("assign_uuids") or [])
            assign_names = list(db_kwargs.get("assign_names") or [])
            created_start = str(db_kwargs.get("create_time_start", created_start)).strip()
            created_end = str(db_kwargs.get("create_time_end", created_end)).strip()
        status_categories = list(statuses_by_tab.get(status_key, []))
        if panel is not None and tab_index == ALM_TAB_TEST_CASE:
            status_categories = panel.selected_status_categories()
    else:
        dataset = "work_items"
        status_key = STATUS_TAB_WORK_ITEMS
        if host is not None and hasattr(host, "_work_item_tab_db_filter_kwargs"):
            db_kwargs = host._work_item_tab_db_filter_kwargs()
            assign_uuids = list(db_kwargs.get("assign_uuids") or [])
            assign_names = list(db_kwargs.get("assign_names") or [])
            status_categories = list(db_kwargs.get("status_categories") or [])
            created_start = str(db_kwargs.get("create_time_start", created_start)).strip()
            created_end = str(db_kwargs.get("create_time_end", created_end)).strip()
        else:
            status_categories = list(statuses_by_tab.get(status_key, []))
            if panel is not None and tab_index == ALM_TAB_WORK_ITEMS:
                status_categories = panel.selected_status_categories()
            assign_names = _filter_member_names(filter_state)

    on_alm_page = _is_on_alm_page(root_host, host)

    detail_plan_uuid = ""
    detail_plan_name = ""
    detail_case_id = ""
    detail_case_name = ""
    detail_plan_case_key = ""
    if host is not None:
        detail_plan_uuid = str(getattr(host, "_alm_test_plan_detail_plan_uuid", "") or "").strip()
        if hasattr(host, "_test_plan_detail_plan_name"):
            try:
                detail_plan_name = str(host._test_plan_detail_plan_name() or "").strip()
            except Exception:
                detail_plan_name = ""
        popup = getattr(host, "_alm_test_plan_case_detail_popup", None)
        if popup is not None and hasattr(popup, "active_case_context"):
            try:
                case_ctx = popup.active_case_context()
                if isinstance(case_ctx, dict):
                    detail_case_id = str(
                        case_ctx.get("detail_case_id") or case_ctx.get("case_identifier") or ""
                    ).strip()
                    detail_case_name = str(case_ctx.get("detail_case_name") or "").strip()
                    detail_plan_case_key = str(case_ctx.get("detail_plan_case_key") or "").strip()
            except Exception:
                pass

    return {
        "on_alm_page": on_alm_page,
        "tab_index": tab_index,
        "tab_label": tab_label,
        "dataset": dataset,
        "status_categories": status_categories,
        "status_labels": _status_labels(status_categories),
        "assign_uuids": assign_uuids,
        "assign_names": assign_names,
        "focused_member_name": focused_name,
        "create_time_start": created_start,
        "create_time_end": created_end,
        "supports_db_query": dataset in {
            "work_items",
            "defects",
            "test_plans",
            "test_plan_cases",
            "test_cases",
        },
        "prefer_live_rows": on_alm_page,
        "detail_plan_uuid": detail_plan_uuid,
        "detail_plan_name": detail_plan_name,
        "detail_case_id": detail_case_id,
        "detail_case_name": detail_case_name,
        "detail_plan_case_key": detail_plan_case_key,
        "_live_host": host,
    }


_SCOPE_WORKER_DROP_KEYS = frozenset({"_live_host"})


def sanitize_scope(scope: dict[str, Any] | None) -> dict[str, Any] | None:
    """去掉不可序列化/不可跨线程传递的 UI 引用（如 MainWindow）。"""
    if not scope:
        return None
    clean = {key: value for key, value in scope.items() if key not in _SCOPE_WORKER_DROP_KEYS}
    return clean or None


def _filter_member_names(filter_state: dict[str, Any]) -> list[str]:
    """无 host 时的成员筛选回退（filter.json）。"""
    members: list[str] = []
    for item in filter_state.get(FILTER_MEMBERS_KEY, []):
        record = normalize_member_record(item)
        if record is None:
            continue
        name = str(record.get("name", "")).strip()
        if name:
            members.append(name)
    return members


def format_scope_hint(scope: dict[str, Any] | None) -> str:
    if not scope:
        return ""
    lines = [
        f"当前页签：{scope.get('tab_label', '工作项')}",
        f"状态筛选：{scope.get('status_labels', '全部状态')}",
    ]
    if scope.get("focused_member_name"):
        lines.append(f"左侧选中成员：{scope['focused_member_name']}")
    elif scope.get("assign_names"):
        names = scope["assign_names"]
        if len(names) <= 3:
            lines.append(f"成员筛选：{'、'.join(names)}")
        else:
            lines.append(f"成员筛选：{'、'.join(names[:3])} 等 {len(names)} 人")
    start = str(scope.get("create_time_start", "")).strip()
    end = str(scope.get("create_time_end", "")).strip()
    if start or end:
        lines.append(f"创建时间：{start or '不限'} ~ {end or '不限'}")
    if scope.get("dataset") in {"test_plans", "test_plan_cases", "test_cases"}:
        lines.append("说明：测试计划/计划用例/步骤数据来自本地库快照，与 ALM 列表同步一致。")
    return "\n".join(lines)


def _scope_without_member_filters(scope: dict[str, Any]) -> dict[str, Any]:
    """排行/负荷类问题不受左侧选中成员限制（时间范围另按问句解析）。"""
    relaxed = dict(scope)
    relaxed["assign_names"] = []
    relaxed["assign_uuids"] = []
    relaxed["focused_member_name"] = ""
    return relaxed


def extract_time_range_from_prompt(prompt: str) -> tuple[str, str] | None:
    """
    从自然语言解析创建时间范围，返回 (YYYY-MM-DD start, YYYY-MM-DD end)。
    无法识别时返回 None。
    """
    text = str(prompt or "").strip()
    if not text:
        return None

    today = datetime.now().date()

    if re.search(r"最近一?个月|近一?个月|过去一?个月|一个月内|近30天|最近30天", text):
        start = today - timedelta(days=30)
        return start.isoformat(), today.isoformat()

    if re.search(r"最近一?周|近一?周|过去一?周|近7天|最近7天", text):
        start = today - timedelta(days=7)
        return start.isoformat(), today.isoformat()

    day_match = re.search(r"最近\s*(\d+)\s*天", text)
    if day_match:
        days = max(1, int(day_match.group(1)))
        start = today - timedelta(days=days)
        return start.isoformat(), today.isoformat()

    if re.search(r"最近三个月|近三个月|过去三个月", text):
        start = today - timedelta(days=90)
        return start.isoformat(), today.isoformat()

    if re.search(r"本周|这周|本周内|这个周", text):
        start = today - timedelta(days=today.weekday())
        return start.isoformat(), today.isoformat()

    if re.search(r"本月|这个月|当月", text):
        start = today.replace(day=1)
        return start.isoformat(), today.isoformat()

    if re.search(r"上个月|上月", text):
        first_this = today.replace(day=1)
        last_day_prev = first_this - timedelta(days=1)
        start_prev = last_day_prev.replace(day=1)
        return start_prev.isoformat(), last_day_prev.isoformat()

    if re.search(r"今年", text):
        start = today.replace(month=1, day=1)
        return start.isoformat(), today.isoformat()

    range_match = re.search(
        r"(\d{4})[年/-](\d{1,2})[月/-](\d{1,2})\s*(?:到|至|~|—|-)\s*"
        r"(\d{4})[年/-](\d{1,2})[月/-](\d{1,2})",
        text,
    )
    if range_match:
        y1, m1, d1, y2, m2, d2 = range_match.groups()
        start = datetime(int(y1), int(m1), int(d1)).date().isoformat()
        end = datetime(int(y2), int(m2), int(d2)).date().isoformat()
        return start, end

    return None


def format_time_range_label(
    create_time_start: str = "",
    create_time_end: str = "",
) -> str:
    start = str(create_time_start or "").strip()
    end = str(create_time_end or "").strip()
    if start and end:
        return f"创建时间 {start} ~ {end}"
    if start:
        return f"创建时间 ≥ {start}"
    if end:
        return f"创建时间 ≤ {end}"
    return "全库"


def _is_global_rank_query(text: str) -> bool:
    return bool(
        re.search(
            r"负荷|工作量|谁最忙|忙不忙|手头最多|工作负荷|"
            r"排行|最高|最多|最大|分布|概览|整体|深度|分析|对比|"
            r"负责人.*(最多|最高|最大)|哪个.*(最多|最高|最大)|谁.*(最多|最高|最大)|"
            r"任务.*(最多|最大)|缺陷.*(最多|最大)",
            text,
        )
    )


def is_weekly_report_query(prompt: str) -> bool:
    text = str(prompt or "").strip()
    return bool(
        re.search(r"周报|工作周报|工作报告|工作汇报|本周总结|本周工作|周总结", text)
    )


def effective_scope_for_prompt(
    prompt: str,
    scope: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """
    将 UI 筛选映射为 AI 查询范围。
    用户明确说「当前筛选」时保留 UI 条件；
    排行类默认可查全库成员，但若问句含「最近一个月」等则按问句时间过滤。
    """
    text = prompt.strip()
    prompt_time = extract_time_range_from_prompt(text)
    if not prompt_time and is_weekly_report_query(text):
        today = datetime.now().date()
        week_start = today - timedelta(days=today.weekday())
        prompt_time = (week_start.isoformat(), today.isoformat())
    base = dict(scope or {})

    if re.search(r"当前筛选|按筛选|筛选条件|当前列表|当前页面|当前页", text):
        if prompt_time:
            base["create_time_start"], base["create_time_end"] = prompt_time
            base["time_range_label"] = format_time_range_label(*prompt_time)
        return sanitize_scope(base) or None

    if _is_global_rank_query(text):
        relaxed = _scope_without_member_filters(base)
        if not re.search(r"未开始|进行中|已完成|待办|待处理", text):
            relaxed["status_categories"] = []
            relaxed["status_labels"] = "全部状态"
        if prompt_time:
            relaxed["create_time_start"], relaxed["create_time_end"] = prompt_time
            relaxed["time_range_label"] = format_time_range_label(*prompt_time)
        else:
            relaxed["create_time_start"] = ""
            relaxed["create_time_end"] = ""
            relaxed["time_range_label"] = "全库"
        return sanitize_scope(relaxed)

    if prompt_time:
        base["create_time_start"], base["create_time_end"] = prompt_time
        base["time_range_label"] = format_time_range_label(*prompt_time)
        return sanitize_scope(base) or None

    return sanitize_scope(scope)


def merge_tool_args_with_scope(
    tool_args: dict[str, Any],
    scope: dict[str, Any] | None,
    *,
    default_dataset: str | None = None,
) -> dict[str, Any]:
    merged = dict(tool_args or {})
    if not scope:
        return merged
    if default_dataset and "dataset" not in merged:
        merged["dataset"] = default_dataset
    if "status_categories" not in merged and scope.get("status_categories"):
        merged["status_categories"] = list(scope["status_categories"])
    if "assignee_names" not in merged and scope.get("assign_names"):
        merged["assignee_names"] = list(scope["assign_names"])
    if "assign_uuids" not in merged and scope.get("assign_uuids"):
        merged["assign_uuids"] = list(scope["assign_uuids"])
    if not str(merged.get("create_time_start", "")).strip() and scope.get("create_time_start"):
        merged["create_time_start"] = scope["create_time_start"]
    if not str(merged.get("create_time_end", "")).strip() and scope.get("create_time_end"):
        merged["create_time_end"] = scope["create_time_end"]
    if scope.get("time_range_label") and "time_range_label" not in merged:
        merged["time_range_label"] = scope["time_range_label"]
    if not str(merged.get("plan_uuid") or "").strip() and scope.get("detail_plan_uuid"):
        merged["plan_uuid"] = scope["detail_plan_uuid"]
    if not str(merged.get("plan_name") or "").strip() and scope.get("detail_plan_name"):
        merged["plan_name"] = scope["detail_plan_name"]
    if not str(merged.get("case_identifier") or "").strip() and scope.get("detail_case_id"):
        merged["case_identifier"] = scope["detail_case_id"]
    if not str(merged.get("plan_case_key") or "").strip() and scope.get("detail_plan_case_key"):
        merged["plan_case_key"] = scope["detail_plan_case_key"]
    return merged


def build_query_scope(
    scope: dict[str, Any] | None,
    tool_payload: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """合并 effective_scope 与工具参数，供查库函数使用。"""
    result = dict(scope or {})
    payload = tool_payload or {}
    for key in (
        "create_time_start",
        "create_time_end",
        "time_range_label",
        "status_categories",
        "status_labels",
        "dataset",
        "tab_label",
        "assign_names",
        "assign_uuids",
        "focused_member_name",
        "on_alm_page",
        "tab_index",
        "detail_plan_uuid",
        "detail_plan_name",
        "detail_case_id",
        "detail_case_name",
        "detail_plan_case_key",
        "plan_uuid",
        "plan_name",
        "case_identifier",
        "plan_case_key",
        "supports_db_query",
    ):
        if key in payload and payload[key] not in (None, "", []):
            result[key] = payload[key]
    if payload.get("assignee_names"):
        result["assign_names"] = list(payload["assignee_names"])
    if payload.get("assign_uuids") and not result.get("assign_uuids"):
        result["assign_uuids"] = list(payload["assign_uuids"])
    if payload.get("create_time_start") or payload.get("create_time_end"):
        result["time_range_label"] = format_time_range_label(
            str(result.get("create_time_start", "")),
            str(result.get("create_time_end", "")),
        )
    return sanitize_scope(result) or None
