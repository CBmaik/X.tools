"""
安全日志工具 - 防止 global_logger 未定义错误

特性:
1. 自动处理 global_logger 不可用的情况
2. 多层后备机制（global_logger → print → 静默）
3. 线程安全
4. 模块级缓存，避免重复导入
5. 零依赖，可被任何模块使用
"""

_cached_logger = None
_import_error = None


def _get_global_logger():
    """获取全局日志记录器（带缓存）

    Returns:
        logger: 全局日志记录器实例，如果不可用则返回 None
    """
    global _cached_logger, _import_error

    if _cached_logger is not None or _import_error is not None:
        return _cached_logger

    try:
        from utils.logger import global_logger
        _cached_logger = global_logger
        return _cached_logger
    except Exception as e:
        _import_error = e
        return None


def safe_log(level, message, *args, **kwargs):
    """
    安全的日志记录函数

    Args:
        level: 日志级别 ("debug", "info", "warning", "error", "critical")
        message: 日志消息
        *args, **kwargs: 额外参数
    """
    logger = _get_global_logger()

    if logger:
        log_func = getattr(logger, level, None)
        if log_func and callable(log_func):
            try:
                log_func(message, *args, **kwargs)
                return
            except Exception:
                pass

    print(f"[{level.upper()}] {message}")


def safe_info(message):
    """安全记录 INFO 级别日志"""
    safe_log("info", message)


def safe_debug(message):
    """安全记录 DEBUG 级别日志"""
    safe_log("debug", message)


def safe_warning(message):
    """安全记录 WARNING 级别日志"""
    safe_log("warning", message)


def safe_error(message):
    """安全记录 ERROR 级别日志"""
    safe_log("error", message)
