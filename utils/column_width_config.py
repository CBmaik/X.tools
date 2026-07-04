import time
from typing import Optional, List


class ColumnWidthConfig:
    CONFIG_FILE = "column_widths.json"
    
    def __init__(self):
        try:
            from utils.config_manager import global_config_manager
            self._config_manager = global_config_manager
        except Exception:
            self._config_manager = None
        self._width_cache = {}
    
    def save_column_widths(self, file_name: str, data_type: str, widths: List[int]) -> None:
        if not self._config_manager:
            return
        try:
            config = self._config_manager.load_config(self.CONFIG_FILE, {})
            
            if file_name not in config:
                config[file_name] = {}
            
            config[file_name][data_type] = {
                'widths': widths,
                'timestamp': time.time()
            }
            
            self._config_manager.save_config(self.CONFIG_FILE, config, file_format='json')
            self._width_cache[(file_name, data_type)] = widths
        except Exception:
            pass
    
    def load_column_widths(self, file_name: str, data_type: str) -> Optional[List[int]]:
        cache_key = (file_name, data_type)
        if cache_key in self._width_cache:
            return self._width_cache[cache_key]
        
        if not self._config_manager:
            return None
        
        try:
            config = self._config_manager.load_config(self.CONFIG_FILE, {})
            if file_name in config and data_type in config[file_name]:
                widths = config[file_name][data_type].get('widths')
                if widths and isinstance(widths, list):
                    self._width_cache[cache_key] = widths
                    return widths
        except Exception:
            pass
        
        return None


try:
    global_column_width_config = ColumnWidthConfig()
except Exception:
    global_column_width_config = None
