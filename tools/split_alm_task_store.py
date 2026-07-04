"""Split components/http/alm_task_store.py by responsibility."""
from __future__ import annotations

import ast
import pathlib
import textwrap

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "components" / "http" / "alm_task_store.py"
OUT_DIR = ROOT / "components" / "http"

# Module-level assignments before first function (constants).
MODULE_CONST_END = 81  # line after SNAPSHOT_STRUCTURED_FIELD_KEYS tuple

FUNCTION_GROUPS: dict[str, list[str]] = {
    "alm_task_db_schema": [
        "_ensure_work_item_snapshots_table",
        "_ensure_defect_snapshots_table",
        "_table_exists",
        "_snapshot_table_uses_content_hash_unique",
        "_migrate_snapshot_table_to_uuid_upsert",
        "_run_schema_migrations",
        "_connect",
        "_ensure_columns",
        "_ensure_column",
    ],
    "alm_task_db_sql": [
        "get_alm_task_db_path",
        "_member_record_from_owner_fields",
        "_normalize_create_time_to_ms",
        "_create_time_raw_for_task",
        "_create_time_ms_sql_expr",
        "_date_bound_ms",
        "_latest_snapshot_row_clause",
        "_defect_snapshot_filter_clause",
        "_member_record_from_assign_fields",
        "_work_item_snapshot_filter_clause",
        "_priority_colors_from_task",
    ],
    "alm_task_db_load": [
        "load_defect_creator_member_cards",
        "load_work_item_assignee_member_cards",
        "load_alm_work_item_table_rows",
        "load_alm_defect_table_rows",
    ],
    "alm_task_db_save": [
        "_canonical_json",
        "_content_hash",
        "_status_name",
        "_assign_name",
        "_task_structured_values",
        "_defect_structured_values",
        "_backfill_structured_fields",
        "_snapshot_row_field_map",
        "_upsert_snapshot_row",
        "_load_existing_content_hashes",
        "summarize_snapshot_field_coverage",
        "_save_snapshot_tasks",
        "save_alm_task_snapshots",
        "save_alm_defect_snapshots",
    ],
    "alm_task_db_ai": [
        "_table_column_names",
        "snapshot_select_columns_for_ai",
        "describe_snapshot_schema_for_ai",
        "_append_snapshot_keyword_filter",
        "_append_snapshot_name_filters",
        "count_latest_snapshots",
        "fetch_latest_snapshots",
        "build_work_item_snapshot_query",
        "build_defect_snapshot_query",
        "search_snapshots_by_keyword",
    ],
}

SHARED_HEADER = textwrap.dedent(
    '''\
    from __future__ import annotations

    import hashlib
    import json
    import os
    import re
    import sqlite3
    from datetime import datetime, time
    from typing import Any

    from .alm_filter_store import (
        MEMBER_KIND_KEY,
        MEMBER_KIND_MEMBER,
        STATUS_CATEGORY_ORDER,
        member_record_identity,
        normalize_member_record,
    )
    from .alm_response_parse import (
        build_alm_task_row_tail_from_snapshot,
        extract_task_snapshot_fields,
        pack_alm_task_row,
        task_priority_visual,
        task_sprint_fields,
    )
    from .alm_ui_constants import AlmTaskRow
    from utils.path_manager import global_path_manager


    '''
)

EXTRA_IMPORTS: dict[str, str] = {
    "alm_task_db_schema": "",
    "alm_task_db_sql": "from .alm_task_db_schema import _connect\n\n",
    "alm_task_db_load": (
        "from .alm_task_db_schema import _connect\n"
        "from .alm_task_db_sql import (\n"
        "    _create_time_ms_sql_expr,\n"
        "    _date_bound_ms,\n"
        "    _defect_snapshot_filter_clause,\n"
        "    _latest_snapshot_row_clause,\n"
        "    _member_record_from_assign_fields,\n"
        "    _member_record_from_owner_fields,\n"
        "    _priority_colors_from_task,\n"
        "    _work_item_snapshot_filter_clause,\n"
        "    get_alm_task_db_path,\n"
        ")\n\n"
    ),
    "alm_task_db_save": (
        "from .alm_task_db_schema import (\n"
        "    SNAPSHOT_STRUCTURED_COLUMN_DEFS,\n"
        "    SNAPSHOT_STRUCTURED_FIELD_KEYS,\n"
        "    _connect,\n"
        "    _ensure_defect_snapshots_table,\n"
        "    _ensure_work_item_snapshots_table,\n"
        ")\n"
        "from .alm_task_db_sql import get_alm_task_db_path\n\n"
    ),
    "alm_task_db_ai": (
        "from .alm_task_db_schema import _connect\n"
        "from .alm_task_db_sql import _latest_snapshot_row_clause, get_alm_task_db_path\n\n"
    ),
}

PUBLIC_BY_MODULE: dict[str, list[str]] = {
    "alm_task_db_sql": ["get_alm_task_db_path"],
    "alm_task_db_load": [
        "load_defect_creator_member_cards",
        "load_work_item_assignee_member_cards",
        "load_alm_work_item_table_rows",
        "load_alm_defect_table_rows",
    ],
    "alm_task_db_save": [
        "summarize_snapshot_field_coverage",
        "save_alm_task_snapshots",
        "save_alm_defect_snapshots",
    ],
    "alm_task_db_ai": [
        "snapshot_select_columns_for_ai",
        "describe_snapshot_schema_for_ai",
        "count_latest_snapshots",
        "fetch_latest_snapshots",
        "build_work_item_snapshot_query",
        "build_defect_snapshot_query",
        "search_snapshots_by_keyword",
    ],
}

