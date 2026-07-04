import logging
import os
import time
import threading
import queue
from logging.handlers import RotatingFileHandler
from typing import Optional, Any, Callable

# 延迟导入路径管理器，避免循环依赖
def _get_path_manager():
    """延迟导入路径管理器"""
    try:
        from utils.path_manager import global_path_manager
        return global_path_manager
    except Exception:
        return None

# 日志优化：环境变量控制（生产环境关闭verbose日志）
_DEBUG_MODE = os.environ.get('APP_DEBUG_MODE', '0') == '1'
_VERBOSE_LOGGING = os.environ.get('APP_VERBOSE_LOG', '0') == '1'

class LoggerManager:
    """
    日志管理器，提供全局日志记录功能
    - 支持不同日志级别
    - 支持文件和控制台输出
    - 支持日志文件自动轮转
    """
    
    def __init__(self, name: str = 'app', log_dir: str = None):
        """
        初始化日志管理器
        
        Args:
            name: 日志名称
            log_dir: 日志文件目录，默认使用路径管理器提供的日志目录
        """
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.DEBUG)  # 设置最低日志级别
        
        # 检查是否已经有处理器，如果有则不再添加，防止重复日志
        if self.logger.handlers:
            return
        
        # 使用延迟导入获取路径管理器
        path_manager = _get_path_manager()
        self.log_dir = log_dir if log_dir else (path_manager.get_log_path() if path_manager else 'logs')
        
        # 确保日志目录存在
        os.makedirs(self.log_dir, exist_ok=True)
        
        # 创建日志文件路径
        log_file = os.path.join(self.log_dir, f'{name}_{time.strftime("%Y%m%d")}.log')
        
        # 创建格式化器
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s'
        )
        
        # 创建控制台处理器
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.WARNING)  # 控制台只输出WARNING级别及以上，减少控制台输出
        console_handler.setFormatter(formatter)
        
        # 创建文件处理器，支持日志轮转
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5,  # 保留5个备份
            encoding='utf-8'
        )
        # 默认文件只记 INFO+，减少高频 DEBUG 刷盘；开发调试：APP_DEBUG_MODE=1 / APP_VERBOSE_LOG=1 / APP_FILE_DEBUG=1
        _file_debug = _DEBUG_MODE or _VERBOSE_LOGGING or os.environ.get('APP_FILE_DEBUG', '0') == '1'
        file_handler.setLevel(logging.DEBUG if _file_debug else logging.INFO)
        file_handler.setFormatter(formatter)
        
        # 添加处理器到日志器
        self.logger.addHandler(console_handler)
        self.logger.addHandler(file_handler)

        # 延迟清理旧日志（优化：异步执行，不阻塞启动）
        import threading
        cleanup_thread = threading.Thread(target=self._cleanup_old_logs, daemon=True)
        cleanup_thread.start()
    
    def _cleanup_old_logs(self):
        """
        清理超过5天的日志文件
        """
        try:
            current_time = time.time()
            for filename in os.listdir(self.log_dir):
                if filename.startswith('app_') and filename.endswith('.log'):
                    file_path = os.path.join(self.log_dir, filename)
                    # 获取文件的修改时间
                    file_mtime = os.path.getmtime(file_path)
                    # 计算文件的年龄（天数）
                    file_age_days = (current_time - file_mtime) / (24 * 3600)
                    # 删除超过5天的日志文件
                    if file_age_days > 5:
                        os.remove(file_path)
                        self.logger.info(f"清理过期日志文件: {filename}")
        except Exception as e:
            self.logger.error(f"清理日志文件失败: {e}")
    
    def debug(self, message: str, exc_info: Optional[bool] = False, extra: dict = None):
        """
        记录DEBUG级别的日志

        Args:
            message: 日志消息
            exc_info: 是否记录异常信息
            extra: 额外的上下文信息字典（可选）
        """
        full_message = self._format_message_with_extra(message, extra)
        self.logger.debug(full_message, exc_info=exc_info)

    def info(self, message: str, exc_info: Optional[bool] = False, extra: dict = None):
        """
        记录INFO级别的日志

        Args:
            message: 日志消息
            exc_info: 是否记录异常信息
            extra: 额外的上下文信息字典（可选）
        """
        full_message = self._format_message_with_extra(message, extra)
        self.logger.info(full_message, exc_info=exc_info)

    def warning(self, message: str, exc_info: Optional[bool] = False, extra: dict = None):
        """
        记录WARNING级别的日志

        Args:
            message: 日志消息
            exc_info: 是否记录异常信息
            extra: 额外的上下文信息字典（可选）
        """
        full_message = self._format_message_with_extra(message, extra)
        self.logger.warning(full_message, exc_info=exc_info)

    def error(self, message: str, exc_info: Optional[bool] = False, extra: dict = None):
        """
        记录ERROR级别的日志

        Args:
            message: 日志消息
            exc_info: 是否记录异常信息
            extra: 额外的上下文信息字典（可选）
        """
        full_message = self._format_message_with_extra(message, extra)
        self.logger.error(full_message, exc_info=exc_info)

    def critical(self, message: str, exc_info: Optional[bool] = False, extra: dict = None):
        """
        记录CRITICAL级别的日志

        Args:
            message: 日志消息
            exc_info: 是否记录异常信息
            extra: 额外的上下文信息字典（可选）
        """
        full_message = self._format_message_with_extra(message, extra)
        self.logger.critical(full_message, exc_info=exc_info)

    def _format_message_with_extra(self, message: str, extra: dict = None) -> str:
        """
        将额外的上下文信息格式化到日志消息中

        Args:
            message: 原始日志消息
            extra: 额外的上下文信息字典

        Returns:
            str: 格式化后的完整消息
        """
        if not extra:
            return message

        try:
            extra_lines = [f"  {k}: {v}" for k, v in extra.items()]
            extra_info = "\n".join(extra_lines)
            return f"{message}\n[上下文信息]\n{extra_info}"
        except Exception as e:
            # 格式化失败时返回原始消息，避免影响日志记录
            return f"{message}\n[上下文信息格式化失败: {e}]"

    def exception(self, message: str):
        """
        记录异常信息，自动添加exc_info=True
        
        Args:
            message: 日志消息
        """
        self.logger.exception(message)

