"""日志显示管理器：按职责拆分为 mixins，本模块为薄门面（首次访问时组装类）。"""

from __future__ import annotations

_LogDisplayManagerCls: type | None = None


def _build_log_display_manager_class() -> type:
    from utils.log.display.mixins.filter_engine import FilterEngineMixin
    from utils.log.display.mixins.recovery import RecoveryMixin
    from utils.log.display.mixins.scroll_control import ScrollControlMixin
    from utils.log.display.mixins.update_flow import UpdateFlowMixin
    from utils.log.display.mixins.virtual_mode import VirtualModeMixin

    class LogDisplayManager(
        UpdateFlowMixin,
        VirtualModeMixin,
        FilterEngineMixin,
        ScrollControlMixin,
        RecoveryMixin,
    ):
        """日志显示管理器，负责日志虚拟列表展示与更新。"""

        def __init__(self) -> None:
            pass

    return LogDisplayManager


def __getattr__(name: str):
    if name == "LogDisplayManager":
        global _LogDisplayManagerCls
        if _LogDisplayManagerCls is None:
            _LogDisplayManagerCls = _build_log_display_manager_class()
        return _LogDisplayManagerCls
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(list(globals().keys()) + ["LogDisplayManager"])
