
class SidebarEventManager:
    """侧边栏事件管理器（MQTT / Perf / ALM / BI / 测试管理）。"""

    def __init__(self, sidebar):
        self.sidebar = sidebar
        self.mqtt_icon_clicked_callback = None
        self.perf_icon_clicked_callback = None
        self.alm_icon_clicked_callback = None
        self.bi_icon_clicked_callback = None
        self.test_mgmt_icon_clicked_callback = None

    def set_mqtt_icon_clicked_callback(self, callback):
        self.mqtt_icon_clicked_callback = callback

    def set_perf_icon_clicked_callback(self, callback):
        self.perf_icon_clicked_callback = callback

    def set_alm_icon_clicked_callback(self, callback):
        self.alm_icon_clicked_callback = callback

    def set_bi_icon_clicked_callback(self, callback):
        self.bi_icon_clicked_callback = callback

    def set_test_mgmt_icon_clicked_callback(self, callback):
        self.test_mgmt_icon_clicked_callback = callback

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

    def _clear_nav_checked(self) -> None:
        for attr in ("mqtt_icon", "perf_icon", "alm_icon", "bi_icon", "test_mgmt_icon"):
            icon = getattr(self.sidebar, attr, None)
            if icon is not None:
                icon.setChecked(False)

    def on_mqtt_icon_clicked(self, event):
        self._clear_nav_checked()
        self.sidebar.mqtt_icon.setChecked(True)
        self._apply_mqtt_toolbar(True)
        self._apply_tab_bar()
        if self.mqtt_icon_clicked_callback:
            self.mqtt_icon_clicked_callback()

    def on_perf_icon_clicked(self, event):
        self._clear_nav_checked()
        perf = getattr(self.sidebar, "perf_icon", None)
        if perf is not None:
            perf.setChecked(True)
        self._apply_mqtt_toolbar(False)
        if self.perf_icon_clicked_callback:
            self.perf_icon_clicked_callback()

    def on_alm_icon_clicked(self, event):
        self._clear_nav_checked()
        alm = getattr(self.sidebar, "alm_icon", None)
        if alm is not None:
            alm.setChecked(True)
        self._apply_mqtt_toolbar(False)
        if self.alm_icon_clicked_callback:
            self.alm_icon_clicked_callback()

    def on_bi_icon_clicked(self, event):
        self._clear_nav_checked()
        bi = getattr(self.sidebar, "bi_icon", None)
        if bi is not None:
            bi.setChecked(True)
        self._apply_mqtt_toolbar(False)
        if self.bi_icon_clicked_callback:
            self.bi_icon_clicked_callback()

    def on_test_mgmt_icon_clicked(self, event):
        self._clear_nav_checked()
        icon = getattr(self.sidebar, "test_mgmt_icon", None)
        if icon is not None:
            icon.setChecked(True)
        self._apply_mqtt_toolbar(False)
        if self.test_mgmt_icon_clicked_callback:
            self.test_mgmt_icon_clicked_callback()