# Constants block copied from source (lines 29-81)
CONST_BLOCK = """\
ALM_TASK_DB_FILE = "alm_tasks.db"
ALM_TASK_DB_SCHEMA_VERSION = 2

# 与 extract_task_snapshot_fields 键名一致；通过 ALTER 增量迁移，raw_json 仍保留完整响应。
SNAPSHOT_STRUCTURED_COLUMN_DEFS: dict[str, str] = {
    "assign_uuid": "TEXT",
    "assign_key": "TEXT",
    "assign_name": "TEXT",
    "task_name": "TEXT",
    "create_time_raw": "TEXT",
    "deadline": "TEXT",
    "server_update_stamp": "TEXT",
    "task_number": "TEXT",
    "status_uuid": "TEXT",
    "status_name": "TEXT",
    "status_category": "TEXT",
    "project_uuid": "TEXT",
    "project_name": "TEXT",
    "project_key": "TEXT",
    "owner_uuid": "TEXT",
    "owner_key": "TEXT",
    "owner_name": "TEXT",
    "priority_uuid": "TEXT",
    "priority_value": "TEXT",
    "priority_bg_color": "TEXT",
    "priority_color": "TEXT",
    "priority_position": "TEXT",
    "sprint_uuid": "TEXT",
    "sprint_name": "TEXT",
    "sprint_key": "TEXT",
    "issue_type_uuid": "TEXT",
    "issue_type_scope_uuid": "TEXT",
    "issue_type_manhour_mode": "TEXT",
    "sub_issue_type_uuid": "TEXT",
    "sub_issue_type_manhour_mode": "TEXT",
    "parent_uuid": "TEXT",
    "path": "TEXT",
    "position": "TEXT",
    "estimated_hours": "TEXT",
    "remaining_manhour": "TEXT",
    "total_estimated_hours": "TEXT",
    "total_manhour": "TEXT",
    "total_remaining_hours": "TEXT",
    "sub_task_count": "TEXT",
    "sub_task_done_count": "TEXT",
    "important_fields_json": "TEXT",
}

SNAPSHOT_STRUCTURED_FIELD_KEYS: tuple[str, ...] = tuple(
    key
    for key in SNAPSHOT_STRUCTURED_COLUMN_DEFS
    if key not in {"assign_name", "task_name", "create_time_raw", "status_name"}
)


"""


def main() -> None:
    source_text = SOURCE.read_text(encoding="utf-8")
    lines = source_text.splitlines(keepends=True)
    tree = ast.parse(source_text)

    funcs_by_name: dict[str, ast.FunctionDef] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            funcs_by_name[node.name] = node

    assigned: set[str] = set()
    for names in FUNCTION_GROUPS.values():
        assigned.update(names)

    missing = set(funcs_by_name) - assigned
    extra = assigned - set(funcs_by_name)
    if missing:
        raise SystemExit(f"Unassigned functions: {sorted(missing)}")
    if extra:
        raise SystemExit(f"Unknown functions: {sorted(extra)}")

    for group, names in FUNCTION_GROUPS.items():
        body_parts: list[str] = []
        for name in names:
            node = funcs_by_name[name]
            body_parts.append("".join(lines[node.lineno - 1 : node.end_lineno]))

        consts = CONST_BLOCK if group in {"alm_task_db_schema", "alm_task_db_sql"} else ""
        if group == "alm_task_db_schema":
            consts = CONST_BLOCK

        module = SHARED_HEADER + consts + EXTRA_IMPORTS.get(group, "") + "\n".join(body_parts)
        out_path = OUT_DIR / f"{group}.py"
        out_path.write_text(module, encoding="utf-8")
        print(f"wrote {out_path.name} ({len(names)} functions)")

    public_exports = [
        "ALM_TASK_DB_FILE",
        "ALM_TASK_DB_SCHEMA_VERSION",
        "SNAPSHOT_STRUCTURED_COLUMN_DEFS",
        "SNAPSHOT_STRUCTURED_FIELD_KEYS",
        "get_alm_task_db_path",
        "load_defect_creator_member_cards",
        "load_work_item_assignee_member_cards",
        "load_alm_work_item_table_rows",
        "load_alm_defect_table_rows",
        "summarize_snapshot_field_coverage",
        "save_alm_task_snapshots",
        "save_alm_defect_snapshots",
        "snapshot_select_columns_for_ai",
        "describe_snapshot_schema_for_ai",
        "count_latest_snapshots",
        "fetch_latest_snapshots",
        "build_work_item_snapshot_query",
        "build_defect_snapshot_query",
        "search_snapshots_by_keyword",
    ]

    shim_lines = [
        '"""ALM 任务本地库：按 schema / SQL / 读取 / 写入 / AI 查询拆分，本模块保持对外 API 不变。"""',
        "from __future__ import annotations",
        "",
        "from .alm_task_db_ai import *  # noqa: F403",
        "from .alm_task_db_load import *  # noqa: F403",
        "from .alm_task_db_save import *  # noqa: F403",
        "from .alm_task_db_schema import (",
        "    ALM_TASK_DB_FILE,",
        "    ALM_TASK_DB_SCHEMA_VERSION,",
        "    SNAPSHOT_STRUCTURED_COLUMN_DEFS,",
        "    SNAPSHOT_STRUCTURED_FIELD_KEYS,",
        ")",
        "from .alm_task_db_sql import get_alm_task_db_path",
        "",
        f"__all__ = {public_exports!r}",
        "",
    ]
    SOURCE.write_text("\n".join(shim_lines), encoding="utf-8")
    print("wrote alm_task_store.py (shim)")


if __name__ == "__main__":
    main()
