"""MQTT message INSERT path and post-store UI notification."""

import json
import os
import time

from utils.data_change_notifier import global_data_change_notifier
from utils.logger import global_logger
from utils.path_manager import global_path_manager
from utils.service_publish_keys import (
    make_service_publish_key,
    publish_data_type_from_opt,
)


class DBStoreMixin:
    """Mixin for DBManager message storage hot path."""

    @staticmethod
    def message_opt(message) -> int:
        """Normalize MQTT message opt to int; default 1 on missing/invalid."""
        if not isinstance(message, dict):
            return 1
        opt = message.get("opt")
        try:
            return int(opt) if opt is not None else 1
        except (TypeError, ValueError):
            return 1

    @staticmethod
    def message_root_ts_ms(message) -> int:
        """报文根级 ts（毫秒）；非法/缺失时回退当前毫秒。"""
        default_ts = int(time.time() * 1000)
        if not isinstance(message, dict):
            return default_ts
        try:
            ts = int(message.get("ts") or 0)
        except (TypeError, ValueError):
            return default_ts
        return ts if ts > 0 else default_ts

    @staticmethod
    def primary_dev_key_from_message(message):
        """从 MQTT 消息取首个 devKey（devs 优先，否则 gateway）。"""
        try:
            data = message.get("data", {}) if isinstance(message, dict) else {}
            if not isinstance(data, dict):
                return ""
            devs = data.get("devs")
            if isinstance(devs, list):
                for first in devs:
                    if isinstance(first, dict):
                        dk = str(first.get("devKey", "") or "").strip()
                        if dk:
                            return dk
            gateway = data.get("gateway")
            if isinstance(gateway, dict):
                return str(gateway.get("devKey", "") or "").strip()
        except Exception:
            pass
        return ""

    def store_message(self, tab_title, file_name, dev_key, message, *, notify=True):
        """写入一条 MQTT 消息（热路径：INSERT + 物化表 + notify）。"""
        from utils.tab_device_paths import normalize_device_file_name

        file_name = normalize_device_file_name(file_name)
        self._schedule_cleanup_if_due(tab_title=tab_title)

        with self._write_lock:
            pool = self._get_connection_pool()
            if pool is None:
                global_logger.error("数据库连接池已关闭，无法存储消息")
                return
            conn = pool.get_connection()
            if not conn:
                global_logger.error("无法获取数据库连接")
                return

            try:
                cursor = self._execute_with_retry(
                    conn,
                    '''
                    INSERT INTO mqtt_messages (tab_title, file_name, dev_key, message)
                    VALUES (?, ?, ?, ?)
                    ''',
                    (tab_title, file_name, dev_key, json.dumps(message)),
                    max_retries=8,
                    retry_delay=0.03,
                    allow_sleep=True,
                )
                message_id = cursor.lastrowid
                self._write_materialized_points(
                    conn, tab_title, file_name, message_id, message, allow_sleep=True
                )
                conn.commit()
            except Exception as e:
                try:
                    conn.rollback()
                except Exception:
                    pass
                global_logger.error(f"存储MQTT消息失败: {e}", exc_info=True)
                return
            finally:
                pool.return_connection(conn)

        if notify:
            self._notify_after_store(tab_title, file_name, message)

    def store_mqtt_message(self, tab_title, file_name, message):
        """便捷接口：一条 MQTT 报文写入 MessageBody/publish.db（可选回退 global）。"""
        from utils.runtime_tuning import publish_tab_db_only_enabled
        from utils.tab_device_paths import normalize_device_file_name

        file_name = normalize_device_file_name(file_name)
        dev_key = self.primary_dev_key_from_message(message)

        tab_ok = False
        try:
            from utils.tab_publish_store import TabPublishStore

            TabPublishStore.for_tab(tab_title).store_message(
                file_name, dev_key, message, notify=False
            )
            tab_ok = True
        except Exception as e:
            global_logger.warning(f"Tab publish.db 写入失败: {e}")

        if not tab_ok and not publish_tab_db_only_enabled():
            self.store_message(tab_title, file_name, dev_key, message, notify=False)
        elif not tab_ok:
            global_logger.error(
                f"Tab publish.db 写入失败且已禁用 global 回退: {tab_title}/{file_name}"
            )
            return

        self._notify_after_store(tab_title, file_name, message)

    def _build_publish_batch_payload(self, tab_title, file_name, message):
        """从 MQTT 消息提取轻量 publish batch（仅 key + publish_val + ts）。"""
        points_data = self._extract_points_from_message(message)
        if not points_data:
            return None, None

        messagebody_dir = global_path_manager.get_messagebody_path()
        file_path = os.path.join(messagebody_dir, tab_title, file_name)

        current_ts = int(time.time() * 1000)
        batch_data = {}
        for point in points_data:
            key = point.get('key', '')
            if not key:
                continue
            batch_data[key] = {
                'publish_val': point.get('val', ''),
                'ts': int(point.get('ts') or current_ts),
            }
        if not batch_data:
            return None, None
        return file_path, batch_data

    def _notify_after_store(self, tab_title, file_name, message, *, notify_ui=True):
        """存储成功后通知前端：store 缓存 + 可选 UI 信号（分离路径）。"""
        try:
            file_path, batch_data = self._build_publish_batch_payload(
                tab_title, file_name, message
            )
            if not batch_data:
                return

            opt_i = self.message_opt(message)
            data_type = publish_data_type_from_opt(opt_i)

            if notify_ui:
                global_data_change_notifier.notify_publish_batch(
                    file_path=file_path,
                    batch_data=batch_data,
                    emit_ui=True,
                    data_type=data_type,
                )
            else:
                global_data_change_notifier.notify_publish_store_batch(
                    file_path, batch_data, data_type=data_type
                )

            # 事件报文上报：仅测点 opt=1 发布触发评估，opt=2 事件报文回灌不递归
            if opt_i == 1:
                try:
                    from utils.mqtt.event_report_manager import global_event_report_manager
                    global_event_report_manager.on_point_publish_batch(
                        tab_title, file_name, file_path, batch_data
                    )
                except Exception as ev_err:
                    global_logger.debug(f"事件报文上报评估失败（不影响主流程）: {ev_err}")

        except ImportError:
            global_logger.warning("⚠️ [实时更新] DataChangeNotifier 模块不可用，跳过通知")
        except Exception as notify_err:
            global_logger.error(
                f"❌ [实时更新] 存储后批量通知失败（不影响已完成的存储）: {notify_err}",
                exc_info=True,
            )

    def _extract_service_io_from_message(self, message):
        """opt=3：从 gateway/devs 的 inParams + outParams 提取；ts 一律用根级 message.ts。"""
        points_list = []
        data = message.get("data", {}) if isinstance(message, dict) else {}
        if not isinstance(data, dict):
            return points_list

        service_id = str(data.get("service", "") or "").strip()
        if not service_id:
            return points_list

        root_ts = self.message_root_ts_ms(message)

        def _consume_params(params):
            if not isinstance(params, list):
                return
            for param in params:
                if not isinstance(param, dict):
                    continue
                pk = str(param.get("key", "") or "").strip()
                if not pk:
                    continue
                composite = make_service_publish_key(service_id, pk)
                if not composite:
                    continue
                val = param.get("val", "")
                points_list.append(
                    {
                        "key": composite,
                        "val": "" if val is None else str(val),
                        "ts": root_ts,
                    }
                )

        gateway = data.get("gateway")
        if isinstance(gateway, dict):
            _consume_params(gateway.get("inParams"))
            _consume_params(gateway.get("outParams"))

        devs = data.get("devs")
        if isinstance(devs, list):
            for dev in devs:
                if isinstance(dev, dict):
                    _consume_params(dev.get("inParams"))
                    _consume_params(dev.get("outParams"))

        return points_list

    # 兼容旧名
    def _extract_service_inparams_from_message(self, message):
        return self._extract_service_io_from_message(message)

    def _extract_points_from_message(self, message):
        """从 MQTT 消息提取发布点。

        opt==2 → event.outParams；opt==3 → gateway/devs inParams+outParams；其余 → points。
        """
        points_list = []

        try:
            opt_i = self.message_opt(message)
            if opt_i == 3:
                return self._extract_service_io_from_message(message)

            data = message.get('data', {})
            if not data:
                return points_list

            devs = data.get('devs', [])
            if not devs or not isinstance(devs, list):
                return points_list

            extract_events = opt_i == 2
            default_ts = int(time.time() * 1000)
            for dev in devs:
                if not isinstance(dev, dict):
                    continue

                if extract_events:
                    events = dev.get('event', [])
                    if isinstance(events, list):
                        for event in events:
                            if not isinstance(event, dict):
                                continue
                            event_ts = int(event.get('ts') or default_ts)
                            out_params = event.get('outParams', [])
                            if isinstance(out_params, list):
                                for param in out_params:
                                    if isinstance(param, dict) and 'key' in param:
                                        points_list.append({
                                            'key': param['key'],
                                            'val': param.get('val', ''),
                                            'ts': int(param.get('ts') or event_ts),
                                        })
                else:
                    points = dev.get('points', [])
                    if isinstance(points, list):
                        for point in points:
                            if isinstance(point, dict) and 'key' in point:
                                points_list.append({
                                    'key': point['key'],
                                    'val': point.get('val', ''),
                                    'ts': int(point.get('ts') or default_ts),
                                })

        except Exception as e:
            global_logger.warning(f"解析消息中的测点数据失败: {e}")

        return points_list
