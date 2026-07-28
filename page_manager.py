import importlib
from PyQt6.QtWidgets import QWidget
from utils.logger import global_logger


class PageManager(QWidget):
    """页面管理器：MQTT 页签页面创建与配置保存。"""

    def __init__(self, parent=None, tooltip=None, tab_manager=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        self.tab_manager = tab_manager

        PageConfigManager = importlib.import_module('utils.page_config_manager').PageConfigManager
        self.page_config_manager = PageConfigManager(parent=self, tooltip=tooltip)

    def _create_mqtt_page(self, title, config):
        MqttPageCreator = importlib.import_module('utils.pages.mqtt_page_creator').MqttPageCreator
        return MqttPageCreator.create_mqtt_page(self.parent, title, config, self.tooltip)

    def _create_other_page(self, title):
        OtherPageCreator = importlib.import_module('utils.pages.other_page_creator').OtherPageCreator
        other_page = OtherPageCreator.create_other_page(self.parent, title)

        def show_points_list(file_name, points_data, initial_edit_row=-1, data_type=None, **kwargs):
            PointsPageCreator = importlib.import_module('utils.pages.points_page_creator').PointsPageCreator
            PointsPageCreator.show_points_list(
                other_page, file_name, points_data, initial_edit_row, data_type, self.tooltip
            )

        def show_points_loading(file_name):
            PointsPageCreator = importlib.import_module('utils.pages.points_page_creator').PointsPageCreator
            PointsPageCreator.show_points_loading(other_page, file_name)

        def show_events_list(file_name, events_data, initial_edit_row=-1):
            EventsPageCreator = importlib.import_module('utils.pages.events_page_creator').EventsPageCreator
            EventsPageCreator.show_events_list(
                other_page, file_name, events_data, initial_edit_row, self.tooltip
            )

        def show_point_history(file_name, points_data, point_key, point_name, data_type="point"):
            from components.history_drawer import HistoryDrawer
            HistoryPageCreator = importlib.import_module('utils.pages.history_page_creator').HistoryPageCreator
            drawer = HistoryDrawer(other_page)

            def on_back():
                drawer.close_drawer()

            HistoryPageCreator.build_history_content(
                drawer.panel, file_name, points_data, point_key, point_name,
                tooltip=self.tooltip, on_back=on_back, tab_title=getattr(other_page, 'tab_title', None),
                data_type=data_type,
            )
            drawer.show_drawer()

        def show_default_icon():
            from utils.pages.empty_state import attach_empty_state
            attach_empty_state(other_page)

        other_page.show_points_list = show_points_list
        other_page.show_points_loading = show_points_loading
        other_page.show_events_list = show_events_list
        other_page.show_point_history = show_point_history
        other_page.show_default_icon = show_default_icon
        return other_page

    def create_mqtt_page(self, title):
        config = self.page_config_manager.load_mqtt_config(title)
        mqtt_page, mqtt_form, mqtt_main_content, mqtt_config_title = self._create_mqtt_page(title, config)

        def on_save_btn_clicked():
            is_valid, missing_fields = mqtt_form.validate_form()
            if not is_valid:
                field_names = mqtt_form.get_field_names_map()
                missing_field_names = [field_names.get(field, field) for field in missing_fields]
                error_msg = f'请填写必填字段：{"、".join(missing_field_names)}'
                if self.tooltip:
                    self.tooltip.show_tooltip(error_msg, status="error")
                return

            form_data = mqtt_form.get_form_data()

            current_title = mqtt_form.title
            new_name = form_data['name'].strip() or current_title

            if new_name != current_title and self.tab_manager:
                tab_index = -1
                for i, tab_data in enumerate(self.tab_manager.tab_pages):
                    if tab_data.get('mqtt_page') == mqtt_page:
                        tab_index = i
                        break
                if tab_index == -1:
                    if self.tooltip:
                        self.tooltip.show_tooltip("无法定位当前页签，改名失败", status="error")
                    return
                if not self.tab_manager.update_tab_title(tab_index, new_name):
                    return
                mqtt_form.title = new_name
                current_title = new_name

            mqtt_config_manager = importlib.import_module(
                'utils.mqtt.mqtt_config_manager'
            ).global_mqtt_config_manager
            client_config = mqtt_config_manager.build_client_config(form_data, mqtt_form.config)
            success, error_msg = mqtt_config_manager.update_config(
                current_title,
                client_config,
                importlib.import_module('utils.mqtt').global_mqtt_manager,
                self.tooltip,
            )
            if not success:
                if self.tooltip and error_msg:
                    self.tooltip.show_tooltip(error_msg, status="error")
                return
            mqtt_form.config = mqtt_config_manager.load_config(current_title)

        mqtt_form.get_save_button().clicked.connect(on_save_btn_clicked)
        return mqtt_page, mqtt_form, mqtt_main_content, mqtt_config_title

    def create_pages(self, title):
        mqtt_page, mqtt_form, mqtt_main_content, mqtt_config_title = self.create_mqtt_page(title)
        other_page = self._create_other_page(title)
        return mqtt_page, other_page, mqtt_form, mqtt_main_content, mqtt_config_title

    def cleanup(self):
        try:
            global_logger.debug("开始清理PageManager资源")

            if self.page_config_manager:
                try:
                    self.page_config_manager.cleanup()
                except Exception as e:
                    global_logger.error(f"清理PageConfigManager失败: {e}")
                finally:
                    self.page_config_manager = None

            self.parent = None
            self.tooltip = None
            self.tab_manager = None

            global_logger.debug("PageManager资源清理完成")
        except Exception as e:
            global_logger.error(f"清理PageManager资源失败: {e}")
