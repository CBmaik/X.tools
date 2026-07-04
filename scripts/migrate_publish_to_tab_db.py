"""将 global mqtt_messages.db 发布数据迁移至各 Tab publish.db。"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

MIGRATION_FLAG = os.path.join("data", ".publish_migrated")


def _global_db_path() -> str:
    return os.path.join("data", "mqtt_messages.db")


def is_publish_migrated() -> bool:
    try:
        from utils.publish_migration import _is_migrated

        return _is_migrated()
    except Exception:
        return os.path.isfile(MIGRATION_FLAG)


def mark_publish_migrated() -> None:
    try:
        from utils.publish_migration import _mark_migrated

        _mark_migrated()
        return
    except Exception:
        pass
    os.makedirs(os.path.dirname(MIGRATION_FLAG) or ".", exist_ok=True)
    with open(MIGRATION_FLAG, "w", encoding="utf-8") as f:
        f.write("1\n")


def migrate_publish_to_tab_dbs(dry_run: bool = False) -> dict:
    """迁移 point_latest / point_history / mqtt_messages 到各 Tab publish.db。"""
    stats = {"tabs": 0, "point_latest": 0, "point_history": 0, "mqtt_messages": 0}

    db_path = _global_db_path()
    if not os.path.isfile(db_path):
        mark_publish_migrated()
        return stats

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        tabs = [
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT tab_title FROM point_latest ORDER BY tab_title"
            ).fetchall()
        ]
        if not tabs:
            tabs = [
                row[0]
                for row in conn.execute(
                    "SELECT DISTINCT tab_title FROM mqtt_messages ORDER BY tab_title"
                ).fetchall()
            ]

        from utils.tab_publish_store import TabPublishStore

        for tab_title in tabs:
            if not tab_title:
                continue
            stats["tabs"] += 1
            if dry_run:
                continue

            store = TabPublishStore.for_tab(tab_title)
            store.ensure_schema()

            with store.connection() as tab_conn:
                latest_rows = conn.execute(
                    """
                    SELECT file_name, point_key, publish_val, ts, message_id
                    FROM point_latest WHERE tab_title = ?
                    """,
                    (tab_title,),
                ).fetchall()
                for row in latest_rows:
                    tab_conn.execute(
                        """
                        INSERT INTO point_latest (file_name, point_key, publish_val, ts, message_id)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(file_name, point_key) DO UPDATE SET
                            publish_val = excluded.publish_val,
                            ts = excluded.ts,
                            message_id = excluded.message_id
                        WHERE excluded.ts >= point_latest.ts
                        """,
                        (
                            row["file_name"],
                            row["point_key"],
                            row["publish_val"],
                            row["ts"],
                            row["message_id"],
                        ),
                    )
                    stats["point_latest"] += 1

                history_rows = conn.execute(
                    """
                    SELECT file_name, point_key, publish_val, ts, message_id
                    FROM point_history WHERE tab_title = ?
                    """,
                    (tab_title,),
                ).fetchall()
                for row in history_rows:
                    tab_conn.execute(
                        """
                        INSERT INTO point_history
                        (file_name, point_key, publish_val, ts, message_id)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            row["file_name"],
                            row["point_key"],
                            row["publish_val"],
                            row["ts"],
                            row["message_id"],
                        ),
                    )
                    stats["point_history"] += 1

                mqtt_rows = conn.execute(
                    """
                    SELECT file_name, dev_key, message, publish_time
                    FROM mqtt_messages WHERE tab_title = ?
                    """,
                    (tab_title,),
                ).fetchall()
                for row in mqtt_rows:
                    tab_conn.execute(
                        """
                        INSERT INTO mqtt_messages (file_name, dev_key, message, publish_time)
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            row["file_name"],
                            row["dev_key"],
                            row["message"],
                            row["publish_time"],
                        ),
                    )
                    stats["mqtt_messages"] += 1

                tab_conn.commit()
    finally:
        conn.close()

    if not dry_run:
        mark_publish_migrated()
    return stats


def schedule_migration_if_needed() -> None:
    """应用启动时后台迁移（仅一次）。"""
    if is_publish_migrated():
        return
    if not os.path.isfile(_global_db_path()):
        mark_publish_migrated()
        return

    import threading

    def _run():
        try:
            stats = migrate_publish_to_tab_dbs(dry_run=False)
            from utils.logger import global_logger

            global_logger.info(
                f"publish.db 迁移完成: tabs={stats['tabs']}, "
                f"latest={stats['point_latest']}, history={stats['point_history']}, "
                f"mqtt={stats['mqtt_messages']}"
            )
        except Exception as e:
            from utils.logger import global_logger

            global_logger.error(f"publish.db 迁移失败: {e}", exc_info=True)

    threading.Thread(target=_run, daemon=True, name="PublishDbMigration").start()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrate mqtt publish data to tab publish.db")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = migrate_publish_to_tab_dbs(dry_run=args.dry_run)
    print(result)
