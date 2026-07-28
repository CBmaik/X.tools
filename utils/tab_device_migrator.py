"""将 legacy 设备 .db 迁移到 Tab 级 devices.db。"""

from __future__ import annotations

import os
import shutil
import threading
from dataclasses import dataclass, field

from utils.legacy_device_db_reader import read_legacy_device_db
from utils.logger import global_logger
from utils.path_manager import global_path_manager
from utils.tab_device_paths import LEGACY_BACKUP_DIRNAME
from utils.tab_device_service import TabDeviceService
from utils.tab_device_store import TabDeviceStore


@dataclass
class MigrationReport:
    tab_title: str
    success: bool = False
    migrated_count: int = 0
    skipped_count: int = 0
    error_count: int = 0
    errors: list[str] = field(default_factory=list)
    message: str = ""


def _list_legacy_device_files(tab_folder: str) -> list[tuple[str, str, float]]:
    """返回 (file_name, file_path, ctime) 列表。"""
    items: list[tuple[str, str, float]] = []
    if not os.path.isdir(tab_folder):
        return items
    with os.scandir(tab_folder) as entries:
        for entry in entries:
            if not entry.is_file():
                continue
            if entry.name.startswith("~$"):
                continue
            if not TabDeviceStore.is_legacy_device_file(entry.name):
                continue
            try:
                stat = entry.stat()
                ctime = stat.st_ctime
            except OSError:
                ctime = 0.0
            items.append((entry.name, entry.path, ctime))
    return items


def _list_backup_device_files(tab_folder: str) -> list[tuple[str, str, float]]:
    backup_dir = os.path.join(tab_folder, LEGACY_BACKUP_DIRNAME)
    if not os.path.isdir(backup_dir):
        return []
    items: list[tuple[str, str, float]] = []
    for file_name in os.listdir(backup_dir):
        if not TabDeviceStore.is_legacy_device_file(file_name):
            continue
        file_path = os.path.join(backup_dir, file_name)
        if not os.path.isfile(file_path):
            continue
        try:
            ctime = os.path.getctime(file_path)
        except OSError:
            ctime = 0.0
        items.append((file_name, file_path, ctime))
    return items


def _cleanup_legacy_files(tab_folder: str, legacy_files: list[tuple[str, str, float]]) -> None:
    """迁移成功后删除 legacy .db 与 .db.backup/ 目录。"""
    from utils.tab_device_paths import is_reserved_tab_db_filename
    from utils.tab_publish_paths import TAB_PUBLISH_DB_FILENAME

    tab_title = os.path.basename(tab_folder)

    for file_name, file_path, _ in legacy_files:
        if file_name == TAB_PUBLISH_DB_FILENAME:
            try:
                from utils.tab_publish_store import TabPublishStore

                TabPublishStore.drop_tab(tab_title)
            except Exception as e:
                global_logger.warning(f"释放 publish.db 连接池失败 {tab_title}: {e}")
            continue
        if is_reserved_tab_db_filename(file_name):
            continue
        try:
            if os.path.isfile(file_path):
                os.remove(file_path)
        except OSError as e:
            global_logger.warning(f"删除 legacy 文件失败 {file_path}: {e}")

    backup_dir = os.path.join(tab_folder, LEGACY_BACKUP_DIRNAME)
    if os.path.isdir(backup_dir):
        try:
            shutil.rmtree(backup_dir)
            global_logger.info(f"已删除 legacy 备份目录: {backup_dir}")
        except OSError as e:
            global_logger.warning(f"删除备份目录失败 {backup_dir}: {e}")


_MIGRATE_LOCK = threading.RLock()


