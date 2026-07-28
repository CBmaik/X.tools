from PyQt6.QtCore import QRunnable, QObject, pyqtSignal
import yaml
import json
import os
import time
import threading
from typing import Any, Dict, Optional, Union
from utils.logger import global_logger


def _is_qobject_alive(obj) -> bool:
    """检查 Qt 对象是否仍有效（避免向已销毁对象发射信号）。"""
    if obj is None:
        return False
    try:
        from PyQt6 import sip
        return not sip.isdeleted(obj)
    except Exception:
        return True


class DictWrapper:
    """
    字典包装器，用于解决PyQt6信号系统无法对dict类型创建弱引用的问题

    PyQt6的信号系统会对某些参数类型尝试创建弱引用以优化内存，
    但Python的dict类型不支持弱引用。此类包装dict数据，使其可以通过信号安全传递。
    """

    def __init__(self, data: dict):
        """
        初始化字典包装器

        Args:
            data: 要包装的字典数据
        """
        self._data = data

    @property
    def data(self) -> dict:
        """获取包装的字典数据"""
        return self._data

    def __repr__(self) -> str:
        return f"DictWrapper({self._data})"

    def __bool__(self) -> bool:
        return bool(self._data)


class AsyncTaskFinishedSignal(QObject):
    """异步任务完成信号"""
    finished = pyqtSignal(bool, str)  # 成功标志, 消息
    loaded = pyqtSignal(object)  # 加载的数据（使用object类型以支持DictWrapper）
    history_loaded = pyqtSignal(dict, int, int)  # 历史数据, 当前页码, 总记录数


class AsyncTask(QRunnable):
    """异步任务基类"""
    def __init__(self, signal: AsyncTaskFinishedSignal):
        super().__init__()
        self.signal = signal
        self.setAutoDelete(True)
        self._is_running = False
        self._is_cancelled = False
        self._timeout = None  # 超时时间（秒）
        self._start_time = None

    def run(self) -> None:
        """
        任务执行逻辑，子类必须实现
        增强了任务取消和超时处理
        """
        try:
            self._is_running = True
            self._start_time = time.time()
            
            # 检查任务是否已被取消
            if self._is_cancelled:
                global_logger.debug(f"任务 {self.__class__.__name__} 已被取消，跳过执行")
                return
                
            # 执行任务
            self._run()
            
            # 检查任务是否超时
            if self.is_timed_out():
                global_logger.warning(f"任务 {self.__class__.__name__} 执行超时")
        except Exception as e:
            if self._is_cancelled:
                # 忽略已取消任务的异常
                global_logger.debug(f"已取消的任务 {self.__class__.__name__} 抛出异常: {e}")
                return
            
            global_logger.exception(f"异步任务执行失败: {e}")
            # 发送失败信号
            self._safe_emit_finished(False, str(e))
        finally:
            self._is_running = False
    
    def _safe_emit_finished(self, success: bool, message: str) -> None:
        """
        安全地发送完成信号，检查信号对象是否有效
        
        Args:
            success: 成功标志
            message: 消息
        """
        if not _is_qobject_alive(self.signal):
            return
        try:
            if hasattr(self.signal, 'finished') and callable(getattr(self.signal, 'finished', None)):
                self.signal.finished.emit(success, message)
        except Exception as signal_e:
            global_logger.error(f"发送完成信号失败: {signal_e}")
    
    def _run(self) -> None:
        """实际任务执行逻辑，子类必须实现"""
        raise NotImplementedError
    
    @property
    def is_running(self) -> bool:
        """获取任务运行状态"""
        return self._is_running
    

    
    def cancel(self) -> bool:
        """取消任务
        
        Returns:
            bool: 取消是否成功
        """
        # 无论任务是否正在运行，都设置取消标志
        # 这样可以确保即使任务还未开始运行，也能被正确取消
        self._is_cancelled = True
        global_logger.debug(f"任务 {self.__class__.__name__} 已被取消")
        return True
    
    def is_timed_out(self) -> bool:
        """
        检查任务是否已超时
        
        Returns:
            bool: 任务是否已超时
        """
        if self._timeout is None or self._start_time is None:
            return False
        
        return time.time() - self._start_time > self._timeout
    
    def set_timeout(self, timeout: float) -> None:
        """设置任务执行超时时间
        
        Args:
            timeout: 超时时间（秒）
        """
        self._timeout = timeout
    



