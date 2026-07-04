"""启动时 publish.db 迁移调度（从遗留 global data 库一次性导入）。"""

from __future__ import annotations

import os
import threading


def _legacy_global_db_path() -> str:
    return os.path.join("data", "mqtt_messages.db")


def _migration_marker_path() -> str:
    from utils.path_manager import global_path_manager

    return os.path.join(global_path_manager.get_config_path(), ".publish_migrated")


def schedule_migration_if_needed() -> None:
    if _is_migrated():
        return
    if not os.path.isfile(_legacy_global_db_path()):
        _mark_migrated()
        return

    def _run():
        try:
            from scripts.migrate_publish_to_tab_db import migrate_publish_to_tab_dbs

            stats = migrate_publish_to_tab_dbs(dry_run=False)
            from utils.logger import global_logger

            global_logger.info(
                f"publish.db 迁移完成: tabs={stats['tabs']}, "
                f"latest={stats['point_latest']}, history={stats['point_history']}, "
                f"mqtt={stats['mqtt_messages']}"
            )
            _mark_migrated()
        except Exception as e:
            from utils.logger import global_logger

            global_logger.error(f"publish.db 迁移失败: {e}", exc_info=True)

    threading.Thread(target=_run, daemon=True, name="PublishDbMigration").start()


def _is_migrated() -> bool:
    marker = _migration_marker_path()
    if os.path.isfile(marker):
        return True
    legacy_marker = os.path.join("data", ".publish_migrated")
    return os.path.isfile(legacy_marker)


def _mark_migrated() -> None:
    marker = _migration_marker_path()
    os.makedirs(os.path.dirname(marker), exist_ok=True)
    with open(marker, "w", encoding="utf-8") as f:
        f.write("1\n")
