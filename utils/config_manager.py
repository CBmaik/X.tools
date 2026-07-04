import yaml
import json
import os
import threading
from typing import Callable, Dict, Any, Optional

from utils.async_utils import run_async


class ConfigManager:
    """配置文件管理类，用于统一处理配置文件的加载、保存和管理"""

    # 类级别的缓存引用（优化：避免重复动态导入）
    _path_manager = None
    _logger = None

    @classmethod
    def _get_path_manager(cls):
        """缓存路径管理器引用（优化：只导入一次）"""
        if cls._path_manager is None:
            try:
                from utils.path_manager import global_path_manager
                cls._path_manager = global_path_manager
            except Exception:
                pass
        return cls._path_manager

    @classmethod
    def _get_logger(cls):
        """缓存logger引用（优化：只导入一次）"""
        if cls._logger is None:
            try:
                from utils.logger import global_logger
                cls._logger = global_logger
            except Exception:
                pass
        return cls._logger

    def __init__(self,
                 config_dir: str = None,
                 default_format: str = 'yaml'):
        """初始化配置管理类

        Args:
            config_dir: 配置文件目录，默认使用路径管理器提供的配置目录
            default_format: 默认配置文件格式，支持 'yaml' 或 'json'
        """
        path_manager = self._get_path_manager()
        self.config_dir = config_dir if config_dir else (path_manager.get_config_path() if path_manager else 'config')
        self.default_format = default_format.lower()
        self._lock = threading.Lock()
        
        # 配置缓存，避免重复加载
        self._config_cache = {}  # 格式: {config_path: (config_data, last_modified_time)}
        
        # 确保配置目录存在
        self.ensure_config_dir()
    
    def ensure_config_dir(self) -> None:
        """确保配置目录存在"""
        if not os.path.exists(self.config_dir):
            os.makedirs(self.config_dir)
    
    def get_config_path(self, 
                       filename: str,
                       file_format: Optional[str] = None) -> str:
        """获取配置文件的完整路径
        
        Args:
            filename: 文件名
            file_format: 文件格式，支持 'yaml' 或 'json'，默认使用类的default_format
            
        Returns:
            配置文件的完整路径
        """
        # 如果文件名已经包含扩展名，则直接使用
        if '.' in filename:
            return os.path.join(self.config_dir, filename)
        
        # 否则添加扩展名
        ext = file_format or self.default_format
        return os.path.join(self.config_dir, f"{filename}.{ext}")
    
    def load_config(self, 
                   filename: str,
                   default_config: Optional[Dict[str, Any]] = None,
                   file_format: Optional[str] = None) -> Dict[str, Any]:
        """同步加载配置文件
        
        Args:
            filename: 文件名
            default_config: 默认配置，如果配置文件不存在或加载失败则返回该值
            file_format: 文件格式，支持 'yaml' 或 'json'
            
        Returns:
            加载的配置字典
        """
        default_config = default_config or {}
        config_path = self.get_config_path(filename, file_format)
        
        with self._lock:  # 添加线程锁
            try:
                # 检查缓存
                if config_path in self._config_cache:
                    cached_config, last_modified = self._config_cache[config_path]
                    # 检查文件是否被修改
                    if os.path.exists(config_path) and os.path.getmtime(config_path) == last_modified:
                        # 缓存有效，直接返回
                        merged_config = {**default_config, **cached_config}
                        return merged_config
                
                if not os.path.exists(config_path):
                    return default_config
                
                # 读取文件
                with open(config_path, 'r', encoding='utf-8') as f:
                    if config_path.endswith('.json') or file_format == 'json':
                        config = json.load(f)
                    else:  # yaml
                        config = yaml.safe_load(f) or {}
                
                # 缓存配置
                last_modified = os.path.getmtime(config_path)
                self._config_cache[config_path] = (config, last_modified)
                
                # 合并默认配置和加载的配置
                merged_config = {**default_config, **config}
                return merged_config
            except Exception as e:
                logger = self._get_logger()
                if logger:
                    logger.error(f"加载配置文件失败: {config_path} - {e}")
                return default_config

    def load_config_async(self,
                          filename: str,
                          default_config: Optional[Dict[str, Any]] = None,
                          file_format: Optional[str] = None,
                          callback: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
        """异步加载配置文件
        
        Args:
            filename: 文件名
            default_config: 默认配置
            file_format: 文件格式
            callback: 回调函数，接收加载的配置字典
        """
        run_async(self.load_config, filename, default_config, file_format, callback=callback)
    
    def invalidate_cache(self,
                         filename: str,
                         file_format: Optional[str] = None) -> None:
        """Clear cached config for a file so the next load reads from disk."""
        config_path = self.get_config_path(filename, file_format)
        with self._lock:
            self._config_cache.pop(config_path, None)

    def load_config_raw(self,
                        filename: str,
                        file_format: Optional[str] = None) -> Dict[str, Any]:
        """Load on-disk config without default merge (for patch/save)."""
        self.invalidate_cache(filename, file_format)
        return self.load_config(filename, default_config={}, file_format=file_format)

    def patch_config(self,
                     filename: str,
                     updates: Dict[str, Any],
                     file_format: Optional[str] = None,
                     merge: bool = True) -> bool:
        """Merge updates into existing config then save (default). Set merge=False to replace."""
        if not updates:
            return True
        if merge:
            existing = self.load_config_raw(filename, file_format)
            merged = self.merge_configs(existing, updates)
            return self.save_config(filename, merged, file_format)
        return self.save_config(filename, updates, file_format)

    def save_config(self, 
                   filename: str,
                   config: Dict[str, Any],
                   file_format: Optional[str] = None,
                   merge: bool = False) -> bool:
        """同步保存配置文件
        
        Args:
            filename: 文件名
            config: 要保存的配置字典
            file_format: 文件格式，支持 'yaml' 或 'json'
            merge: 为 True 时先读盘再合并 updates，避免覆盖未传入的键
            
        Returns:
            保存成功返回 True，否则返回 False
        """
        if merge:
            return self.patch_config(filename, config, file_format=file_format, merge=True)
        config_path = self.get_config_path(filename, file_format)
        
        with self._lock:  # 添加线程锁
            try:
                # 确保目录存在
                self.ensure_config_dir()
                
                with open(config_path, 'w', encoding='utf-8') as f:
                    if config_path.endswith('.json') or file_format == 'json':
                        json.dump(config, f, ensure_ascii=False, indent=2)
                    else:  # yaml
                        yaml.dump(config, f, default_flow_style=False, allow_unicode=True)
                
                # 更新缓存
                last_modified = os.path.getmtime(config_path)
                self._config_cache[config_path] = (config, last_modified)
                
                return True
            except Exception as e:
                logger = self._get_logger()
                if logger:
                    logger.error(f"保存配置文件失败: {config_path} - {e}")
                return False

    def save_config_async(self,
                          filename: str,
                          config: Dict[str, Any],
                          file_format: Optional[str] = None,
                          merge: bool = False,
                          callback: Optional[Callable[[bool], None]] = None) -> None:
        """异步保存配置文件
        
        Args:
            filename: 文件名
            config: 要保存的配置字典
            file_format: 文件格式
            merge: 是否合并
            callback: 回调函数，接收保存结果
        """
        run_async(self.save_config, filename, config, file_format, merge, callback=callback)

    def update_cache(self,
                     filename: str,
                     config: Dict[str, Any],
                     file_format: Optional[str] = None) -> None:
        """仅更新内存缓存，不写盘（供 DebouncedConfigWriter 等热路径使用）。"""
        config_path = self.get_config_path(filename, file_format)
        with self._lock:
            self._config_cache[config_path] = (config, os.path.getmtime(config_path) if os.path.exists(config_path) else 0.0)
    

    
    def merge_configs(self, 
                     base_config: Dict[str, Any],
                     update_config: Dict[str, Any]) -> Dict[str, Any]:
        """合并配置字典，支持嵌套字典
        
        Args:
            base_config: 基础配置
            update_config: 要合并的配置
            
        Returns:
            合并后的配置字典
        """
        result = base_config.copy()
        
        for key, value in update_config.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                # 递归合并嵌套字典
                result[key] = self.merge_configs(result[key], value)
            else:
                # 直接替换值
                result[key] = value
        
        return result
    



# 创建全局配置管理器实例（添加容错处理 - 问题12修复）
try:
    global_config_manager = ConfigManager()
except Exception as e:
    print(f"[ERROR] Failed to initialize ConfigManager: {e}")
    # 提供一个最小化的备用配置管理器
    class FallbackConfigManager:
        def __init__(self):
            import os
            self.config_dir = os.path.join(os.getcwd(), 'config')
            self.default_format = 'json'
            self._config_cache = {}
            self._lock = __import__('threading').Lock()

        def get_config_path(self, filename, file_format=None):
            if '.' in filename:
                return os.path.join(self.config_dir, filename)
            ext = file_format or self.default_format
            return os.path.join(self.config_dir, f"{filename}.{ext}")

        def load_config(self, filename, default_config=None, file_format=None):
            default_config = default_config or {}
            config_path = self.get_config_path(filename, file_format)
            try:
                if not os.path.exists(config_path):
                    return default_config
                import json
                with open(config_path, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                return {**default_config, **config}
            except Exception:
                return default_config

        def save_config(self, filename, config, file_format=None):
            config_path = self.get_config_path(filename, file_format)
            try:
                os.makedirs(self.config_dir, exist_ok=True)
                import json
                with open(config_path, 'w', encoding='utf-8') as f:
                    json.dump(config, f, ensure_ascii=False, indent=2)
                return True
            except Exception:
                return False

        def merge_configs(self, base, update):
            result = base.copy()
            for k, v in update.items():
                if k in result and isinstance(result[k], dict) and isinstance(v, dict):
                    result[k] = self.merge_configs(result[k], v)
                else:
                    result[k] = v
            return result

        def invalidate_cache(self, filename, file_format=None):
            pass

        def load_config_raw(self, filename, file_format=None):
            return self.load_config(filename, default_config={}, file_format=file_format)

        def patch_config(self, filename, updates, file_format=None, merge=True):
            if merge:
                existing = self.load_config_raw(filename, file_format)
                merged = self.merge_configs(existing, updates)
                return self.save_config(filename, merged, file_format)
            return self.save_config(filename, updates, file_format)
    global_config_manager = FallbackConfigManager()