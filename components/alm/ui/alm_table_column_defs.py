from __future__ import annotations

from typing import Final

COLUMN_KEY_PRIMARY = "primary"
COLUMN_KEY_PROJECT = "project"
COLUMN_KEY_SPRINT = "sprint"
COLUMN_KEY_PRIORITY = "priority"
COLUMN_KEY_STATUS = "status"
COLUMN_KEY_CREATED = "created"
COLUMN_KEY_CREATOR = "creator"
COLUMN_KEY_ASSIGNEE = "assignee"
COLUMN_KEY_NUMBER = "number"
COLUMN_KEY_PARENT = "parent"
COLUMN_KEY_SUB_TASKS = "sub_tasks"
COLUMN_KEY_MANHOUR = "manhour"
COLUMN_KEY_DEADLINE = "deadline"
COLUMN_KEY_UPDATED = "updated"
COLUMN_KEY_DESCRIPTION = "description"
COLUMN_KEY_RDM_PROJECT = "rdm_project"
COLUMN_KEY_COMPLETED_ITEM_APPEAR_TIME = "completed_item_appear_time"
COLUMN_KEY_ACTUAL_STEP_STATS = "actual_step_stats"
COLUMN_KEY_DEFECT_SOFTWARE_TYPE = "defect_software_type"
COLUMN_KEY_DEFECT_SOFTWARE_PROBLEM_CATEGORY = "defect_software_problem_category"
COLUMN_KEY_DEFECT_STAGE = "defect_stage"
COLUMN_KEY_DEFECT_LEVEL = "defect_level"
COLUMN_KEY_DEFECT_QUALITY = "defect_quality"
COLUMN_KEY_DEFECT_PENDING_REGRESSION_TIME = "defect_pending_regression_time"
COLUMN_KEY_DEFECT_REGRESSION_FAIL_STAY_COUNT = "defect_regression_fail_stay_count"

DEFAULT_COLUMN_ORDER: tuple[str, ...] = (
    COLUMN_KEY_PRIMARY,
    COLUMN_KEY_PROJECT,
    COLUMN_KEY_SPRINT,
    COLUMN_KEY_PRIORITY,
    COLUMN_KEY_STATUS,
    COLUMN_KEY_CREATED,
    COLUMN_KEY_CREATOR,
    COLUMN_KEY_ASSIGNEE,
)

DEFECT_DEFAULT_COLUMN_ORDER: tuple[str, ...] = (
    COLUMN_KEY_PRIMARY,
    COLUMN_KEY_PROJECT,
    COLUMN_KEY_SPRINT,
    COLUMN_KEY_PRIORITY,
    COLUMN_KEY_STATUS,
    COLUMN_KEY_DEFECT_SOFTWARE_TYPE,
    COLUMN_KEY_DEFECT_SOFTWARE_PROBLEM_CATEGORY,
    COLUMN_KEY_DEFECT_STAGE,
    COLUMN_KEY_DEFECT_LEVEL,
    COLUMN_KEY_DEFECT_QUALITY,
    COLUMN_KEY_DEFECT_PENDING_REGRESSION_TIME,
    COLUMN_KEY_DEFECT_REGRESSION_FAIL_STAY_COUNT,
    COLUMN_KEY_CREATED,
    COLUMN_KEY_CREATOR,
    COLUMN_KEY_ASSIGNEE,
)

DEFECT_COLUMN_LABELS: dict[str, str] = {
    COLUMN_KEY_DEFECT_SOFTWARE_TYPE: "缺陷类型(软件）",
    COLUMN_KEY_DEFECT_SOFTWARE_PROBLEM_CATEGORY: "软件问题分类",
    COLUMN_KEY_DEFECT_STAGE: "缺陷所属阶段",
    COLUMN_KEY_DEFECT_LEVEL: "缺陷等级",
    COLUMN_KEY_DEFECT_QUALITY: "缺陷质量",
    COLUMN_KEY_DEFECT_PENDING_REGRESSION_TIME: "切为待回归时间",
    COLUMN_KEY_DEFECT_REGRESSION_FAIL_STAY_COUNT: "回归不通过-停留次数",
}

DEFECT_DEFAULT_WIDTHS_BY_KEY: Final[dict[str, int]] = {
    COLUMN_KEY_DEFECT_SOFTWARE_TYPE: 120,
    COLUMN_KEY_DEFECT_SOFTWARE_PROBLEM_CATEGORY: 120,
    COLUMN_KEY_DEFECT_STAGE: 120,
    COLUMN_KEY_DEFECT_LEVEL: 88,
    COLUMN_KEY_DEFECT_QUALITY: 88,
    COLUMN_KEY_DEFECT_PENDING_REGRESSION_TIME: 140,
    COLUMN_KEY_DEFECT_REGRESSION_FAIL_STAY_COUNT: 120,
}

