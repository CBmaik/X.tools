"""日志 UI 刷新闭环：inflight / pending / backlog / 可见性状态收敛。"""

from __future__ import annotations

from typing import Any, Optional

from utils.logger import global_logger


def reset_refresh_gate(page_data: dict) -> None:
    """解除卡死的 inflight 门闩（异常路径或容器隐藏后）。"""
    if not page_data:
        return
    page_data.pop("_log_refresh_inflight", None)


def schedule_pending_refresh(page_data: dict, display_manager: Any) -> None:
    """合帧执行 pending 刷新，避免 inflight finally 中同步重入 update。"""
    if not page_data or not page_data.pop("_log_refresh_pending", False):
        return
    if not page_data.get("is_log_container_visible", False):
        return
    if page_data.get("is_logging_paused"):
        return

    from utils.qt_main_thread import run_on_main_thread

    def _run() -> None:
        try:
            display_manager.update_log_display(page_data)
        except Exception as exc:
            reset_refresh_gate(page_data)
            global_logger.debug(f"[LogRefreshCoordinator] pending 刷新失败: {exc}")

    run_on_main_thread(_run)


def on_log_container_hidden(page_data: dict) -> None:
    """隐藏日志区：收敛刷新状态，避免 invisible 时 backlog/inflight 泄漏。"""
    if not page_data:
        return
    reset_refresh_gate(page_data)
    page_data["_log_refresh_pending"] = False
    page_data.pop("_log_append_backlog", None)
    page_data["_log_backlog_drain_scheduled"] = False
    page_data.pop("_log_burst_until", None)


def on_log_container_shown(page_data: dict, display_manager: Any) -> None:
    """显示日志区：清 backlog / 门闩，触发一次全量对齐。"""
    if not page_data:
        return
    reset_refresh_gate(page_data)
    page_data.pop("_log_append_backlog", None)
    page_data["_log_backlog_drain_scheduled"] = False
    page_data.pop("_log_burst_until", None)
    page_data["_log_force_resync"] = True

    from PyQt6.QtCore import QTimer

    def _resync() -> None:
        if not page_data.get("is_log_container_visible", False):
            return
        try:
            display_manager.update_log_display(page_data)
        except Exception as exc:
            reset_refresh_gate(page_data)
            global_logger.warning(f"[LogRefreshCoordinator] 显示后 resync 失败: {exc}")
        finally:
            page_data.pop("_log_force_resync", None)
            vl = page_data.get("virtual_log_list")
            if vl is not None and hasattr(vl, "flush_materialize"):
                try:
                    vl.flush_materialize()
                except Exception:
                    pass

    QTimer.singleShot(0, _resync)
