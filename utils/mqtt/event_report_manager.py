"""事件报文上报管理器。

测点发布值满足事件"输出条件"时，构建并发送 opt=2 事件报文。
挂在 db_store_mixin._notify_after_store(opt==1) 上，按测点 loop 周期与 change 变位触发。
opt==2 事件报文回灌时 opt!=1，天然规避递归。
"""
from __future__ import annotations

import os
import time
import uuid
from typing import Dict, List, Optional

from utils.logger import global_logger
from .event_condition_parser import condition_holds

# 后端事件类型 → 报文 type（大写）
_TYPE_UPPER = {"Info": "INFO", "Alert": "ALERT", "Error": "ERROR"}


def _norm(file_path: Optional[str]) -> str:
    """归一化文件路径作为缓存键（消除正反斜杠差异）。"""
    if not file_path:
        return ""
    return os.path.normpath(str(file_path))


def _upper_type(raw: str) -> str:
    if not raw:
        return "INFO"
    key = str(raw).strip()
    if key in _TYPE_UPPER:
        return _TYPE_UPPER[key]
    low = key.lower()
    if low in ("info", "信息"):
        return "INFO"
    if low in ("alert", "alarm", "告警"):
        return "ALERT"
    if low in ("error", "fault", "故障"):
        return "ERROR"
    up = key.upper()
    return up if up in ("INFO", "ALERT", "ERROR") else "INFO"