TEST_CASE_DEFAULT_COLUMN_ORDER: tuple[str, ...] = (
    COLUMN_KEY_NUMBER,
    COLUMN_KEY_PRIMARY,
    COLUMN_KEY_ASSIGNEE,
    COLUMN_KEY_PRIORITY,
    COLUMN_KEY_STATUS,
    COLUMN_KEY_CREATED,
    COLUMN_KEY_DEADLINE,
)

TEST_CASE_COLUMN_LABELS: dict[str, str] = {
    COLUMN_KEY_NUMBER: "ID",
    COLUMN_KEY_PRIMARY: "用例名称",
    COLUMN_KEY_ASSIGNEE: "维护人",
    COLUMN_KEY_PRIORITY: "优先级",
    COLUMN_KEY_STATUS: "用例类型",
    COLUMN_KEY_CREATED: "创建时间",
    COLUMN_KEY_DEADLINE: "更新时间",
}

TEST_CASE_DEFAULT_WIDTHS_BY_KEY: Final[dict[str, int]] = {
    COLUMN_KEY_NUMBER: 88,
    COLUMN_KEY_PRIMARY: 320,
    COLUMN_KEY_ASSIGNEE: 120,
    COLUMN_KEY_PRIORITY: 72,
    COLUMN_KEY_STATUS: 100,
    COLUMN_KEY_CREATED: 140,
    COLUMN_KEY_DEADLINE: 140,
}

TEST_PLAN_DETAIL_DEFAULT_COLUMN_ORDER: tuple[str, ...] = (
    COLUMN_KEY_NUMBER,
    COLUMN_KEY_PRIMARY,
    COLUMN_KEY_ACTUAL_STEP_STATS,
    COLUMN_KEY_ASSIGNEE,
    COLUMN_KEY_PRIORITY,
    COLUMN_KEY_STATUS,
    COLUMN_KEY_CREATOR,
    COLUMN_KEY_SUB_TASKS,
    COLUMN_KEY_DEADLINE,
)

TEST_PLAN_DETAIL_COLUMN_LABELS: dict[str, str] = {
    COLUMN_KEY_NUMBER: "ID",
    COLUMN_KEY_PRIMARY: "用例名称",
    COLUMN_KEY_ACTUAL_STEP_STATS: "实际结果统计",
    COLUMN_KEY_ASSIGNEE: "维护人",
    COLUMN_KEY_PRIORITY: "优先级",
    COLUMN_KEY_STATUS: "用例类型",
    COLUMN_KEY_CREATOR: "执行人",
    COLUMN_KEY_SUB_TASKS: "执行结果",
    COLUMN_KEY_DEADLINE: "最后执行时间",
}

TEST_PLAN_DETAIL_DEFAULT_HIDDEN_KEYS: Final[frozenset[str]] = frozenset({COLUMN_KEY_NUMBER})

TEST_PLAN_DETAIL_DEFAULT_WIDTHS_BY_KEY: Final[dict[str, int]] = {
    COLUMN_KEY_NUMBER: 88,
    COLUMN_KEY_PRIMARY: 320,
    COLUMN_KEY_ACTUAL_STEP_STATS: 120,
    COLUMN_KEY_ASSIGNEE: 120,
    COLUMN_KEY_PRIORITY: 80,
    COLUMN_KEY_STATUS: 100,
    COLUMN_KEY_CREATOR: 120,
    COLUMN_KEY_SUB_TASKS: 96,
    COLUMN_KEY_DEADLINE: 140,
}

TEST_PLAN_DEFAULT_COLUMN_ORDER: tuple[str, ...] = (
    COLUMN_KEY_PRIMARY,
    COLUMN_KEY_NUMBER,
    COLUMN_KEY_ACTUAL_STEP_STATS,
    COLUMN_KEY_SUB_TASKS,
    COLUMN_KEY_ASSIGNEE,
    COLUMN_KEY_PROJECT,
    COLUMN_KEY_SPRINT,
    COLUMN_KEY_PRIORITY,
    COLUMN_KEY_STATUS,
    COLUMN_KEY_CREATED,
    COLUMN_KEY_CREATOR,
    COLUMN_KEY_DEADLINE,
    COLUMN_KEY_UPDATED,
    COLUMN_KEY_DESCRIPTION,
)

