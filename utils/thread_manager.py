from PyQt6.QtCore import QThreadPool, QRunnable
import threading
import time
import psutil
from typing import Dict
from utils.logger import global_logger


class ThreadManager:
    """
    线程管理器，负责统一管理所有线程和线程池
    - 提供线程池管理
    - 提供线程状态监控和管理接口
    - 实现线程资源的自动回收
    - 智能线程数计算和调整
    - 逻辑闭环处理和自我修复
    """
    
    # 版本信息
    VERSION = "1.1.0"
    """线程管理器版本"""
    
    # 配置常量
    DEFAULT_BATCH_SIZE = 5  # 默认批处理大小
    DEFAULT_BATCH_INTERVAL = 0.1  # 默认批处理间隔（秒）

    def __init__(self):
        """初始化线程管理器"""
        # 获取全局线程池实例
        self.thread_pool = QThreadPool.globalInstance()

        # 系统信息获取（添加容错处理）
        try:
            self.cpu_count = psutil.cpu_count() or 4  # 提供默认值
            self.total_memory = psutil.virtual_memory().total / (1024 * 1024 * 1024) or 8.0
        except Exception as e:
            self.cpu_count = 4  # 默认值
            self.total_memory = 8.0  # 默认8GB
            global_logger.warning(f"获取系统信息失败，使用默认值: {e}")
        
        # 线程池配置
        self.min_thread_count = max(2, min(4, self.cpu_count))  # 最小线程数
        self.calculate_max_threads()  # 智能计算最大线程数
        self.thread_pool.setMaxThreadCount(self.max_thread_count)
        
        # 线程管理
        self._threads = []  # 活跃线程列表
        self._threads_lock = threading.Lock()
        
        # 任务管理
        self._tasks = []  # 活跃任务列表
        self._tasks_lock = threading.Lock()
        
        # 任务队列管理
        self._task_queue = []  # 任务队列
        self._task_queue_lock = threading.Lock()
        self._queue_processing = False
        
        # 任务批处理配置
        self.batch_size = self.DEFAULT_BATCH_SIZE  # 批处理大小
        self.batch_interval = self.DEFAULT_BATCH_INTERVAL  # 批处理间隔（秒）

        # 监控线程控制
        self._is_shutdown = False  # 关闭标志位
        self._shutdown_event = threading.Event()  # 关闭事件（用于可中断的等待）
        self._monitoring_thread = None  # 监控线程引用
        self._monitor_started_at = time.time()
        self._last_cpu_warning_at = 0.0
        self._last_mem_warning_at = 0.0

        global_logger.info(
            f"线程管理器初始化完成，版本: {self.VERSION}, "
            f"最大线程数: {self.max_thread_count}, "
            f"CPU核心数: {self.cpu_count}, "
            f"内存: {self.total_memory:.2f}GB"
        )
    
    def _read_system_load(self) -> tuple[float, float]:
        """非阻塞读取系统 CPU/内存占用（统一 SystemMetrics 快照）。"""
        try:
            from utils.system_metrics import global_system_metrics

            snap = global_system_metrics.snapshot()
            self.last_cpu_load = snap.cpu_percent
            self.last_cpu_load_time = snap.timestamp
            return snap.cpu_percent, snap.mem_percent
        except Exception as e:
            global_logger.warning(f"获取系统资源信息失败: {e}")
            return 0.0, 0.0

    def calculate_max_threads(self):
        """
        智能计算最大线程数
        - 基于CPU核心数
        - 基于内存大小
        - 基于系统负载
        """
        # 基础线程数 = CPU核心数
        base_threads = self.cpu_count
        
        # 内存因子：内存越大，可支持更多线程
        memory_factor = min(1.5, self.total_memory / 8)  # 8GB内存为基准
        
        # 系统负载因子：根据当前CPU负载调整（使用缓存快照，不阻塞 GUI/监控线程）
        cpu_load, _ = self._read_system_load()
        self.last_cpu_load = cpu_load
        self.last_cpu_load_time = time.time()
        
        load_factor = max(0.5, min(1.0, 1 - (cpu_load / 100)))
        
        # 计算最大线程数
        calculated_max = int(base_threads * memory_factor * load_factor)
        
        # 限制范围：最小2，最大不超过CPU核心数的2倍
        self.max_thread_count = max(self.min_thread_count, min(calculated_max, self.cpu_count * 2))
        
        # 确保至少有2个线程
        self.max_thread_count = max(2, self.max_thread_count)
        
        # 使用节流日志（每10秒最多输出1次）
        from utils.logger import throttled_debug_log
        throttled_debug_log(f"智能计算最大线程数: {self.max_thread_count} (基础: {base_threads}, 内存因子: {memory_factor:.2f}, 负载因子: {load_factor:.2f})", interval_sec=10)
    
    def submit_task(self, task: QRunnable):
        """
        提交任务到线程池
        
        Args:
            task: 要执行的任务
        """
        # 添加任务到队列
        with self._task_queue_lock:
            self._task_queue.append(task)
        
        # 处理任务队列
        self._process_task_queue()
    
    def _process_task_queue(self):
        """
        处理任务队列，实现任务批处理

        持续排空队列直至为空；批间保留原有间隔，避免突发任务积压后只处理首批就退出。
        处理期间若有新任务入队，在 finally 中二次检查并继续调度。
        """
        if self._queue_processing:
            return

        self._queue_processing = True

        try:
            while not self._is_shutdown:
                with self._task_queue_lock:
                    if not self._task_queue:
                        break
                    tasks_to_process = self._task_queue[:self.batch_size]
                    self._task_queue = self._task_queue[self.batch_size:]

                for task in tasks_to_process:
                    try:
                        if self._is_shutdown:
                            break
                        self.thread_pool.start(task)
                        with self._tasks_lock:
                            self._tasks.append(task)
                    except Exception as e:
                        global_logger.error(f"提交任务到线程池失败: {e}", exc_info=True)

                self._cleanup_finished_tasks()

                with self._task_queue_lock:
                    has_more = bool(self._task_queue)
                if not has_more:
                    break
                time.sleep(self.batch_interval)
        except Exception as e:
            global_logger.error(f"处理任务队列失败: {e}", exc_info=True)
        finally:
            self._queue_processing = False
            if not self._is_shutdown:
                with self._task_queue_lock:
                    pending = bool(self._task_queue)
                if pending:
                    self._process_task_queue()
    
    def cancel_all_tasks(self) -> int:
        """
        取消所有正在运行的任务
        
        Returns:
            int: 成功取消的任务数
        """
        cancelled_count = 0
        
        with self._tasks_lock:
            for task in self._tasks:
                if hasattr(task, 'cancel') and callable(task.cancel):
                    if task.cancel():
                        cancelled_count += 1
        
        global_logger.debug(f"已取消 {cancelled_count} 个任务")
        return cancelled_count
    
    def _cleanup_finished_tasks(self):
        """
        清理已完成的任务
        """
        with self._tasks_lock:
            # 移除已完成的任务
            # 注意：这里需要根据具体任务类型判断任务是否已完成
            # 对于AsyncTask类型的任务，可以通过is_running属性判断
            self._tasks = [task for task in self._tasks if hasattr(task, 'is_running') and task.is_running]
    
    def get_thread_pool_status(self, *, include_system_load: bool = True) -> Dict:
        """
        获取线程池当前状态

        Args:
            include_system_load: 是否附带 CPU/内存占用。UI 状态栏仅需线程数时可设为 False。
        """
        # 检查线程池对象是否有效
        if self._is_shutdown:
            return {
                'active_threads': 0,
                'max_threads': 0,
                'wait_for_threads': True,
                'task_count': 0,
                'queue_size': 0,
                'cpu_load': 0,
                'memory_usage': 0,
                'system_cpu_count': self.cpu_count,
                'system_memory_gb': self.total_memory,
                'status': 'shutdown'
            }

        try:
            # 使用 sip.isdeleted() 检查Qt对象是否已被删除
            from PyQt6 import sip
            if sip.isdeleted(self.thread_pool):
                global_logger.warning("QThreadPool对象已被删除，返回默认状态")
                return {
                    'active_threads': 0,
                    'max_threads': 0,
                    'wait_for_threads': True,
                    'task_count': 0,
                    'queue_size': 0,
                    'cpu_load': 0,
                    'memory_usage': 0,
                    'system_cpu_count': self.cpu_count,
                    'system_memory_gb': self.total_memory,
                    'status': 'deleted'
                }
        except Exception as e:
            global_logger.warning(f"检查QThreadPool对象状态失败: {e}")

        # 获取系统资源使用情况（可选；默认走 ResourceManager 非阻塞缓存）
        if include_system_load:
            cpu_load, memory_usage = self._read_system_load()
        else:
            cpu_load, memory_usage = 0, 0
        
        return {
            'active_threads': self.thread_pool.activeThreadCount(),
            'max_threads': self.thread_pool.maxThreadCount(),
            'wait_for_threads': self.thread_pool.waitForDone(0),  # 立即返回，不阻塞
            'task_count': len(self._tasks),
            'queue_size': len(self._task_queue),
            'cpu_load': cpu_load,
            'memory_usage': memory_usage,
            'system_cpu_count': self.cpu_count,
            'system_memory_gb': self.total_memory
        }
    
    def shutdown_monitoring(self):
        """
        安全地停止监控线程
        """
        global_logger.info("开始停止线程池监控")

        # 设置关闭标志位和事件
        self._is_shutdown = True
        self._shutdown_event.set()  # ✅ 立即唤醒可能正在sleep的监控线程

        # 等待监控线程退出（最多等待5秒，比原来10秒更短）
        if self._monitoring_thread and self._monitoring_thread.is_alive():
            self._monitoring_thread.join(timeout=5)
            if self._monitoring_thread.is_alive():
                global_logger.warning("监控线程未能在超时时间内退出")
            else:
                global_logger.info("监控线程已安全退出")

        self._monitoring_thread = None
        global_logger.info("线程池监控已停止")

    def shutdown(self, wait: bool = True):
        """
        关闭线程池

        Args:
            wait: 是否等待所有任务完成
        """
        global_logger.info(f"关闭线程池，等待所有任务完成: {wait}")

        # 先停止监控线程
        self.shutdown_monitoring()

        # 取消所有任务
        self.cancel_all_tasks()

        # 等待所有任务完成
        if wait:
            try:
                from PyQt6 import sip
                if not sip.isdeleted(self.thread_pool):
                    # 最多等待5秒
                    self.thread_pool.waitForDone(5000)
            except Exception as e:
                global_logger.warning(f"等待线程池任务完成失败: {e}")

        global_logger.info("线程池已关闭")
    
    def start_monitoring(self):
        """
        启动线程池监控
        启动一个守护线程，定期检查线程池状态并执行自我修复
        """
        # 创建监控线程
        self._monitoring_thread = threading.Thread(target=self._monitor_thread_pool, daemon=True)
        self._monitoring_thread.start()
        global_logger.info("线程池监控已启动")
    
    def _monitor_thread_pool(self):
        """
        线程池监控线程
        实现逻辑闭环处理
        """
        global_logger.info("线程池监控线程已启动")

        while not self._is_shutdown:
            try:
                # ✅ 使用event.wait()替代time.sleep()，可以被立即中断
                # 每30秒检查一次，但可以通过shutdown_event立即唤醒
                if self._shutdown_event.wait(timeout=30):
                    # 如果返回True，说明事件被触发（收到关闭信号）
                    break

                # 检查是否应该退出（双重检查）
                if self._is_shutdown:
                    break

                # 检查线程池状态（监控循环已有 SystemMetrics 快照，无需重复采样 CPU/内存）
                status = self.get_thread_pool_status(include_system_load=False)

                # 如果线程池已被删除或已关闭，停止监控
                if status.get('status') in ['shutdown', 'deleted']:
                    global_logger.warning(f"线程池状态异常: {status.get('status')}，停止监控")
                    break

                # 分析状态
                self._analyze_status(status)

                # 执行自我修复
                self._self_heal()

            except Exception as e:
                global_logger.error(f"监控线程池失败: {e}", exc_info=True)
                # ✅ 使用短时间的event.wait()替代time.sleep()
                if not self._shutdown_event.wait(timeout=5):
                    pass  # 正常超时，继续循环

        global_logger.info("线程池监控线程已退出")
    
    def _analyze_status(self, status):
        """
        分析线程池状态
        
        Args:
            status: 线程池状态信息
        """
        from utils.observability import (
            collect_runtime_context,
            format_cpu_alert_message,
            format_observability_suffix,
        )
        from utils.system_metrics import global_system_metrics

        now = time.time()
        startup_grace = 30.0
        warn_throttle = 120.0

        snap = global_system_metrics.snapshot()
        ctx = None
        past_grace = now - self._monitor_started_at > startup_grace

        def _obs_suffix() -> str:
            nonlocal ctx
            if ctx is None:
                ctx = collect_runtime_context(include_system_metrics=False)
            return format_observability_suffix(ctx)

        if (
            snap.is_sustained_high_cpu
            and past_grace
            and now - self._last_cpu_warning_at > warn_throttle
        ):
            self._last_cpu_warning_at = now
            if ctx is None:
                ctx = collect_runtime_context(include_system_metrics=False)
            global_logger.warning(
                format_cpu_alert_message(
                    system_cpu=snap.cpu_percent,
                    process_cpu=snap.process_cpu_percent,
                    alert_kind="system",
                    ctx=ctx,
                )
            )
        elif (
            snap.is_sustained_high_process_cpu
            and past_grace
            and now - self._last_cpu_warning_at > warn_throttle
        ):
            self._last_cpu_warning_at = now
            if ctx is None:
                ctx = collect_runtime_context(include_system_metrics=False)
            global_logger.warning(
                format_cpu_alert_message(
                    system_cpu=snap.cpu_percent,
                    process_cpu=snap.process_cpu_percent,
                    alert_kind="process",
                    ctx=ctx,
                )
            )

        memory_usage = snap.mem_percent
        if (
            memory_usage > 90
            and past_grace
            and now - self._last_mem_warning_at > warn_throttle
        ):
            self._last_mem_warning_at = now
            global_logger.warning(
                f"内存使用过高: {memory_usage}% "
                f"(process={snap.process_cpu_percent:.1f}% "
                f"system={snap.cpu_percent:.1f}%) "
                f"({_obs_suffix()})"
            )
        
        if status['queue_size'] > 50:
            global_logger.warning(
                f"任务队列积压严重: {status['queue_size']} 个任务 "
                f"(active_threads={status.get('active_threads', 0)}) "
                f"({_obs_suffix()})"
            )
        
        if status['active_threads'] == 0 and status['queue_size'] > 0:
            global_logger.warning(
                f"任务队列不为空但无活跃线程 "
                f"({_obs_suffix()})"
            )
    
    def _self_heal(self):
        """
        自我修复机制
        """
        try:
            # 检查线程池是否正常工作
            if not self.thread_pool:
                global_logger.error("线程池未初始化")
                return
            
            # 检查并清理任务队列（高水位裁剪，保留较新任务）
            trim_high = 200
            trim_keep = 100
            try:
                import os
                trim_high = max(50, int(os.environ.get("MQTT_THREAD_QUEUE_TRIM_HIGH", "200")))
                trim_keep = max(25, int(os.environ.get("MQTT_THREAD_QUEUE_TRIM_KEEP", "100")))
            except (TypeError, ValueError):
                pass
            with self._task_queue_lock:
                if len(self._task_queue) > trim_high:
                    removed_count = len(self._task_queue) - trim_keep
                    self._task_queue = self._task_queue[-trim_keep:]
                    global_logger.warning(
                        f"任务队列过长({trim_high}+)，裁剪保留最新 {trim_keep} 个，"
                        f"丢弃 {removed_count} 个"
                    )
            
            # 检查并清理任务列表
            self._cleanup_finished_tasks()
            
            # 重新计算最大线程数（采样走 SystemMetrics 缓存，不重复 psutil）
            self.calculate_max_threads()
            
        except Exception as e:
            global_logger.error(f"自我修复失败: {e}", exc_info=True)
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            global_logger.debug("开始清理线程管理器资源")
            
            # 取消所有任务
            cancelled_count = self.cancel_all_tasks()
            global_logger.debug(f"已取消 {cancelled_count} 个任务")
            
            # 清理任务列表
            self._cleanup_finished_tasks()
            
            # 清理线程列表
            if hasattr(self, '_threads') and self._threads:
                with self._threads_lock:
                    self._threads.clear()
                    self._threads = None
            
            # 清理任务列表
            if hasattr(self, '_tasks') and self._tasks:
                with self._tasks_lock:
                    for task in self._tasks:
                        try:
                            if hasattr(task, 'cancel'):
                                task.cancel()
                        except Exception:
                            pass
                    self._tasks.clear()
                    self._tasks = None
            
            # 清理监控线程
            if hasattr(self, '_monitoring_thread') and self._monitoring_thread:
                # 监控线程是守护线程，会自动退出
                self._monitoring_thread = None
            
            # 清理线程池引用（不销毁全局线程池）
            self.thread_pool = None
            
            # 记录清理后的状态
            global_logger.debug("线程管理器资源清理完成")
        except Exception as e:
            global_logger.error(f"清理线程管理器资源失败: {e}", exc_info=True)


# 创建全局线程管理器实例
global_thread_manager = ThreadManager()