# 创建全局日志管理器实例（添加容错处理）
try:
    global_logger = LoggerManager()
except Exception as e:
    print(f"[ERROR] Failed to initialize LoggerManager: {e}")
    # 提供一个最小化的备用logger
    import logging as _logging
    global_logger = _logging.getLogger('app_fallback')
    global_logger.setLevel(_logging.DEBUG)


# ========== 日志优化工具函数（条件性输出）==========

def debug_log(message: str, *args, **kwargs):
    """
    条件性debug日志（仅在开发环境或显式开启时输出）

    用于高频路径的调试日志，生产环境下自动跳过以减少I/O开销。

    使用方式：
        # 原代码：global_logger.debug(f"详细信息: {data}")
        # 优化后：debug_log(f"详细信息: {data}")

    Args:
        message: 日志消息
        *args: 格式化参数
        **kwargs: 额外参数（传递给logger.debug）
    """
    if _DEBUG_MODE or _VERBOSE_LOGGING:
        global_logger.debug(message, *args, **kwargs)


def throttled_debug_log(message: str, interval_sec: float = 5.0):
    """
    节流版debug日志（N秒内只输出一次）

    用于可能被频繁触发的调试日志，避免刷屏。

    使用方式：
        # 每次调用都检查时间间隔
        throttled_debug_log("处理数据变更事件")

    Args:
        message: 日志消息
        interval_sec: 最小输出间隔（秒），默认5秒
    """
    if not (_DEBUG_MODE or _VERBOSE_LOGGING):
        return

    import time as _time

    # 使用函数属性实现状态保持（避免全局变量）
    if not hasattr(throttled_debug_log, '_last_log_times'):
        throttled_debug_log._last_log_times = {}

    current_time = _time.time()

    # 简单hash用于区分不同消息
    key = hash(message) % 10000  # 限制hash范围避免内存膨胀

    last_time = throttled_debug_log._last_log_times.get(key, 0)

    if (current_time - last_time) >= interval_sec:
        throttled_debug_log._last_log_times[key] = current_time
        global_logger.debug(message)

        # 定期清理过期的记录（防止内存泄漏）
        if len(throttled_debug_log._last_log_times) > 100:
            expired_keys = [
                k for k, t in throttled_debug_log._last_log_times.items()
                if (current_time - t) > interval_sec * 10
            ]
            for k in expired_keys[:50]:  # 每次最多清理50条
                del throttled_debug_log._last_log_times[k]


# ========== 异步日志写入器 ==========

