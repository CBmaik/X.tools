from __future__ import annotations

from main_window_alm.mixin_imports import *  # noqa: F403


class AlmPageShellMixin:
    """ALM mixin: page shell"""
    def _build_header(
        self,
        title: str | None = None,
        *,
        icon_type: str | None = None,
    ) -> QWidget:
        from components.common.app_page_header import AppPageHeader

        header = AppPageHeader(self, main_window=self)
        header.setStyleSheet(alm_page_header_style())
        layout = QHBoxLayout(header)
        layout.setContentsMargins(12, 4, 4, 4)
        if icon_type:
            from components.common.alm_timeline_popup import AlmTimelinePopup

            icon_btn = LineIconButton(icon_type, header)
            icon_btn.set_icon_size(16)
            icon_btn.set_line_width(1.6)
            icon_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            icon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            icon_btn.apply_timeline_header_style()
            icon_btn.setToolTip("迭代时间节点")
            icon_btn.clicked.connect(lambda: AlmTimelinePopup.toggle(icon_btn))
            layout.addWidget(icon_btn)

            from components.common.alm_iteration_timeline import AlmTimelineHeaderStatusStrip

            status_strip = AlmTimelineHeaderStatusStrip(icon_btn, header)
            status_strip.refresh()
            layout.addWidget(status_strip, 1)
        elif title:
            label = QLabel(title)
            label.setObjectName("AppPageHeaderLabel")
            label.setStyleSheet(alm_page_header_label_style())
            layout.addWidget(label)
        layout.addStretch(1)
        from components.window_controls import WindowControls

        layout.addWidget(WindowControls(header, main_window=self))
        return header
    def _refresh_app_page_header_window_controls(self, header: QWidget | None) -> None:
        if header is None:
            return
        from components.window_controls import WindowControls

        for controls in header.findChildren(WindowControls):
            controls.refresh_theme()

    def _refresh_alm_timeline_header_status(self, header: QWidget | None) -> None:
        if header is None:
            return
        from components.common.alm_iteration_timeline import AlmTimelineHeaderStatusStrip

        status_strip = header.findChild(AlmTimelineHeaderStatusStrip, "AppPageHeaderTimelineStrip")
        if status_strip is None:
            return
        status_strip.refresh()
    def _section_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("HttpSectionLabel")
        label.setStyleSheet(http_section_label_style())
        return label
