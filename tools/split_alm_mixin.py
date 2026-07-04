"""One-off splitter: main_window_alm_mixin.py -> main_window_alm/*.py"""
from __future__ import annotations

import ast
import pathlib
import textwrap

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "main_window_alm_mixin.py"
OUT_DIR = ROOT / "main_window_alm"

# Method -> mixin module (class name suffix)
METHOD_GROUPS: dict[str, list[str]] = {
    "connection": [
        "_create_alm_status_activity_dot",
        "_alm_has_inflight_requests",
        "_touch_alm_connection_ui",
        "_maybe_probe_alm_connection",
        "_on_alm_session_watch_tick",
        "_handle_alm_icon_clicked",
        "_is_alm_session_locally_valid",
        "_set_alm_status_label_visible",
        "_paint_alm_status_label",
        "_set_alm_online_status",
        "_sync_alm_auth_status_label",
        "_format_alm_duration_since_mono",
        "_format_alm_elapsed_seconds",
        "_parse_alm_request_time",
        "_format_alm_activity_age",
        "_format_alm_duration_until",
        "_record_alm_http_activity",
        "_alm_inflight_request_summary",
        "_build_alm_connection_tooltip",
        "_refresh_alm_status_tooltip",
    ],
    "perf": [
        "_init_alm_perf_helpers",
        "_schedule_apply_alm_table_column_widths",
        "_invalidate_alm_table_render_signature",
        "_member_cards_roster_signature",
        "_member_cards_detail_signature",
        "_member_cards_signature",
        "_alm_filtered_rows_signature",
    ],
    "data": [
        "_row_status_category",
        "_alm_rows_after_panel_filters",
        "_work_item_rows_for_member_cards",
        "_alm_list_uses_database",
        "_alm_defect_list_uses_database",
        "_alm_work_item_list_uses_database",
        "_defect_panel_owner_scope_for_db",
        "_focused_member_owner_scope_for_db",
        "_defect_owner_scope_for_db",
        "_defect_tab_db_filter_kwargs",
        "_work_item_panel_assign_scope_for_db",
        "_focused_member_assign_scope_for_db",
        "_work_item_assign_scope_for_db",
        "_work_item_tab_db_filter_kwargs",
        "_work_item_member_counts_signature",
        "_defect_member_cards_signature",
        "_invalidate_alm_member_count_caches",
        "_task_count_by_member_from_db",
        "_work_item_task_count_for_member_from_db",
        "_refresh_work_item_table_from_database",
        "_apply_work_item_list_display",
        "_store_alm_api_task_rows",
        "_apply_test_plan_list_display",
        "_store_alm_api_test_plan_rows",
        "_extract_alm_test_plan_rows",
        "_alm_post_url_for_tab",
        "_refresh_defect_table_from_database",
        "_apply_defect_list_display",
        "_store_alm_api_defect_rows",
        "_build_member_roster_from_rows",
        "_merge_member_roster_from_rows",
        "_member_records_from_work_item_rows",
        "_member_records_from_table_rows",
        "_work_item_count_for_member",
    ],
    "members": [
        "_member_card_title",
        "_member_card_tooltip",
        "_member_record_from_assign_name",
        "_canonical_member_id_in_merged",
        "_merge_member_card_record",
        "_merged_member_records_for_cards",
        "_member_records_for_cards",
        "_member_card_subtitle",
        "_member_task_count",
        "_member_card_focus_tokens",
        "_member_card_is_focused",
        "_row_matches_focused_member",
        "_clear_alm_member_focus",
        "_apply_alm_active_tab_list_display",
        "_on_alm_member_card_clicked",
        "_update_alm_member_focus_controls",
        "_validate_alm_member_focus",
        "_build_alm_member_card",
        "_apply_alm_member_card_appearance",
        "_update_alm_member_cards_in_place",
        "_rebuild_alm_left_member_cards",
        "_sync_alm_left_member_cards",
    ],
    "ui": [
        "_build_alm_left_panel",
        "_build_left_panel",
        "_build_header",
        "_refresh_app_page_header_window_controls",
        "_build_mqtt_page",
        "_alm_tab_button_text",
        "_update_alm_work_items_tab_count",
        "_update_alm_defects_tab_count",
        "_update_alm_test_plans_tab_count",
        "_build_alm_defects_page",
        "_build_alm_test_plan_page",
        "_build_alm_tab_placeholder",
        "_apply_alm_page_theme",
        "_apply_http_workspace_theme",
        "_refresh_alm_member_cards_theme",
        "_build_http_page",
        "_section_label",
        "_preview_table",
    ],
    "table": [
        "_alm_table_for_tab",
        "_alm_pagination",
        "_alm_rows_for_tab",
        "_set_alm_rows_for_tab",
        "_view_column_for_key",
        "_bounded_table_column_width",
        "_apply_alm_table_column_widths",
        "_install_alm_table_column_width_persistence",
        "_install_alm_table_pagination_trigger",
        "_on_alm_table_scroll_value_changed",
        "_run_debounced_alm_next_page_request",
        "_start_alm_next_page_request",
        "_on_alm_table_section_resized",
        "_set_alm_table_column_widths",
        "_persist_alm_table_column_widths",
        "_apply_alm_table_filters",
        "_append_alm_table_rows",
    ],
    "filter": [
        "_alm_status_tab_key",
        "_alm_statuses_for_tab",
        "_capture_alm_statuses_from_panel",
        "_apply_alm_filter_panel_status_for_tab",
        "_switch_alm_tab",
        "_has_alm_credentials",
        "_show_login_dialog",
        "_show_authorization_dialog",
        "_toggle_alm_filter_panel",
        "_restore_alm_filter_state",
        "_persist_alm_filter_state",
        "_flush_alm_filter_state",
        "_on_alm_filters_changed",
        "_member_match_tokens",
        "_assign_matches_members",
        "_set_alm_task_rows",
        "_append_alm_task_rows",
        "_alm_task_row_identity",
        "_selected_member_uuids",
        "_build_alm_task_request_payload",
        "_alm_query_key_for_payload",
    ],
    "sync": [
        "_install_alm_sync_progress_in_header",
        "_hide_alm_full_sync_progress",
        "_alm_full_sync_accumulated_rows",
        "_alm_full_sync_total_for_tab",
        "_compute_alm_full_sync_progress_ratio",
        "_update_alm_full_sync_progress",
        "_on_alm_sync_clicked",
        "_start_alm_full_sync",
        "_begin_alm_full_sync_tab",
        "_start_alm_full_sync_page",
        "_schedule_alm_full_sync_ui_refresh",
        "_flush_alm_full_sync_ui",
        "_apply_alm_full_sync_table_rows",
        "_apply_alm_full_sync_tab_display",
        "_continue_alm_full_sync_after_page",
        "_on_alm_full_sync_page_saved",
        "_advance_alm_full_sync_to_next_tab",
        "_finish_alm_full_sync",
        "_abort_alm_full_sync",
    ],
    "refresh": [
        "_set_alm_list_fetch_busy",
        "_poll_alm_tasks",
        "_stop_alm_refresh_batch",
        "_alm_sidebar_blocks_list_fetch",
        "_finish_alm_tab_refresh_without_network",
        "_complete_alm_list_request_cycle",
        "_dispatch_next_alm_refresh_batch_item",
        "_start_alm_refresh_batch",
        "_refresh_all_alm_items_from_filter",
        "_reset_alm_pagination_state",
        "_refresh_alm_tasks_from_filter",
        "_refresh_alm_defects_from_filter",
        "_refresh_alm_test_plans_from_filter",
        "_refresh_alm_items_from_filter",
        "_persist_and_fetch_alm_filters",
        "_restore_alm_button",
    ],
    "request": [
        "_start_alm_member_search",
        "_remove_alm_member_search_task",
        "_on_alm_member_search_finished",
        "_on_alm_member_search_error",
        "_extract_alm_member_search_rows",
        "_prompt_alm_login_and_refresh",
        "_show_http_request_log_popup",
        "_start_alm_stamps_request",
        "_remove_alm_stamps_task",
        "_on_alm_stamps_finished",
        "_extract_alm_user_groups",
        "_extract_alm_project_names_by_uuid",
        "_on_alm_stamps_error",
        "_start_alm_request",
        "_remove_alm_task",
        "_iter_alm_login_buttons",
        "_set_alm_login_loading",
        "_sync_alm_login_button_state",
        "_start_alm_browser_auth",
        "_on_alm_browser_auth_finished",
        "_on_alm_browser_auth_error",
        "_remove_alm_auth_task",
        "_get_authorization_expiry",
        "_enqueue_alm_token_refresh",
        "_start_alm_token_refresh",
        "_dispatch_alm_token_refresh_callbacks",
        "_on_alm_token_refresh_finished",
        "_on_alm_token_refresh_error",
        "_remove_alm_token_refresh_task",
        "_maybe_refresh_access_token_before_request",
        "_fallback_alm_browser_auth",
        "_refresh_alm_auth_or_prompt",
        "_is_alm_auth_failure",
        "_with_auth_failure_hint",
        "_extract_alm_task_rows",
        "_persist_alm_defect_snapshots",
        "_persist_alm_work_item_snapshots",
        "_enqueue_alm_snapshot_persist",
        "_on_alm_snapshot_persist_finished",
        "_on_alm_snapshot_persist_error",
        "_remove_alm_snapshot_task",
        "_enqueue_alm_db_table_load",
        "_on_alm_db_table_load_finished",
        "_on_alm_db_table_load_error",
        "_remove_alm_db_load_task",
        "_extract_alm_tasks",
        "_extract_alm_api_total_count",
        "_extract_page_info_total_count",
        "_extract_alm_page_info",
        "_page_info_has_next",
        "_update_alm_pagination_from_result",
        "_update_alm_task_table",
        "_apply_alm_task_result",
        "_on_alm_request_finished",
        "_on_alm_request_error",
    ],
}

