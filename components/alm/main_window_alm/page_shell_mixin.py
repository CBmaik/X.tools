from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmPageShellMixin:
    """ALM mixin: page shell"""
    def _build_header(
        self,
        title: str | None = None,
        *,
        icon_type: str | None = None,
    ) -> QWidget:
        from components.common.app_page_chrome import build_app_page_header

        host_window = getattr(self, "_main_window", None) or self
        leading: list[QWidget] = []
        leading_stretch = False
        if icon_type:
            from components.alm.ui.alm_iteration_timeline import AlmTimelineHeaderStatusStrip
            from components.alm.ui.alm_timeline_popup import AlmTimelinePopup

            icon_btn = LineIconButton(icon_type, self)
            icon_btn.set_icon_size(16)
            icon_btn.set_line_width(1.6)
            icon_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            icon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            icon_btn.apply_timeline_header_style()
            icon_btn.setToolTip("迭代时间节点")
            icon_btn.clicked.connect(lambda: AlmTimelinePopup.toggle(icon_btn))
            status_strip = AlmTimelineHeaderStatusStrip(icon_btn, self)
            status_strip.refresh()
            leading = [icon_btn, status_strip]
            leading_stretch = True

        return build_app_page_header(
            self,
            title=None if leading else title,
            main_window=host_window,
            leading_widgets=leading or None,
            leading_stretch=leading_stretch,
            include_window_controls=True,
        )

    def _refresh_app_page_header_window_controls(self, header: QWidget | None) -> None:
        from components.common.app_page_chrome import refresh_window_controls_in

        refresh_window_controls_in(header)

    def _refresh_alm_timeline_header_status(self, header: QWidget | None) -> None:
        if header is None:
            return
        from components.alm.ui.alm_iteration_timeline import AlmTimelineHeaderStatusStrip

        status_strip = header.findChild(AlmTimelineHeaderStatusStrip, "AppPageHeaderTimelineStrip")
        if status_strip is None:
            return
        status_strip.refresh()
    def _section_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("HttpSectionLabel")
        label.setStyleSheet(http_section_label_style())
        return label
