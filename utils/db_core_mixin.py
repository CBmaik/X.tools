"""DB init, schema, SQL retry, storage config, and cleanup scheduling."""

import os
import sqlite3
import threading
import time

from utils.config_manager import global_config_manager
from utils.db_cleanup_mixin import _FREELIST_RATIO_THRESHOLD, _MIN_RECLAIM_BYTES
from utils.logger import global_logger


class DBCoreMixin:
    """Mixin for DBManager connection lifecycle and SQL execution."""

    def _get_connection_pool(self):
        return getattr(self, "_connection_pool", None)

    def _load_storage_config(self, tab_title=None):
        """从页签配置文件加载存储大小限制
        
        Args:
            tab_title: 页签标题，如果为None则使用默认值
        """
        try:
            # 默认存储限制
            default_limit = 50  # 默认50MB
            
            if tab_title:
                # 从页签配置文件加载
                config = global_config_manager.load_config(tab_title, {
                    'data_retention_size': str(default_limit)
                })
                
                # 设置存储大小限制
                storage_limit_str = config.get('data_retention_size', str(default_limit))
                # 解析存储大小，支持带单位的格式，如'50M', '1G'等
                try:
                    # 去除空格并转换为小写
                    storage_limit_str = storage_limit_str.strip().lower()
                    if storage_limit_str.endswith('g'):
                        # 处理GB单位
                        storage_limit = float(storage_limit_str[:-1]) * 1024  # 转换为MB
                    elif storage_limit_str.endswith('m'):
                        # 处理MB单位
                        storage_limit = float(storage_limit_str[:-1])
                    else:
                        # 直接转换为整数（默认MB）
                        storage_limit = int(storage_limit_str)
                except (ValueError, TypeError):
                    # 解析失败，使用默认值
                    storage_limit = default_limit
                self._storage_limit = storage_limit * 1024 * 1024  # 转换为字节
                
                # 清理阈值固定为60%
                self._cleanup_threshold = 0.6  # 60%
                
                # 只有当配置发生变化或距离上次记录超过60秒时才记录日志，减少重复日志
                import time
                current_time = time.time()
                last_config = self._last_storage_config.get(tab_title)

                if (last_config != storage_limit) or (current_time - self._last_storage_log_time > 60):
                    global_logger.info(f"从页签 {tab_title} 配置文件加载存储配置: 限制={storage_limit}MB, 清理阈值=60%")
                    self._last_storage_config[tab_title] = storage_limit
                    self._last_storage_log_time = current_time
            else:
                # 使用默认值
                self._storage_limit = default_limit * 1024 * 1024  # 默认50MB
                self._cleanup_threshold = 0.6  # 默认60%
                global_logger.info(f"使用默认存储配置: 限制={default_limit}MB, 清理阈值=60%")
        except Exception as e:
            # 如果加载失败，使用默认值
            default_limit = 50  # 默认50MB
            self._storage_limit = default_limit * 1024 * 1024  # 默认50MB
            self._cleanup_threshold = 0.6  # 默认60%
            global_logger.error(f"加载存储配置失败，使用默认值: {e}")
    
    def _ensure_data_folder_exists(self):
        """确保data文件夹存在"""
        if not os.path.exists(self.db_dir):
            os.makedirs(self.db_dir, exist_ok=True)
    
    def _init_db(self):
        """初始化数据库，创建表和索引"""
        conn = self._connection_pool.get_connection()
        if not conn:
            global_logger.error("无法获取数据库连接")
            return
        
        try:
            # 创建表
            self._execute_with_retry(conn, '''
            CREATE TABLE IF NOT EXISTS mqtt_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tab_title TEXT NOT NULL,
                file_name TEXT NOT NULL,
                dev_key TEXT NOT NULL,
                message TEXT NOT NULL,
                publish_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            ''')
            
            # 创建索引
            self._execute_with_retry(conn, '''
            CREATE INDEX IF NOT EXISTS idx_mqtt_messages_tab_file_dev 
            ON mqtt_messages (tab_title, file_name, dev_key)
            ''')
            
            # 创建时间索引，用于定期清理
            self._execute_with_retry(conn, '''
            CREATE INDEX IF NOT EXISTS idx_mqtt_messages_time 
            ON mqtt_messages (publish_time)
            ''')

            self._execute_with_retry(conn, '''
            CREATE TABLE IF NOT EXISTS point_latest (
                tab_title TEXT NOT NULL,
                file_name TEXT NOT NULL,
                point_key TEXT NOT NULL,
                publish_val TEXT NOT NULL DEFAULT '',
                ts INTEGER NOT NULL DEFAULT 0,
                message_id INTEGER NOT NULL,
                PRIMARY KEY (tab_title, file_name, point_key)
            )
            ''')

            self._execute_with_retry(conn, '''
            CREATE INDEX IF NOT EXISTS idx_point_latest_file
            ON point_latest (tab_title, file_name)
            ''')

            self._execute_with_retry(conn, '''
            CREATE TABLE IF NOT EXISTS point_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tab_title TEXT NOT NULL,
                file_name TEXT NOT NULL,
                point_key TEXT NOT NULL,
                publish_val TEXT NOT NULL DEFAULT '',
                ts INTEGER NOT NULL DEFAULT 0,
                message_id INTEGER NOT NULL
            )
            ''')

            self._execute_with_retry(conn, '''
            CREATE INDEX IF NOT EXISTS idx_point_history_lookup
            ON point_history (tab_title, file_name, point_key, ts DESC)
            ''')

            self._execute_with_retry(conn, '''
            CREATE INDEX IF NOT EXISTS idx_point_history_message_id
            ON point_history (message_id)
            ''')

            self._execute_with_retry(conn, '''
            CREATE TABLE IF NOT EXISTS db_schema_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            ''')

            conn.commit()
            self._schedule_materialized_backfill_if_needed()
        except Exception as e:
            global_logger.error(f"初始化数据库失败: {e}")
        finally:
            self._connection_pool.return_connection(conn)
    
    def _get_db_size(self):
        """获取数据库文件大小"""
        try:
            if os.path.exists(self.db_path):
                return os.path.getsize(self.db_path)
            return 0
        except Exception as e:
            global_logger.error(f"获取数据库大小失败: {e}")
            return 0
    
    def _execute_with_retry(
        self,
        conn,
        query,
        params=None,
        max_retries=5,
        retry_delay=0.5,
        allow_sleep=True,
    ):
        """执行 SQL；热路径（allow_sleep=False）依赖 PRAGMA busy_timeout，不阻塞 sleep。"""
        retries = 0
        while retries < max_retries:
            try:
                cursor = conn.cursor()
                if params:
                    cursor.execute(query, params)
                else:
                    cursor.execute(query)
                return cursor
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and retries < max_retries - 1:
                    retries += 1
                    if allow_sleep:
                        time.sleep(retry_delay)
                        global_logger.warning(f"数据库锁定，第 {retries} 次重试...")
                    continue
                raise
            except Exception:
                raise

    def _schedule_cleanup_if_due(self, tab_title=None):
        """非阻塞：到期则投递异步清理任务（不在 store 热路径执行 DELETE/VACUUM）。"""
        current_time = time.time()
        if current_time - self._last_size_check < self._size_check_interval:
            return
        self._last_size_check = current_time
        if self._cleanup_worker is not None:
            self._cleanup_worker.schedule(tab_title=tab_title)

    def _run_cleanup_job(self, tab_title=None):
        """由 DBCleanupWorker 调用；执行容量检查与分批删除。"""
        with self._write_lock:
            self._check_and_cleanup_old_data(tab_title=tab_title, allow_sleep=True)

    def _schedule_startup_maintenance(self):
        """启动后异步检查：超配额、碎片或过大 WAL 时投递清理（不阻塞启动）。"""
        if getattr(self, '_shutting_down', False):
            return
        worker = getattr(self, '_cleanup_worker', None)
        pool = self._get_connection_pool()
        if worker is None or pool is None:
            return
        conn = pool.get_connection()
        if not conn:
            return
        try:
            db_size = self._get_db_size()
            page_count, freelist, wal_bytes = self._fragmentation_stats(conn)
            ratio = (freelist / page_count) if page_count else 0.0
            if (
                db_size > self._storage_limit
                or (db_size >= _MIN_RECLAIM_BYTES and ratio > _FREELIST_RATIO_THRESHOLD)
                or wal_bytes > 4 * 1024 * 1024
            ):
                worker.schedule(tab_title=None)
        except Exception as e:
            global_logger.warning(f"启动数据库维护调度失败: {e}")
        finally:
            pool.return_connection(conn)

    def get_storage_limit(self):
        """获取存储大小限制（单位：MB）"""
        return self._storage_limit / 1024 / 1024

    def reload_storage_config(self, tab_title=None):
        """重新加载存储配置
        
        Args:
            tab_title: 页签标题，如果为None则使用默认值
        """
        self._load_storage_config(tab_title)
        global_logger.info(f"重新加载存储配置完成: 限制={self.get_storage_limit():.2f}MB, 清理阈值={self._cleanup_threshold*100:.1f}%")
    