class AsyncLoadHistoryTask(AsyncTask):
    """异步加载历史数据任务"""
    def __init__(self, 
                 tab_title: str, 
                 file_name: str, 
                 point_key: str,
                 signal: AsyncTaskFinishedSignal,
                 page: int = 1,
                 page_size: int = 100,
                 search_text: str = '',
                 start_time: Optional[float] = None,
                 end_time: Optional[float] = None,
                 data_type: str = "point"):
        """
        初始化异步加载历史数据任务
        
        Args:
            tab_title: 页签标题
            file_name: 文件名
            point_key: 测点key
            signal: 信号实例
            page: 页码，默认1
            page_size: 每页记录数，默认100
            search_text: 搜索文本，默认空
            start_time: 开始时间戳，默认None
            end_time: 结束时间戳，默认None
            data_type: 发布分区 point|event|service
        """
        super().__init__(signal)
        self.tab_title = tab_title
        self.file_name = file_name
        self.point_key = point_key
        self.page = page
        self.page_size = page_size
        self.search_text = search_text
        self.start_time = start_time
        self.end_time = end_time
        from utils.publish_scope import normalize_publish_data_type

        self.data_type = normalize_publish_data_type(data_type)
        self._filter_key = (
            tab_title,
            file_name,
            point_key,
            (search_text or ""),
            start_time,
            end_time,
            self.data_type,
        )

    def _run(self) -> None:
        """执行异步加载历史数据任务"""
        global_logger.debug(
            f"开始加载历史数据: {self.tab_title} - {self.file_name} - "
            f"{self.point_key} (data_type={self.data_type})"
        )
        try:
            from utils.publish_scope import PublishScope
            from utils import publish_read_service as publish_read
            from utils.tab_device_paths import normalize_device_file_name

            scope = PublishScope.from_parts(
                self.tab_title,
                normalize_device_file_name(self.file_name),
                data_type=self.data_type,
            )
            series = publish_read.collect_point_history_series(
                scope,
                self.point_key,
                search_text=self.search_text or "",
                start_time=self.start_time,
                end_time=self.end_time,
                dev_key=None,
                batch_size=400,
            )
            total_count = len(series)
            offset = (self.page - 1) * self.page_size
            history_data = series[offset : offset + self.page_size]

            # 发送加载完成信号（附带全量序列供界面翻页缓存，避免每页重复扫库）
            self._safe_emit_history_loaded(
                {
                    "history_data": history_data,
                    "full_series": series,
                    "page": self.page,
                    "page_size": self.page_size,
                    "_filter_key": self._filter_key,
                },
                self.page,
                total_count,
            )
        except Exception as e:
            error_msg = f"加载历史数据失败: {str(e)}"
            global_logger.error(error_msg, exc_info=True)
            # 发送空数据信号
            self._safe_emit_history_loaded(
                {
                    "history_data": [],
                    "full_series": [],
                    "page": self.page,
                    "page_size": self.page_size,
                    "_filter_key": self._filter_key,
                },
                self.page,
                0,
            )

    def _safe_emit_history_loaded(self, data: dict, page: int, total_count: int) -> None:
        """
        安全地发送历史数据加载完成信号，检查信号对象是否有效
        
        Args:
            data: 加载的数据
            page: 当前页码
            total_count: 总记录数
        """
        if not _is_qobject_alive(self.signal):
            return
        try:
            if hasattr(self.signal, 'history_loaded') and callable(getattr(self.signal, 'history_loaded', None)):
                self.signal.history_loaded.emit(data, page, total_count)
        except Exception as signal_e:
            global_logger.error(f"发送历史数据加载完成信号失败: {signal_e}")


class AsyncSaveTask(AsyncTask):
    """异步保存任务"""
    def __init__(self, 
                 file_path: str, 
                 data: Dict[str, Any], 
                 signal: AsyncTaskFinishedSignal,
                 delay: float = 0.0,  # 延迟保存时间（秒）
                 file_format: str = 'yaml'):  # 文件格式：yaml 或 json
        super().__init__(signal)
        self.file_path = file_path
        self.data = data
        self.delay = delay
        self.file_format = file_format.lower()

    def _run(self) -> None:
        """执行异步保存任务"""
        try:
            # 确保目录存在
            os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
            
            # 延迟写入，避免频繁保存
            if self.delay > 0:
                time.sleep(self.delay)
            
            # 根据文件格式选择保存方式
            if self.file_format == 'json':
                with open(self.file_path, 'w', encoding='utf-8') as f:
                    json.dump(self.data, f, ensure_ascii=False, indent=2)
            else:  # yaml
                with open(self.file_path, 'w', encoding='utf-8') as f:
                    yaml.dump(self.data, f, default_flow_style=False, allow_unicode=True)
            
            # 发送成功信号
            self._safe_emit_finished(True, self.file_path)
        except Exception as e:
            error_msg = f"保存失败: {str(e)}"
            global_logger.error(error_msg, exc_info=True)
            # 发送失败信号
            self._safe_emit_finished(False, str(e))


