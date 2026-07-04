"""MQTT 消息 → 发布列 UI 通知辅助。"""

from __future__ import annotations

import os
import time

from utils.path_manager import global_path_manager


def extract_publish_batch_from_message(message: dict) -> dict:
    """从 MQTT 报文提取 {key: {publish_val, ts}}。"""
    batch: dict = {}
    if not message or not isinstance(message, dict):
        return batch
    data = message.get("data")
    if not isinstance(data, dict):
        return batch
    devs = data.get("devs")
    if not isinstance(devs, list):
        return batch
    fallback_ts = int(time.time() * 1000)
    for dev in devs:
        if not isinstance(dev, dict):
            continue
        points = dev.get("points") or []
        if not isinstance(points, list):
            continue
        for point in points:
            if not isinstance(point, dict):
                continue
            key = point.get("key", "")
            if not key:
                continue
            batch[str(key)] = {
                "publish_val": point.get("val", ""),
                "ts": point.get("ts", fallback_ts),
            }
    return batch


def resolve_device_file_path(tab_title: str, filename: str) -> str:
    messagebody_dir = global_path_manager.get_messagebody_path()
    actual = os.path.basename(filename) if filename else filename
    return os.path.join(messagebody_dir, tab_title, actual)
