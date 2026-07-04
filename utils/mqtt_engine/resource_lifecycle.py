"""MQTT 资源生命周期：统一回收入口，防止运行期无界增长。"""

from __future__ import annotations

from utils.logger import global_logger as logger


def sweep_publish_scheduler() -> int:
    """回收 PublishScheduler 中已失效的调度条目。"""
    try:
        from utils.mqtt_engine.publish_scheduler import global_publish_scheduler

        return global_publish_scheduler.purge_inactive_entries()
    except Exception as e:
        logger.debug(f"sweep_publish_scheduler 失败: {e}")
        return 0


def sweep_file_reader_cache() -> int:
    """按 LRU 上限裁剪 FileReader 类级缓存。"""
    try:
        from utils.mqtt_processing.file_reader import FileReader

        return FileReader.enforce_cache_limit()
    except Exception as e:
        logger.debug(f"sweep_file_reader_cache 失败: {e}")
        return 0


def sweep_tab_publish_resources(publish_manager) -> dict:
    """单 Tab 发布管理器运行期资源回收（任务列表、调度器、文件缓存）。"""
    stats = {"tasks_pruned": 0, "scheduler_purged": 0, "file_cache_pruned": 0}
    if publish_manager is None:
        return stats

    try:
        stats["tasks_pruned"] = publish_manager._prune_finished_publish_tasks()
    except Exception as e:
        logger.debug(f"prune publish tasks 失败: {e}")

    stats["scheduler_purged"] = sweep_publish_scheduler()
    stats["file_cache_pruned"] = sweep_file_reader_cache()
    return stats