TEST_PLAN_COLUMN_LABELS: dict[str, str] = {
    COLUMN_KEY_NUMBER: "已测用例",
    COLUMN_KEY_ACTUAL_STEP_STATS: "实际结果统计",
    COLUMN_KEY_PRIORITY: "测试阶段",
    COLUMN_KEY_SUB_TASKS: "用例进度",
    COLUMN_KEY_DEADLINE: "计划日期",
    COLUMN_KEY_UPDATED: "关联缺陷类型",
    COLUMN_KEY_DESCRIPTION: "报告/检查点",
}

TEST_PLAN_DEFAULT_WIDTHS_BY_KEY: Final[dict[str, int]] = {
    COLUMN_KEY_NUMBER: 108,
    COLUMN_KEY_ACTUAL_STEP_STATS: 120,
}

WORK_ITEM_DEFAULT_COLUMN_ORDER: tuple[str, ...] = (
    COLUMN_KEY_PRIMARY,
    COLUMN_KEY_PROJECT,
    COLUMN_KEY_RDM_PROJECT,
    COLUMN_KEY_SPRINT,
    COLUMN_KEY_ASSIGNEE,
    COLUMN_KEY_PRIORITY,
    COLUMN_KEY_STATUS,
    COLUMN_KEY_COMPLETED_ITEM_APPEAR_TIME,
    COLUMN_KEY_CREATED,
    COLUMN_KEY_CREATOR,
    COLUMN_KEY_MANHOUR,
    COLUMN_KEY_DEADLINE,
    COLUMN_KEY_UPDATED,
    COLUMN_KEY_DESCRIPTION,
)

WORK_ITEM_COLUMN_LABELS: dict[str, str] = {
    COLUMN_KEY_RDM_PROJECT: "RDM项目编号(工时)",
    COLUMN_KEY_COMPLETED_ITEM_APPEAR_TIME: "已完成项出现时间",
}

WORK_ITEM_DEFAULT_HIDDEN_KEYS: Final[frozenset[str]] = frozenset({COLUMN_KEY_RDM_PROJECT})

WORK_ITEM_FRONTEND_EXCLUDED_KEYS: Final[frozenset[str]] = frozenset(
    {COLUMN_KEY_NUMBER, COLUMN_KEY_PARENT, COLUMN_KEY_SUB_TASKS}
)

COLUMN_KEY_TO_LOGICAL: dict[str, int] = {
    COLUMN_KEY_PRIMARY: 0,
    COLUMN_KEY_PROJECT: 1,
    COLUMN_KEY_SPRINT: 2,
    COLUMN_KEY_PRIORITY: 3,
    COLUMN_KEY_STATUS: 4,
    COLUMN_KEY_CREATED: 5,
    COLUMN_KEY_CREATOR: 6,
    COLUMN_KEY_ASSIGNEE: 7,
    COLUMN_KEY_NUMBER: 8,
    COLUMN_KEY_PARENT: 9,
    COLUMN_KEY_SUB_TASKS: 10,
    COLUMN_KEY_MANHOUR: 11,
    COLUMN_KEY_DEADLINE: 12,
    COLUMN_KEY_UPDATED: 13,
    COLUMN_KEY_DESCRIPTION: 14,
    COLUMN_KEY_RDM_PROJECT: 15,
    COLUMN_KEY_ACTUAL_STEP_STATS: 16,
    COLUMN_KEY_COMPLETED_ITEM_APPEAR_TIME: 17,
    COLUMN_KEY_DEFECT_SOFTWARE_TYPE: 18,
    COLUMN_KEY_DEFECT_SOFTWARE_PROBLEM_CATEGORY: 23,
    COLUMN_KEY_DEFECT_STAGE: 24,
    COLUMN_KEY_DEFECT_LEVEL: 19,
    COLUMN_KEY_DEFECT_QUALITY: 20,
    COLUMN_KEY_DEFECT_PENDING_REGRESSION_TIME: 21,
    COLUMN_KEY_DEFECT_REGRESSION_FAIL_STAY_COUNT: 22,
}

TABLE_KEY_WORK_ITEMS: Final[str] = "work_items"
TABLE_KEY_DEFECTS: Final[str] = "defects"
TABLE_KEY_TEST_PLANS: Final[str] = "test_plans"
TABLE_KEY_TEST_CASES: Final[str] = "test_cases"
TABLE_KEY_TEST_PLAN_DETAIL: Final[str] = "test_plan_detail"

