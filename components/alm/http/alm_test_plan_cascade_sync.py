from __future__ import annotations

import threading
from typing import Any

from components.alm.http.alm_request_worker import (
    build_alm_test_plan_case_detail_body,
    build_alm_test_plan_case_detail_url,
    build_alm_test_plan_case_list_body,
    build_alm_test_plan_case_list_url,
)
from components.alm.http.alm_response_parse import (
    alm_page_info_has_next,
    collect_alm_test_plan_case_records,
    extract_alm_response_page_info,
    parse_alm_test_plan_case_detail,
)
from components.alm.http.alm_test_plan_case_db import (
    apply_alm_test_plan_case_detail_snapshot,
    filter_cases_needing_step_sync,
    mark_test_plan_case_steps_synced,
    save_alm_test_plan_detail_page,
)
from components.alm.http.alm_test_plan_db import (
    filter_plans_needing_case_list_sync,
    mark_test_plan_case_list_synced,
    plan_needs_case_list_sync,
)
from components.alm.http.alm_test_plan_case_step_db import save_alm_test_plan_case_steps
from components.alm.http.alm_sync_http import execute_alm_post, is_auth_failure_result
from components.alm.support.alm_logger import global_logger

_cascade_lock = threading.Lock()
_cascade_running = False
_cascade_pending: list[str] = []
_seen_pending: set[str] = set()
_pending_ui_cascade_plan_uuids: set[str] = set()


def mark_test_plan_cascade_pending(plan_uuids: list[str]) -> None:
    """标记计划步骤级联进行中，供列表「实际结果步骤」列显示同步中。"""
    tokens = [str(value).strip() for value in plan_uuids if str(value).strip()]
    if not tokens:
        return
    with _cascade_lock:
        _pending_ui_cascade_plan_uuids.update(tokens)


def clear_test_plan_cascade_pending(plan_uuids: list[str]) -> None:
    tokens = [str(value).strip() for value in plan_uuids if str(value).strip()]
    if not tokens:
        return
    with _cascade_lock:
        for token in tokens:
            _pending_ui_cascade_plan_uuids.discard(token)


def snapshot_pending_test_plan_cascade_uuids() -> set[str]:
    with _cascade_lock:
        return set(_pending_ui_cascade_plan_uuids)


def _pagination_has_next(result: dict[str, Any], *, page_after: str = "") -> tuple[bool, str]:
    page_info = extract_alm_response_page_info(result)
    end_cursor = str(page_info.get("endCursor", "")).strip() if page_info else ""
    has_next = alm_page_info_has_next(page_info) if page_info else None
    token = str(page_after or "").strip()
    return (
        bool(
            end_cursor
            and end_cursor != token
            and (has_next is not False)
        ),
        end_cursor,
    )


def _case_uuid_from_record(plan_case: dict[str, Any]) -> str:
    case = plan_case.get("testcaseCase")
    if isinstance(case, dict):
        token = str(case.get("uuid", "")).strip()
        if token:
            return token
    return str(plan_case.get("inCaseUUID", "")).strip()


def _sync_plan_case_steps(
    plan_uuid: str,
    case_uuid: str,
    *,
    session: dict[str, Any],
    plan_case_key: str = "",
    last_case_uuid: str = "",
    nav_case_uuids: list[str] | None = None,
) -> dict[str, Any]:
    token = str(case_uuid or "").strip()
    plan_token = str(plan_uuid or "").strip()
    if not token or not plan_token:
        return {"ok": False, "reason": "missing_uuid"}

    url = build_alm_test_plan_case_detail_url(token)
    body = build_alm_test_plan_case_detail_body(
        plan_token,
        token,
        last_case_uuid=last_case_uuid or token,
        nav_case_uuids=nav_case_uuids,
    )
    result = execute_alm_post(url, body, session)
    if str(result.get("status", "")) != "200":
        return {"ok": False, "status": result.get("status", ""), "auth": is_auth_failure_result(result)}

    detail = parse_alm_test_plan_case_detail(result)
    if detail is None:
        return {"ok": False, "reason": "parse_failed"}

    resolved_case_key = str(plan_case_key or detail.get("plan_case_key", "")).strip()
    case_stats = apply_alm_test_plan_case_detail_snapshot(plan_token, detail)
    steps = detail.get("steps")
    step_stats: dict[str, Any] = {}
    if isinstance(steps, list) and resolved_case_key:
        step_stats = save_alm_test_plan_case_steps(
            plan_token,
            resolved_case_key,
            steps,
            case_uuid=str(detail.get("case_uuid", "") or token),
            replace=True,
        )
        mark_test_plan_case_steps_synced(
            plan_token,
            resolved_case_key,
            executed_time_raw=str(detail.get("executed_time", "")).strip(),
        )
    return {"ok": True, "case": case_stats, "steps": step_stats}


