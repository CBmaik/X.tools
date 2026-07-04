"""异步文件操作工具类，提供非阻塞的文件系统操作"""

import asyncio
import os
from typing import List, Optional, Tuple, Any
from utils.logger import global_logger


async def async_scandir(path: str) -> List[os.DirEntry]:
    """
    异步扫描目录内容
    
    Args:
        path: 目录路径
        
    Returns:
        目录条目列表
    """
    loop = asyncio.get_event_loop()
    try:
        entries = await loop.run_in_executor(None, lambda: list(os.scandir(path)))
        return entries
    except OSError as e:
        global_logger.error(f"异步扫描目录失败: {path}, 错误: {e}")
        return []


async def async_listdir(path: str) -> List[str]:
    """
    异步获取目录文件列表
    
    Args:
        path: 目录路径
        
    Returns:
        文件名列表
    """
    loop = asyncio.get_event_loop()
    try:
        files = await loop.run_in_executor(None, os.listdir, path)
        return files
    except OSError as e:
        global_logger.error(f"异步获取目录列表失败: {path}, 错误: {e}")
        return []


async def async_is_dir(path: str) -> bool:
    """
    异步检查路径是否为目录
    
    Args:
        path: 文件路径
        
    Returns:
        是否为目录
    """
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, os.path.isdir, path)


async def async_exists(path: str) -> bool:
    """
    异步检查路径是否存在
    
    Args:
        path: 文件路径
        
    Returns:
        是否存在
    """
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, os.path.exists, path)


async def async_walk(top: str) -> List[Tuple[str, List[str], List[str]]]:
    """
    异步遍历目录树
    
    Args:
        top: 根目录路径
        
    Returns:
        目录树列表 (root, dirs, files)
    """
    loop = asyncio.get_event_loop()
    
    def _walk():
        result = []
        for root, dirs, files in os.walk(top):
            result.append((root, dirs, files))
        return result
    
    try:
        return await loop.run_in_executor(None, _walk)
    except OSError as e:
        global_logger.error(f"异步遍历目录树失败: {top}, 错误: {e}")
        return []


async def async_stat(path: str) -> Optional[os.stat_result]:
    """
    异步获取文件状态
    
    Args:
        path: 文件路径
        
    Returns:
        文件状态对象
    """
    loop = asyncio.get_event_loop()
    try:
        return await loop.run_in_executor(None, os.stat, path)
    except OSError as e:
        global_logger.debug(f"异步获取文件状态失败: {path}, 错误: {e}")
        return None


async def async_remove(path: str) -> bool:
    """
    异步删除文件
    
    Args:
        path: 文件路径
        
    Returns:
        是否删除成功
    """
    loop = asyncio.get_event_loop()
    try:
        await loop.run_in_executor(None, os.remove, path)
        return True
    except OSError as e:
        global_logger.error(f"异步删除文件失败: {path}, 错误: {e}")
        return False


async def async_copy_file(source: str, destination: str) -> bool:
    """
    异步复制文件
    
    Args:
        source: 源文件路径
        destination: 目标文件路径
        
    Returns:
        是否复制成功
    """
    loop = asyncio.get_event_loop()
    
    def _copy():
        try:
            with open(source, 'rb') as src, open(destination, 'wb') as dst:
                dst.write(src.read())
            return True
        except Exception as e:
            global_logger.error(f"复制文件失败: {source} -> {destination}, 错误: {e}")
            return False
    
    return await loop.run_in_executor(None, _copy)


async def async_getsize(path: str) -> int:
    """
    异步获取文件大小
    
    Args:
        path: 文件路径
        
    Returns:
        文件大小（字节）
    """
    loop = asyncio.get_event_loop()
    try:
        return await loop.run_in_executor(None, os.path.getsize, path)
    except OSError as e:
        global_logger.debug(f"异步获取文件大小失败: {path}, 错误: {e}")
        return 0