class EventReportManager:
    """事件报文上报单例。

    通过 global_mqtt_manager.get_client(tab_title) 按页签解析对应的 MqttClient，
    从而支持多页签多设备。set_mqtt_client 仅作为单页签场景的回退绑定。
    """

    def __init__(self):
        # 单页签回退绑定（多页签场景下按 tab_title 解析）
        self._mqtt_client = None
        self._topic = None
        # file_path -> {point_key -> [event_dict, ...]}
        self._index_cache: Dict[str, Dict[str, List[dict]]] = {}
        # file_path -> devKey
        self._devkey_cache: Dict[str, str] = {}

    # ------------------------------------------------------------------ wiring
    def set_mqtt_client(self, mqtt_client, client_id=None, topic=None):
        """单页签回退绑定；多页签场景下 on_point_publish_batch 按 tab_title 解析。"""
        self._mqtt_client = mqtt_client
        if topic:
            self._topic = topic
        elif client_id:
            self._topic = f"test/{str(client_id).lower()}"
        else:
            self._topic = "test/default"

    def _resolve_mqtt_client(self, tab_title: Optional[str]):
        """按页签标题从 global_mqtt_manager 解析对应 MqttClient；回退到单页签绑定。"""
        if tab_title:
            try:
                from utils.mqtt.mqtt_manager import global_mqtt_manager
                client = global_mqtt_manager.get_client(tab_title)
                if client is not None:
                    return client
            except Exception as e:
                global_logger.debug(f"EventReportManager 解析 mqtt_client 失败: {e}")
        return self._mqtt_client

    def _resolve_topic(self, client) -> Optional[str]:
        if self._topic:
            return self._topic
        if client is not None:
            config = getattr(client, "config", None)
            if config:
                topic = config.get("topic")
                if topic:
                    return topic
            client_id = getattr(client, "client_id", None)
            if client_id:
                return f"test/{str(client_id).lower()}"
        return "test/default"

    # ------------------------------------------------------------------ cache
    def invalidate(self, file_path: Optional[str] = None):
        if not file_path:
            self._index_cache.clear()
            self._devkey_cache.clear()
            return
        key = _norm(file_path)
        self._index_cache.pop(key, None)
        self._devkey_cache.pop(key, None)

    clear_cache = invalidate

    def _resolve_tab_title(self, file_path: str, tab_title: Optional[str] = None) -> Optional[str]:
        if tab_title:
            return tab_title
        if self._mqtt_client is not None:
            t = getattr(self._mqtt_client, "tab_title", None)
            if t:
                return t
        try:
            from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path
            resolved = resolve_tab_title_from_device_path(file_path)
            if resolved:
                return resolved
        except Exception:
            pass
        return None

    @staticmethod
    def _extract_filename(file_path: str) -> str:
        return os.path.basename(file_path) if file_path else ""

    def _build_index(self, file_path: str, tab_title: Optional[str] = None) -> Dict[str, List[dict]]:
        """读取设备事件，按 outParams[0].key 建倒排索引，并缓存 devKey。"""
        key = _norm(file_path)
        resolved_tab = self._resolve_tab_title(file_path, tab_title)
        file_name = self._extract_filename(file_path)
        events: List[dict] = []
        dev_key = ""
        if resolved_tab and file_name:
            try:
                from utils.tab_device_service import TabDeviceService
                data = TabDeviceService.read_device(resolved_tab, file_name, table_name="events")
                events = data.get("events", []) or []
                dev_key = str(data.get("devKey", "") or "")
            except Exception as e:
                global_logger.debug(f"EventReportManager 读取事件失败: {e}")
        if not dev_key:
            dev_key = os.path.splitext(file_name)[0] if file_name else ""
        index: Dict[str, List[dict]] = {}
        for ev in events:
            if not isinstance(ev, dict):
                continue
            out_params = ev.get("outParams", []) or []
            if not isinstance(out_params, list) or not out_params:
                continue
            first = out_params[0]
            pkey = str(first.get("key", "") or "") if isinstance(first, dict) else ""
            if not pkey:
                continue
            index.setdefault(pkey, []).append(ev)
        self._index_cache[key] = index
        self._devkey_cache[key] = dev_key
        return index

    def _get_index(self, file_path: str, tab_title: Optional[str] = None) -> Dict[str, List[dict]]:
        key = _norm(file_path)
        cached = self._index_cache.get(key)
        if cached is not None:
            return cached
        return self._build_index(file_path, tab_title)

    def _get_devkey(self, file_path: str, tab_title: Optional[str] = None) -> str:
        key = _norm(file_path)
        if key in self._devkey_cache:
            return self._devkey_cache[key]
        self._build_index(file_path, tab_title)
        return self._devkey_cache.get(key, "")

    # ------------------------------------------------------------------ build
    def _build_event_message(self, dev_key, event, point_key, val, ts_ms) -> dict:
        return {
            "msgId": str(uuid.uuid4()),
            "ts": ts_ms,
            "opt": 2,
            "ver": "1.0",
            "ext": "1",
            "data": {
                "devs": [{
                    "devKey": dev_key,
                    "event": [{
                        "type": _upper_type(event.get("type", "")),
                        "code": str(event.get("code", "") or ""),
                        "ts": ts_ms,
                        "outParams": [{
                            "key": str(point_key or ""),
                            "val": val,
                            "ts": ts_ms,
                        }],
                    }],
                }],
            },
        }

    # ------------------------------------------------------------------ send
    def _publish_message(self, message: dict, tab_title: Optional[str], file_path: str) -> bool:
        mqtt_client = self._resolve_mqtt_client(tab_title)
        if not mqtt_client:
            global_logger.debug(f"EventReportManager 未找到页签对应的 mqtt_client: tab_title={tab_title}")
            return False
        try:
            client = mqtt_client.connection_manager.get_client()
        except Exception as e:
            global_logger.debug(f"EventReportManager 获取 client 失败: {e}")
            client = None
        if not client:
            return False
        topic = self._resolve_topic(mqtt_client)
        resolved_tab = self._resolve_tab_title(file_path, tab_title)
        filename = self._extract_filename(file_path)
        try:
            handler = mqtt_client.message_handler
            return bool(handler.publish_message(client, topic, message, resolved_tab, filename))
        except Exception as e:
            global_logger.debug(f"EventReportManager 发布失败: {e}")
            return False

    # ------------------------------------------------------------------ entry
    def on_point_publish_batch(self, tab_title: str, file_name: str, file_path: str, batch_data: dict) -> None:
        """测点 opt=1 发布成功后调用：评估事件条件并发送 opt=2 报文。"""
        try:
            if not file_path or not batch_data:
                return
            index = self._get_index(file_path, tab_title)
            if not index:
                return
            dev_key = self._get_devkey(file_path, tab_title)
            ts_ms = int(time.time() * 1000)
            for point_key, info in batch_data.items():
                if not point_key:
                    continue
                events = index.get(str(point_key))
                if not events:
                    continue
                val = info.get("publish_val", info.get("val", "")) if isinstance(info, dict) else ""
                for ev in events:
                    if not bool(ev.get("started")):
                        continue
                    expression = ev.get("expression", "") or ""
                    if not condition_holds(expression, str(point_key), val):
                        continue
                    message = self._build_event_message(dev_key, ev, point_key, val, ts_ms)
                    self._publish_message(message, tab_title, file_path)
        except Exception as e:
            global_logger.debug(f"EventReportManager 评估失败: {e}")


# 全局单例（供 db_store_mixin / mqtt_client / 导入与保存路径调用）
global_event_report_manager = EventReportManager()
