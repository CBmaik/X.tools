"""服务入参在 publish.db 中的复合 key：{service_identifier}:{param_key}。"""

from __future__ import annotations

SERVICE_PUBLISH_KEY_SEP = ":"


def make_service_publish_key(service_id: str, param_key: str) -> str:
    sid = str(service_id or "").strip()
    pk = str(param_key or "").strip()
    if not sid or not pk:
        return ""
    return f"{sid}{SERVICE_PUBLISH_KEY_SEP}{pk}"


def split_service_publish_key(composite: str) -> tuple[str, str]:
    raw = str(composite or "").strip()
    if not raw or SERVICE_PUBLISH_KEY_SEP not in raw:
        return "", ""
    sid, _, pk = raw.partition(SERVICE_PUBLISH_KEY_SEP)
    return sid.strip(), pk.strip()


def publish_data_type_from_opt(opt: int) -> str:
    if opt == 2:
        return "event"
    if opt == 3:
        return "service"
    return "point"