def sync_test_plan_case_steps_for_cases(
    plan_uuid: str,
    changed_cases: list[dict[str, str]],
    session: dict[str, Any],
    *,
    source: str = "",
) -> dict[str, Any]:
    """仅对指定用例拉取弹窗步骤（详情列表已落库后调用）。"""
    plan_token = str(plan_uuid or "").strip()
    if not plan_token or not changed_cases:
        return {"plans": 0, "steps_synced": 0, "errors": []}

    label = source or "case-steps"
    steps_synced = 0
    errors: list[str] = []
    step_targets = filter_cases_needing_step_sync(plan_token, list(changed_cases))
    nav_uuids = [
        str(item.get("case_uuid", "")).strip()
        for item in step_targets
        if isinstance(item, dict) and str(item.get("case_uuid", "")).strip()
    ]
    last_uuid = ""
    for changed in step_targets:
        if not isinstance(changed, dict):
            continue
        case_uuid = str(changed.get("case_uuid", "")).strip()
        plan_case_key = str(changed.get("plan_case_key", "")).strip()
        if not case_uuid:
            continue
        step_outcome = _sync_plan_case_steps(
            plan_token,
            case_uuid,
            session=session,
            plan_case_key=plan_case_key,
            last_case_uuid=last_uuid or case_uuid,
            nav_case_uuids=nav_uuids,
        )
        last_uuid = case_uuid
        if step_outcome.get("ok"):
            steps_synced += 1
        else:
            errors.append(
                f"{plan_token}:{case_uuid}:{step_outcome.get('reason', step_outcome.get('status', ''))}"
            )

    summary = {"plans": 1, "steps_synced": steps_synced, "errors": errors}
    global_logger.info("[ALM Test Plan Cascade] case-steps finished source=%s %s", label, summary)
    return summary