DEFAULT_PRIMARY_LABELS: dict[str, str] = {
    TABLE_KEY_WORK_ITEMS: "工作项",
    TABLE_KEY_DEFECTS: "缺陷",
    TABLE_KEY_TEST_PLANS: "测试计划",
    TABLE_KEY_TEST_CASES: "测试用例",
    TABLE_KEY_TEST_PLAN_DETAIL: "用例名称",
}

DEFAULT_COLUMN_LABELS: dict[str, str] = {
    COLUMN_KEY_PRIMARY: "工作项",
    COLUMN_KEY_PROJECT: "项目",
    COLUMN_KEY_SPRINT: "迭代",
    COLUMN_KEY_PRIORITY: "优先级",
    COLUMN_KEY_STATUS: "状态",
    COLUMN_KEY_CREATED: "创建时间",
    COLUMN_KEY_CREATOR: "创建人",
    COLUMN_KEY_ASSIGNEE: "负责人",
    COLUMN_KEY_NUMBER: "编号",
    COLUMN_KEY_PARENT: "父项",
    COLUMN_KEY_SUB_TASKS: "子任务",
    COLUMN_KEY_MANHOUR: "工时",
    COLUMN_KEY_DEADLINE: "截止时间",
    COLUMN_KEY_UPDATED: "更新时间",
    COLUMN_KEY_DESCRIPTION: "描述",
    COLUMN_KEY_RDM_PROJECT: "RDM项目编号(工时)",
    COLUMN_KEY_COMPLETED_ITEM_APPEAR_TIME: "已完成项出现时间",
    COLUMN_KEY_DEFECT_SOFTWARE_TYPE: "缺陷类型(软件）",
    COLUMN_KEY_DEFECT_SOFTWARE_PROBLEM_CATEGORY: "软件问题分类",
    COLUMN_KEY_DEFECT_STAGE: "缺陷所属阶段",
    COLUMN_KEY_DEFECT_LEVEL: "缺陷等级",
    COLUMN_KEY_DEFECT_QUALITY: "缺陷质量",
    COLUMN_KEY_DEFECT_PENDING_REGRESSION_TIME: "切为待回归时间",
    COLUMN_KEY_DEFECT_REGRESSION_FAIL_STAY_COUNT: "回归不通过-停留次数",
}


def default_column_order_for_table(table_key: str) -> tuple[str, ...]:
    if table_key == TABLE_KEY_TEST_PLAN_DETAIL:
        return TEST_PLAN_DETAIL_DEFAULT_COLUMN_ORDER
    if table_key == TABLE_KEY_TEST_CASES:
        return TEST_CASE_DEFAULT_COLUMN_ORDER
    if table_key == TABLE_KEY_TEST_PLANS:
        return TEST_PLAN_DEFAULT_COLUMN_ORDER
    if table_key == TABLE_KEY_WORK_ITEMS:
        return WORK_ITEM_DEFAULT_COLUMN_ORDER
    if table_key == TABLE_KEY_DEFECTS:
        return DEFECT_DEFAULT_COLUMN_ORDER
    return DEFAULT_COLUMN_ORDER


def default_hidden_keys_for_table(table_key: str) -> set[str]:
    if table_key == TABLE_KEY_WORK_ITEMS:
        return set(WORK_ITEM_DEFAULT_HIDDEN_KEYS)
    if table_key == TABLE_KEY_TEST_PLAN_DETAIL:
        return set(TEST_PLAN_DETAIL_DEFAULT_HIDDEN_KEYS)
    return set()


def default_widths_by_key_for_table(table_key: str) -> dict[str, int]:
    if table_key == TABLE_KEY_TEST_PLAN_DETAIL:
        return dict(TEST_PLAN_DETAIL_DEFAULT_WIDTHS_BY_KEY)
    if table_key == TABLE_KEY_TEST_PLANS:
        return dict(TEST_PLAN_DEFAULT_WIDTHS_BY_KEY)
    if table_key == TABLE_KEY_TEST_CASES:
        return dict(TEST_CASE_DEFAULT_WIDTHS_BY_KEY)
    if table_key == TABLE_KEY_DEFECTS:
        return dict(DEFECT_DEFAULT_WIDTHS_BY_KEY)
    return {}


