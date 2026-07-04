"""统一异步工具模块

提供统一的异步任务封装、标准化回调处理和线程安全的结果传递机制。
"""

from __future__ import annotations

from typing import Any, Callable, Optional, TypedDict
from PyQt6.QtCore import QRunnable, QThreadPool, pyqtSlot
from utils.logger import global_logger


class AsyncResult(TypedDict):
    """统一异步操作结果结构"""
    success: bool
    data: Any | None
    error: str | None


def create_async_result(success: bool, data: Any = None, error: str = None) -> AsyncResult:
    """创建统一的异步结果对象

    Args:
        success: 操作是否成功
        data: 返回的数据
        error: 错误信息（失败时使用）

    Returns:
        AsyncResult: 统一结果对象
    """
    return {
        'success': success,
        'data': data,
        'error': error
    }


class AsyncTask(QRunnable):
    """统一异步任务封装类

    使用方式：
        task = AsyncTask(my_function, args, callback)
        thread_pool.start(task)
    """

    def __init__(
        self,
        func: Callable[..., Any],
        args: tuple = (),
        kwargs: dict = None,
        callback: Optional[Callable[[AsyncResult], None]] = None
    ):
        """
        Args:
            func: 要异步执行的函数
            args: 函数的位置参数
            kwargs: 函数的关键字参数
            callback: 回调函数，接收 AsyncResult 参数
        """
        super().__init__()
        self._func = func
        self._args = args
        self._kwargs = kwargs or {}
        self._callback = callback
        self.setAutoDelete(True)

    @pyqtSlot()
    def run(self) -> None:
        """执行异步任务"""
        try:
            # 执行目标函数
            result = self._func(*self._args, **self._kwargs)
            
            # 构建成功结果
            async_result = create_async_result(True, result)
            
        except Exception as e:
            # 记录错误日志
            global_logger.error(f"异步任务执行失败: {e}", exc_info=True)
            
            # 构建失败结果
            async_result = create_async_result(False, error=str(e))
        
        # 在主线程中调用回调
        if self._callback:
            from utils.qt_main_thread import run_on_main_thread
            run_on_main_thread(lambda: self._callback(async_result))


class AsyncWorker:
    """异步工作器，提供便捷的异步执行接口"""

    _instance: Optional['AsyncWorker'] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._thread_pool = QThreadPool.globalInstance()
        return cls._instance

    def execute_async(
        self,
        func: Callable[..., Any],
        *args,
        callback: Optional[Callable[[AsyncResult], None]] = None,
        **kwargs
    ) -> None:
        """异步执行函数

        Args:
            func: 要执行的函数
            *args: 函数的位置参数
            callback: 回调函数
            **kwargs: 函数的关键字参数
        """
        task = AsyncTask(func, args, kwargs, callback)
        self._thread_pool.start(task)

    def execute_with_result(
        self,
        func: Callable[..., Any],
        *args,
        callback: Optional[Callable[[AsyncResult], None]] = None,
        **kwargs
    ) -> None:
        """异步执行函数并处理返回结果（别名）

        Args:
            func: 要执行的函数
            *args: 函数的位置参数
            callback: 回调函数，接收 AsyncResult
            **kwargs: 函数的关键字参数
        """
        self.execute_async(func, *args, callback=callback, **kwargs)


# 创建全局异步工作器实例
global_async_worker = AsyncWorker()


def run_async(
    func: Callable[..., Any],
    *args,
    callback: Optional[Callable[[AsyncResult], None]] = None,
    **kwargs
) -> None:
    """便捷函数：异步执行指定函数

    Args:
        func: 要异步执行的函数
        *args: 函数的位置参数
        callback: 回调函数，接收 AsyncResult
        **kwargs: 函数的关键字参数

    Example:
        def my_long_running_task(param1, param2):
            # 耗时操作
            return result

        def on_completed(result):
            if result['success']:
                print(result['data'])
            else:
                print(f"Error: {result['error']}")

        run_async(my_long_running_task, 'value1', 'value2', callback=on_completed)
    """
    global_async_worker.execute_async(func, *args, callback=callback, **kwargs)


class AsyncMethodWrapper:
    """异步方法包装器

    将同步方法包装为异步方法，自动处理结果转换和回调。

    Example:
        class MyClass:
            def sync_method(self, arg1, arg2):
                # 同步操作
                return result

        # 包装为异步方法
        obj = MyClass()
        async_wrapper = AsyncMethodWrapper(obj.sync_method, obj)
        
        def callback(result):
            print(result)
        
        async_wrapper.async_execute(arg1, arg2, callback=callback)
    """

    def __init__(self, sync_method: Callable[..., Any], instance=None):
        """
        Args:
            sync_method: 要包装的同步方法
            instance: 方法所属的实例（如果是实例方法）
        """
        self._sync_method = sync_method
        self._instance = instance

    def async_execute(
        self,
        *args,
        callback: Optional[Callable[[AsyncResult], None]] = None,
        **kwargs
    ) -> None:
        """异步执行包装的同步方法

        Args:
            *args: 方法的位置参数
            callback: 回调函数
            **kwargs: 方法的关键字参数
        """
        def wrapped_func():
            if self._instance:
                return self._sync_method(self._instance, *args, **kwargs)
            return self._sync_method(*args, **kwargs)

        run_async(wrapped_func, callback=callback)


def async_decorator(func: Callable[..., Any]) -> Callable[..., Callable]:
    """装饰器：将同步函数转换为异步函数工厂

    Example:
        @async_decorator
        def my_sync_function(arg1, arg2):
            # 同步操作
            return result

        # 使用方式
        async_func = my_sync_function.async_version
        
        def callback(result):
            print(result)
        
        async_func(arg1, arg2, callback=callback)
    """
    def async_version(*args, callback=None, **kwargs):
        def wrapped():
            return func(*args, **kwargs)
        run_async(wrapped, callback=callback)
    
    func.async_version = async_version
    return func