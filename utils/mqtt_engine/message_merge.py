"""应用层发布报文合并（多设备文件 → 单条 MQTT 消息）。"""

from __future__ import annotations

import copy
import time
import uuid
from typing import Any


def can_merge_messages(messages: list[dict | None]) -> bool:
    valid = [m for m in messages if _is_merge_candidate(m)]
    if len(valid) <= 1:
        return False
    base_opt = valid[0].get("opt")
    base_ver = valid[0].get("ver")
    return all(m.get("opt") == base_opt and m.get("ver") == base_ver for m in valid)


def _build_merged(valid: list[dict]) -> dict:
    """将多条单设备报文合并为一条。"""
    if len(valid) == 1:
        return copy.deepcopy(valid[0])
    merged = copy.deepcopy(valid[0])
    merged["msgId"] = str(uuid.uuid4())
    merged["ts"] = int(time.time() * 1000)
    all_devs: list[Any] = []
    for msg in valid:
        devs = msg.get("data", {}).get("devs") or []
        if isinstance(devs, list):
            all_devs.extend(devs)
    if not isinstance(merged.get("data"), dict):
        merged["data"] = {}
    merged["data"]["devs"] = all_devs
    _validate_message_structure(merged)
    return merged


def estimate_message_bytes(message: dict, *, max_payload_bytes: int = 256 * 1024) -> int:
    from utils.mqtt_engine.serde import dumps

    return len(dumps(message).encode("utf-8"))


def merge_publish_messages(
    messages: list[dict | None],
    *,
    max_payload_bytes: int = 256 * 1024,
) -> list[dict]:
    """
    将同一 tick 内多条单设备报文合并为一条（data.devs 拼接）。
    超过 max_payload_bytes 时按设备分组拆成多条，避免 Broker 因报文过大踢线。
    无法合并时原样返回过滤后的列表。
    """
    valid = [m for m in messages if _is_merge_candidate(m)]
    non_candidates = [m for m in messages if m and not _is_merge_candidate(m)]
    if len(valid) <= 1:
        return [m for m in messages if m]

    if not can_merge_messages(valid):
        return valid + non_candidates

    merged_all = _build_merged(valid)
    if estimate_message_bytes(merged_all, max_payload_bytes=max_payload_bytes) <= max_payload_bytes:
        return [merged_all] + non_candidates

    chunks: list[dict] = []
    current: list[dict] = []
    for msg in valid:
        trial = current + [msg]
        candidate = _build_merged(trial) if len(trial) > 1 else copy.deepcopy(msg)
        if current and estimate_message_bytes(candidate, max_payload_bytes=max_payload_bytes) > max_payload_bytes:
            chunks.append(_build_merged(current) if len(current) > 1 else copy.deepcopy(current[0]))
            current = [msg]
        else:
            current = trial
    if current:
        chunks.append(_build_merged(current) if len(current) > 1 else copy.deepcopy(current[0]))

    return chunks + non_candidates


def _is_merge_candidate(message: dict | None) -> bool:
    if not message or not isinstance(message, dict):
        return False
    data = message.get("data")
    if not isinstance(data, dict):
        return False
    devs = data.get("devs")
    if not isinstance(devs, list) or len(devs) != 1:
        return False
    dev = devs[0]
    return isinstance(dev, dict) and dev.get("devKey") and dev.get("points")


def _validate_message_structure(message: dict) -> None:
    """
    验证消息结构完整性，确保符合MQTT协议要求。
    
    Args:
        message: 消息字典
        
    Raises:
        ValueError: 如果消息结构不完整
    """
    required_fields = ["msgId", "ts", "opt", "ver", "data"]
    
    for field in required_fields:
        if field not in message:
            raise ValueError(f"消息缺少必需字段: {field}")
    
    data = message.get("data")
    if not isinstance(data, dict):
        raise ValueError("消息 data 字段必须是字典")
    
    if "devs" not in data:
        raise ValueError("消息 data 字段缺少 devs")
    
    devs = data.get("devs")
    if not isinstance(devs, list) or len(devs) == 0:
        raise ValueError("消息 data.devs 必须是非空列表")
    
    # 验证每个设备的结构
    for i, dev in enumerate(devs):
        if not isinstance(dev, dict):
            raise ValueError(f"设备 {i} 必须是字典")
        if "devKey" not in dev:
            raise ValueError(f"设备 {i} 缺少 devKey")
        if "points" not in dev:
            raise ValueError(f"设备 {i} 缺少 points")
        if not isinstance(dev.get("points"), list):
            raise ValueError(f"设备 {i} 的 points 必须是列表")
