from __future__ import annotations

from typing import TypeAlias

# 0-11: 负责人/创建人/标题/创建时间/状态/状态类/项目/迭代/优先级/bg/fg/uuid
# 12-20: 编号/父项/子任务/工时/截止时间/更新时间/描述/RDM/已完成项出现时间
# 21-23: 缺陷类型(软件) value/bg/fg
# 24-26: 缺陷等级 value/bg/fg
# 27-29: 缺陷质量 value/bg/fg
# 30: 切为待回归时间
# 31: 回归不通过-停留次数
# 32-34: 软件问题分类 value/bg/fg
# 35-37: 缺陷所属阶段 value/bg/fg
ALM_TASK_ROW_LEN = 38
ALM_ROW_DEFECT_SOFTWARE_TYPE_VALUE_INDEX = 21
ALM_ROW_DEFECT_SOFTWARE_TYPE_BG_INDEX = 22
ALM_ROW_DEFECT_SOFTWARE_TYPE_FG_INDEX = 23
ALM_ROW_DEFECT_LEVEL_VALUE_INDEX = 24
ALM_ROW_DEFECT_LEVEL_BG_INDEX = 25
ALM_ROW_DEFECT_LEVEL_FG_INDEX = 26
ALM_ROW_DEFECT_QUALITY_VALUE_INDEX = 27
ALM_ROW_DEFECT_QUALITY_BG_INDEX = 28
ALM_ROW_DEFECT_QUALITY_FG_INDEX = 29
ALM_ROW_DEFECT_PENDING_REGRESSION_TIME_INDEX = 30
ALM_ROW_DEFECT_REGRESSION_FAIL_STAY_COUNT_INDEX = 31
ALM_ROW_DEFECT_SOFTWARE_PROBLEM_CATEGORY_VALUE_INDEX = 32
ALM_ROW_DEFECT_SOFTWARE_PROBLEM_CATEGORY_BG_INDEX = 33
ALM_ROW_DEFECT_SOFTWARE_PROBLEM_CATEGORY_FG_INDEX = 34
ALM_ROW_DEFECT_STAGE_VALUE_INDEX = 35
ALM_ROW_DEFECT_STAGE_BG_INDEX = 36
ALM_ROW_DEFECT_STAGE_FG_INDEX = 37
AlmTaskRow: TypeAlias = tuple[
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
]

ALM_TAB_WORK_ITEMS = 0
ALM_TAB_DEFECTS = 1
ALM_TAB_TEST_PLAN = 2
ALM_TAB_TEST_CASE = 3
ALM_TAB_LABELS = ("工作项", "缺陷", "测试计划", "测试用例")
ALM_DATA_TABS = (
    ALM_TAB_WORK_ITEMS,
    ALM_TAB_DEFECTS,
    ALM_TAB_TEST_PLAN,
    ALM_TAB_TEST_CASE,
)

LEFT_PANEL_WIDTH = 340

# 与 BI 左侧 HttpPreviewCard 一致：上下边距 10、标题行 ~22、间距 4、第二行 ~20
LEFT_SIDEBAR_CARD_MIN_HEIGHT = 72
LEFT_SIDEBAR_CARD_MARGIN_H = 12
LEFT_SIDEBAR_CARD_MARGIN_V = 10


def empty_alm_pagination_state() -> dict[str, bool | str]:
    return {
        "has_next_page": False,
        "end_cursor": "",
    }
