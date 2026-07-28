"""托盘后台定时轮询：不依赖主线程 Qt 事件泵，在线程池/守护线程中直接发起 HTTP 并写库。"""
from __future__ import annotations

import json
import time
from typing import Any, Callable

from components.alm.http.alm_filter_store import (
    FILTER_CREATED_DATES_BY_TAB_KEY,
    FILTER_STATUSES_BY_TAB_KEY,
    MEMBER_KIND_KEY,
    MEMBER_KIND_USER_GROUP,
    MEMBER_UUID_KEY,
    STATUS_TAB_DEFECTS,
    STATUS_TAB_TEST_CASES,
    STATUS_TAB_TEST_PLANS,
    STATUS_TAB_WORK_ITEMS,
    created_date_range_for_tab,
    default_status_categories_for_tab,
    load_alm_filter_state,
    normalize_statuses_by_tab,
)
from components.alm.http.alm_request_worker import (
    ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS,
    ALM_POST_URL,
    ALM_TEST_CASE_POST_URL,
    ALM_TEST_PLAN_POST_URL,
    build_alm_defect_request_body,
    build_alm_task_request_body,
    build_alm_test_case_request_body,
    build_alm_test_plan_request_body,
)
from components.alm.http.alm_sync_http import execute_alm_post, is_auth_failure_result
from components.alm.http.alm_response_parse import (
    collect_alm_response_tasks,
    collect_alm_test_case_records,
    collect_alm_test_plan_tasks,
)
from components.alm.http.alm_session_store import get_access_expires_at, load_alm_session
from components.alm.http.alm_token_refresh import (
    has_alm_refresh_token,
    is_access_token_expiring_soon,
    refresh_alm_tokens_sync,
)
from components.alm.http.alm_task_db_save import save_alm_defect_snapshots, save_alm_task_snapshots
from components.alm.http.alm_test_case_db import save_alm_test_case_snapshots
from components.alm.http.alm_test_plan_db import save_alm_test_plan_snapshots
from components.alm.http.alm_test_plan_cascade_sync import (
    merge_test_plan_cascade_queue,
    run_test_plan_cascade_batches,
)
from components.alm.http.alm_ui_constants import (
    ALM_TAB_DEFECTS,
    ALM_TAB_LABELS,
    ALM_TAB_TEST_CASE,
    ALM_TAB_TEST_PLAN,
    ALM_TAB_WORK_ITEMS,
)
from components.alm.support.alm_logger import global_logger, log_preview_text

_TAB_STATUS_KEYS = {
    ALM_TAB_WORK_ITEMS: STATUS_TAB_WORK_ITEMS,
    ALM_TAB_DEFECTS: STATUS_TAB_DEFECTS,
    ALM_TAB_TEST_PLAN: STATUS_TAB_TEST_PLANS,
    ALM_TAB_TEST_CASE: STATUS_TAB_TEST_CASES,
}


def _assign_uuids_from_filter_state(state: dict[str, Any]) -> list[str]:
    uuids: list[str] = []
    seen: set[str] = set()
    raw_members = state.get("members", [])
    if not isinstance(raw_members, list):
        return uuids
    for item in raw_members:
        if not isinstance(item, dict):
            continue
        uuid = str(item.get(MEMBER_UUID_KEY, "")).strip()
        if not uuid or uuid in seen:
            continue
        seen.add(uuid)
        kind = str(item.get(MEMBER_KIND_KEY, "")).strip()
        if kind == MEMBER_KIND_USER_GROUP:
            uuids.append(f"$*userGroup:{uuid}")
        else:
            uuids.append(uuid)
    return uuids


