"""应用页顶栏与窗控主题刷新：ALM / BI 共用，不改 margins 与控件顺序。"""

from __future__ import annotations

from collections.abc import Sequence

from PyQt6.QtWidgets import QHBoxLayout, QLabel, QWidget


def build_app_page_header(
    parent: QWidget,
    *,
    title: str | None = None,
    main_window: QWidget | None = None,
    leading_widgets: Sequence[QWidget] | None = None,
    leading_stretch: bool = False,
    include_window_controls: bool = True,
) -> QWidget:
    """构建 AppPageHeader：可选 leading 插槽、标题、窗控。

    leading_widgets 按序插入；若 leading_stretch 为 True，第一个之后的 leading
    以 stretch=1 添加（供 ALM timeline status strip）。
    """
    from components.alm.http.alm_surface_styles import (
        alm_page_header_label_style,
        alm_page_header_style,
    )
    from components.alm.ui.app_page_header import AppPageHeader
    from components.window_controls import WindowControls

    host_window = main_window if main_window is not None else parent
    header = AppPageHeader(parent, main_window=host_window)
    header.setStyleSheet(alm_page_header_style())
    layout = QHBoxLayout(header)
    # 上间距与 MQTT 右侧页签胶囊 / 左侧顶栏 LEFT_TOP_BAR_MARGIN_TOP 一致
    from utils.left_container.layout_constants import LEFT_TOP_BAR_MARGIN_TOP

    m_top = int(LEFT_TOP_BAR_MARGIN_TOP)
    layout.setContentsMargins(12, m_top, 4, 0)

    if leading_widgets:
        for index, widget in enumerate(leading_widgets):
            if leading_stretch and index > 0:
                layout.addWidget(widget, 1)
            else:
                layout.addWidget(widget)
    elif title:
        label = QLabel(title)
        label.setObjectName("AppPageHeaderLabel")
        label.setStyleSheet(alm_page_header_label_style())
        layout.addWidget(label)

    layout.addStretch(1)
    if include_window_controls:
        layout.addWidget(WindowControls(header, main_window=host_window))
    return header


def refresh_window_controls_in(widget: QWidget | None) -> None:
    if widget is None:
        return
    from components.window_controls import WindowControls

    for controls in widget.findChildren(WindowControls):
        refresh = getattr(controls, "refresh_theme", None) or getattr(controls, "apply_theme", None)
        if callable(refresh):
            refresh()


def apply_workspace_page_chrome_theme(page: QWidget) -> None:
    """刷新工作区页壳层：右栏底色、顶栏、标题、窗控、body。"""
    from components.alm.http.alm_surface_styles import (
        alm_page_header_label_style,
        alm_page_header_style,
        workspace_body_style,
    )
    from utils.style_manager import global_style_manager

    page.setStyleSheet(global_style_manager.get_style("window", "right_container"))
    header = page.findChild(QWidget, "AppPageHeader")
    if header is not None:
        header.setStyleSheet(alm_page_header_style())
        header_label = header.findChild(QLabel, "AppPageHeaderLabel")
        if header_label is not None:
            header_label.setStyleSheet(alm_page_header_label_style())
        host = getattr(page, "_main_window", None)
        if host is not None and hasattr(host, "_refresh_app_page_header_window_controls"):
            host._refresh_app_page_header_window_controls(header)
        else:
            refresh_window_controls_in(header)
    body = page.findChild(QWidget, "AppWorkspaceBody")
    if body is not None:
        body.setStyleSheet(workspace_body_style())
