"""ALM 任务本地库：按 schema / SQL / 读取 / 写入 / AI 查询拆分，本模块保持对外 API 不变。"""
from __future__ import annotations

from .alm_task_db_ai import *  # noqa: F403
from .alm_task_db_load import *  # noqa: F403
from .alm_task_db_save import *  # noqa: F403
from .alm_test_case_db import (  # noqa: F401
    load_alm_test_case_table_rows,
    load_test_case_assignee_member_cards,
    save_alm_test_case_snapshots,
)
from .alm_test_plan_db import (  # noqa: F401
    load_alm_test_plan_table_rows,
    load_test_plan_member_cards,
    save_alm_test_plan_snapshots,
)
from .alm_test_plan_case_db import (  # noqa: F401
    apply_alm_test_plan_case_detail_snapshot,
    load_alm_test_plan_case_table_rows,
    load_test_plan_executor_member_cards,
    save_alm_test_plan_case_snapshots,
    save_alm_test_plan_detail_page,
)
from .alm_test_plan_case_step_db import save_alm_test_plan_case_steps  # noqa: F401
from .alm_task_db_schema import (
    ALM_TASK_DB_FILE,
    ALM_TASK_DB_SCHEMA_VERSION,
    SNAPSHOT_STRUCTURED_COLUMN_DEFS,
    SNAPSHOT_STRUCTURED_FIELD_KEYS,
)
from .alm_task_db_schema import get_alm_task_db_path
from .alm_task_db_sql import _latest_snapshot_row_clause

__all__ = [
    "ALM_TASK_DB_FILE",
    "ALM_TASK_DB_SCHEMA_VERSION",
    "SNAPSHOT_STRUCTURED_COLUMN_DEFS",
    "SNAPSHOT_STRUCTURED_FIELD_KEYS",
    "SNAPSHOT_COVERAGE_OPTIONAL_KEYS",
    "_latest_snapshot_row_clause",
    "get_alm_task_db_path",
    "load_defect_creator_member_cards",
    "load_work_item_assignee_member_cards",
    "load_member_card_count_bundle",
    "load_alm_work_item_table_rows",
    "load_alm_defect_table_rows",
    "load_defect_project_options",
    "load_defect_sprint_options",
    "summarize_snapshot_field_coverage",
    "save_alm_task_snapshots",
    "save_alm_defect_snapshots",
    "save_alm_test_case_snapshots",
    "load_alm_test_case_table_rows",
    "load_test_case_assignee_member_cards",
    "save_alm_test_plan_snapshots",
    "save_alm_test_plan_case_snapshots",
    "save_alm_test_plan_detail_page",
    "apply_alm_test_plan_case_detail_snapshot",
    "save_alm_test_plan_case_steps",
    "load_alm_test_plan_table_rows",
    "load_alm_test_plan_case_table_rows",
    "load_test_plan_member_cards",
    "load_test_plan_executor_member_cards",
    "snapshot_select_columns_for_ai",
    "describe_snapshot_schema_for_ai",
    "count_latest_snapshots",
    "fetch_latest_snapshots",
    "build_work_item_snapshot_query",
    "build_defect_snapshot_query",
    "search_snapshots_by_keyword",
]
