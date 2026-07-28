"""小泰情境洞察：打招呼、巡检、变更汇报的统一智能层。"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from components.ai.alm_data_tools import (
    aggregate_by_assignee,
    format_sync_status_brief,
    get_db_overview,
)
from components.ai.alm_ui_context import resolve_alm_query_scope
from components.ai.deepseek_config_store import API_KEY_KEY, load_deepseek_config
from components.ai.xiaotai_config_store import (
    SECTION_AUTONOMOUS_STATE,
    SECTION_GREETING_HISTORY,
    load_xiaotai_config_section,
    save_xiaotai_config_section,
)
from components.alm.http.alm_filter_store import STATUS_IN_PROGRESS

_WEEKDAY_LABELS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_STATE_FILE = "xiaotai_config.json"  # legacy alias → unified config
_GREETING_HISTORY_FILE = "xiaotai_config.json"
_MAX_GREETING_HISTORY = 14


class AlertLevel(str, Enum):
    NONE = "none"
    INFO = "info"
    NOTICE = "notice"
    ALERT = "alert"


class ChangeKind(str, Enum):
    NONE = "none"
    MINOR = "minor"
    MODERATE = "moderate"
    MAJOR = "major"
    ALERT = "alert"


@dataclass
class XiaotaiSituation:
    captured_at: str
    time_slot: str
    weekday_label: str
    weekday: int
    hour: int
    db_ok: bool
    work_total: int
    defect_total: int
    work_in_progress: int
    defect_in_progress: int
    sync_brief: str
    sync_fresh: bool
    sync_age_hours: float | None
    alm_online: str
    alm_connected: bool
    list_brief: str
    scope_tab: str
    focused_member: str
    assignee_count: int
    on_alm_page: bool
    has_api_key: bool
    top_busy_member: str
    top_busy_total: int
    priority_insights: list[str] = field(default_factory=list)
    suggested_prompts: list[str] = field(default_factory=list)
    alert_level: AlertLevel = AlertLevel.NONE


@dataclass
class SituationChange:
    kind: ChangeKind
    headlines: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)


def _state_path() -> str:
    from components.ai.xiaotai_config_store import get_xiaotai_config_path

    return get_xiaotai_config_path()


def _greeting_history_path() -> str:
    from components.ai.xiaotai_config_store import get_xiaotai_config_path

    return get_xiaotai_config_path()


def load_autonomous_state() -> dict[str, Any]:
    return load_xiaotai_config_section(SECTION_AUTONOMOUS_STATE)


def save_autonomous_state(state: dict[str, Any]) -> None:
    try:
        save_xiaotai_config_section(
            SECTION_AUTONOMOUS_STATE,
            dict(state) if isinstance(state, dict) else {},
        )
    except OSError:
        pass


def _read_greeting_history() -> list[str]:
    data = load_xiaotai_config_section(SECTION_GREETING_HISTORY)
    entries = data.get("entries", [])
    if not isinstance(entries, list):
        return []
    return [str(item).strip() for item in entries if str(item).strip()][-_MAX_GREETING_HISTORY:]


def _write_greeting_history(entries: list[str]) -> None:
    trimmed = [str(item).strip() for item in entries if str(item).strip()][-_MAX_GREETING_HISTORY:]
    try:
        save_xiaotai_config_section(SECTION_GREETING_HISTORY, {"entries": trimmed})
    except OSError:
        pass


def _time_slot(hour: int) -> str:
    if hour < 6:
        return "夜深了"
    if hour < 9:
        return "早上好"
    if hour < 12:
        return "上午好"
    if hour < 14:
        return "中午好"
    if hour < 18:
        return "下午好"
    return "晚上好"


def _parse_sync_age_hours(raw: str) -> float | None:
    text = str(raw or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            synced = datetime.strptime(text[:19], fmt)
            return max(0.0, (datetime.now() - synced).total_seconds() / 3600.0)
        except ValueError:
            continue
    return None


def _sync_is_fresh(work_sync: str, defect_sync: str, *, within_hours: int = 36) -> bool:
    for raw in (work_sync, defect_sync):
        age = _parse_sync_age_hours(raw)
        if age is not None and age <= within_hours:
            return True
    return False


def _alm_online_label(host: Any) -> str:
    label = getattr(host, "alm_status_label", None)
    if label is None:
        return "未知"
    return str(label.text() or "").strip() or "未知"


def _alm_is_connected(text: str) -> bool:
    lowered = str(text or "").lower()
    if any(token in lowered for token in ("离线", "断开", "失败", "未登录", "未连接")):
        return False
    if any(token in lowered for token in ("在线", "已连接", "正常", "connected")):
        return True
    return "未知" not in lowered and bool(text.strip())


def _list_counts_brief(host: Any) -> str:
    counts: list[str] = []
    mapping = (
        ("工作项", "_alm_api_task_rows"),
        ("缺陷", "_alm_api_defect_rows"),
        ("测试计划", "_alm_api_test_plan_rows"),
        ("测试用例", "_alm_api_test_case_rows"),
    )
    for name, attr in mapping:
        rows = getattr(host, attr, None)
        if isinstance(rows, list):
            counts.append(f"{name} {len(rows)}")
    return " · ".join(counts) if counts else ""


def _short_member_name(name: str) -> str:
    import re

    text = str(name or "").strip()
    short = re.sub(r"\(\d+\)$", "", text).strip()
    return short or text


def _pick_top_busy_member(scope_tab: str = "") -> tuple[str, int]:
    dataset = "defects" if "缺陷" in str(scope_tab or "") else "work_items"
    try:
        payload = aggregate_by_assignee(dataset, top_n=1)
        items = payload.get("top_assignees") or []
        if not items:
            return "", 0
        top = items[0]
        return _short_member_name(str(top.get("name") or "")), int(top.get("count") or 0)
    except Exception:
        return "", 0


def _compose_priority_insights(
    *,
    db_ok: bool,
    work_total: int,
    defect_total: int,
    work_in_progress: int,
    defect_in_progress: int,
    sync_fresh: bool,
    sync_age_hours: float | None,
    alm_connected: bool,
    alm_online: str,
    focused_member: str,
    assignee_count: int,
    scope_tab: str,
    on_alm_page: bool,
    top_busy_member: str,
    top_busy_total: int,
    has_api_key: bool,
    weekday: int,
    hour: int,
) -> tuple[list[str], list[str], AlertLevel]:
    """只保留值得开口的洞察；常规库存/页签/配置类信息不进入列表。"""
    _ = has_api_key, weekday, hour, assignee_count, on_alm_page
    insights: list[str] = []
    prompts: list[str] = []
    alert = AlertLevel.NONE

    if not db_ok:
        insights.append("本地库还没有数据，请先在 ALM 页同步一次。")
        prompts.append("同步完成后可问「数据库概况」")
        return insights, prompts, AlertLevel.ALERT

    if not alm_connected:
        insights.append(f"ALM 当前 {alm_online}，我会优先用本地库回答。")
        alert = AlertLevel.NOTICE

    if sync_age_hours is not None and sync_age_hours >= 72:
        insights.append("快照已超过 3 天未刷新，建议重新同步后再做决策。")
        prompts.append("同步后问「进行中的缺陷有多少」")
        alert = AlertLevel.ALERT
    elif sync_age_hours is not None and sync_age_hours >= 24 and not sync_fresh:
        insights.append("数据已超过 24 小时未刷新，统计结论可能滞后。")
        prompts.append("刷新后我可以帮你写周报或做分析")
        if alert == AlertLevel.NONE:
            alert = AlertLevel.NOTICE

    defect_ratio = defect_in_progress / max(defect_total, 1)
    if defect_in_progress >= 15:
        insights.append(f"未关闭缺陷 {defect_in_progress} 条，建议按项目或创建人排查。")
        prompts.append("试试问「缺陷按项目分布」")
        if alert == AlertLevel.NONE:
            alert = AlertLevel.NOTICE
    elif defect_in_progress >= 8 and defect_ratio >= 0.55:
        insights.append(
            f"缺陷进行中占比偏高（{defect_in_progress}/{defect_total}），质量闭环需关注。"
        )
        prompts.append("试试问「分析一下缺陷质量」")
        if alert == AlertLevel.NONE:
            alert = AlertLevel.NOTICE

    if work_in_progress >= 25:
        insights.append(f"进行中工作项 {work_in_progress} 条，并行较多，可关注负荷分布。")
        prompts.append("试试问「谁最忙」")
        if alert == AlertLevel.NONE:
            alert = AlertLevel.INFO

    if top_busy_member and top_busy_total >= 12:
        busy_label = "提交缺陷" if "缺陷" in scope_tab else "工作项"
        insights.append(f"「{top_busy_member}」相关{busy_label}最多（{top_busy_total} 条）。")
        if "缺陷" in scope_tab:
            prompts.append(f"问「{top_busy_member}提了多少缺陷」")
        else:
            prompts.append(f"问「{top_busy_member}的工作量大吗」")

    if focused_member:
        insights.append(f"你正在关注 {focused_member}，需要汇总可以直接问我。")
        prompts.append(f"问「{focused_member}有多少任务」")

    if weekday == 0 and hour < 11 and alert == AlertLevel.NONE:
        prompts.append("试试「写一个本周周报」")
    elif weekday == 4 and hour >= 15 and (work_in_progress or defect_in_progress):
        prompts.append("周五收尾前，可问「本周工作概况」")

    if alert == AlertLevel.NONE and insights:
        alert = AlertLevel.INFO

    deduped_prompts: list[str] = []
    for item in prompts:
        if item not in deduped_prompts:
            deduped_prompts.append(item)

    return insights[:3], deduped_prompts[:2], alert


def capture_situation_ui_snapshot(host: Any) -> dict[str, Any]:
    """Read Qt/host UI hints on the GUI thread before background situation build."""
    scope = resolve_alm_query_scope(host)
    return {
        "scope": dict(scope or {}),
        "alm_online": _alm_online_label(host),
        "list_brief": _list_counts_brief(host),
    }


def build_situation_from_snapshot(snapshot: dict[str, Any]) -> XiaotaiSituation:
    """Heavy DB/aggregate work; safe to run off the UI thread with a plain snapshot."""
    now = datetime.now()
    overview = get_db_overview()
    scope = dict(snapshot.get("scope") or {})
    work_status = overview.get("work_status") or {}
    defect_status = overview.get("defect_status") or {}
    work_sync = str(overview.get("work_sync_at", ""))
    defect_sync = str(overview.get("defect_sync_at", ""))
    db_ok = bool(overview.get("ok"))
    sync_age_candidates = [_parse_sync_age_hours(work_sync), _parse_sync_age_hours(defect_sync)]
    sync_age_hours = max((age for age in sync_age_candidates if age is not None), default=None)
    alm_online = str(snapshot.get("alm_online", "") or "")
    alm_connected = _alm_is_connected(alm_online)
    top_busy_member, top_busy_total = (
        _pick_top_busy_member(str(scope.get("tab_label", ""))) if db_ok else ("", 0)
    )

    insights, prompts, alert = _compose_priority_insights(
        db_ok=db_ok,
        work_total=int(overview.get("work_item_total", 0) or 0),
        defect_total=int(overview.get("defect_total", 0) or 0),
        work_in_progress=int(work_status.get(STATUS_IN_PROGRESS, 0) or 0),
        defect_in_progress=int(defect_status.get(STATUS_IN_PROGRESS, 0) or 0),
        sync_fresh=db_ok and _sync_is_fresh(work_sync, defect_sync),
        sync_age_hours=sync_age_hours,
        alm_connected=alm_connected,
        alm_online=alm_online,
        focused_member=str(scope.get("focused_member_name", "")).strip(),
        assignee_count=len(scope.get("assign_names") or []),
        scope_tab=str(scope.get("tab_label", "")).strip(),
        on_alm_page=bool(scope.get("on_alm_page")),
        top_busy_member=top_busy_member,
        top_busy_total=top_busy_total,
        has_api_key=bool(load_deepseek_config().get(API_KEY_KEY, "").strip()),
        weekday=now.weekday(),
        hour=now.hour,
    )

    return XiaotaiSituation(
        captured_at=now.isoformat(timespec="seconds"),
        time_slot=_time_slot(now.hour),
        weekday_label=_WEEKDAY_LABELS[now.weekday()],
        weekday=now.weekday(),
        hour=now.hour,
        db_ok=db_ok,
        work_total=int(overview.get("work_item_total", 0) or 0),
        defect_total=int(overview.get("defect_total", 0) or 0),
        work_in_progress=int(work_status.get(STATUS_IN_PROGRESS, 0) or 0),
        defect_in_progress=int(defect_status.get(STATUS_IN_PROGRESS, 0) or 0),
        sync_brief=format_sync_status_brief() if db_ok else "",
        sync_fresh=db_ok and _sync_is_fresh(work_sync, defect_sync),
        sync_age_hours=sync_age_hours,
        alm_online=alm_online,
        alm_connected=alm_connected,
        list_brief=str(snapshot.get("list_brief", "") or ""),
        scope_tab=str(scope.get("tab_label", "")).strip(),
        focused_member=str(scope.get("focused_member_name", "")).strip(),
        assignee_count=len(scope.get("assign_names") or []),
        on_alm_page=bool(scope.get("on_alm_page")),
        has_api_key=bool(load_deepseek_config().get(API_KEY_KEY, "").strip()),
        top_busy_member=top_busy_member,
        top_busy_total=top_busy_total,
        priority_insights=insights,
        suggested_prompts=prompts,
        alert_level=alert,
    )


def build_situation(host: Any) -> XiaotaiSituation:
    return build_situation_from_snapshot(capture_situation_ui_snapshot(host))


def situation_signature(situation: XiaotaiSituation) -> dict[str, Any]:
    return {
        "db_ok": situation.db_ok,
        "work_total": situation.work_total,
        "defect_total": situation.defect_total,
        "work_in_progress": situation.work_in_progress,
        "defect_in_progress": situation.defect_in_progress,
        "sync_brief": situation.sync_brief,
        "alm_online": situation.alm_online,
        "scope_tab": situation.scope_tab,
        "focused_member": situation.focused_member,
        "assignee_count": situation.assignee_count,
        "list_brief": situation.list_brief,
    }


def compare_situations(
    previous: dict[str, Any] | None,
    current: XiaotaiSituation,
) -> SituationChange:
    if not previous:
        return SituationChange(
            kind=ChangeKind.MODERATE,
            headlines=["已建立最新数据基线。"],
        )

    headlines: list[str] = []
    details: list[str] = []
    kind = ChangeKind.NONE

    def _bump(next_kind: ChangeKind) -> None:
        nonlocal kind
        order = list(ChangeKind)
        if order.index(next_kind) > order.index(kind):
            kind = next_kind

    prev_db = bool(previous.get("db_ok"))
    if prev_db != current.db_ok:
        if current.db_ok:
            headlines.append("本地库已就绪，可以开始分析了。")
        else:
            headlines.append("本地库暂不可用，请先同步。")
        _bump(ChangeKind.MAJOR)

    prev_online = str(previous.get("alm_online", ""))
    if prev_online != current.alm_online:
        if current.alm_connected and not _alm_is_connected(prev_online):
            headlines.append(f"ALM 已恢复：{current.alm_online}")
            _bump(ChangeKind.MAJOR)
        elif not current.alm_connected and _alm_is_connected(prev_online):
            headlines.append(f"ALM 连接变化：{current.alm_online}")
            _bump(ChangeKind.ALERT)
        else:
            details.append(f"连接状态：{prev_online} → {current.alm_online}")
            _bump(ChangeKind.MINOR)

    for label, key in (("工作项", "work_total"), ("缺陷", "defect_total")):
        old_val = int(previous.get(key, 0) or 0)
        new_val = int(getattr(current, key, 0) or 0)
        delta = new_val - old_val
        if delta == 0:
            continue
        sign = f"+{delta}" if delta > 0 else str(delta)
        headlines.append(f"{label} {old_val} → {new_val}（{sign}）")
        _bump(ChangeKind.MAJOR if abs(delta) >= 10 else ChangeKind.MODERATE)

    prev_sync = str(previous.get("sync_brief", ""))
    counts_changed = any(
        int(previous.get(key, 0) or 0) != int(getattr(current, key, 0) or 0)
        for key in ("work_total", "defect_total")
    )
    if prev_sync != current.sync_brief and current.sync_brief and counts_changed:
        details.append(f"同步更新：{current.sync_brief}")
        _bump(ChangeKind.MODERATE)

    prev_focus = str(previous.get("focused_member", ""))
    if prev_focus != current.focused_member and current.focused_member:
        details.append(f"正在关注 {current.focused_member}")
        _bump(ChangeKind.MINOR)

    prev_tab = str(previous.get("scope_tab", ""))
    if prev_tab != current.scope_tab and current.scope_tab:
        details.append(f"切换到「{current.scope_tab}」")
        _bump(ChangeKind.MINOR)

    if not headlines and not details:
        return SituationChange(kind=ChangeKind.NONE)

    if kind == ChangeKind.NONE:
        kind = ChangeKind.MINOR
    return SituationChange(kind=kind, headlines=headlines[:3], details=details[:3])


def _pick_unique(candidates: list[str], history: list[str]) -> str:
    fresh = [item for item in candidates if item not in history]
    pool = fresh or candidates
    if len(fresh) < max(2, len(candidates) // 4) and history:
        recent = set(history[-3:])
        pool = [item for item in candidates if item not in recent] or candidates
    return random.choice(pool)


def _greeting_opener(situation: XiaotaiSituation) -> str:
    slot = situation.time_slot
    if situation.weekday == 0 and situation.hour < 11:
        return f"新的一周，{slot}！我是小泰。"
    if situation.hour < 6:
        return f"{slot}，还在忙吗？我是小泰。"
    return f"{slot}！我是小泰。"


def situation_worth_speaking(situation: XiaotaiSituation) -> bool:
    """是否存在值得主动开口的重要信息。"""
    if situation.alert_level in {AlertLevel.ALERT, AlertLevel.NOTICE}:
        return True
    if situation.priority_insights:
        return True
    if situation.focused_member:
        return True
    return False


def generate_smart_greeting(situation: XiaotaiSituation) -> str:
    """基于优先级洞察生成简短、可行动的打招呼话术。"""
    opener = _greeting_opener(situation)

    if not situation.db_ok:
        return (
            f"{opener}\n本地库还没有数据，请先在 ALM 页同步。\n"
            f"同步后点我即可统计和写周报。"
        )

    if situation.alert_level == AlertLevel.ALERT:
        insight = situation.priority_insights[0] if situation.priority_insights else "建议先刷新同步。"
        action = situation.suggested_prompts[0] if situation.suggested_prompts else "点我查看数据概况"
        return f"{opener}\n{insight}\n{action}。"

    if situation.priority_insights:
        insight = situation.priority_insights[0]
        prompt = situation.suggested_prompts[0] if situation.suggested_prompts else "点我即可提问"
        return f"{opener}\n{insight}\n{prompt}。"

    if situation.suggested_prompts:
        return f"{opener}\n{situation.suggested_prompts[0]}。"

    return f"{opener}\n有需要随时点我提问。"


def generate_change_report(situation: XiaotaiSituation, change: SituationChange) -> str:
    """数据变化时的智能汇报：只播报实质变化，不堆砌上下文。"""
    if change.kind in {ChangeKind.NONE, ChangeKind.MINOR}:
        return ""

    lines: list[str] = []
    if change.kind in {ChangeKind.ALERT, ChangeKind.MAJOR}:
        lines.append("【小泰提醒】")
    else:
        lines.append("【数据更新】")

    lines.extend(change.headlines[:2])
    if change.kind in {ChangeKind.ALERT, ChangeKind.MAJOR} and change.details:
        lines.extend(change.details[:1])

    if change.kind in {ChangeKind.ALERT, ChangeKind.MAJOR}:
        prompt = situation.suggested_prompts[0] if situation.suggested_prompts else "点我即可继续提问"
        lines.append(f"{prompt}。")

    return "\n".join(lines[:4])


def generate_stale_reminder(situation: XiaotaiSituation) -> str | None:
    """长时间未同步时的温和提醒（非频繁巡检）。"""
    if not situation.db_ok:
        return "【小泰提醒】\n本地库还没有数据，完成 ALM 同步后我就能帮你统计。\n点我查看能查什么。"
    if situation.sync_age_hours is None:
        return None
    if situation.sync_age_hours < 48:
        return None
    hours = int(situation.sync_age_hours)
    days = hours // 24
    if days >= 3:
        return (
            f"【小泰提醒】\n快照已 {days} 天未刷新，分析结论可能滞后。\n"
            f"建议先在 ALM 页同步，再问我「数据库概况」。"
        )
    return (
        f"【小泰提醒】\n数据已超过 {hours} 小时未同步。\n"
        f"刷新后我可以给出更准确的统计与周报。"
    )


def should_speak_periodic_patrol(
    situation: XiaotaiSituation,
    *,
    stable_cycles: int,
    last_spoken_at: str | None,
) -> tuple[bool, str | None]:
    """定时巡检：仅在告警或数据严重过期时开口，平稳态保持沉默。"""
    if situation.hour >= 22 or situation.hour < 7:
        if situation.alert_level != AlertLevel.ALERT:
            return False, None

    if stable_cycles < 3:
        return False, None

    now = datetime.now()
    if last_spoken_at:
        try:
            last = datetime.fromisoformat(last_spoken_at)
            if now - last < timedelta(hours=6):
                return False, None
        except ValueError:
            pass

    reminder = generate_stale_reminder(situation)
    if reminder:
        return True, reminder

    if situation.alert_level == AlertLevel.ALERT and situation.priority_insights:
        insight = situation.priority_insights[0]
        return True, f"【小泰提醒】\n{insight}\n点我即可处理或查询。"

    return False, None


def persist_situation_snapshot(situation: XiaotaiSituation, state: dict[str, Any]) -> None:
    state["last_signature"] = situation_signature(situation)
    state["last_snapshot_at"] = situation.captured_at
    save_autonomous_state(state)


def load_last_signature(state: dict[str, Any]) -> dict[str, Any] | None:
    raw = state.get("last_signature")
    return raw if isinstance(raw, dict) else None
