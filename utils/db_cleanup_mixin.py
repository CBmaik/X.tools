"""MQTT message DB retention cleanup operations."""

import os
import time

from utils.logger import global_logger

# 空闲页占比超过此值且主库大于 MIN_RECLAIM_BYTES 时触发碎片回收
_FREELIST_RATIO_THRESHOLD = 0.20
_MIN_RECLAIM_BYTES = 5 * 1024 * 1024

class DBCleanupMixin:
    """Mixin for DBManager cleanup path."""

    def _fetch_oldest_message_ids(self, conn, limit, tab_title=None, allow_sleep=True):
        if limit <= 0:
            return []
        if tab_title:
            cursor = self._execute_with_retry(
                conn,
                '''
                SELECT id FROM mqtt_messages
                WHERE tab_title = ?
                ORDER BY publish_time ASC
                LIMIT ?
                ''',
                (tab_title, int(limit)),
                allow_sleep=allow_sleep,
            )
        else:
            cursor = self._execute_with_retry(
                conn,
                '''
                SELECT id FROM mqtt_messages
                ORDER BY publish_time ASC
                LIMIT ?
                ''',
                (int(limit),),
                allow_sleep=allow_sleep,
            )
        return [row[0] for row in cursor.fetchall()]

    def _delete_messages_by_ids(self, conn, message_ids, allow_sleep=True):
        if not message_ids:
            return 0
        placeholders = ','.join('?' * len(message_ids))
        params = tuple(message_ids)
        self._execute_with_retry(
            conn,
            f'DELETE FROM point_history WHERE message_id IN ({placeholders})',
            params,
            allow_sleep=allow_sleep,
        )
        self._execute_with_retry(
            conn,
            f'DELETE FROM point_latest WHERE message_id IN ({placeholders})',
            params,
            allow_sleep=allow_sleep,
        )
        self._execute_with_retry(
            conn,
            f'DELETE FROM mqtt_messages WHERE id IN ({placeholders})',
            params,
            allow_sleep=allow_sleep,
        )
        return len(message_ids)

    def _delete_oldest_messages(self, conn, delete_count, tab_title=None, allow_sleep=True):
        """按 publish_time 升序分批删除最旧记录（级联 point_history / point_latest）。"""
        if delete_count <= 0:
            return 0

        total_deleted = 0
        remaining = int(delete_count)
        batch_size = self._cleanup_batch_size

        while remaining > 0:
            chunk = min(batch_size, remaining)
            ids = self._fetch_oldest_message_ids(
                conn, chunk, tab_title=tab_title, allow_sleep=allow_sleep
            )
            if not ids:
                break
            deleted = self._delete_messages_by_ids(conn, ids, allow_sleep=allow_sleep)
            if deleted <= 0:
                break
            conn.commit()
            total_deleted += deleted
            remaining -= deleted

        if total_deleted > 0:
            self._reconcile_point_latest(conn, tab_title=tab_title, allow_sleep=allow_sleep)

        return total_deleted

    def _reconcile_point_latest(self, conn, tab_title=None, allow_sleep=True):
        """清理后：移除失效 latest 行，并从 point_history 回填缺失项。"""
        try:
            if tab_title:
                self._execute_with_retry(
                    conn,
                    '''
                    DELETE FROM point_latest
                    WHERE tab_title = ?
                      AND message_id NOT IN (SELECT id FROM mqtt_messages)
                    ''',
                    (tab_title,),
                    allow_sleep=allow_sleep,
                )
                scope_sql = 'WHERE tab_title = ?'
                scope_params = (tab_title,)
            else:
                self._execute_with_retry(
                    conn,
                    '''
                    DELETE FROM point_latest
                    WHERE message_id NOT IN (SELECT id FROM mqtt_messages)
                    ''',
                    allow_sleep=allow_sleep,
                )
                scope_sql = ''
                scope_params = ()

            refill_sql = f'''
                INSERT INTO point_latest (
                    tab_title, file_name, point_key, publish_val, ts, message_id
                )
                SELECT
                    h.tab_title,
                    h.file_name,
                    h.point_key,
                    h.publish_val,
                    h.ts,
                    h.message_id
                FROM point_history h
                INNER JOIN (
                    SELECT tab_title, file_name, point_key, MAX(ts) AS max_ts
                    FROM point_history
                    {scope_sql}
                    GROUP BY tab_title, file_name, point_key
                ) g ON h.tab_title = g.tab_title
                   AND h.file_name = g.file_name
                   AND h.point_key = g.point_key
                   AND h.ts = g.max_ts
                WHERE NOT EXISTS (
                    SELECT 1 FROM point_latest pl
                    WHERE pl.tab_title = h.tab_title
                      AND pl.file_name = h.file_name
                      AND pl.point_key = h.point_key
                )
                GROUP BY h.tab_title, h.file_name, h.point_key
                ON CONFLICT(tab_title, file_name, point_key) DO UPDATE SET
                    publish_val = excluded.publish_val,
                    ts = excluded.ts,
                    message_id = excluded.message_id
                WHERE excluded.ts >= point_latest.ts
            '''
            self._execute_with_retry(conn, refill_sql, scope_params, allow_sleep=allow_sleep)
            conn.commit()
        except Exception as e:
            global_logger.warning(f"回填 point_latest 失败: {e}")

    def _post_cleanup_checkpoint(self, conn, allow_sleep=True):
        """WAL 模式下用 checkpoint 代替同步 VACUUM，缩短锁库时间。"""
        try:
            self._execute_with_retry(
                conn, 'PRAGMA wal_checkpoint(TRUNCATE)', allow_sleep=allow_sleep
            )
        except Exception as e:
            global_logger.warning(f"WAL checkpoint 失败: {e}")

    def _fragmentation_stats(self, conn):
        """返回 (page_count, freelist_count, wal_bytes)。"""
        page_count = int(conn.execute('PRAGMA page_count').fetchone()[0])
        freelist = int(conn.execute('PRAGMA freelist_count').fetchone()[0])
        wal_path = self.db_path + '-wal'
        wal_bytes = os.path.getsize(wal_path) if os.path.isfile(wal_path) else 0
        return page_count, freelist, wal_bytes

    def _maybe_reclaim_fragmented_space(self, conn, allow_sleep=True):
        """DELETE 后或未超配额但空闲页过多时回收文件体积（不影响业务数据）。"""
        try:
            page_count, freelist, wal_bytes = self._fragmentation_stats(conn)
            if page_count <= 0:
                return
            db_size = self._get_db_size()
            ratio = freelist / page_count
            needs_reclaim = (
                db_size >= _MIN_RECLAIM_BYTES
                and ratio > _FREELIST_RATIO_THRESHOLD
            )
            if not needs_reclaim and wal_bytes <= 4 * 1024 * 1024:
                return

            before = db_size
            if needs_reclaim:
                used_pages = max(page_count - freelist, 1)
                target_size = int(used_pages * 4096 * 1.05)
                global_logger.info(
                    f"数据库碎片回收: 空闲页 {freelist}/{page_count} "
                    f"({ratio * 100:.1f}%), 文件 {before / 1024 / 1024:.2f}MB"
                )
                self._reclaim_db_file_space(conn, target_size, allow_sleep=allow_sleep)
            elif wal_bytes > 4 * 1024 * 1024:
                global_logger.info(
                    f"WAL 文件 {wal_bytes / 1024 / 1024:.2f}MB，执行 checkpoint 回收"
                )
                self._post_cleanup_checkpoint(conn, allow_sleep=allow_sleep)

            after = self._get_db_size()
            if after < before:
                global_logger.info(
                    f"数据库文件回收完成: {before / 1024 / 1024:.2f}MB → {after / 1024 / 1024:.2f}MB"
                )
        except Exception as e:
            global_logger.warning(f"碎片回收失败: {e}")

    def _reclaim_db_file_space(self, conn, target_size, allow_sleep=True):
        """DELETE 后回收主库文件体积（incremental_vacuum；必要时一次性启用 INCREMENTAL）。"""
        try:
            row = conn.execute('PRAGMA auto_vacuum').fetchone()
            mode = int(row[0]) if row else 0
            if mode == 0:
                self._execute_with_retry(
                    conn, 'PRAGMA auto_vacuum=INCREMENTAL', allow_sleep=allow_sleep
                )
                self._execute_with_retry(conn, 'VACUUM', allow_sleep=allow_sleep)
            pages_per_pass = 512
            for _ in range(24):
                current = self._get_db_size()
                if current <= target_size:
                    break
                before = current
                self._execute_with_retry(
                    conn,
                    f'PRAGMA incremental_vacuum({pages_per_pass})',
                    allow_sleep=allow_sleep,
                )
                after = self._get_db_size()
                if after >= before:
                    break
            self._post_cleanup_checkpoint(conn, allow_sleep=allow_sleep)
        except Exception as e:
            global_logger.warning(f"回收数据库文件空间失败: {e}")

    def _check_and_cleanup_old_data(self, tab_title=None, allow_sleep=True):
        """检查并清理旧数据，基于大小限制
        
        Args:
            tab_title: 页签标题，用于加载存储配置和清理对应页签的数据
        """
        # 控制日志打印频率，每60秒只打印一次
        current_time = time.time()
        last_log = getattr(self, "_last_cleanup_log_time", None)
        if last_log is not None and current_time - last_log < 60:
            log_enabled = False
        else:
            log_enabled = True
            self._last_cleanup_log_time = current_time
        
        # 如果提供了页签标题，重新加载存储配置
        if tab_title:
            self._load_storage_config(tab_title)
        
        if log_enabled:
            global_logger.info(f"开始检查清理: 限制={self._storage_limit/1024/1024:.2f}MB, 清理阈值={self._cleanup_threshold*100:.1f}%")
        
        try:
            # 检查数据库大小
            db_size = self._get_db_size()
            if log_enabled:
                global_logger.info(f"当前数据库大小: {db_size/1024/1024:.2f}MB")
            
            # 如果数据库大小超过限制，进行清理
            if db_size > self._storage_limit:
                target_size = int(self._storage_limit * self._cleanup_threshold)
                initial_db_size = db_size
                global_logger.info(f"数据库大小 {db_size/1024/1024:.2f}MB 超过限制 {self._storage_limit/1024/1024:.2f}MB，开始清理至 {target_size/1024/1024:.2f}MB")
                
                pool = self._get_connection_pool()
                if pool is None:
                    global_logger.error("数据库连接池已关闭，跳过清理")
                    return
                conn = pool.get_connection()
                if not conn:
                    global_logger.error("无法获取数据库连接，跳过清理")
                    return
                
                try:
                    total_deleted = 0
                    cleanup_attempts = 0
                    max_attempts = 3
                    
                    while db_size > target_size and cleanup_attempts < max_attempts:
                        cleanup_attempts += 1
                        global_logger.info(f"清理尝试 {cleanup_attempts}/{max_attempts}")
                        
                        # 首先尝试清理指定页签的数据
                        if tab_title:
                            # 获取该页签的数据条数
                            cursor = self._execute_with_retry(conn, "SELECT COUNT(*) FROM mqtt_messages WHERE tab_title = ?", (tab_title,))
                            tab_count = cursor.fetchone()[0]
                            
                            if tab_count > 0:
                                # 计算需要删除的数据量
                                # 基于当前大小和目标大小的差值，动态计算需要删除的数据比例
                                size_ratio = target_size / db_size
                                keep_ratio = max(0.1, size_ratio)  # 至少保留10%的数据
                                keep_count = int(tab_count * keep_ratio)
                                
                                # 确保至少保留一条数据
                                if keep_count < 1:
                                    keep_count = 1
                                
                                # 计算需要删除的数据数量
                                delete_count = tab_count - keep_count
                                
                                # 确保至少删除一条数据
                                if delete_count < 1:
                                    delete_count = 1
                                
                                global_logger.info(
                                    f"页签 {tab_title} 中有 {tab_count} 条数据，"
                                    f"计划删除 {delete_count} 条，保留 {keep_count} 条"
                                )

                                deleted_count = self._delete_oldest_messages(
                                    conn,
                                    delete_count,
                                    tab_title=tab_title,
                                    allow_sleep=allow_sleep,
                                )
                                total_deleted += deleted_count
                                
                                if deleted_count > 0:
                                    global_logger.info(f"已删除页签 {tab_title} 的 {deleted_count} 条旧数据")
                                
                                # 重新检查数据库大小
                                db_size = self._get_db_size()
                                global_logger.info(f"清理后数据库大小: {db_size/1024/1024:.2f}MB")
                                
                                # 如果已经达到目标大小，退出循环
                                if db_size <= target_size:
                                    break
                        
                        # 如果指定页签的清理不足以达到目标大小，清理所有页签的数据
                        if db_size > target_size:
                            # 获取总数据条数
                            cursor = self._execute_with_retry(conn, "SELECT COUNT(*) FROM mqtt_messages")
                            total_count = cursor.fetchone()[0]
                            
                            if total_count == 0:
                                global_logger.info("数据库中没有数据可删除")
                                break
                            
                            # 计算需要删除的数据量
                            # 基于当前大小和目标大小的差值，动态计算需要删除的数据比例
                            size_ratio = target_size / db_size
                            keep_ratio = max(0.1, size_ratio)  # 至少保留10%的数据
                            keep_count = int(total_count * keep_ratio)
                            
                            # 确保至少保留一条数据
                            if keep_count < 1:
                                keep_count = 1
                            
                            # 计算需要删除的数据数量
                            delete_count = total_count - keep_count
                            
                            # 确保至少删除一条数据
                            if delete_count < 1:
                                delete_count = 1
                            
                            global_logger.info(
                                f"数据库中有 {total_count} 条数据，"
                                f"计划删除 {delete_count} 条，保留 {keep_count} 条"
                            )

                            deleted_count = self._delete_oldest_messages(
                                conn,
                                delete_count,
                                tab_title=None,
                                allow_sleep=allow_sleep,
                            )
                            total_deleted += deleted_count
                            
                            if deleted_count > 0:
                                global_logger.info(f"已删除 {deleted_count} 条旧数据")
                            
                            # 重新检查数据库大小
                            db_size = self._get_db_size()
                            global_logger.info(f"清理后数据库大小: {db_size/1024/1024:.2f}MB")
                    
                    if total_deleted > 0:
                        self._post_cleanup_checkpoint(conn, allow_sleep=allow_sleep)
                    final_db_size = self._get_db_size()
                    if final_db_size > target_size and total_deleted > 0:
                        self._reclaim_db_file_space(
                            conn, target_size, allow_sleep=allow_sleep
                        )
                        final_db_size = self._get_db_size()
                    global_logger.info(f"最终清理后数据库大小: {final_db_size/1024/1024:.2f}MB")
                    
                    # 验证清理效果
                    if final_db_size <= target_size:
                        global_logger.info(f"清理成功！数据库大小已降至 {final_db_size/1024/1024:.2f}MB，达到目标大小 {target_size/1024/1024:.2f}MB")
                    elif total_deleted > 0 and final_db_size < initial_db_size:
                        global_logger.info(
                            f"清理已删除 {total_deleted} 条记录，库文件 "
                            f"{initial_db_size/1024/1024:.2f}MB → {final_db_size/1024/1024:.2f}MB"
                            f"（目标 {target_size/1024/1024:.2f}MB，WAL/碎片需后续 checkpoint 继续回收）"
                        )
                    elif total_deleted > 0:
                        global_logger.warning(
                            f"清理后数据库大小 {final_db_size/1024/1024:.2f}MB "
                            f"仍未达到目标大小 {target_size/1024/1024:.2f}MB"
                        )
                    
                    if total_deleted > 0:
                        if tab_title:
                            global_logger.info(f"清理完成，共清理了 {total_deleted} 条旧数据（包括页签 {tab_title} 和其他页签），数据库大小现在为 {final_db_size/1024/1024:.2f}MB")
                        else:
                            global_logger.info(f"清理完成，共清理了 {total_deleted} 条旧数据，数据库大小现在为 {final_db_size/1024/1024:.2f}MB")
                    else:
                        global_logger.info("没有数据被清理")
                finally:
                    pool.return_connection(conn)
            else:
                if log_enabled:
                    global_logger.info(f"数据库大小 {db_size/1024/1024:.2f}MB 未超过限制 {self._storage_limit/1024/1024:.2f}MB，无需清理")
                pool = self._get_connection_pool()
                if pool is not None:
                    frag_conn = pool.get_connection()
                    if frag_conn:
                        try:
                            self._maybe_reclaim_fragmented_space(
                                frag_conn, allow_sleep=allow_sleep
                            )
                        finally:
                            pool.return_connection(frag_conn)
        except Exception as e:
            global_logger.error(f"清理旧数据失败: {e}", exc_info=True)

