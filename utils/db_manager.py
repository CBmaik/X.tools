import os
import threading
from utils.logger import global_logger
from utils.db_connection_pool import ConnectionPool
from utils.db_cleanup_mixin import DBCleanupMixin
from utils.db_point_history_mixin import DBPointHistoryMixin
from utils.db_materialized_mixin import DBMaterializedMixin
from utils.db_store_mixin import DBStoreMixin
from utils.db_query_mixin import DBQueryMixin
from utils.db_core_mixin import DBCoreMixin


class DBManager(DBCleanupMixin, DBPointHistoryMixin, DBMaterializedMixin, DBStoreMixin, DBQueryMixin, DBCoreMixin):
    """数据库管理器，负责MQTT消息的存储和管理 - 优化版（带连接池）"""
    
    _instance = None
    _initialized = False
    
    def __new__(cls, db_path=None):
        if cls._instance is None:
            cls._instance = super(DBManager, cls).__new__(cls)
            cls._instance._pending_db_path = db_path
        return cls._instance

    def __init__(self, db_path=None):
        """初始化数据库管理器

        Args:
            db_path: 可选，测试或自定义库路径（默认 data/mqtt_messages.db）
        """
        if self._initialized:
            return

        db_path = db_path or getattr(self, '_pending_db_path', None)

        try:
            from utils.publish_migration import schedule_migration_if_needed

            schedule_migration_if_needed()
        except Exception as e:
            global_logger.warning(f"publish.db 迁移调度失败: {e}")

        from utils.runtime_tuning import publish_tab_db_only_enabled

        if publish_tab_db_only_enabled() and not db_path:
            self._global_disabled = True
            self._lock = threading.Lock()
            self._write_lock = threading.RLock()
            self._connection_pool = None
            self._cleanup_worker = None
            self._shutting_down = False
            self._initialized = True
            global_logger.info(
                "发布数据仅写入 MessageBody/publish.db，已跳过 global data 库"
            )
            return

        if db_path:
            self.db_dir = os.path.dirname(os.path.abspath(db_path))
            self.db_path = os.path.abspath(db_path)
        else:
            self.db_dir = 'data'
            self.db_path = os.path.join(self.db_dir, 'mqtt_messages.db')
        self._global_disabled = False
        self._lock = threading.Lock()
        self._write_lock = threading.RLock()
        self._last_storage_config = {}
        self._last_storage_log_time = 0

        self._load_storage_config()
        self._ensure_data_folder_exists()

        from utils.runtime_tuning import db_pool_max_connections

        self._connection_pool = ConnectionPool(
            self.db_path,
            max_connections=db_pool_max_connections(),
            connection_timeout=30
        )

        self._backfill_lock = threading.Lock()
        self._backfill_started = False
        self._shutting_down = False

        self._init_db()

        self._last_size_check = 0
        self._size_check_interval = 300
        self._cleanup_batch_size = 5000

        from utils.db_cleanup_worker import DBCleanupWorker
        self._cleanup_worker = DBCleanupWorker(self)

        self._initialized = True
        self._schedule_startup_maintenance()
        global_logger.info("数据库管理器初始化完成（带连接池）")

    def reload_storage_config(self, tab_title=None):
        """重新加载存储配置；Tab-only 模式下为 no-op。"""
        if getattr(self, "_global_disabled", False):
            return
        super().reload_storage_config(tab_title)

    def cleanup(self):
        """清理所有资源"""
        try:
            global_logger.debug("开始清理数据库管理器资源")
            self._shutting_down = True

            cleanup_worker = getattr(self, "_cleanup_worker", None)
            if cleanup_worker is not None:
                cleanup_worker.stop()
                self._cleanup_worker = None

            if self._connection_pool:
                self._connection_pool.close_all()
                self._connection_pool = None

            global_logger.debug("数据库管理器资源清理完成")
        except Exception as e:
            global_logger.error(f"清理数据库管理器资源失败: {e}", exc_info=True)


class _LazyDBManager:
    """惰性代理：首次属性访问才真正构造 DBManager（跑 DDL/连接池）。

    避免模块导入即在主线程承担 _init_db 开销；真正使用前可由后台预热任务
    调用 warmup() 在 worker 线程触发初始化。线程安全：仅一个线程执行构造，
    其余线程阻塞等待就绪。
    """

    def __init__(self):
        self._real = None
        self._lock = threading.Lock()
        self._materialized = False

    def _materialize(self):
        if self._materialized:
            return self._real
        with self._lock:
            if self._materialized:
                return self._real
            try:
                self._real = DBManager()
            except Exception as e:
                print(f"[ERROR] Failed to initialize DBManager: {e}")
                from utils.db_fallback import FallbackDBManager

                self._real = FallbackDBManager()
            self._materialized = True
            return self._real

    def warmup(self):
        """后台预热：在 worker 线程触发真正初始化，DDL/连接池在后台跑完。"""
        self._materialize()

    def is_materialized(self) -> bool:
        return self._materialized

    def __getattr__(self, name):
        # 仅当常规属性查找失败时触发；_real/_lock/_materialized 已在 __init__ 设置，
        # 不会进入此路径，避免递归。
        real = self._materialize()
        return getattr(real, name)


def warmup_global_db_manager() -> None:
    """在后台线程预热全局 DBManager（由启动编排器调用）。"""
    global_db_manager.warmup()


# 惰性全局实例：导入时不构造，首次方法访问或 warmup() 时才真正初始化
global_db_manager = _LazyDBManager()
