"""Point history query helpers for DBManager."""

import json

from utils.logger import global_logger


class DBPointHistoryMixin:
    """Mixin for DBManager point history queries."""

    @staticmethod
    @staticmethod
    def extract_point_history_rows_from_message(
        self, message, point_key, search_text="", start_time=None, end_time=None
    ):
        """从单条 MQTT 消息体中提取指定测点的历史行（时间、搜索过滤后）。"""
        rows = []
        if not message or not point_key:
            return rows
        try:
            for p in self._extract_points_from_message(message):
                if p.get("key") != point_key:
                    continue
                val, ts = p.get("val", ""), p.get("ts", 0)
                if not self._history_ts_in_range(ts, start_time, end_time):
                    continue
                if not self._history_val_matches_search(val, search_text):
                    continue
                rows.append({"val": val, "ts": ts})
        except Exception as e:
            global_logger.warning(f"提取测点历史行失败: {e}")
        return rows

    def _query_point_history_series(
        self,
        tab_title,
        file_name,
        point_key,
        search_text="",
        start_time=None,
        end_time=None,
    ):
        """从 point_history 物化表读取单测点历史（索引查询）。"""
        pool = self._get_connection_pool()
        if pool is None:
            return None
        conn = pool.get_connection()
        if not conn:
            return None

        try:
            count_cursor = self._execute_with_retry(
                conn,
                '''
                SELECT COUNT(*) FROM point_history
                WHERE tab_title = ? AND file_name = ?
                ''',
                (tab_title, file_name),
                allow_sleep=False,
            )
            if count_cursor.fetchone()[0] == 0:
                return None

            query = '''
                SELECT publish_val, ts FROM point_history
                WHERE tab_title = ? AND file_name = ? AND point_key = ?
            '''
            params = [tab_title, file_name, point_key]

            if start_time is not None:
                query += ' AND ts >= ?'
                params.append(int(start_time * 1000))
            if end_time is not None:
                query += ' AND ts <= ?'
                params.append(int(end_time * 1000))
            if search_text:
                query += ' AND LOWER(publish_val) LIKE ?'
                params.append(f'%{search_text.lower()}%')

            query += ' ORDER BY ts DESC'
            cursor = self._execute_with_retry(conn, query, params, allow_sleep=False)
            return [
                {'val': row['publish_val'], 'ts': int(row['ts'] or 0)}
                for row in cursor.fetchall()
            ]
        except Exception as e:
            global_logger.warning(f'point_history 查询失败，回退 mqtt_messages: {e}')
            return None
        finally:
            pool.return_connection(conn)

    def _collect_point_history_from_messages_legacy(
        self,
        tab_title,
        file_name,
        point_key,
        search_text="",
        start_time=None,
        end_time=None,
        dev_key=None,
        batch_size=400,
    ):
        all_rows = []
        offset = 0
        while True:
            batch = self.get_messages(
                tab_title, file_name, dev_key, limit=batch_size, offset=offset
            )
            if not batch:
                break
            for msg in batch:
                body = msg.get("message")
                if body is None:
                    continue
                if isinstance(body, str):
                    try:
                        body = json.loads(body)
                    except Exception:
                        continue
                all_rows.extend(
                    self.extract_point_history_rows_from_message(
                        body, point_key, search_text, start_time, end_time
                    )
                )
            if len(batch) < batch_size:
                break
            offset += len(batch)
        all_rows.sort(key=lambda x: x.get("ts", 0), reverse=True)
        return all_rows

    def collect_point_history_series(
        self,
        tab_title,
        file_name,
        point_key,
        search_text="",
        start_time=None,
        end_time=None,
        dev_key=None,
        batch_size=400,
    ):
        """
        读取指定测点的历史序列（优先 point_history 物化表，回退 mqtt_messages 扫描）。
        """
        rows = self._query_point_history_series(
            tab_title,
            file_name,
            point_key,
            search_text=search_text,
            start_time=start_time,
            end_time=end_time,
        )
        if rows is not None:
            return rows

        return self._collect_point_history_from_messages_legacy(
            tab_title,
            file_name,
            point_key,
            search_text=search_text,
            start_time=start_time,
            end_time=end_time,
            dev_key=dev_key,
            batch_size=batch_size,
        )

