"""BI 指标卡片可见性：持久化、菜单与左右侧联动。"""

from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QWidget

from components.bi.bi_metric_catalog import (
    load_bi_escape_rate_metric_catalog,
    load_bi_metric_catalog,
    load_bi_work_item_metric_catalog,
)
from components.bi.bi_metric_visibility_popup import BiMetricVisibilityPopup
from components.alm.http.bi_filter_store import (
    load_bi_metric_display_order,
    load_bi_visible_metric_keys,
    merge_metric_display_order,
    save_bi_metric_display_order,
    save_bi_visible_metric_keys,
)

BI_METRIC_VISIBILITY_SCOPES = ("email", "headers", "params", "escape")


def _catalog_for_scope(scope: str):
    token = str(scope or "").strip()
    if token == "params":
        return load_bi_work_item_metric_catalog()
    if token == "escape":
        return load_bi_escape_rate_metric_catalog()
    return load_bi_metric_catalog()


class BiMetricVisibilityController(QObject):
    """按左侧卡片 scope 独立管理指标勾选、排序，并同步到对应右侧页面。"""

    visibility_changed = pyqtSignal(str, set)
    order_changed = pyqtSignal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._catalog = load_bi_metric_catalog()
        catalog_keys = [metric.key for metric in self._catalog.metrics]
        self._visible_by_scope: dict[str, set[str]] = {}
        self._order_by_scope: dict[str, list[str]] = {}
        for scope in BI_METRIC_VISIBILITY_SCOPES:
            scope_catalog = _catalog_for_scope(scope)
            scope_keys = [metric.key for metric in scope_catalog.metrics]
            self._visible_by_scope[scope] = load_bi_visible_metric_keys(
                scope=scope,
                catalog_keys=scope_keys,
            )
            self._order_by_scope[scope] = load_bi_metric_display_order(
                scope=scope,
                catalog_keys=scope_keys,
            )
        self._active_scope = BI_METRIC_VISIBILITY_SCOPES[0]
        self._popup: BiMetricVisibilityPopup | None = None

    def visible_keys(self, scope: str | None = None) -> set[str]:
        token = str(scope or self._active_scope or "").strip() or BI_METRIC_VISIBILITY_SCOPES[0]
        return set(self._visible_by_scope.get(token, set()))

    def display_order(self, scope: str | None = None) -> list[str]:
        token = str(scope or self._active_scope or "").strip() or BI_METRIC_VISIBILITY_SCOPES[0]
        return list(self._order_by_scope.get(token, []))

    def ordered_visible_keys(self, scope: str | None = None) -> list[str]:
        token = str(scope or self._active_scope or "").strip() or BI_METRIC_VISIBILITY_SCOPES[0]
        visible = self.visible_keys(token)
        return [key for key in self.display_order(token) if key in visible]

    def reload_catalog(self) -> None:
        self._catalog = load_bi_metric_catalog()
        for scope in BI_METRIC_VISIBILITY_SCOPES:
            scope_catalog = _catalog_for_scope(scope)
            catalog_keys = [metric.key for metric in scope_catalog.metrics]
            catalog_set = set(catalog_keys)
            current = {key for key in self._visible_by_scope.get(scope, set()) if key in catalog_set}
            if catalog_set and not current:
                current = set(catalog_keys)
            self._visible_by_scope[scope] = current
            self._order_by_scope[scope] = merge_metric_display_order(
                self._order_by_scope.get(scope, []),
                catalog_keys,
            )
            self._persist_scope(scope)
            self.visibility_changed.emit(scope, set(current))
            self.order_changed.emit(scope)

    def show_menu(self, anchor: QWidget, scope: str) -> None:
        scope_token = str(scope or "").strip()
        if scope_token not in BI_METRIC_VISIBILITY_SCOPES:
            return

        self._active_scope = scope_token
        scope_catalog = _catalog_for_scope(scope_token)
        catalog_keys = [metric.key for metric in scope_catalog.metrics]
        catalog_set = set(catalog_keys)
        current = {key for key in self._visible_by_scope.get(scope_token, set()) if key in catalog_set}
        if catalog_set and not current:
            current = set(catalog_keys)
        self._visible_by_scope[scope_token] = current
        self._order_by_scope[scope_token] = merge_metric_display_order(
            self._order_by_scope.get(scope_token, []),
            catalog_keys,
        )

        metrics_by_key = {metric.key: metric for metric in scope_catalog.metrics}
        ordered_metrics = [
            metrics_by_key[key]
            for key in self._order_by_scope[scope_token]
            if key in metrics_by_key
        ]

        popup = BiMetricVisibilityPopup(anchor.window())
        self._popup = popup
        popup.open_with_metrics(
            anchor,
            ordered_metrics,
            current,
            on_toggle=self._on_metric_toggled,
            on_reorder=self._on_metric_reordered,
        )

    def _on_metric_toggled(self, metric_key: str, checked: bool) -> bool:
        token = str(metric_key or "").strip()
        scope = self._active_scope
        if not token or scope not in BI_METRIC_VISIBILITY_SCOPES:
            return False

        visible = set(self._visible_by_scope.get(scope, set()))
        if checked:
            visible.add(token)
        else:
            remaining = {key for key in visible if key != token}
            if not remaining:
                return False
            visible = remaining

        self._visible_by_scope[scope] = visible
        self._persist_scope(scope)
        self.visibility_changed.emit(scope, set(visible))
        return True

    def _on_metric_reordered(self, ordered_keys: list[str]) -> None:
        scope = self._active_scope
        if scope not in BI_METRIC_VISIBILITY_SCOPES:
            return
        catalog_keys = [metric.key for metric in _catalog_for_scope(scope).metrics]
        normalized = merge_metric_display_order(ordered_keys, catalog_keys)
        if normalized == self._order_by_scope.get(scope, []):
            return
        self._order_by_scope[scope] = normalized
        save_bi_metric_display_order(scope=scope, metric_keys=normalized)
        self.order_changed.emit(scope)

    def _persist_scope(self, scope: str) -> None:
        catalog_keys = [metric.key for metric in _catalog_for_scope(scope).metrics]
        visible = self._visible_by_scope.get(scope, set())
        ordered_visible = [key for key in self._order_by_scope.get(scope, catalog_keys) if key in visible]
        if not ordered_visible:
            ordered_visible = [key for key in catalog_keys if key in visible]
        save_bi_visible_metric_keys(scope=scope, metric_keys=ordered_visible)
