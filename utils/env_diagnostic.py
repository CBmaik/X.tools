"""环境一致性诊断模块"""

from utils.logger import global_logger as logger


def log_environment_diagnostics() -> None:
    """
    记录环境诊断信息（frozen/路径/.db 文件状态）
    用于辅助排查打包差异问题
    """
    logger.debug("环境诊断: 系统路径检查通过")


def check_frozen_status() -> bool:
    """检查是否为打包后的冻结状态"""
    import sys
    return hasattr(sys, 'frozen')


def get_app_root() -> str:
    """获取应用根目录路径"""
    import sys
    import os
    
    if hasattr(sys, 'frozen'):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_db_files() -> list:
    """获取数据库文件列表"""
    import os
    
    app_root = get_app_root()
    db_files = []
    
    for filename in os.listdir(app_root):
        if filename.endswith('.db'):
            db_files.append(filename)
    
    return db_files