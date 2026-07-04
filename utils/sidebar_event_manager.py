
class SidebarEventManager:
    """侧边栏事件管理器（MQTT 工作区）。"""

    def __init__(self, sidebar):
        self.sidebar = sidebar
        self.mqtt_icon_clicked_callback = None

    def set_mqtt_icon_clicked_callback(self, callback):
        self.mqtt_icon_clicked_callback = callback

    @staticmethod
    def _set_visible(widget, visible):
        if widget is not None:
            widget.setVisible(visible)

    def _left_container_manager(self):
        parent = getattr(self.sidebar, "parent", None)
        return getattr(parent, "left_container_manager", None) if parent else None

    def _mqtt_tab_manager(self):
        parent = getattr(self.sidebar, "parent", None)
        return getattr(parent, "mqtt_tab_manager", None) if parent else None

    def _mqtt_status_manager(self):
        parent = getattr(self.sidebar, "parent", None)
        return getattr(parent, "mqtt_status_manager", None) if parent else None

    def _apply_mqtt_toolbar(self, visible: bool) -> None:
        msm = self._mqtt_status_manager()
        if not msm:
            return
        for attr in ("gateway_icon", "mqtt_status_btn", "settings_btn"):
            btn = getattr(msm, attr, None)
            self._set_visible(btn, visible)

    def _apply_tab_bar(self) -> None:
        tab_manager = self._mqtt_tab_manager()
        if not tab_manager:
            return

        for indicator in getattr(tab_manager, "status_indicators", []) or []:
            self._set_visible(indicator, True)

        self._set_visible(getattr(tab_manager, "add_tab_btn", None), True)

        for label in getattr(tab_manager, "tab_labels", []) or []:
            self._set_visible(label, True)

        for button in getattr(tab_manager, "close_buttons", []) or []:
            self._set_visible(button, False)

    def on_mqtt_icon_clicked(self, event):
        self.sidebar.mqtt_icon.setChecked(True)
        self._apply_mqtt_toolbar(True)
        self._apply_tab_bar()
        if self.mqtt_icon_clicked_callback:
            self.mqtt_icon_clicked_callback()
