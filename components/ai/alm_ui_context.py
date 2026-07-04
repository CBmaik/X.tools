"""从主窗口 MQTT 状态解析小泰上下文（轻量，无 ALM 页）。"""

from __future__ import annotations

from typing import Any

from utils.mqtt.mqtt_enums import MqttConnectionStatus
from utils.tab_helper import get_active_tab_manager, get_active_tab_title

_SCOPE_WORKER_DROP_KEYS = frozenset({"_live_host"})

_MQTT_STATUS_LABELS = {
    MqttConnectionStatus.CONNECTED: "已连接",
    MqttConnectionStatus.CONNECTING: "正在连接",
    MqttConnectionStatus.RECONNECTING: "正在重连",
    MqttConnectionStatus.DISCONNECTED: "未连接",
    MqttConnectionStatus.FAILED: "连接失败",
}


def _mqtt_status_text(host: Any | None) -> str:
    if host is None:
        return "未知"
    mgr = getattr(host, "mqtt_status_manager", None)
    if mgr is not None:
        try:
            status = mgr.get_state("mqtt_status")
            if status:
                return _MQTT_STATUS_LABELS.get(str(status), str(status))
        except Exception:
            pass
    label = getattr(host, "alm_status_label", None)
    if label is not None:
        text = str(getattr(label, "text", lambda: "")() or "").strip()
        if text:
            return text
    return "未知"


def resolve_alm_query_scope(host: Any | None) -> dict[str, Any]:
    tab_label = ""
    tab_count = 0
    mqtt_tm = get_active_tab_manager(host) if host is not None else None
    if mqtt_tm is not None:
        tab_pages = getattr(mqtt_tm, "tab_pages", None) or []
        tab_count = len(tab_pages)
        title = get_active_tab_title(mqtt_tm)
        if title:
            tab_label = str(title).strip()

    mqtt_status = _mqtt_status_text(host)
    return {
        "on_alm_page": False,
        "on_mqtt_page": True,
        "tab_label": tab_label or "MQTT",
        "tab_index": int(getattr(mqtt_tm, "active_tab_index", -1)) if mqtt_tm else -1,
        "tab_count": tab_count,
        "mqtt_status": mqtt_status,
        "status_labels": "全部状态",
        "assign_names": [],
        "assign_uuids": [],
        "focused_member_name": "",
        "dataset": "mqtt",
        "create_time_start": "",
        "create_time_end": "",
    }


def sanitize_scope(scope: dict[str, Any] | None) -> dict[str, Any] | None:
    if not scope:
        return None
    clean = {key: value for key, value in scope.items() if key not in _SCOPE_WORKER_DROP_KEYS}
    return clean or None


def format_scope_hint(scope: dict[str, Any] | None) -> str:
    if not scope:
        return ""
    lines = [
        f"当前 MQTT 页签：{scope.get('tab_label', 'MQTT')}",
        f"连接状态：{scope.get('mqtt_status', '未知')}",
    ]
    tab_count = int(scope.get("tab_count") or 0)
    if tab_count:
        lines.append(f"页签数量：{tab_count}")
    return "\n".join(lines)


def effective_scope_for_prompt(
    prompt: str,
    scope: dict[str, Any] | None,
) -> dict[str, Any] | None:
    return sanitize_scope(scope)
