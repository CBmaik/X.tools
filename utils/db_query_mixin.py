"""MQTT message query and scoped delete helpers."""

import json

from utils.logger import global_logger


class DBQueryMixin:
    """Mixin for DBManager read/delete by tab or file."""

    def delete_by_tab_title(self, tab_title):
        """根据页签标题删除所有相关消息"""
        pool = self._get_connection_pool()
        if pool is None:
            return
        conn = pool.get_connection()
        if not conn:
            return

        try:
            self._execute_with_retry(
                conn, 'DELETE FROM point_history WHERE tab_title = ?', (tab_title,)
            )
            self._execute_with_retry(
                conn, 'DELETE FROM point_latest WHERE tab_title = ?', (tab_title,)
            )
            self._execute_with_retry(conn, '''
            DELETE FROM mqtt_messages WHERE tab_title = ?
            ''', (tab_title,))

            conn.commit()
            global_logger.info(f"已删除页签 {tab_title} 的所有消息")
        except Exception as e:
            global_logger.error(f"删除页签消息失败: {e}", exc_info=True)
        finally:
            pool.return_connection(conn)

    def rename_file_name(self, tab_title, old_file_name, new_file_name):
        """重命名设备时同步更新 mqtt_messages 相关表中的 file_name。"""
        pool = self._get_connection_pool()
        if pool is None:
            return
        conn = pool.get_connection()
        if not conn:
            return

        try:
            for table in ("point_history", "point_latest", "mqtt_messages"):
                self._execute_with_retry(
                    conn,
                    f"UPDATE {table} SET file_name = ? WHERE tab_title = ? AND file_name = ?",
                    (new_file_name, tab_title, old_file_name),
                )
            conn.commit()
            global_logger.info(
                f"已重命名遥测数据 file_name: {tab_title}/{old_file_name} -> {new_file_name}"
            )
        except Exception as e:
            global_logger.error(f"重命名 file_name 失败: {e}", exc_info=True)
        finally:
            pool.return_connection(conn)

    def delete_by_file_name(self, tab_title, file_name):
        """根据文件名删除所有相关消息"""
        pool = self._get_connection_pool()
        if pool is None:
            return
        conn = pool.get_connection()
        if not conn:
            return

        try:
            self._execute_with_retry(
                conn,
                'DELETE FROM point_history WHERE tab_title = ? AND file_name = ?',
                (tab_title, file_name),
            )
            self._execute_with_retry(
                conn,
                'DELETE FROM point_latest WHERE tab_title = ? AND file_name = ?',
                (tab_title, file_name),
            )
            self._execute_with_retry(conn, '''
            DELETE FROM mqtt_messages WHERE tab_title = ? AND file_name = ?
            ''', (tab_title, file_name))

            conn.commit()
            global_logger.info(f"已删除页签 {tab_title} 中文件 {file_name} 的所有消息")
        except Exception as e:
            global_logger.error(f"删除文件消息失败: {e}", exc_info=True)
        finally:
            pool.return_connection(conn)

    def get_messages(self, tab_title, file_name=None, dev_key=None, limit=100, offset=0):
        """获取指定条件的消息"""
        pool = self._get_connection_pool()
        if pool is None:
            return []
        conn = pool.get_connection()
        if not conn:
            return []

        try:
            query = "SELECT * FROM mqtt_messages WHERE tab_title = ?"
            params = [tab_title]

            if file_name:
                query += " AND file_name = ?"
                params.append(file_name)

            if dev_key:
                query += " AND dev_key = ?"
                params.append(dev_key)

            query += " ORDER BY publish_time DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            cursor = self._execute_with_retry(conn, query, params)
            messages = cursor.fetchall()

            result = []
            for msg in messages:
                result.append({
                    'id': msg['id'],
                    'tab_title': msg['tab_title'],
                    'file_name': msg['file_name'],
                    'dev_key': msg['dev_key'],
                    'message': json.loads(msg['message']),
                    'publish_time': msg['publish_time']
                })

            return result
        except Exception as e:
            global_logger.error(f"获取消息失败: {e}", exc_info=True)
            return []
        finally:
            pool.return_connection(conn)

    def get_message_count(self, tab_title, file_name=None, dev_key=None):
        """获取指定条件的消息总数"""
        pool = self._get_connection_pool()
        if pool is None:
            return 0
        conn = pool.get_connection()
        if not conn:
            return 0

        try:
            query = "SELECT COUNT(*) FROM mqtt_messages WHERE tab_title = ?"
            params = [tab_title]

            if file_name:
                query += " AND file_name = ?"
                params.append(file_name)

            if dev_key:
                query += " AND dev_key = ?"
                params.append(dev_key)

            cursor = self._execute_with_retry(conn, query, params)
            count = cursor.fetchone()[0]

            return count
        except Exception as e:
            global_logger.error(f"获取消息计数失败: {e}", exc_info=True)
            return 0
        finally:
            pool.return_connection(conn)