def normalize_column_order(order: list[str] | None, *, table_key: str | None = None) -> list[str]:
    resolved_key = table_key or TABLE_KEY_WORK_ITEMS
    default_order = default_column_order_for_table(resolved_key)
    if resolved_key == TABLE_KEY_TEST_PLAN_DETAIL:
        allowed_keys = frozenset(TEST_PLAN_DETAIL_DEFAULT_COLUMN_ORDER)
    elif resolved_key == TABLE_KEY_TEST_CASES:
        allowed_keys = frozenset(TEST_CASE_DEFAULT_COLUMN_ORDER)
    elif resolved_key == TABLE_KEY_TEST_PLANS:
        allowed_keys = frozenset(TEST_PLAN_DEFAULT_COLUMN_ORDER)
    else:
        allowed_keys = frozenset(COLUMN_KEY_TO_LOGICAL)
    excluded_keys = (
        WORK_ITEM_FRONTEND_EXCLUDED_KEYS
        if resolved_key == TABLE_KEY_WORK_ITEMS
        else frozenset()
    )
    seen: set[str] = set()
    normalized: list[str] = []
    for key in order or []:
        token = str(key).strip()
        if token not in allowed_keys or token in seen or token in excluded_keys:
            continue
        seen.add(token)
        normalized.append(token)
    for key in default_order:
        if key not in seen and key not in excluded_keys:
            normalized.append(key)
    if resolved_key == TABLE_KEY_TEST_PLAN_DETAIL:
        stats_key = COLUMN_KEY_ACTUAL_STEP_STATS
        if stats_key in normalized and COLUMN_KEY_PRIMARY in normalized:
            normalized.remove(stats_key)
            primary_idx = normalized.index(COLUMN_KEY_PRIMARY)
            normalized.insert(primary_idx + 1, stats_key)
        elif stats_key not in normalized and COLUMN_KEY_PRIMARY in normalized:
            primary_idx = normalized.index(COLUMN_KEY_PRIMARY)
            normalized.insert(primary_idx + 1, stats_key)
    elif resolved_key == TABLE_KEY_TEST_PLANS:
        stats_key = COLUMN_KEY_ACTUAL_STEP_STATS
        anchor = COLUMN_KEY_NUMBER
        if stats_key in normalized and anchor in normalized:
            normalized.remove(stats_key)
            anchor_idx = normalized.index(anchor)
            normalized.insert(anchor_idx + 1, stats_key)
        elif stats_key not in normalized and anchor in normalized:
            anchor_idx = normalized.index(anchor)
            normalized.insert(anchor_idx + 1, stats_key)
    return normalized


def normalize_hidden_keys(hidden: list[str] | None) -> set[str]:
    hidden_set: set[str] = set()
    for key in hidden or []:
        token = str(key).strip()
        if token in COLUMN_KEY_TO_LOGICAL:
            hidden_set.add(token)
    return hidden_set


def visible_column_keys(
    order: list[str],
    hidden: set[str],
    *,
    table_key: str | None = None,
) -> list[str]:
    return [
        key
        for key in normalize_column_order(order, table_key=table_key)
        if key not in hidden
    ]


def column_labels_for_table(table_key: str, order: list[str], hidden: set[str]) -> list[str]:
    primary = DEFAULT_PRIMARY_LABELS.get(table_key, "工作项")
    if table_key == TABLE_KEY_TEST_PLAN_DETAIL:
        labels = dict(TEST_PLAN_DETAIL_COLUMN_LABELS)
    elif table_key == TABLE_KEY_TEST_CASES:
        labels = dict(TEST_CASE_COLUMN_LABELS)
    elif table_key == TABLE_KEY_TEST_PLANS:
        labels = dict(DEFAULT_COLUMN_LABELS)
        labels.update(TEST_PLAN_COLUMN_LABELS)
        labels[COLUMN_KEY_PRIMARY] = primary
        labels.setdefault(COLUMN_KEY_ACTUAL_STEP_STATS, "实际结果统计")
    elif table_key == TABLE_KEY_WORK_ITEMS:
        labels = dict(DEFAULT_COLUMN_LABELS)
        labels.update(WORK_ITEM_COLUMN_LABELS)
        labels[COLUMN_KEY_PRIMARY] = primary
    elif table_key == TABLE_KEY_DEFECTS:
        labels = dict(DEFAULT_COLUMN_LABELS)
        labels.update(DEFECT_COLUMN_LABELS)
        labels[COLUMN_KEY_PRIMARY] = primary
    else:
        labels = dict(DEFAULT_COLUMN_LABELS)
        labels[COLUMN_KEY_PRIMARY] = primary
    return [
        labels.get(key, DEFAULT_COLUMN_LABELS.get(key, key))
        for key in visible_column_keys(order, hidden, table_key=table_key)
    ]
