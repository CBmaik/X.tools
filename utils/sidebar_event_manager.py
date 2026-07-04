class SidebarEventManager:
    def __init__(self, sidebar):
        self.sidebar = sidebar
        self._mqtt_callback = None
        self._bi_callback = None
        self._http_callback = None
        self._log_callback = None

    def set_mqtt_icon_clicked_callback(self, callback):
        self._mqtt_callback = callback

    def set_bi_icon_clicked_callback(self, callback):
        self._bi_callback = callback

    def set_http_icon_clicked_callback(self, callback):
        self._http_callback = callback

    def set_log_icon_clicked_callback(self, callback):
        self._log_callback = callback

    def on_mqtt_icon_clicked(self):
        if callable(self._mqtt_callback):
            self._mqtt_callback()

    def on_bi_icon_clicked(self):
        if callable(self._bi_callback):
            self._bi_callback()

    def on_http_icon_clicked(self):
        if callable(self._http_callback):
            self._http_callback()

    def on_log_icon_clicked(self):
        if callable(self._log_callback):
            self._log_callback()
