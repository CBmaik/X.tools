"""应用启动时批量迁移 Tab 设备库至单 DB（devices.db）。"""

from __future__ import annotations

import os

from utils.logger import global_logger
from utils.path_manager import global_path_manager
from utils.tab_device_migrator import MigrationReport, migrate_all_tabs, maybe_migrate_tab
from utils.tab_device_store import TabDeviceStore


def _prepair_tab_schemas(tab_titles: list[str]) -> None:
    """启动前补全各 Tab devices.db 子表（修复 version=2 但缺 device_stats 的坏库）。"""
    for tab_title in tab_titles:
        try:
            store = TabDeviceStore.for_tab(tab_title)
            if store.tab_db_exists() or os.path.isdir(
                os.path.join(global_path_manager.get_messagebody_path(), tab_title)
            ):
                store.ensure_schema()
        except Exception as e:
            global_logger.warning(f"Tab schema 预修复失败 {tab_title}: {e}")


def _collect_tab_titles() -> list[str]:
    titles: set[str] = set()
    try:
        from utils.config_manager import global_config_manager

        tabs_cfg = global_config_manager.load_config("mqtt_tabs", default_config={})
        for name in tabs_cfg.get("tabs") or []:
            if name and str(name).strip():
                titles.add(str(name).strip())
    except Exception as e:
        global_logger.debug(f"读取 mqtt_tabs 失败: {e}")

    messagebody_dir = global_path_manager.get_messagebody_path()
    if os.path.isdir(messagebody_dir):
        for entry in os.scandir(messagebody_dir):
            if entry.is_dir() and not entry.name.startswith("."):
                if entry.name.startswith("_"):
                    continue
                titles.add(entry.name)
    return sorted(titles)


def bootstrap_device_storage_on_startup() -> None:
    """启动时后台迁移 legacy 设备文件（不阻塞 UI）。"""
    try:
        from PyQt6.QtCore import QRunnable, QThreadPool

        class _MigrateWorker(QRunnable):
            def run(self):
                tab_titles = _collect_tab_titles()
                _prepair_tab_schemas(tab_titles)
                migrate_all_tabs()

        QThreadPool.globalInstance().start(_MigrateWorker())
        global_logger.info("已调度 Tab 设备库启动迁移（单 DB 模式）")
    except Exception:
        tab_titles = _collect_tab_titles()
        _prepair_tab_schemas(tab_titles)
        migrate_all_tabs()


def main():
    import argparse

    parser = argparse.ArgumentParser(description="批量迁移 Tab 设备至 devices.db")
    parser.add_argument("--force", action="store_true", help="强制扫描所有 Tab")
    args = parser.parse_args()
    if args.force:
        reports: list[MigrationReport] = []
        for tab_title in _collect_tab_titles():
            from utils.tab_device_migrator import migrate_tab

            reports.append(migrate_tab(tab_title))
    else:
        reports = migrate_all_tabs()
    if not reports:
        print("无 Tab 需要迁移")
        return
    for r in reports:
        status = "OK" if r.success else "FAIL"
        print(f"[{status}] {r.tab_title}: {r.message}")


if __name__ == "__main__":
    main()