class AsyncLoadTask(AsyncTask):
    """异步加载任务"""
    def __init__(self, 
                 file_path: str, 
                 signal: AsyncTaskFinishedSignal,
                 file_format: str = 'yaml'):  # 文件格式：yaml 或 json
        super().__init__(signal)
        self.file_path = file_path
        self.file_format = file_format.lower()

    def _run(self) -> None:
        """执行异步加载任务"""
        global_logger.debug(f"开始加载文件: {self.file_path}")
        try:
            # 检查文件是否存在
            if not os.path.exists(self.file_path):
                global_logger.warning(f"文件不存在: {self.file_path}")
                self._safe_emit_loaded({})
                return
            
            # 根据文件格式选择加载方式
            if self.file_format == 'json':
                with open(self.file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            else:  # yaml
                with open(self.file_path, 'r', encoding='utf-8') as f:
                    data = yaml.safe_load(f) or {}
            
            global_logger.debug(f"文件加载成功: {self.file_path}")
            # 发送加载完成信号
            self._safe_emit_loaded(data)
        except Exception as e:
            error_msg = f"加载失败: {str(e)}"
            global_logger.error(error_msg, exc_info=True)
            # 发送空数据信号
            self._safe_emit_loaded({})
    
    def _safe_emit_loaded(self, data: Union[dict, DictWrapper]) -> None:
        """
        安全地发送加载完成信号，检查信号对象是否有效

        Args:
            data: 加载的数据（dict或DictWrapper）
        """
        if not _is_qobject_alive(self.signal):
            return
        try:
            if hasattr(self.signal, 'loaded') and callable(getattr(self.signal, 'loaded', None)):
                if isinstance(data, dict):
                    wrapped_data = DictWrapper(data)
                else:
                    wrapped_data = data
                self.signal.loaded.emit(wrapped_data)
        except Exception as signal_e:
            global_logger.error(f"发送加载完成信号失败: {signal_e}")


class AsyncTaskManager:
    """异步任务管理器"""
    def __init__(self):
        """初始化异步任务管理器"""
        from utils.thread_manager import global_thread_manager
        self.thread_manager = global_thread_manager
        self.thread_pool = self.thread_manager.thread_pool
        self.signal = AsyncTaskFinishedSignal()
        
        # 任务管理
        self._tasks = []
        self._tasks_lock = threading.Lock()

    def submit_task(self, task: AsyncTask, timeout: float = None) -> None:
        """提交异步任务
        
        Args:
            task: 要执行的异步任务
            timeout: 任务超时时间（秒），默认无超时
        """
        # 设置超时时间
        if timeout is not None:
            task.set_timeout(timeout)
        
        # 添加任务到任务列表
        with self._tasks_lock:
            self._tasks.append(task)
        
        # 使用线程管理器提交任务（线程管理器会自动调整线程池大小）
        self.thread_manager.submit_task(task)
        
        # 清理完成的任务
        self._cleanup_finished_tasks()

    def cancel_all_tasks(self) -> int:
        """取消所有正在运行的任务
        
        Returns:
            int: 成功取消的任务数
        """
        cancelled_count = 0
        with self._tasks_lock:
            for task in self._tasks:
                if task.cancel():
                    cancelled_count += 1
        
        global_logger.debug(f"已取消 {cancelled_count} 个任务")
        return cancelled_count

    def _cleanup_finished_tasks(self) -> None:
        """清理已完成的任务"""
        with self._tasks_lock:
            # 清理已完成的任务，增加健壮性检查
            remaining_tasks = []
            for task in self._tasks:
                try:
                    # 只有真正运行中的任务才被保留
                    # 检查任务是否存在且is_running属性为True
                    if hasattr(task, 'is_running') and task.is_running:
                        remaining_tasks.append(task)
                except Exception as e:
                    # 忽略任务状态检查错误，避免清理过程出错
                    global_logger.debug(f"检查任务状态时出错: {e}")
                    # 保留可能有问题的任务，避免误清理
                    remaining_tasks.append(task)
            
            self._tasks = remaining_tasks

    def create_save_task(
        self,
        file_path: str,
        data: Dict[str, Any],
        delay: float = 0.0,
        file_format: str = 'yaml',
    ) -> AsyncSaveTask:
        return AsyncSaveTask(file_path, data, self.signal, delay, file_format)

    def create_load_task(self, file_path: str, file_format: str = 'yaml') -> AsyncLoadTask:
        return AsyncLoadTask(file_path, self.signal, file_format)

    def load_history_data(
        self,
        tab_title: str,
        file_name: str,
        point_key: str,
        page: int = 1,
        page_size: int = 100,
        search_text: str = '',
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
        data_type: str = "point",
    ) -> None:
        self.submit_task(
            AsyncLoadHistoryTask(
                tab_title,
                file_name,
                point_key,
                self.signal,
                page,
                page_size,
                search_text,
                start_time,
                end_time,
                data_type=data_type,
            )
        )

    def get_signal(self) -> AsyncTaskFinishedSignal:
        return self.signal

    def cleanup(self):
        try:
            global_logger.debug("开始清理异步任务管理器资源")
            cancelled_count = self.cancel_all_tasks()
            global_logger.debug(f"已取消 {cancelled_count} 个任务")
            self._cleanup_finished_tasks()

            with self._tasks_lock:
                for task in self._tasks:
                    try:
                        task.cancel()
                    except Exception:
                        pass
                self._tasks.clear()
                self._tasks = None

            for signal_name in ('finished', 'loaded', 'history_loaded'):
                try:
                    getattr(self.signal, signal_name).disconnect()
                except TypeError:
                    pass
            self.signal = None
            self.thread_manager = None
            self.thread_pool = None
            global_logger.debug("异步任务管理器资源清理完成")
        except Exception as e:
            global_logger.error(f"清理异步任务管理器资源失败: {e}", exc_info=True)




# 创建全局异步任务管理器实例
global_task_manager = AsyncTaskManager()