def migrate_tab(tab_title: str, batch_commit: int = 20) -> MigrationReport:
    """幂等迁移单个 Tab 的 legacy .db 到 devices.db。

    用 RLock 串行化，保证启动 bootstrap 迁移与 LoadFilesWorker 的
    ensure_tab_ready→maybe_migrate_tab 即使并发也不会同时写 schema / 导入 / 删 legacy。
    """
    with _MIGRATE_LOCK:
        report = MigrationReport(tab_title=tab_title)
        tab_title = str(tab_title or "").strip()
        if not tab_title:
            report.message = "tab_title 为空"
            return report

        messagebody_dir = global_path_manager.get_messagebody_path()
        tab_folder = os.path.join(messagebody_dir, tab_title)
        store = TabDeviceStore.for_tab(tab_title)

        TabDeviceService.remove_bogus_publish_device_records(tab_title)

        legacy_files = _list_legacy_device_files(tab_folder)
        backup_files = _list_backup_device_files(tab_folder)
        all_sources: dict[str, tuple[str, str, float]] = {}
        for item in legacy_files + backup_files:
            all_sources[item[0]] = item
        sources = list(all_sources.values())

        if not sources:
            store.ensure_schema()
            TabDeviceService.normalize_existing_dev_keys(tab_title)
            report.success = True
            report.message = "无 legacy 文件"
            return report

        store.ensure_schema()
        migrated = 0
        pending_since_commit = 0

        for file_name, file_path, ctime in sources:
            try:
                if TabDeviceService.device_exists(tab_title, file_name):
                    report.skipped_count += 1
                    continue
                file_data = read_legacy_device_db(file_path)
                if not file_data:
                    report.error_count += 1
                    report.errors.append(f"读取失败: {file_name}")
                    continue
                device_id = TabDeviceService.import_device_from_dict(
                    tab_title,
                    file_name,
                    file_data,
                    source_path=file_path,
                    ctime=ctime,
                )
                if device_id is None:
                    report.error_count += 1
                    report.errors.append(f"导入失败: {file_name}")
                    continue
                migrated += 1
                pending_since_commit += 1
                if pending_since_commit >= batch_commit:
                    pending_since_commit = 0
                    global_logger.debug(
                        f"[TabDeviceMigrator] {tab_title}: 已迁移 {migrated}/{len(sources)} 台设备"
                    )
            except Exception as e:
                report.error_count += 1
                report.errors.append(f"{file_name}: {e}")
                global_logger.error(f"迁移设备失败 {tab_title}/{file_name}: {e}")

        report.migrated_count = migrated

        with store.connection() as conn:
            device_count = conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
        expected = len(sources)
        processed = migrated + report.skipped_count + report.error_count
        if processed != expected:
            report.success = False
            report.message = (
                f"校验失败: 未处理完所有文件 processed={processed}, legacy={expected}"
            )
            return report
        if device_count < migrated + report.skipped_count:
            report.success = False
            report.message = (
                f"校验失败: devices={device_count}, migrated={migrated}, "
                f"skipped={report.skipped_count}, errors={report.error_count}"
            )
            return report
        if report.error_count > 0:
            global_logger.warning(
                f"[TabDeviceMigrator] {tab_title}: {report.error_count} 个文件迁移失败"
                f"（可能 dev_key 重复），已导入 {migrated} 台"
            )

        TabDeviceService.normalize_existing_dev_keys(tab_title)

        if report.error_count == 0:
            _cleanup_legacy_files(tab_folder, legacy_files + backup_files)

        report.success = report.error_count == 0
        report.message = (
            f"迁移完成: migrated={migrated}, skipped={report.skipped_count}, "
            f"errors={report.error_count}"
        )
        global_logger.info(f"[TabDeviceMigrator] {tab_title}: {report.message}")
        return report


def maybe_migrate_tab(tab_title: str) -> MigrationReport | None:
    """Tab 打开时按需触发迁移。"""
    messagebody_dir = global_path_manager.get_messagebody_path()
    tab_folder = os.path.join(messagebody_dir, tab_title)
    legacy = _list_legacy_device_files(tab_folder)
    backup = _list_backup_device_files(tab_folder)
    if not legacy and not backup:
        return None
    return migrate_tab(tab_title)


_SCHEDULED_MIGRATE: set[str] = set()
_SCHEDULED_MIGRATE_LOCK = threading.Lock()


def schedule_tab_migrate(tab_title: str, *, reload_files: bool = True) -> None:
    """将 maybe_migrate_tab 下沉到后台；GUI 热路径勿同步调用迁移。"""
    tab_title = str(tab_title or "").strip()
    if not tab_title:
        return
    with _SCHEDULED_MIGRATE_LOCK:
        if tab_title in _SCHEDULED_MIGRATE:
            return
        _SCHEDULED_MIGRATE.add(tab_title)

    def _work():
        try:
            from utils.tab_device_service import TabDeviceService

            TabDeviceService.remove_bogus_publish_device_records(tab_title)
            return maybe_migrate_tab(tab_title)
        finally:
            with _SCHEDULED_MIGRATE_LOCK:
                _SCHEDULED_MIGRATE.discard(tab_title)

    def _on_done(result) -> None:
        report = None
        if isinstance(result, dict) and result.get("success"):
            report = result.get("data")
        if report is None:
            return
        migrated = int(getattr(report, "migrated_count", 0) or 0)
        if migrated <= 0 or not reload_files:
            return
        try:
            from utils.observability import get_registered_main_window
            from utils.qt_main_thread import defer_on_main_thread

            def _reload() -> None:
                mw = get_registered_main_window()
                lcm = getattr(mw, "left_container_manager", None) if mw else None
                flm = getattr(lcm, "file_list_manager", None) if lcm else None
                if flm is not None and hasattr(flm, "update_files"):
                    flm.update_files(tab_title)

            defer_on_main_thread(_reload)
        except Exception as e:
            global_logger.debug(f"schedule_tab_migrate 完成后刷新列表失败: {e}")

    from utils.async_utils import run_async

    run_async(_work, callback=_on_done)


def migrate_all_tabs() -> list[MigrationReport]:
    """迁移所有 Tab 的 legacy 设备文件。"""
    from utils.device_storage_bootstrap import _collect_tab_titles

    reports: list[MigrationReport] = []
    for tab_title in _collect_tab_titles():
        try:
            report = maybe_migrate_tab(tab_title)
            if report is None:
                continue
            reports.append(report)
            if report.success:
                global_logger.info(f"[TabDeviceMigrator] {tab_title}: {report.message}")
            else:
                global_logger.warning(f"[TabDeviceMigrator] {tab_title}: {report.message}")
        except Exception as e:
            global_logger.error(f"[TabDeviceMigrator] 迁移失败 {tab_title}: {e}")
    return reports


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Tab 设备 DB 迁移工具")
    parser.add_argument("--tab", required=True, help="页签名称")
    args = parser.parse_args()
    report = migrate_tab(args.tab)
    print(report.message)
    if report.errors:
        for err in report.errors[:20]:
            print(f"  - {err}")
    raise SystemExit(0 if report.success else 1)


if __name__ == "__main__":
    main()