def _log_poll_request(
    tab_index: int,
    url: str,
    payload: dict[str, Any],
    *,
    session: dict[str, Any],
) -> None:
    variables = payload.get("variables", {})
    filter_group = variables.get("filterGroup", [])
    filter_entry = filter_group[0] if isinstance(filter_group, list) and filter_group else {}
    label = ALM_TAB_LABELS[tab_index] if 0 <= tab_index < len(ALM_TAB_LABELS) else "列表"
    if tab_index == ALM_TAB_DEFECTS:
        global_logger.info(
            "[ALM] POST %s tab=%s statusCategory_in=%s owner_in=%s",
            url,
            label,
            filter_entry.get("statusCategory_in", []) if isinstance(filter_entry, dict) else [],
            filter_entry.get("owner_in", []) if isinstance(filter_entry, dict) else [],
        )
    elif tab_index == ALM_TAB_TEST_PLAN:
        global_logger.info(
            "[ALM] POST %s tab=%s assigns_in=%s status_in=%s date_range=%s",
            url,
            label,
            filter_entry.get("assigns_in", []) if isinstance(filter_entry, dict) else [],
            filter_entry.get("status_in", []) if isinstance(filter_entry, dict) else [],
            filter_entry.get("_X5cdKi4y_range", {}) if isinstance(filter_entry, dict) else {},
        )
    elif tab_index == ALM_TAB_TEST_CASE:
        test_filters = variables.get("testCaseFilter", [])
        entry = test_filters[0] if isinstance(test_filters, list) and test_filters else {}
        global_logger.info(
            "[ALM] POST %s tab=%s testcaseLibrary_in=%s assign_in=%s date_range=%s",
            url,
            label,
            entry.get("testcaseLibrary_in", []) if isinstance(entry, dict) else [],
            entry.get("assign_in", []) if isinstance(entry, dict) else [],
            entry.get("createTime_range", {}) if isinstance(entry, dict) else {},
        )
    else:
        global_logger.info(
            "[ALM] POST %s tab=%s statusCategory_in=%s assign_in=%s",
            url,
            label,
            filter_entry.get("statusCategory_in", []) if isinstance(filter_entry, dict) else [],
            filter_entry.get("assign_in", []) if isinstance(filter_entry, dict) else [],
        )
    global_logger.debug("[ALM] request_body=%s", json.dumps(payload, ensure_ascii=False, indent=2))
    if str(session.get("cookie", "") or "").strip():
        global_logger.debug("[ALM] cookie=present")
    elif str(session.get("authorization", "") or "").strip():
        global_logger.debug("[ALM] authorization=present")


def _session_has_credentials(session: dict[str, Any]) -> bool:
    return bool(
        str(session.get("cookie", "") or "").strip()
        or str(session.get("authorization", "") or "").strip()
    )


def _session_needs_token_refresh(session: dict[str, Any]) -> bool:
    if not has_alm_refresh_token(session):
        return False
    if is_access_token_expiring_soon(session):
        return True
    expires_at = get_access_expires_at(session)
    return expires_at is not None and expires_at <= int(time.time())


def _ensure_fresh_session_for_tray_poll() -> tuple[dict[str, Any], bool]:
    """托盘轮询前同步刷新 OAuth（不依赖主线程槽）。返回 (session, auth_refreshed)。"""
    session = load_alm_session()
    if not _session_has_credentials(session):
        return session, False
    if not _session_needs_token_refresh(session):
        return session, False

    global_logger.info("[ALM] oauth token refresh start: tray-poll")
    outcome = refresh_alm_tokens_sync(reason="tray-poll")
    if outcome.get("ok"):
        global_logger.info(
            "[ALM] oauth token refresh finished reason=tray-poll refresh_token=%s",
            outcome.get("refresh_token", ""),
        )
        return load_alm_session(), True

    global_logger.warning(
        "[ALM] oauth token refresh failed reason=tray-poll error=%s",
        outcome.get("error", ""),
    )
    return session, False


def _persist_tab_result(tab_index: int, result: dict[str, str], session: dict[str, Any]) -> bool:
    if str(result.get("status", "")) != "200":
        return False
    if tab_index == ALM_TAB_WORK_ITEMS:
        tasks = collect_alm_response_tasks(result)
        if tasks:
            save_alm_task_snapshots(tasks)
            return True
        return False
    if tab_index == ALM_TAB_DEFECTS:
        tasks = collect_alm_response_tasks(result)
        if tasks:
            save_alm_defect_snapshots(tasks)
            return True
        return False
    if tab_index == ALM_TAB_TEST_PLAN:
        plans = collect_alm_test_plan_tasks(result)
        if plans:
            stats = save_alm_test_plan_snapshots(plans)
            case_sync = stats.get("case_list_sync_plan_uuids")
            if not isinstance(case_sync, list):
                changed = stats.get("changed_plan_uuids") if isinstance(stats, dict) else []
                from components.alm.http.alm_test_plan_db import filter_plans_needing_case_list_sync

                case_sync = filter_plans_needing_case_list_sync(
                    [str(value).strip() for value in (changed or []) if str(value).strip()]
                )
            if isinstance(case_sync, list) and case_sync:
                batch = merge_test_plan_cascade_queue(case_sync)
                if batch:
                    run_test_plan_cascade_batches(batch, session, source="tray-poll")
            return True
        return False
    if tab_index == ALM_TAB_TEST_CASE:
        cases = collect_alm_test_case_records(result)
        if cases:
            save_alm_test_case_snapshots(cases)
            return True
        return False
    return False


