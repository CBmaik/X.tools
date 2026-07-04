"""MQTT message INSERT path and post-store UI notification."""

import json
import os
import time

from utils.data_change_notifier import global_data_change_notifier
from utils.logger import global_logger
from utils.path_manager import global_path_manager


class DBStoreMixin:
    """Mixin for DBManager message storage hot path."""

    @staticmethod
    def primary_dev_key_from_message(message):
        """从 MQTT 消息取首个 devKey（单条消息单行存储时使用）。"""
        try:
            devs = message.get('data', {}).get('devs', [])
            if not devs or not isinstance(devs, list):
                return ''
            first = devs[0]
            if isinstance(first, dict):
                return str(first.get('devKey', '') or '')
        except Exception:
            pass
        return ''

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

            if notify_ui:
                global_data_change_notifier.notify_publish_batch(
                    file_path=file_path,
                    batch_data=batch_data,
                    emit_ui=True,
                )
            else:
                global_data_change_notifier.notify_publish_store_batch(
                    file_path, batch_data
                )

        except ImportError:
            global_logger.warning("⚠️ [实时更新] DataChangeNotifier 模块不可用，跳过通知")
        except Exception as notify_err:
            global_logger.error(
                f"❌ [实时更新] 存储后批量通知失败（不影响已完成的存储）: {notify_err}",
                exc_info=True,
            )

    def _extract_points_from_message(self, message):
        """从MQTT消息中提取测点数据

        Args:
            message: MQTT消息字典

        Returns:
            list: 测点数据列表 [{key, val, ts}, ...]
        """
        points_list = []

        try:
            data = message.get('data', {})
            if not data:
                return points_list

            devs = data.get('devs', [])
            if not devs or not isinstance(devs, list):
                return points_list

            default_ts = int(time.time() * 1000)
            for dev in devs:
                if not isinstance(dev, dict):
                    continue

                # 提取 points 数组
                points = dev.get('points', [])
                if isinstance(points, list):
                    for point in points:
                        if isinstance(point, dict) and 'key' in point:
                            points_list.append({
                                'key': point['key'],
                                'val': point.get('val', ''),
                                'ts': int(point.get('ts') or default_ts),
                            })

                # 提取 event.outParams（事件数据的输出参数）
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

        except Exception as e:
            global_logger.warning(f"解析消息中的测点数据失败: {e}")

        return points_list
    
