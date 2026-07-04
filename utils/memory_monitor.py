"""
内存监控器
用于实时监控应用程序内存使用情况，检测内存泄漏，自动触发清理
"""
import threading
import time
import gc
import os
from typing import Dict, Any, Optional, List, Callable
from dataclasses import dataclass
from collections import deque
from utils.logger import global_logger

# 尝试导入psutil，如果不存在则使用备用方法
try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False
    global_logger.warning("psutil未安装，内存监控功能将受限")


@dataclass
class MemorySnapshot:
    """内存快照"""
    timestamp: float
    rss_mb: float  # 实际使用内存（MB）
    vms_mb: float  # 虚拟内存（MB）
    percent: float  # 内存使用百分比
    gc_objects: int  # GC对象数量


class MemoryMonitor:
    """
    内存监控器

    功能：
    1. 实时监控内存使用
    2. 检测内存增长趋势
    3. 自动触发清理
    4. 生成内存报告
    """

    _instance = None
    _lock = threading.Lock()
    _initialized = False  # 添加类级别的初始化标志

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        # 使用类级别的锁确保只有一个线程能执行初始化
        with self.__class__._lock:
            if MemoryMonitor._initialized:
                return
        
        # 配置
        from utils.runtime_tuning import memory_monitor_sampling_interval_sec

        self._sampling_interval = memory_monitor_sampling_interval_sec()
        self._history_size = 480  # 保留2小时的采样数据（480 * 15秒）
        self._warning_threshold = 400  # 警告阈值（MB）
        self._critical_threshold = 800  # 严重阈值（MB）
        self._growth_threshold = 80  # 增长阈值（MB/小时）
        
        # 历史数据
        self._history: deque = deque(maxlen=self._history_size)
        self._history_lock = threading.Lock()
        
        # 基线内存
        self._baseline_memory = 0
        self._peak_memory = 0
        
        # 回调函数
        self._warning_callbacks: List[Callable] = []
        self._critical_callbacks: List[Callable] = []
        self._cleanup_callbacks: List[Callable] = []
        
        # 组件内存监控
        self._component_memory: Dict[str, Dict[str, Any]] = {}
        self._component_lock = threading.Lock()
        
        # 控制
        self._running = False
        self._monitor_thread: Optional[threading.Thread] = None
        
        # 统计
        self._stats = {
            'total_samples': 0,
            'warning_count': 0,
            'critical_count': 0,
            'cleanup_count': 0
        }
        self._stats_lock = threading.Lock()
        
        self._last_growth_warning_time = 0

        # 内存查询缓存（减少系统调用频率）
        self._cache_ttl = 10  # 缓存有效期（秒）
        self._cached_memory = None
        self._cache_timestamp = 0
        self._cache_lock = threading.Lock()

        # 标记初始化完成（在锁内设置）
        MemoryMonitor._initialized = True

        global_logger.info("内存监控器初始化完成")
    
    def start(self):
        """启动内存监控"""
        if self._running:
            return
        
        self._running = True
        
        # 记录基线内存
        snapshot = self._take_snapshot()
        if snapshot:
            self._baseline_memory = snapshot.rss_mb
            self._peak_memory = snapshot.rss_mb
        
        # 启动监控线程
        self._monitor_thread = threading.Thread(target=self._monitor_task, daemon=True)
        self._monitor_thread.start()

        try:
            import utils.log.log_memory_guard  # noqa: F401 — 注册日志 UI 内存回收钩子
        except Exception:
            pass
        
        global_logger.info("内存监控已启动")
    
    def stop(self):
        """停止内存监控"""
        self._running = False
        if self._monitor_thread:
            self._monitor_thread.join(timeout=5)
        global_logger.info("内存监控已停止")
    
    def _take_snapshot(self) -> Optional[MemorySnapshot]:
        """获取内存快照"""
        try:
            if HAS_PSUTIL:
                process = psutil.Process(os.getpid())
                memory_info = process.memory_info()
                memory_percent = process.memory_percent()
                
                # 确保使用正确的进程ID
                os.getpid()
                
                return MemorySnapshot(
                    timestamp=time.time(),
                    rss_mb=memory_info.rss / 1024 / 1024,
                    vms_mb=memory_info.vms / 1024 / 1024,
                    percent=memory_percent,
                    gc_objects=len(gc.get_objects())
                )
            else:
                # 备用方法：仅统计GC对象
                return MemorySnapshot(
                    timestamp=time.time(),
                    rss_mb=0,
                    vms_mb=0,
                    percent=0,
                    gc_objects=len(gc.get_objects())
                )
        except Exception as e:
            global_logger.error(f"获取内存快照失败: {e}")
            return None
    
    def _monitor_task(self):
        """监控任务"""
        while self._running:
            try:
                # 获取快照
                snapshot = self._take_snapshot()
                if snapshot:
                    with self._history_lock:
                        self._history.append(snapshot)
                    
                    with self._stats_lock:
                        self._stats['total_samples'] += 1
                    
                    # 更新峰值
                    if snapshot.rss_mb > self._peak_memory:
                        self._peak_memory = snapshot.rss_mb
                    
                    # 检查阈值
                    try:
                        self._check_thresholds(snapshot)
                    except Exception as e:
                        global_logger.error(f"检查内存阈值失败: {e}")
                    
                    # 检查增长趋势
                    try:
                        self._check_growth_trend()
                    except Exception as e:
                        global_logger.error(f"检查内存增长趋势失败: {e}")
                
                time.sleep(self._sampling_interval)
            except Exception as e:
                global_logger.error(f"内存监控任务失败: {e}")
                time.sleep(self._sampling_interval)
    
    def _check_thresholds(self, snapshot: MemorySnapshot):
        """检查内存阈值"""
        # 检查警告阈值
        if snapshot.rss_mb > self._warning_threshold:
            with self._stats_lock:
                self._stats['warning_count'] += 1
            
            global_logger.warning(f"内存使用超过警告阈值: {snapshot.rss_mb:.1f}MB > {self._warning_threshold}MB")
            
            # 触发警告回调
            for callback in self._warning_callbacks:
                try:
                    callback(snapshot)
                except Exception as e:
                    global_logger.error(f"警告回调执行失败: {e}")
        
        # 检查严重阈值
        if snapshot.rss_mb > self._critical_threshold:
            with self._stats_lock:
                self._stats['critical_count'] += 1
            
            global_logger.critical(f"内存使用超过严重阈值: {snapshot.rss_mb:.1f}MB > {self._critical_threshold}MB")
            
            # 触发严重回调
            for callback in self._critical_callbacks:
                try:
                    callback(snapshot)
                except Exception as e:
                    global_logger.error(f"严重回调执行失败: {e}")
            
            self._auto_cleanup(snapshot)
    
    def _check_growth_trend(self):
        with self._history_lock:
            if len(self._history) < 6:
                return
            
            window_size = min(10, len(self._history))
            first_snapshot = self._history[-window_size]
            last_snapshot = self._history[-1]
        
        time_diff_hours = (last_snapshot.timestamp - first_snapshot.timestamp) / 3600
        if time_diff_hours < 0.1:
            return
        
        memory_diff = last_snapshot.rss_mb - first_snapshot.rss_mb
        growth_rate = memory_diff / time_diff_hours
        
        if growth_rate > self._growth_threshold:
            current_time = time.time()
            if current_time - self._last_growth_warning_time > 60:
                global_logger.warning(f"内存增长过快: {growth_rate:.1f}MB/小时")
                self._last_growth_warning_time = current_time
    
    def _auto_cleanup(self, snapshot=None):
        global_logger.info("触发自动内存清理")
        
        with self._stats_lock:
            self._stats['cleanup_count'] += 1
        
        self.force_gc()
        
        for callback in self._cleanup_callbacks:
            try:
                callback()
            except Exception as e:
                global_logger.error(f"清理回调执行失败: {e}")
        
        if snapshot is None:
            snapshot = self._take_snapshot()
        
        if snapshot and snapshot.rss_mb > self._critical_threshold:
            global_logger.warning(f"执行严重级别清理，当前内存: {snapshot.rss_mb:.1f}MB")
            with self._component_lock:
                self._component_memory.clear()
    
    def force_gc(self):
        """强制垃圾回收"""
        global_logger.debug("执行强制垃圾回收")
        
        # 执行3代垃圾回收
        gc.collect(0)
        gc.collect(1)
        gc.collect(2)
        
        # 记录清理后的内存
        snapshot = self._take_snapshot()
        if snapshot:
            global_logger.debug(f"垃圾回收后内存: {snapshot.rss_mb:.1f}MB")
    
    def get_current_memory(self) -> Dict[str, float]:
        """获取当前内存使用情况（进程 RSS + SystemMetrics 系统内存快照）。"""
        import time
        current_time = time.time()
        
        # 检查缓存是否有效（线程安全）
        with self._cache_lock:
            if (self._cached_memory and 
                current_time - self._cache_timestamp < self._cache_ttl):
                return self._cached_memory.copy()  # 返回副本防止外部修改
        
        # 缓存过期或无效，重新获取数据
        snapshot = self._take_snapshot()
        if snapshot:
            current_pid = os.getpid()
            system_mem_percent = snapshot.percent
            try:
                from utils.system_metrics import global_system_metrics

                system_mem_percent = global_system_metrics.snapshot().mem_percent
            except Exception:
                pass
            result = {
                'rss_mb': snapshot.rss_mb,
                'vms_mb': snapshot.vms_mb,
                'percent': system_mem_percent,
                'process_percent': snapshot.percent,
                'gc_objects': snapshot.gc_objects,
                'pid': current_pid
            }
            
            # 更新缓存（线程安全）
            with self._cache_lock:
                self._cached_memory = result.copy()
                self._cache_timestamp = current_time
            
            return result
        
        return {}
    
    def get_memory_report(self) -> Dict[str, Any]:
        """获取内存使用报告"""
        current = self.get_current_memory()
        
        with self._history_lock:
            history_list = list(self._history)
        
        with self._stats_lock:
            stats = self._stats.copy()
        
        # 计算统计信息
        if history_list:
            rss_values = [s.rss_mb for s in history_list if s.rss_mb > 0]
            if rss_values:
                avg_memory = sum(rss_values) / len(rss_values)
                min_memory = min(rss_values)
                max_memory = max(rss_values)
            else:
                avg_memory = min_memory = max_memory = 0
        else:
            avg_memory = min_memory = max_memory = 0
        
        # 获取组件内存信息
        components_memory = self.get_all_components_memory()
        
        return {
            'current': current,
            'baseline_mb': self._baseline_memory,
            'peak_mb': self._peak_memory,
            'average_mb': avg_memory,
            'min_mb': min_memory,
            'max_mb': max_memory,
            'stats': stats,
            'sample_count': len(history_list),
            'components': components_memory
        }
    
    def get_all_components_memory(self) -> Dict[str, Dict[str, Any]]:
        """获取所有组件的内存使用信息"""
        with self._component_lock:
            return self._component_memory.copy()
    
    def on_cleanup(self, callback: Callable):
        """注册清理回调"""
        self._cleanup_callbacks.append(callback)

    def on_warning(self, callback: Callable):
        """注册内存警告阈值回调"""
        self._warning_callbacks.append(callback)
    
    def cleanup(self):
        """清理资源"""
        self.stop()
        
        with self._history_lock:
            self._history.clear()
        
        self._warning_callbacks.clear()
        self._critical_callbacks.clear()
        self._cleanup_callbacks.clear()
        
        global_logger.info("内存监控器清理完成")


# 创建全局内存监控器实例（添加容错处理）
try:
    global_memory_monitor = MemoryMonitor()
except Exception as e:
    print(f"[ERROR] Failed to initialize MemoryMonitor: {e}")
    # 提供一个最小化的备用内存监控器
    class FallbackMemoryMonitor:
        def start(self): pass
        def stop(self): pass
        def get_current_memory(self): return {}
        def get_memory_report(self): return {}
        def cleanup(self): pass
    global_memory_monitor = FallbackMemoryMonitor()


# 便捷函数
def start_memory_monitor():
    """启动内存监控"""
    global_memory_monitor.start()


def stop_memory_monitor():
    """停止内存监控"""
    global_memory_monitor.stop()


def get_memory_report() -> Dict[str, Any]:
    """获取内存报告"""
    return global_memory_monitor.get_memory_report()


def force_gc():
    """强制垃圾回收"""
    global_memory_monitor.force_gc()
