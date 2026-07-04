"""MQTT QoS 与 clean_session 策略（P2）。"""

from __future__ import annotations

import os
from typing import Any


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return max(0, min(2, int(raw)))
    except (TypeError, ValueError):
        return default


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def publish_merge_enabled(default: bool = True) -> bool:
    return _bool_env("MQTT_PUBLISH_MERGE", default)


def mqtt_clean_session(config: dict | None = None) -> bool:
    """Paho clean_session；默认 False（持久会话）。"""
    if config and "mqtt_clean_session" in config:
        val = config.get("mqtt_clean_session")
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.strip().lower() in ("1", "true", "yes", "on")
    return _bool_env("MQTT_CLEAN_SESSION", False)


def resolve_publish_qos(
    message: dict | None,
    topic: str | None,
    *,
    config: dict | None = None,
) -> int:
    """发布 QoS：控制/应答走 1，周期上报走 0。"""
    if config and config.get("mqtt_qos_publish") is not None:
        try:
            return max(0, min(2, int(config["mqtt_qos_publish"])))
        except (TypeError, ValueError):
            pass

    opt = None
    is_reply = False
    if isinstance(message, dict):
        opt = message.get("opt")
        data = message.get("data")
        if isinstance(data, dict) and data.get("is_reply"):
            is_reply = True

    if opt == 1010:
        return 0

    topic_l = (topic or "").lower()
    sub_topic = ""
    if config:
        sub_topic = str(config.get("sub_topics") or "").lower()
    # 周期上报走 report 主题时优先 QoS0（日志证实 QoS1 上报曾触发 Broker rc=7）
    if "/report" in topic_l and not is_reply:
        return _int_env("MQTT_QOS_REPORT", 0)

    if is_reply or opt in (3, 8, 9):
        return _int_env("MQTT_QOS_CONTROL", 1)

    if "/set" in topic_l or "/set" in sub_topic:
        return _int_env("MQTT_QOS_CONTROL", 1)
    if "/report" in topic_l:
        return _int_env("MQTT_QOS_REPORT", 0)

    return _int_env("MQTT_QOS_PUBLISH_DEFAULT", 0)


def resolve_subscribe_qos(topic: str | None, *, config: dict | None = None) -> int:
    """订阅 QoS：set 主题默认 1，其余 0。"""
    if config and config.get("mqtt_qos_subscribe") is not None:
        try:
            return max(0, min(2, int(config["mqtt_qos_subscribe"])))
        except (TypeError, ValueError):
            pass

    topic_l = (topic or "").lower()
    if "/set" in topic_l:
        return _int_env("MQTT_QOS_SUBSCRIBE_SET", 1)
    return _int_env("MQTT_QOS_SUBSCRIBE_DEFAULT", 0)


def connection_pool_enabled(default: bool = False) -> bool:
    """是否启用连接池。"""
    return _bool_env("MQTT_CONNECTION_POOL_ENABLED", default)