async def async_path_join(*paths: str) -> str:
    """
    异步路径拼接（实际是同步操作，但保持接口一致）
    
    Args:
        paths: 路径片段
        
    Returns:
        拼接后的路径
    """
    return os.path.join(*paths)


class AsyncFileScanner:
    """异步文件扫描器"""
    
    @staticmethod
    async def scan_directory(
        directory_path: str,
        extensions: Optional[List[str]] = None,
        exclude_patterns: Optional[List[str]] = None
    ) -> List[str]:
        """
        异步扫描目录中的文件
        
        Args:
            directory_path: 目录路径
            extensions: 要过滤的扩展名列表（如 ['.db', '.json']）
            exclude_patterns: 要排除的文件名模式列表
            
        Returns:
            匹配的文件名列表
        """
        files = await async_listdir(directory_path)
        
        result = []
        for filename in files:
            # 检查排除模式
            if exclude_patterns:
                if any(pattern in filename for pattern in exclude_patterns):
                    continue
            
            # 检查扩展名
            if extensions:
                ext = os.path.splitext(filename)[1].lower()
                if ext not in extensions:
                    continue
            
            result.append(filename)
        
        return result
    
    @staticmethod
    async def scan_recursively(
        root_path: str,
        extensions: Optional[List[str]] = None,
        exclude_patterns: Optional[List[str]] = None
    ) -> List[Tuple[str, str]]:
        """
        异步递归扫描目录
        
        Args:
            root_path: 根目录路径
            extensions: 要过滤的扩展名列表
            exclude_patterns: 要排除的文件名模式列表
            
        Returns:
            (目录路径, 文件名) 元组列表
        """
        result = []
        walk_result = await async_walk(root_path)
        
        for root, _, files in walk_result:
            for filename in files:
                # 检查排除模式
                if exclude_patterns and any(pattern in filename for pattern in exclude_patterns):
                    continue
                
                # 检查扩展名
                if extensions:
                    ext = os.path.splitext(filename)[1].lower()
                    if ext not in extensions:
                        continue
                
                result.append((root, filename))
        
        return result


class AsyncFileOperations:
    """异步文件操作类"""
    
    @staticmethod
    async def read_file(file_path: str) -> Optional[str]:
        """
        异步读取文件内容
        
        Args:
            file_path: 文件路径
            
        Returns:
            文件内容
        """
        loop = asyncio.get_event_loop()
        
        async def _read():
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    return f.read()
            except Exception as e:
                global_logger.error(f"异步读取文件失败: {file_path}, 错误: {e}")
                return None
        
        return await loop.run_in_executor(None, _read)
    
    @staticmethod
    async def write_file(file_path: str, content: str) -> bool:
        """
        异步写入文件内容
        
        Args:
            file_path: 文件路径
            content: 要写入的内容
            
        Returns:
            是否写入成功
        """
        loop = asyncio.get_event_loop()
        
        async def _write():
            try:
                os.makedirs(os.path.dirname(file_path), exist_ok=True)
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(content)
                return True
            except Exception as e:
                global_logger.error(f"异步写入文件失败: {file_path}, 错误: {e}")
                return False
        
        return await loop.run_in_executor(None, _write)
    
    @staticmethod
    async def delete_file_with_retry(file_path: str, max_retries: int = 3, retry_delay: float = 0.5) -> bool:
        """
        异步删除文件（带重试机制）
        
        Args:
            file_path: 文件路径
            max_retries: 最大重试次数
            retry_delay: 重试间隔（秒）
            
        Returns:
            是否删除成功
        """
        loop = asyncio.get_event_loop()
        
        for attempt in range(max_retries):
            try:
                await loop.run_in_executor(None, os.remove, file_path)
                global_logger.info(f"文件已删除: {file_path}")
                return True
            except OSError as e:
                if e.winerror == 32 and attempt < max_retries - 1:
                    await asyncio.sleep(retry_delay)
                    continue
                else:
                    global_logger.error(f"删除文件失败: {file_path}, 错误: {e}")
                    return False
        
        return False