CLASS_ATTRS = """\
    _ALM_COLUMN_WIDTH_SAMPLE_ROW_LIMIT = 60
    _ALM_CONNECTION_PROBE_STALE_SEC = 90
    _ALM_FULL_SYNC_PAGE_GAP_MS = 120
    _ALM_FULL_SYNC_UI_DEBOUNCE_MS = 450

    _ALM_DEFAULT_WIDTH_BOUNDS: dict[str, tuple[int, int]] = {
        COLUMN_KEY_PRIMARY: (180, 360),
        COLUMN_KEY_NUMBER: (72, 110),
        COLUMN_KEY_PROJECT: (150, 300),
        COLUMN_KEY_SPRINT: (110, 220),
        COLUMN_KEY_PRIORITY: (72, 72),
        COLUMN_KEY_STATUS: (78, 78),
        COLUMN_KEY_CREATED: (128, 150),
        COLUMN_KEY_CREATOR: (104, 170),
        COLUMN_KEY_ASSIGNEE: (104, 170),
        COLUMN_KEY_PARENT: (88, 140),
        COLUMN_KEY_SUB_TASKS: (64, 90),
        COLUMN_KEY_MANHOUR: (110, 200),
        COLUMN_KEY_DEADLINE: (128, 150),
    }
"""

