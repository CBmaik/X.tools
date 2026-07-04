"""Materialized point_latest / point_history writes and reads."""

import json
import sqlite3
import threading
import time

from utils.logger import global_logger


class DBMaterializedMixin:
    """Mixin for DBManager materialized point tables."""

    def _write_materialized_points(
        self, conn, tab_title, file_name, message_id, message, allow_sleep=False
    ):
        """同事务内更新 point_latest / point_history。"""
        points = self._extract_points_from_message(message)
        if not points:
            return

        default_ts = int(time.time() * 1000)
        upsert_sql = '''
            INSERT INTO point_latest (
                tab_title, file_name, point_key, publish_val, ts, message_id
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(tab_title, file_name, point_key) DO UPDATE SET
                publish_val = excluded.publish_val,
                ts = excluded.ts,
                message_id = excluded.message_id
            WHERE excluded.ts >= point_latest.ts
        '''
        history_sql = '''
            INSERT INTO point_history (
                tab_title, file_name, point_key, publish_val, ts, message_id
            ) VALUES (?, ?, ?, ?, ?, ?)
        '''

        history_rows = []
        for point in points:
            key = point.get('key', '')
            if not key:
                continue
            val = '' if point.get('val') is None else str(point.get('val'))
            try:
                ts = int(point.get('ts') or default_ts)
            except (TypeError, ValueError):
                ts = default_ts

            self._execute_with_retry(
                conn,
                upsert_sql,
                (tab_title, file_name, key, val, ts, message_id),
                allow_sleep=allow_sleep,
                max_retries=8,
            )
            history_rows.append((tab_title, file_name, key, val, ts, message_id))

        if history_rows:
            retries = 0
            while retries < 8:
                try:
                    conn.executemany(history_sql, history_rows)
                    break
                except sqlite3.OperationalError as e:
                    if "database is locked" in str(e) and retries < 7:
                        retries += 1
                        if allow_sleep:
                            time.sleep(0.02 * retries)
                        continue
                    raise

    def _needs_materialized_backfill(self):
        pool = self._get_connection_pool()
        if pool is None:
            return False
        conn = pool.get_connection()
        if not conn:
            return False
        try:
            cursor = self._execute_with_retry(
                conn,
                'SELECT value FROM db_schema_meta WHERE key = ?',
                ('materialized_backfill_done',),
                allow_sleep=False,
            )
            row = cursor.fetchone()
            if row and str(row[0]).lower() in ('1', 'true', 'yes'):
                return False
            mqtt_count = self._execute_with_retry(
                conn, 'SELECT COUNT(*) FROM mqtt_messages', allow_sleep=False
            ).fetchone()[0]
            latest_count = self._execute_with_retry(
                conn, 'SELECT COUNT(*) FROM point_latest', allow_sleep=False
            ).fetchone()[0]
            return mqtt_count > 0 and latest_count == 0
        except Exception:
            return False
        finally:
            pool.return_connection(conn)

    def _schedule_materialized_backfill_if_needed(self):
        if getattr(self, "_shutting_down", False):
            return
        pool = self._get_connection_pool()
        if pool is None:
            return
        with self._backfill_lock:
            if self._backfill_started:
                return
            self._backfill_started = True

        def _deferred_backfill():
            try:
                time.sleep(3)
                if getattr(self, "_shutting_down", False):
                    return
                if self._get_connection_pool() is None:
                    return
                if self._needs_materialized_backfill():
                    global_logger.info(
                        '检测到 mqtt_messages 有数据但 point_latest 为空，开始后台回填物化表…'
                    )
                    self._run_materialized_backfill()
            except Exception as e:
                global_logger.error(f'物化表回填调度失败: {e}', exc_info=True)

        threading.Thread(
            target=_deferred_backfill,
            daemon=True,
            name='MaterializedBackfill',
        ).start()

    def _run_materialized_backfill(self):
        pool = self._get_connection_pool()
        if pool is None or getattr(self, "_shutting_down", False):
            return
        batch_size = 200
        offset = 0
        total = 0
        conn = pool.get_connection()
        if not conn:
            return
        try:
            while True:
                cursor = self._execute_with_retry(
                    conn,
                    '''
                    SELECT id, tab_title, file_name, message
                    FROM mqtt_messages
                    ORDER BY id ASC
                    LIMIT ? OFFSET ?
                    ''',
                    (batch_size, offset),
                    allow_sleep=True,
                )
                rows = cursor.fetchall()
                if not rows:
                    break
                for row in rows:
                    try:
                        body = json.loads(row['message'])
                    except Exception:
                        continue
                    self._write_materialized_points(
                        conn,
                        row['tab_title'],
                        row['file_name'],
                        row['id'],
                        body,
                        allow_sleep=True,
                    )
                    total += 1
                conn.commit()
                if len(rows) < batch_size:
                    break
                offset += len(rows)

            self._execute_with_retry(
                conn,
                '''
                INSERT INTO db_schema_meta (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                ''',
                ('materialized_backfill_done', '1'),
                allow_sleep=True,
            )
            conn.commit()
            global_logger.info(f'物化表回填完成，处理 {total} 条 mqtt_messages')
        except Exception as e:
            global_logger.error(f'物化表回填失败: {e}', exc_info=True)
        finally:
            pool.return_connection(conn)

    def has_point_latest_data(self, tab_title, file_name):
        pool = self._get_connection_pool()
        if pool is None:
            return False
        conn = pool.get_connection()
        if not conn:
            return False
        try:
            cursor = self._execute_with_retry(
                conn,
                '''
                SELECT 1 FROM point_latest
                WHERE tab_title = ? AND file_name = ?
                LIMIT 1
                ''',
                (tab_title, file_name),
                allow_sleep=False,
            )
            return cursor.fetchone() is not None
        except Exception:
            return False
        finally:
            pool.return_connection(conn)

    def get_point_latest_batch(self, tab_title, file_name, keys, chunk_size=400):
        """批量读取测点最新发布值 O(K)。"""
        if not keys or not tab_title or not file_name:
            return {}

        unique_keys = []
        seen = set()
        for key in keys:
            if not key or key in seen:
                continue
            seen.add(key)
            unique_keys.append(str(key))

        if not unique_keys:
            return {}

        result = {}
        pool = self._get_connection_pool()
        if pool is None:
            return {
                k: {'publish_val': '', 'ts': 0}
                for k in unique_keys
            }
        conn = pool.get_connection()
        if not conn:
            return {
                k: {'publish_val': '', 'ts': 0}
                for k in unique_keys
            }

        try:
            for i in range(0, len(unique_keys), chunk_size):
                batch = unique_keys[i:i + chunk_size]
                placeholders = ','.join('?' * len(batch))
                params = [tab_title, file_name, *batch]
                cursor = self._execute_with_retry(
                    conn,
                    f'''
                    SELECT point_key, publish_val, ts
                    FROM point_latest
                    WHERE tab_title = ? AND file_name = ?
                      AND point_key IN ({placeholders})
                    ''',
                    params,
                    allow_sleep=False,
                )
                for row in cursor.fetchall():
                    result[row['point_key']] = {
                        'publish_val': row['publish_val'] if row['publish_val'] is not None else '',
                        'ts': int(row['ts'] or 0),
                    }
        except Exception as e:
            global_logger.error(f'批量读取 point_latest 失败: {e}', exc_info=True)
        finally:
            pool.return_connection(conn)

        for key in unique_keys:
            result.setdefault(key, {'publish_val': '', 'ts': 0})
        return result

    def get_point_latest_for_file(self, tab_title, file_name, limit=10000):
        """读取某文件下全部测点最新值（供 L2 预热 / 索引构建）。"""
        pool = self._get_connection_pool()
        if pool is None:
            return []
        conn = pool.get_connection()
        if not conn:
            return []
        try:
            cursor = self._execute_with_retry(
                conn,
                '''
                SELECT point_key, publish_val, ts, message_id
                FROM point_latest
                WHERE tab_title = ? AND file_name = ?
                ORDER BY ts DESC
                LIMIT ?
                ''',
                (tab_title, file_name, int(limit)),
                allow_sleep=False,
            )
            return [
                {
                    'point_key': row['point_key'],
                    'publish_val': row['publish_val'] if row['publish_val'] is not None else '',
                    'ts': int(row['ts'] or 0),
                    'message_id': int(row['message_id'] or 0),
                }
                for row in cursor.fetchall()
            ]
        except Exception as e:
            global_logger.error(f'读取 point_latest 文件视图失败: {e}', exc_info=True)
            return []
        finally:
            pool.return_connection(conn)

