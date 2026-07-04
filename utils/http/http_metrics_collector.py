from dataclasses import dataclass, field
from collections import defaultdict
import threading
from typing import Dict, Any, Optional

@dataclass
class RequestMetrics:
    """请求指标数据类"""
    request_count: int = 0
    success_count: int = 0
    failure_count: int = 0
    total_response_time: float = 0.0
    min_response_time: float = float('inf')
    max_response_time: float = 0.0
    status_codes: Dict[int, int] = field(default_factory=lambda: defaultdict(int))
    errors: Dict[str, int] = field(default_factory=lambda: defaultdict(int))
    
    def record_request(self, response_time: float, status_code: Optional[int] = None, error: Optional[str] = None):
        """记录请求指标"""
        self.request_count += 1
        self.total_response_time += response_time
        
        if response_time < self.min_response_time:
            self.min_response_time = response_time
        if response_time > self.max_response_time:
            self.max_response_time = response_time
        
        if status_code is not None:
            if 200 <= status_code < 400:
                self.success_count += 1
            else:
                self.failure_count += 1
            self.status_codes[status_code] += 1
        
        if error:
            self.failure_count += 1
            self.errors[error] += 1
    
    @property
    def avg_response_time(self) -> float:
        """平均响应时间（毫秒）"""
        if self.request_count == 0:
            return 0.0
        return self.total_response_time / self.request_count
    
    @property
    def success_rate(self) -> float:
        """成功率"""
        if self.request_count == 0:
            return 0.0
        return (self.success_count / self.request_count) * 100
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'request_count': self.request_count,
            'success_count': self.success_count,
            'failure_count': self.failure_count,
            'avg_response_time_ms': round(self.avg_response_time, 2),
            'min_response_time_ms': round(self.min_response_time, 2) if self.min_response_time != float('inf') else 0,
            'max_response_time_ms': round(self.max_response_time, 2),
            'success_rate': round(self.success_rate, 2),
            'status_codes': dict(self.status_codes),
            'errors': dict(self.errors)
        }

class HttpMetricsCollector:
    """HTTP请求指标收集器"""
    
    def __init__(self):
        # 类级别的全局指标
        self._global_metrics = RequestMetrics()
        self._metrics_lock = threading.Lock()
    
    def record_request(self, method: str, url: str, response_time: float, 
                       status_code: Optional[int] = None, error: Optional[str] = None):
        """记录请求指标"""
        # 记录到全局指标（线程安全）
        with self._metrics_lock:
            self._global_metrics.record_request(response_time, status_code, error)
    
    def get_global_metrics(self) -> Dict[str, Any]:
        """获取全局性能指标"""
        with self._metrics_lock:
            return self._global_metrics.to_dict()
    
    def reset_global_metrics(self):
        """重置全局性能指标"""
        with self._metrics_lock:
            self._global_metrics = RequestMetrics()

# 创建全局指标收集器实例
global_http_metrics_collector = HttpMetricsCollector()