def sync_test_plan_details_and_steps(
    plan_uuids: list[str],
    session: dict[str, Any],
    *,
    source: str = "",
) -> dict[str, Any]:
    """对列表数据已变更的测试计划：分页拉取详情列表落库，再按需拉取弹窗步骤。"""
    tokens = filter_plans_needing_case_list_sync(
        [str(value).strip() for value in plan_uuids if str(value).strip()]
    )
    if not tokens:
        return {"plans": 0, "pages": 0, "cases_changed": 0, "steps_synced": 0, "errors": []}

    label = source or "cascade"
    plans_done = 0
    pages_done = 0
    cases_changed = 0
    steps_synced = 0
    errors: list[str] = []

    for plan_uuid in tokens:
        if not plan_needs_case_list_sync(plan_uuid):
            global_logger.info(
                "[ALM Test Plan Cascade] skip plan=%s case-list already synced source=%s",
                plan_uuid,
                label,
            )
            continue

        page_after = ""
        first_page = True
        plan_case_keys_for_nav: list[str] = []
        plan_list_ok = True
        plan_pages = 0

        while True:
            list_url = build_alm_test_plan_case_list_url(plan_uuid)
            list_body = build_alm_test_plan_case_list_body(plan_uuid, page_after=page_after)
            list_result = execute_alm_post(list_url, list_body, session)
            status = str(list_result.get("status", "")).strip()
            if status != "200":
                errors.append(f"{plan_uuid}:list:{status}")
                plan_list_ok = False
                if is_auth_failure_result(list_result):
                    break
                break

            plan_cases = collect_alm_test_plan_case_records(list_result)
            page_stats = save_alm_test_plan_detail_page(
                plan_uuid,
                list_result,
                plan_cases,
                replace_cases=first_page,
            )
            pages_done += 1
            plan_pages += 1
            case_stats = page_stats.get("cases") if isinstance(page_stats.get("cases"), dict) else {}
            changed_cases = case_stats.get("changed_cases") if isinstance(case_stats.get("changed_cases"), list) else []
            step_targets = filter_cases_needing_step_sync(plan_uuid, changed_cases)
            cases_changed += len(step_targets)

            page_nav_uuids = [_case_uuid_from_record(item) for item in plan_cases if isinstance(item, dict)]
            page_nav_uuids = [token for token in page_nav_uuids if token]
            if page_nav_uuids:
                plan_case_keys_for_nav = page_nav_uuids

            last_uuid = ""
            for changed in step_targets:
                if not isinstance(changed, dict):
                    continue
                case_uuid = str(changed.get("case_uuid", "")).strip()
                plan_case_key = str(changed.get("plan_case_key", "")).strip()
                if not case_uuid:
                    continue
                step_outcome = _sync_plan_case_steps(
                    plan_uuid,
                    case_uuid,
                    session=session,
                    plan_case_key=plan_case_key,
                    last_case_uuid=last_uuid or case_uuid,
                    nav_case_uuids=plan_case_keys_for_nav or page_nav_uuids,
                )
                last_uuid = case_uuid
                if step_outcome.get("ok"):
                    steps_synced += 1
                else:
                    errors.append(f"{plan_uuid}:{case_uuid}:{step_outcome.get('reason', step_outcome.get('status', ''))}")

            has_next, end_cursor = _pagination_has_next(list_result, page_after=page_after)
            if not has_next:
                break
            page_after = end_cursor
            first_page = False

        if plan_list_ok and plan_pages > 0:
            mark_test_plan_case_list_synced(plan_uuid)
            plans_done += 1
            global_logger.info(
                "[ALM Test Plan Cascade] plan=%s pages=%s synced=%s source=%s",
                plan_uuid,
                plan_pages,
                plan_list_ok,
                label,
            )
        elif plan_pages > 0:
            global_logger.warning(
                "[ALM Test Plan Cascade] plan=%s pages=%s list incomplete source=%s",
                plan_uuid,
                plan_pages,
                label,
            )

    summary = {
        "plans": plans_done,
        "pages": pages_done,
        "cases_changed": cases_changed,
        "steps_synced": steps_synced,
        "errors": errors,
    }
    global_logger.info("[ALM Test Plan Cascade] finished source=%s %s", label, summary)
    return summary


def merge_test_plan_cascade_queue(plan_uuids: list[str]) -> list[str]:
    """合并待同步计划 UUID，返回当前应处理的批次（若已有任务在跑则仅入队）。"""
    global _cascade_running, _cascade_pending, _seen_pending

    tokens = filter_plans_needing_case_list_sync(
        [str(value).strip() for value in plan_uuids if str(value).strip()]
    )
    if not tokens:
        return []

    with _cascade_lock:
        for token in tokens:
            if token not in _seen_pending:
                _seen_pending.add(token)
                _cascade_pending.append(token)
        if _cascade_running:
            return []
        batch = list(_cascade_pending)
        _cascade_pending = []
        _seen_pending.clear()
        _cascade_running = True
    return batch


def finish_test_plan_cascade_batch() -> list[str]:
    """标记一批级联同步结束；若期间有新计划入队则返回下一批。"""
    global _cascade_running, _cascade_pending, _seen_pending

    with _cascade_lock:
        _cascade_running = False
        if not _cascade_pending:
            return []
        batch = list(_cascade_pending)
        _cascade_pending = []
        _seen_pending.clear()
        _cascade_running = True
    return batch


def run_test_plan_cascade_batches(
    initial_batch: list[str],
    session: dict[str, Any],
    *,
    source: str = "",
) -> dict[str, Any]:
    """顺序处理一批或多批计划级联同步（供后台线程调用）。"""
    totals = {
        "plans": 0,
        "pages": 0,
        "cases_changed": 0,
        "steps_synced": 0,
        "errors": [],
    }
    batch = list(initial_batch)
    while batch:
        stats = sync_test_plan_details_and_steps(batch, session, source=source)
        for key in ("plans", "pages", "cases_changed", "steps_synced"):
            totals[key] = int(totals.get(key, 0) or 0) + int(stats.get(key, 0) or 0)
        errors = stats.get("errors")
        if isinstance(errors, list):
            totals["errors"].extend(errors)
        batch = finish_test_plan_cascade_batch()
    return totals
