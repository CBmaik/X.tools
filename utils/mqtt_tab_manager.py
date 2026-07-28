import importlib
import random

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QPushButton

from utils.workspace_tab_manager_base import WorkspaceTabManagerBase


class MqttTabManager(WorkspaceTabManagerBase):
    page_type = "mqtt"

    def __init__(self, parent=None, tooltip=None, main_window=None):
        super().__init__(parent)
        self._init_workspace_state(parent, tooltip, main_window)

        self._init_workspace_managers()
        self._finish_workspace_setup()

    def init_tab_container(self):
        self._create_tab_bar_container()

        self.add_tab_btn = QPushButton("+", self.tab_container)
        self.add_tab_btn.setObjectName("MqttAddTabButton")
        self.add_tab_btn.setFixedSize(28, 28)
        from utils.theme_styles import apply_themed_style

        apply_themed_style(self.add_tab_btn, "tab_add_button")
        self.add_tab_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.add_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_tab_btn.setToolTip("新建页签")
        self.add_tab_btn.clicked.connect(self.on_add_tab_clicked)
        self.tab_layout.addWidget(self.add_tab_btn)
        self.update_tab_widths()

    @staticmethod
    def _mqtt_config_incomplete(title: str, page_data: dict | None = None) -> bool:
        """MQTT 必填是否不完整。自动弹窗判定以落盘配置为准，避免表单未回填误判。"""
        from utils.mqtt.mqtt_config_validator import MqttConfigValidator
        from utils.tab_config_store import load_tab_config

        page_data = page_data or {}
        config = dict(load_tab_config(title) or {})
        # 表单用 title 回填 name；判定时对齐，避免仅缺 name 键误判
        if not str(config.get("name") or "").strip():
            config["name"] = title
        is_valid, _missing, _err = MqttConfigValidator.validate_config(config)
        if is_valid:
            return False

        # 落盘已不全时，仅当表单里已有实质输入才以表单为准（用户正在编辑）
        mqtt_form = page_data.get("mqtt_form")
        if mqtt_form is not None and hasattr(mqtt_form, "get_form_data"):
            try:
                form_data = dict(mqtt_form.get_form_data() or {})
                has_input = any(
                    str(form_data.get(key) or "").strip()
                    for key in ("server", "password", "topic", "port")
                )
                if has_input:
                    if not str(form_data.get("name") or "").strip():
                        form_data["name"] = title
                    form_ok, _, _ = MqttConfigValidator.validate_config(form_data)
                    return not form_ok
            except Exception:
                pass
        return True

    @classmethod
    def _tab_needs_gateway_setup(cls, title: str, page_data: dict | None = None) -> bool:
        """仅当页签「无设备且 MQTT 无完整配置」时需要自动引导（完全无数据）。"""
        try:
            from utils.tab_device_service import TabDeviceService

            no_devices = not TabDeviceService.list_devices(title)
            if not no_devices:
                return False
            return cls._mqtt_config_incomplete(title, page_data)
        except Exception:
            # 自动弹窗失败时宁可不弹，避免有数据页签被误打扰
            return False

    def _open_gateway_dialog(self) -> None:
        main_window = self.__dict__.get("main_window")
        if main_window is None:
            return
        try:
            msm = getattr(main_window, "mqtt_status_manager", None)
            if msm is not None and hasattr(msm, "toggle_gateway_container"):
                msm.toggle_gateway_container()
                return
            from components.gateway_container import GatewayContainer

            GatewayContainer(main_window).exec()
        except Exception as e:
            global_logger = importlib.import_module("utils.logger").global_logger
            global_logger.error(f"自动打开网关弹窗失败: {e}")

    def maybe_prompt_gateway_setup(self, *, force: bool = False, delay_ms: int = 150) -> None:
        """活动页签首次需要引导时弹出网关注册。

        - 仅「无设备 + MQTT 配置不完整」的空页签才自动弹。
        - 每个页签会话内只自动评估/弹一次（page_data['_gateway_setup_prompted']）。
        - 新建页签：force=True，忽略已评估标记，仍按空页签条件决定。
        """
        attempts = {"n": 0}

        def _try_open() -> None:
            state = self.__dict__
            main_window = state.get("main_window")
            if main_window is None:
                return
            tsm = state.get("tab_state_manager")
            if tsm is not None and getattr(tsm, "_restoring", False):
                attempts["n"] += 1
                if attempts["n"] < 50:
                    QTimer.singleShot(100, _try_open)
                return
            if getattr(main_window, "mqtt_status_manager", None) is None:
                attempts["n"] += 1
                if attempts["n"] < 50:
                    QTimer.singleShot(100, _try_open)
                return
            tab_pages = state.get("tab_pages") or []
            if not tab_pages:
                attempts["n"] += 1
                if attempts["n"] < 50:
                    QTimer.singleShot(100, _try_open)
                return
            idx = state.get("active_tab_index", 0)
            if not (0 <= idx < len(tab_pages)):
                return
            page = tab_pages[idx]
            if not isinstance(page, dict):
                return
            title = page.get("title") or ""
            if not title:
                return
            if page.get("_gateway_setup_prompted") and not force:
                return
            needs = self._tab_needs_gateway_setup(title, page)
            page["_gateway_setup_prompted"] = True
            if not needs:
                return
            self._gateway_setup_auto_prompted = True
            self._open_gateway_dialog()

        QTimer.singleShot(max(0, int(delay_ms)), _try_open)

    def on_add_tab_clicked(self):
        if len(self.tabs) >= self.tab_ui_manager.max_tabs:
            global_logger = importlib.import_module("utils.logger").global_logger
            global_logger.warning(f"添加页签失败：已达到最大页签数量 {self.tab_ui_manager.max_tabs}")
            if self.tooltip:
                self.tooltip.show_tooltip(
                    f"已达到最大页签数量 {self.tab_ui_manager.max_tabs}", status="error"
                )
            return

        tab_names = [
            "翠微", "望舒", "灵泽", "纤凝", "扶摇", "寒酥", "碧落", "青冥",
            "紫宸", "玄渊", "赤霄", "银汉", "玉衡", "天玑", "天枢", "摇光",
        ]
        available_names = [
            name for name in tab_names
            if not self.tab_ui_manager.is_tab_title_exists(self.tab_pages, name)
        ]
        if available_names:
            new_title = random.choice(available_names)
        else:
            tab_count = 1
            while True:
                new_title = f"页签{tab_count}"
                if not self.tab_ui_manager.is_tab_title_exists(self.tab_pages, new_title):
                    break
                tab_count += 1
        if not self.add_new_tab(new_title):
            return
        # 新建成功后切到新页签展示
        new_index = len(self.tabs) - 1
        if new_index < 0:
            return
        # 避免与 active 同索引时 on_tab_clicked 早退（如首个页签）
        if new_index == self.active_tab_index:
            self.active_tab_index = -1
        self.on_tab_clicked(new_index)
        self.maybe_prompt_gateway_setup(force=True, delay_ms=100)

    def cleanup(self):
        self.cleanup_workspace_tab_manager(
            manager_label="MqttTabManager",
            page_widget_keys=("mqtt_page",),
        )
