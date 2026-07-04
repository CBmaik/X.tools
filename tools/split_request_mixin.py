"""Split main_window_alm/request_mixin.py into focused mixins."""
from __future__ import annotations

import ast
import pathlib
import textwrap

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "main_window_alm" / "request_mixin.py"
OUT_DIR = ROOT / "main_window_alm"

METHOD_GROUPS: dict[str, list[str]] = {
    "member_search": [
        "_start_alm_member_search",
        "_remove_alm_member_search_task",
        "_on_alm_member_search_finished",
        "_on_alm_member_search_error",
        "_extract_alm_member_search_rows",
    ],
    "auth": [
        "_prompt_alm_login_and_refresh",
        "_show_http_request_log_popup",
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
    ],
    "stamps": [
        "_start_alm_stamps_request",
        "_remove_alm_stamps_task",
        "_on_alm_stamps_finished",
        "_extract_alm_user_groups",
        "_extract_alm_project_names_by_uuid",
        "_on_alm_stamps_error",
    ],
    "persist": [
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
    ],
    "result": [
        "_extract_alm_task_rows",
        "_extract_alm_tasks",
        "_extract_alm_api_total_count",
        "_extract_page_info_total_count",
        "_extract_alm_page_info",
        "_page_info_has_next",
        "_update_alm_pagination_from_result",
        "_update_alm_task_table",
        "_apply_alm_task_result",
    ],
    "request_core": [
        "_start_alm_request",
        "_remove_alm_task",
        "_on_alm_request_finished",
        "_on_alm_request_error",
    ],
}

MIXIN_HEADER = """\
from __future__ import annotations

from main_window_alm.mixin_imports import *  # noqa: F403


"""


def main() -> None:
    source_text = SOURCE.read_text(encoding="utf-8")
    lines = source_text.splitlines(keepends=True)
    tree = ast.parse(source_text)

    class_node = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AlmRequestMixin"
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

    for group, names in METHOD_GROUPS.items():
        class_name = f"Alm{''.join(part.title() for part in group.split('_'))}Mixin"
        body_parts: list[str] = []
        for name in names:
            node = methods_by_name[name]
            body_parts.append("".join(lines[node.lineno - 1 : node.end_lineno]))

        module = (
            MIXIN_HEADER
            + f"\n\nclass {class_name}:\n"
            + '    """ALM mixin: '
            + group.replace("_", " ")
            + '"""\n'
            + "".join(body_parts)
        )
        out_path = OUT_DIR / f"{group}_mixin.py"
        out_path.write_text(module, encoding="utf-8")
        print(f"wrote {out_path.name} ({len(names)} methods)")

    compose = textwrap.dedent(
        """\
        from __future__ import annotations

        from main_window_alm.auth_mixin import AlmAuthMixin
        from main_window_alm.member_search_mixin import AlmMemberSearchMixin
        from main_window_alm.persist_mixin import AlmPersistMixin
        from main_window_alm.request_core_mixin import AlmRequestCoreMixin
        from main_window_alm.result_mixin import AlmResultMixin
        from main_window_alm.stamps_mixin import AlmStampsMixin


        class AlmRequestMixin(
            AlmRequestCoreMixin,
            AlmAuthMixin,
            AlmMemberSearchMixin,
            AlmStampsMixin,
            AlmPersistMixin,
            AlmResultMixin,
        ):
            \"\"\"ALM HTTP 请求：组合认证、检索、基础数据、持久化与结果处理。\"\"\"


        __all__ = ["AlmRequestMixin"]
        """
    )
    (OUT_DIR / "request_mixin.py").write_text(compose, encoding="utf-8")
    print("wrote request_mixin.py (composer)")


if __name__ == "__main__":
    main()
