"""ALM 筛选常量 stub — 供 insight_engine / query_task import。"""

from __future__ import annotations

STATUS_TO_DO = "to_do"
STATUS_IN_PROGRESS = "in_progress"
STATUS_DONE = "done"

STATUS_LABEL_BY_CATEGORY = {
    STATUS_TO_DO: "未开始",
    STATUS_IN_PROGRESS: "进行中",
    STATUS_DONE: "已完成",
}

STATUS_TAB_WORK_ITEMS = "work_items"
STATUS_TAB_DEFECTS = "defects"
STATUS_TAB_TEST_PLANS = "test_plans"
STATUS_TAB_TEST_CASES = "test_cases"

FILTER_MEMBERS_KEY = "members"
FILTER_STATUSES_BY_TAB_KEY = "statuses_by_tab"
FILTER_CREATED_START_KEY = "created_start"
FILTER_CREATED_END_KEY = "created_end"
FILTER_CREATED_DATES_BY_TAB_KEY = "created_dates_by_tab"