def run_tray_scheduled_poll(source: str = "tray-worker") -> dict[str, Any] | None:
    """在非 GUI 线程执行 ALM 列表拉取；返回最后一次请求摘要供主线程更新状态栏。"""
    session, auth_refreshed = _ensure_fresh_session_for_tray_poll()
    if not _session_has_credentials(session):
        global_logger.warning("[ALM] scheduled poll skipped (%s): empty session", source)
        return None

    filter_state = load_alm_filter_state()
    assign_uuids = _assign_uuids_from_filter_state(filter_state)
    statuses_by_tab = normalize_statuses_by_tab(
        filter_state.get(FILTER_STATUSES_BY_TAB_KEY),
        legacy_statuses=filter_state.get("statuses"),
    )
    created_dates_by_tab = filter_state.get(FILTER_CREATED_DATES_BY_TAB_KEY) or {}
    from components.alm.http.alm_filter_store import resolve_page_search_keyword

    search_keyword = resolve_page_search_keyword(filter_state)

    global_logger.info("[ALM] scheduled poll start (%s)", source)

    specs: list[tuple[int, str, Callable[..., dict[str, Any]], Callable[[dict[str, Any]], list]]] = [
        (ALM_TAB_WORK_ITEMS, ALM_POST_URL, build_alm_task_request_body, collect_alm_response_tasks),
        (ALM_TAB_DEFECTS, ALM_POST_URL, build_alm_defect_request_body, collect_alm_response_tasks),
        (ALM_TAB_TEST_PLAN, ALM_TEST_PLAN_POST_URL, build_alm_test_plan_request_body, collect_alm_test_plan_tasks),
        (ALM_TAB_TEST_CASE, ALM_TEST_CASE_POST_URL, build_alm_test_case_request_body, collect_alm_test_case_records),
    ]

    ran = False
    retried_auth = False
    persisted_tabs: list[int] = []
    last_summary: dict[str, Any] | None = None
    for tab_index, url, builder, _collector in specs:
        tab_key = _TAB_STATUS_KEYS[tab_index]
        statuses = statuses_by_tab.get(
            tab_key,
            default_status_categories_for_tab(tab_key),
        )
        label = ALM_TAB_LABELS[tab_index] if 0 <= tab_index < len(ALM_TAB_LABELS) else "列表"
        created_start, created_end = created_date_range_for_tab(created_dates_by_tab, tab_key)
        try:
            if tab_index == ALM_TAB_DEFECTS:
                payload = builder(
                    assign_uuids,
                    status_categories=statuses,
                    create_time_start=created_start,
                    create_time_end=created_end,
                    search_keyword=search_keyword,
                )
            elif tab_index == ALM_TAB_TEST_PLAN:
                payload = builder(
                    assign_uuids,
                    status_categories=statuses,
                    create_time_start="",
                    create_time_end="",
                    search_keyword=search_keyword,
                )
            elif tab_index == ALM_TAB_TEST_CASE:
                payload = builder(
                    assign_uuids,
                    status_categories=statuses,
                    create_time_start=created_start,
                    create_time_end=created_end,
                    library_uuids=list(ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS),
                    search_keyword=search_keyword,
                )
            else:
                payload = builder(
                    assign_uuids,
                    status_categories=statuses,
                    create_time_start=created_start,
                    create_time_end=created_end,
                    search_keyword=search_keyword,
                )
            _log_poll_request(tab_index, url, payload, session=session)
            result = execute_alm_post(url, payload, session)
            if (
                not retried_auth
                and is_auth_failure_result(result)
                and has_alm_refresh_token(session)
            ):
                global_logger.info("[ALM] oauth token refresh start: tray-poll-retry")
                retry_outcome = refresh_alm_tokens_sync(reason="tray-poll-retry")
                if retry_outcome.get("ok"):
                    global_logger.info(
                        "[ALM] oauth token refresh finished reason=tray-poll-retry refresh_token=%s",
                        retry_outcome.get("refresh_token", ""),
                    )
                    session = load_alm_session()
                    auth_refreshed = True
                    retried_auth = True
                    result = execute_alm_post(url, payload, session)
            ran = True
            global_logger.info("[ALM] response status=%s", result.get("status", ""))
            global_logger.debug(
                "[ALM] response_preview=%s",
                log_preview_text(result.get("response_preview", "")),
            )
            if _persist_tab_result(tab_index, result, session):
                persisted_tabs.append(tab_index)
            last_summary = {
                "kind": f"{label}列表（托盘轮询）",
                "result": result,
                "url": url,
                "persisted_tabs": list(persisted_tabs),
                "poll_ok": str(result.get("status", "")) == "200",
            }
        except Exception as exc:
            global_logger.error("[ALM] request failed: %s", exc)
            last_summary = {
                "kind": f"{label}列表（托盘轮询）",
                "error": str(exc),
                "url": url,
            }

    if ran:
        global_logger.info("[ALM] scheduled poll finished (%s)", source)
    if last_summary is not None:
        last_summary["auth_refreshed"] = auth_refreshed
        last_summary.setdefault("persisted_tabs", list(persisted_tabs))
        last_summary.setdefault("poll_ok", bool(persisted_tabs))
    return last_summary
