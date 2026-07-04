import os
import shutil
from PyQt6.QtCore import QObject
from utils.path_manager import global_path_manager


class FolderManager(QObject):
    """文件夹管理服务，负责管理MessageBody和config文件夹"""

    def __init__(self, messagebody_dir: str = None, config_dir: str = None):
        """初始化文件夹管理器

        Args:
            messagebody_dir: MessageBody文件夹路径，如果为None则使用路径管理器获取
            config_dir: config文件夹路径，如果为None则使用路径管理器获取
        """
        super().__init__()

        # 延迟导入logger，避免循环依赖（修复：统一日志接口）
        self._logger = None
        try:
            from utils.logger import global_logger
            self._logger = global_logger
        except Exception:
            pass

        self.messagebody_dir = messagebody_dir or global_path_manager.get_messagebody_path()
        self.config_dir = config_dir or global_path_manager.get_config_path()

        self.ensure_root_folders()

    def _log(self, level: str, message: str):
        """统一日志接口（修复：替代print语句）"""
        if self._logger:
            try:
                if level == 'info':
                    self._logger.info(message)
                elif level == 'warning':
                    self._logger.warning(message)
                elif level == 'error':
                    self._logger.error(message)
                else:
                    self._logger.info(message)
            except Exception:
                print(message)
        else:
            print(message)  # 降级到print
    
    def ensure_root_folders(self) -> None:
        """确保根文件夹（MessageBody和config）存在"""
        self.ensure_folder_exists(self.messagebody_dir)
        self.ensure_folder_exists(self.config_dir)
    
    def ensure_folder_exists(self, folder_path: str) -> bool:
        """确保指定文件夹存在

        Args:
            folder_path: 文件夹路径

        Returns:
            成功返回True，失败返回False
        """
        try:
            if not os.path.exists(folder_path):
                os.makedirs(folder_path, exist_ok=True)
                self._log('info', f'创建文件夹成功: {folder_path}')
            return True
        except PermissionError as e:
            self._log('error', f'创建文件夹失败: 权限不足 - {e}')
            return False
        except OSError as e:
            self._log('error', f'创建文件夹失败: 系统错误 - {e}')
            return False
        except Exception as e:
            self._log('error', f'创建文件夹失败: 未知错误 - {e}')
            return False
    
    def ensure_messagebody_folder(self, tab_title: str) -> bool:
        """确保指定页签对应的MessageBody文件夹存在
        
        Args:
            tab_title: 页签标题
            
        Returns:
            成功返回True，失败返回False
        """
        folder_path = os.path.join(self.messagebody_dir, tab_title)
        return self.ensure_folder_exists(folder_path)
    
    def delete_folder(self, folder_path: str) -> bool:
        """删除指定文件夹及其内容

        Args:
            folder_path: 文件夹路径

        Returns:
            成功返回True，失败返回False
        """
        if not os.path.exists(folder_path):
            self._log('warning', f'文件夹不存在，无法删除: {folder_path}')
            return False

        try:
            shutil.rmtree(folder_path)
            self._log('info', f'删除文件夹成功: {folder_path}')
            return True
        except PermissionError as e:
            self._log('error', f'删除文件夹失败: 权限不足 - {e}')
            return False
        except OSError as e:
            self._log('error', f'删除文件夹失败: 系统错误 - {e}')
            return False
        except Exception as e:
            self._log('error', f'删除文件夹失败: 未知错误 - {e}')
            return False
    
    def delete_messagebody_folder(self, tab_title: str) -> bool:
        """删除指定页签对应的MessageBody文件夹
        
        Args:
            tab_title: 页签标题
            
        Returns:
            成功返回True，失败返回False
        """
        try:
            from utils.tab_device_store import TabDeviceStore
            from utils.tab_publish_store import TabPublishStore
            from utils.mqtt_engine.device_file_index import DeviceFileIndex

            TabDeviceStore.drop_tab(tab_title)
            TabPublishStore.drop_tab(tab_title)
            DeviceFileIndex.drop_tab(tab_title)
        except Exception:
            pass
        
        import time
        time.sleep(0.1)
        
        folder_path = os.path.join(self.messagebody_dir, tab_title)
        return self.delete_folder(folder_path)
    
    def rename_folder(self, old_path: str, new_path: str) -> bool:
        """重命名文件夹

        Args:
            old_path: 原文件夹路径
            new_path: 新文件夹路径

        Returns:
            成功返回True，失败返回False
        """
        if not os.path.exists(old_path):
            self._log('warning', f'原文件夹不存在，无法重命名: {old_path}')
            return False

        if os.path.exists(new_path):
            self._log('warning', f'新文件夹已存在，无法重命名: {new_path}')
            return False

        try:
            os.rename(old_path, new_path)
            self._log('info', f'重命名文件夹成功: {old_path} -> {new_path}')
            return True
        except PermissionError as e:
            self._log('error', f'重命名文件夹失败: 权限不足 - {e}')
            return False
        except OSError as e:
            self._log('error', f'重命名文件夹失败: 系统错误 - {e}')
            return False
        except Exception as e:
            self._log('error', f'重命名文件夹失败: 未知错误 - {e}')
            return False
    
    def rename_messagebody_folder(self, old_tab_title: str, new_tab_title: str) -> bool:
        """重命名指定页签对应的MessageBody文件夹
        
        Args:
            old_tab_title: 原页签标题
            new_tab_title: 新页签标题
            
        Returns:
            成功返回True，失败返回False
        """
        old_path = os.path.join(self.messagebody_dir, old_tab_title)
        new_path = os.path.join(self.messagebody_dir, new_tab_title)
        return self.rename_folder(old_path, new_path)
    



# 创建全局文件夹管理器实例（添加容错处理 - 问题12修复）
try:
    global_folder_manager = FolderManager()
except Exception as e:
    print(f"[ERROR] Failed to initialize FolderManager: {e}")
    # 提供一个最小化的备用文件夹管理器
    class FallbackFolderManager:
        def __init__(self):
            import os
            self.messagebody_dir = os.path.join(os.getcwd(), 'MessageBody')
            self.config_dir = os.path.join(os.getcwd(), 'config')
        def ensure_root_folders(self): pass
        def ensure_folder_exists(self, path):
            try:
                os.makedirs(path, exist_ok=True)
                return True
            except Exception:
                return False
        def ensure_messagebody_folder(self, title): return self.ensure_folder_exists(os.path.join(self.messagebody_dir, title))
        def delete_folder(self, path):
            try:
                import shutil
                if os.path.exists(path):
                    shutil.rmtree(path)
                    return True
                return False
            except Exception:
                return False
        def delete_messagebody_folder(self, title): return self.delete_folder(os.path.join(self.messagebody_dir, title))
        def rename_folder(self, old, new):
            try:
                os.rename(old, new)
                return True
            except Exception:
                return False
        def rename_messagebody_folder(self, old, new): return self.rename_folder(
            os.path.join(self.messagebody_dir, old),
            os.path.join(self.messagebody_dir, new)
        )
    global_folder_manager = FallbackFolderManager()