class AsyncLogger:
    """
    异步日志写入器，使用队列缓冲日志消息，后台线程异步写入
    
    特点：
    - 非阻塞写入：日志消息先入队，立即返回
    - 线程安全：使用线程安全队列
    - 队列上限：防止内存无限增长
    - 优雅关闭：程序退出前刷新队列
    
    使用方式：
        async_logger = AsyncLogger(global_logger)
        async_logger.debug("异步调试消息")
        async_logger.info("异步信息消息")
    """

    def __init__(self, logger, max_queue_size: int = 1000):
        """
        初始化异步日志写入器
        
        Args:
            logger: 底层日志记录器（支持 LoggerManager 或标准 logging.Logger）
            max_queue_size: 队列最大容量，超过时丢弃旧日志
        """
        # 兼容 LoggerManager 和标准 logging.Logger
        if hasattr(logger, 'logger') and isinstance(logger.logger, logging.Logger):
            self._logger = logger.logger
        elif isinstance(logger, logging.Logger):
            self._logger = logger
        else:
            raise TypeError("logger 必须是 LoggerManager 或 logging.Logger 实例")
        
        self._queue = queue.Queue(maxsize=max_queue_size)
        self._shutdown_event = threading.Event()
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()

    def _worker_loop(self):
        """后台工作线程循环"""
        while not self._shutdown_event.is_set():
            try:
                # 等待消息，最多阻塞1秒（便于检查shutdown）
                item = self._queue.get(timeout=1)
                if item is None:
                    break
                level, message, exc_info, extra = item
                self._write_log(level, message, exc_info, extra)
                self._queue.task_done()
            except queue.Empty:
                continue
            except Exception as e:
                # 日志写入失败时不影响主程序
                try:
                    print(f"[AsyncLogger] 写入日志失败: {e}")
                except:
                    pass

    def _write_log(self, level: int, message: str, exc_info: bool, extra: dict):
        """实际写入日志"""
        self._logger.log(level, message, exc_info=exc_info, extra=extra)

    def _enqueue(self, level: int, message: str, exc_info: bool = False, extra: dict = None):
        """将日志消息入队"""
        if self._shutdown_event.is_set():
            # 已关闭，直接同步写入
            self._write_log(level, message, exc_info, extra)
            return

        try:
            self._queue.put((level, message, exc_info, extra), block=False)
        except queue.Full:
            # 队列满了，尝试丢弃最旧的消息
            try:
                self._queue.get(block=False)
            except queue.Empty:
                pass
            # 再次尝试入队
            try:
                self._queue.put((level, message, exc_info, extra), block=False)
            except queue.Full:
                # 仍然满，丢弃此消息
                pass

    def debug(self, message: str, exc_info: bool = False, extra: dict = None):
        """异步记录DEBUG级别的日志"""
        self._enqueue(logging.DEBUG, message, exc_info, extra)

    def info(self, message: str, exc_info: bool = False, extra: dict = None):
        """异步记录INFO级别的日志"""
        self._enqueue(logging.INFO, message, exc_info, extra)

    def warning(self, message: str, exc_info: bool = False, extra: dict = None):
        """异步记录WARNING级别的日志"""
        self._enqueue(logging.WARNING, message, exc_info, extra)

    def error(self, message: str, exc_info: bool = False, extra: dict = None):
        """异步记录ERROR级别的日志"""
        self._enqueue(logging.ERROR, message, exc_info, extra)

    def critical(self, message: str, exc_info: bool = False, extra: dict = None):
        """异步记录CRITICAL级别的日志"""
        self._enqueue(logging.CRITICAL, message, exc_info, extra)

    def shutdown(self, timeout: float = 5.0):
        """
        优雅关闭异步日志写入器
        
        Args:
            timeout: 等待队列清空的最大时间（秒）
        """
        self._shutdown_event.set()
        
        # 发送结束信号
        try:
            self._queue.put(None, block=False)
        except queue.Full:
            pass
        
        # 等待工作线程结束
        self._worker_thread.join(timeout=timeout)
        
        # 强制清空剩余队列
        while not self._queue.empty():
            try:
                item = self._queue.get(block=False)
                if item is not None:
                    level, message, exc_info, extra = item
                    self._write_log(level, message, exc_info, extra)
                self._queue.task_done()
            except queue.Empty:
                break


# 创建全局异步日志实例
try:
    global_async_logger = AsyncLogger(global_logger)
except Exception as e:
    print(f"[ERROR] Failed to initialize AsyncLogger: {e}")
    global_async_logger = None


def async_debug(message: str, *args, **kwargs):
    """异步DEBUG日志（非阻塞）"""
    if global_async_logger:
        global_async_logger.debug(message, *args, **kwargs)


def async_info(message: str, *args, **kwargs):
    """异步INFO日志（非阻塞）"""
    if global_async_logger:
        global_async_logger.info(message, *args, **kwargs)


def async_warning(message: str, *args, **kwargs):
    """异步WARNING日志（非阻塞）"""
    if global_async_logger:
        global_async_logger.warning(message, *args, **kwargs)


def async_error(message: str, *args, **kwargs):
    """异步ERROR日志（非阻塞）"""
    if global_async_logger:
        global_async_logger.error(message, *args, **kwargs)