MIXIN_ORDER = [
    "request",
    "refresh",
    "sync",
    "filter",
    "table",
    "ui",
    "members",
    "data",
    "perf",
    "connection",
]

MIXIN_HEADER = """\
from __future__ import annotations

from main_window_alm.mixin_imports import *  # noqa: F403


"""


def main() -> None:
    source_text = SOURCE.read_text(encoding="utf-8")
    lines = source_text.splitlines(keepends=True)
    tree = ast.parse(source_text)

    class_node = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AlmPageMixin"
    )
    methods_by_name = {
        n.name: n for n in class_node.body if isinstance(n, ast.FunctionDef)
    }

    assigned: set[str] = set()
    for names in METHOD_GROUPS.values():
        assigned.update(names)

    missing = set(methods_by_name) - assigned
    extra = assigned - set(methods_by_name)
    if missing:
        raise SystemExit(f"Unassigned methods: {sorted(missing)}")
    if extra:
        raise SystemExit(f"Unknown methods in groups: {sorted(extra)}")

    OUT_DIR.mkdir(exist_ok=True)

    for group, names in METHOD_GROUPS.items():
        class_name = f"Alm{group.title()}Mixin"
        body_parts: list[str] = []
        for name in names:
            node = methods_by_name[name]
            body_parts.append("".join(lines[node.lineno - 1 : node.end_lineno]))

        attrs = ""
        if group == "table":
            attrs = "\n" + CLASS_ATTRS + "\n"
        elif group == "connection":
            attrs = ""

        module = (
            MIXIN_HEADER
            + f"\n\nclass {class_name}:\n"
            + '    """ALM mixin: '
            + group
            + '"""\n'
            + attrs
            + "".join(body_parts)
        )
        out_path = OUT_DIR / f"{group}_mixin.py"
        out_path.write_text(module, encoding="utf-8")
        print(f"wrote {out_path.name} ({len(names)} methods)")

    # Compose AlmPageMixin
    imports = textwrap.dedent(
        """\
        from __future__ import annotations

        from main_window_alm.connection_mixin import AlmConnectionMixin
        from main_window_alm.data_mixin import AlmDataMixin
        from main_window_alm.filter_mixin import AlmFilterMixin
        from main_window_alm.members_mixin import AlmMembersMixin
        from main_window_alm.perf_mixin import AlmPerfMixin
        from main_window_alm.refresh_mixin import AlmRefreshMixin
        from main_window_alm.request_mixin import AlmRequestMixin
        from main_window_alm.sync_mixin import AlmSyncMixin
        from main_window_alm.table_mixin import AlmTableMixin
        from main_window_alm.ui_mixin import AlmUiMixin


        class AlmPageMixin(
            AlmRequestMixin,
            AlmRefreshMixin,
            AlmSyncMixin,
            AlmFilterMixin,
            AlmTableMixin,
            AlmUiMixin,
            AlmMembersMixin,
            AlmDataMixin,
            AlmPerfMixin,
            AlmConnectionMixin,
        ):
            \"\"\"ALM 工作区：组合各职责 mixin，保持与 MainWindow 的单一接入点。\"\"\"


        __all__ = ["AlmPageMixin"]
        """
    )

    init_path = OUT_DIR / "__init__.py"
    init_path.write_text(imports, encoding="utf-8")

    shim = (
        '"""Backward-compatible import path for AlmPageMixin."""\n'
        "from main_window_alm import AlmPageMixin\n\n"
        "__all__ = [\"AlmPageMixin\"]\n"
    )
    (ROOT / "main_window_alm_mixin.py").write_text(shim, encoding="utf-8")
    print("wrote main_window_alm/__init__.py and main_window_alm_mixin.py shim")


if __name__ == "__main__":
    main()
