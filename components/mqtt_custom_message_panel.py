import json

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSizePolicy, QFrame, QTextEdit,
)
from PyQt6.QtCore import Qt, QTimer, QEvent
from PyQt6.QtGui import QCursor

from components.custom_button import TextIconButton
from components.custom_scrollbar import CustomScrollBar
from components.trimmed_line_edit import TrimmedLineEdit
from utils.components.http.json_editor_widget import JsonEditorWidget
from utils.config_manager import global_config_manager
from utils.left_container.layout_constants import (
    LEFT_MARGIN_H,
    LEFT_MARGIN_BOTTOM,
    LEFT_CONTENT_PAD_H,
    LEFT_SECTION_SPACING,
    LEFT_JSON_PAD_H,
)
from utils.mqtt import global_mqtt_manager
from utils.mqtt.mqtt_enums import MqttConnectionStatus
from utils.mqtt.mqtt_message_handler import global_tab_logs_manager
from utils.mqtt_engine.publish_queue import mqtt_client_publish
from utils.logger import global_logger
from utils.theme_palette import divider_color, is_app_dark, text_header, text_muted, text_primary
from utils.theme_styles import edit_field_bg, edit_field_border

_JSON_PLACEHOLDER = '{\n  "opt": 1,\n  "data": {}\n}'


def _card_style() -> str:
    if is_app_dark():
        bg = "rgba(46, 48, 51, 0.88)"
        border = "rgba(255, 255, 255, 0.08)"
    else:
        bg = "rgba(255, 255, 255, 0.96)"
        border = "rgba(0, 0, 0, 0.08)"
    return f"""
    QWidget#mqttCustomMessageCard {{
        background-color: {bg};
        border: 1px solid {border};
        border-radius: 10px;
    }}
"""


def _section_label_style() -> str:
    return (
        f"color: {text_primary()}; font-size: 12px; margin: 0; padding: 0; "
        "background: transparent;"
    )


def _field_style() -> str:
    return (
        f"background: {edit_field_bg()}; color: {text_primary()}; "
        f"border: 1px solid {edit_field_border()}; border-radius: 6px; padding: 6px 8px;"
    )


def _json_frame_style(*, valid: bool | None = None) -> str:
    base = f"background: {edit_field_bg()}; border-radius: 6px;"
    if valid is True:
        return f"{base} border: 1px solid rgba(13, 148, 136, 0.4);"
    if valid is False:
        return f"{base} border: 1px solid rgba(232, 76, 61, 0.85);"
    return f"{base} border: 1px solid {edit_field_border()};"


def _json_error_style() -> str:
    return (
        "color: rgba(232, 76, 61, 0.95); font-size: 11px;"
        "background: transparent; margin: 2px 0 0 0; padding: 0;"
    )


def _json_editor_style() -> str:
    return f"""
    QTextEdit {{
        background: transparent;
        border: none;
        padding: 6px 8px;
        color: {text_primary()};
        font-family: Consolas, 'Cascadia Mono', 'Courier New', monospace;
        font-size: 12px;
        selection-background-color: rgba(13, 148, 136, 0.35);
    }}
"""


def _title_style() -> str:
    return (
        f"color: {text_header()}; font-size: 15px; font-weight: bold;"
        "background: transparent; margin: 0; padding: 0;"
    )


def _subtitle_style() -> str:
    return (
        f"color: {text_muted()}; font-size: 11px;"
        "background: transparent; margin: 2px 0 0 0; padding: 0;"
    )


def _hint_style() -> str:
    return f"color: {text_muted()}; font-size: 11px; background: transparent;"


def _json_badge_style() -> str:
    return (
        "color: rgba(13, 148, 136, 0.95); font-size: 11px; font-weight: bold;"
        "background: rgba(13, 148, 136, 0.14);"
        "border: 1px solid rgba(13, 148, 136, 0.25);"
        "border-radius: 4px; padding: 0 6px; margin: 0;"
    )


def _separator_style(margin_h: int) -> str:
    return f"background: {divider_color()}; border: none; margin: 0 {margin_h}px;"


class _MqttMessageCard(QWidget):
    """半透明圆角卡片容器（背景直接绘制在卡片上，避免子层错位）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("mqttCustomMessageCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(_card_style())


class MqttCustomMessagePanel(QWidget):
    """设备列表与发布控制之间的自定义 MQTT 报文编辑/发送区域。"""

    def __init__(self, parent=None, tab_manager=None, tooltip=None):
        super().__init__(parent)
        self.tab_manager = tab_manager
        self.tooltip = tooltip
        self._json_v_scroll = None
        self._json_h_scroll = None
        self._format_timer = QTimer(self)
        self._format_timer.setSingleShot(True)
        self._format_timer.setInterval(600)
        self._format_timer.timeout.connect(self._auto_format_json)
        self._validate_timer = QTimer(self)
        self._validate_timer.setSingleShot(True)
        self._validate_timer.setInterval(300)
        self._validate_timer.timeout.connect(self._refresh_json_validation_ui)
        self._json_is_valid = None
        self._init_ui()

    def _init_ui(self):
        self.setStyleSheet(
            f"background: transparent; margin: 0 {LEFT_MARGIN_H}px {LEFT_MARGIN_BOTTOM}px {LEFT_MARGIN_H}px;"
        )
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        root = QVBoxLayout(self)
        root.setSpacing(0)
        root.setContentsMargins(0, 0, 0, 0)

        self.card = _MqttMessageCard(self)
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        card_layout = QVBoxLayout(self.card)
        card_layout.setSpacing(0)
        card_layout.setContentsMargins(0, 0, 0, 0)

        header = QWidget(self.card)
        header.setStyleSheet("background: transparent;")
        header_layout = QVBoxLayout(header)
        header_layout.setSpacing(0)
        header_layout.setContentsMargins(
            LEFT_CONTENT_PAD_H, 12, LEFT_CONTENT_PAD_H, LEFT_SECTION_SPACING
        )

        self._title_label = QLabel("自定义 MQTT 报文", header)
        self._title_label.setStyleSheet(_title_style())
        header_layout.addWidget(self._title_label)

        self._subtitle_label = QLabel("编辑 JSON 后发送至当前页签的发布主题", header)
        self._subtitle_label.setStyleSheet(_subtitle_style())
        self._subtitle_label.setWordWrap(True)
        header_layout.addWidget(self._subtitle_label)
        card_layout.addWidget(header)

        self._sep1 = QFrame(self.card)
        self._sep1.setFrameShape(QFrame.Shape.HLine)
        self._sep1.setFixedHeight(1)
        self._sep1.setStyleSheet(_separator_style(LEFT_CONTENT_PAD_H))
        card_layout.addWidget(self._sep1)

        body = QWidget(self.card)
        body.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(body)
        body_layout.setSpacing(LEFT_SECTION_SPACING)
        body_layout.setContentsMargins(0, LEFT_SECTION_SPACING, 0, LEFT_SECTION_SPACING)

        fields_block = QWidget(body)
        fields_block.setStyleSheet("background: transparent;")
        fields_layout = QVBoxLayout(fields_block)
        fields_layout.setSpacing(LEFT_SECTION_SPACING)
        fields_layout.setContentsMargins(LEFT_JSON_PAD_H, 0, LEFT_JSON_PAD_H, 0)

        self._topic_label = QLabel("主题", fields_block)
        self._topic_label.setStyleSheet(_section_label_style())
        fields_layout.addWidget(self._topic_label)

        self.topic_input = TrimmedLineEdit(fields_block)
        self.topic_input.setPlaceholderText("persistent://…/report")
        self.topic_input.setStyleSheet(_field_style())
        self.topic_input.setFixedHeight(34)
        self.topic_input.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        fields_layout.addWidget(self.topic_input)

        json_header_row = QWidget(fields_block)
        json_header_row.setFixedHeight(22)
        json_header_row.setStyleSheet("background: transparent;")
        json_header = QHBoxLayout(json_header_row)
        json_header.setSpacing(6)
        json_header.setContentsMargins(0, 0, 0, 0)
        json_header.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self._json_label = QLabel("报文内容", json_header_row)
        self._json_label.setStyleSheet(_section_label_style())
        self._json_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        json_header.addWidget(self._json_label)

        self._json_badge = QLabel("JSON", json_header_row)
        self._json_badge.setStyleSheet(_json_badge_style())
        self._json_badge.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._json_badge.setFixedHeight(20)
        json_header.addWidget(self._json_badge)
        json_header.addStretch(1)
        fields_layout.addWidget(json_header_row)

        self.json_frame = QWidget(fields_block)
        self.json_frame.setStyleSheet(_json_frame_style())
        self.json_frame.setMinimumHeight(120)
        self.json_frame.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        json_frame_layout = QVBoxLayout(self.json_frame)
        json_frame_layout.setContentsMargins(0, 0, 0, 0)
        json_frame_layout.setSpacing(0)

        self.json_editor_widget = JsonEditorWidget(self.json_frame, show_line_numbers=False)
        self.json_editor_widget.json_editor.setStyleSheet(_json_editor_style())
        self.json_editor_widget.json_editor.setPlaceholderText(_JSON_PLACEHOLDER)
        self.json_editor_widget.json_editor.setTabChangesFocus(True)
        self.json_editor_widget.json_editor.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        json_frame_layout.addWidget(self.json_editor_widget)

        self._install_json_scrollbars()
        self.json_editor_widget.json_editor.textChanged.connect(self._schedule_auto_format)
        self.json_editor_widget.json_editor.textChanged.connect(self._schedule_json_validation)

        fields_layout.addWidget(self.json_frame, 1)

        self.json_error_label = QLabel(fields_block)
        self.json_error_label.setStyleSheet(_json_error_style())
        self.json_error_label.setWordWrap(True)
        self.json_error_label.hide()
        fields_layout.addWidget(self.json_error_label)

        self._refresh_json_validation_ui()
        body_layout.addWidget(fields_block, 1)

        card_layout.addWidget(body, 1)

        self._sep2 = QFrame(self.card)
        self._sep2.setFrameShape(QFrame.Shape.HLine)
        self._sep2.setFixedHeight(1)
        self._sep2.setStyleSheet(_separator_style(LEFT_CONTENT_PAD_H))
        card_layout.addWidget(self._sep2)

        footer = QWidget(self.card)
        footer.setFixedHeight(60)
        footer.setStyleSheet("background: transparent;")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setSpacing(12)
        footer_layout.setContentsMargins(LEFT_CONTENT_PAD_H, 0, LEFT_CONTENT_PAD_H, 16)
        footer_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self._footer_hint = QLabel("发送至上方主题", footer)
        self._footer_hint.setStyleSheet(_hint_style())
        footer_layout.addWidget(self._footer_hint)
        footer_layout.addStretch(1)

        self.send_btn = TextIconButton(
            footer,
            text="发送",
            icon_path="creatives/Release.svg",
            style_category="form",
            style_name="button",
        )
        self.send_btn.setObjectName("MqttCustomSendButton")
        from utils.theme_styles import apply_themed_style
        apply_themed_style(self.send_btn, "mqtt_custom_send")
        self.send_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.send_btn.set_icon_size(18, 18)
        self.send_btn.setFixedHeight(38)
        self.send_btn.setMinimumWidth(96)
        self.send_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.send_btn.setToolTip("发送自定义报文")
        self.send_btn.clicked.connect(self._on_send_clicked)
        footer_layout.addWidget(self.send_btn)
        card_layout.addWidget(footer)

        root.addWidget(self.card, 1)

    def apply_theme(self) -> None:
        from utils.theme_styles import apply_themed_style

        self.card.setStyleSheet(_card_style())
        self._title_label.setStyleSheet(_title_style())
        self._subtitle_label.setStyleSheet(_subtitle_style())
        self._sep1.setStyleSheet(_separator_style(LEFT_CONTENT_PAD_H))
        self._sep2.setStyleSheet(_separator_style(LEFT_CONTENT_PAD_H))
        self._topic_label.setStyleSheet(_section_label_style())
        self._json_label.setStyleSheet(_section_label_style())
        self._json_badge.setStyleSheet(_json_badge_style())
        self._footer_hint.setStyleSheet(_hint_style())
        self.topic_input.setStyleSheet(_field_style())
        self.json_editor_widget.json_editor.setStyleSheet(_json_editor_style())
        self.json_error_label.setStyleSheet(_json_error_style())
        self._refresh_json_validation_ui()
        apply_themed_style(self.send_btn, "mqtt_custom_send")
        for scroll in (self._json_v_scroll, self._json_h_scroll):
            if scroll is not None and hasattr(scroll, "apply_theme"):
                scroll.apply_theme()

    def _install_json_scrollbars(self):
        editor = self.json_editor_widget.json_editor
        self._json_v_scroll = CustomScrollBar(Qt.Orientation.Vertical, editor)
        self._json_h_scroll = CustomScrollBar(Qt.Orientation.Horizontal, editor)
        editor.setVerticalScrollBar(self._json_v_scroll)
        editor.setHorizontalScrollBar(self._json_h_scroll)
        editor.viewport().installEventFilter(self)
        self.json_frame.installEventFilter(self)

    def eventFilter(self, obj, event):
        if self._json_v_scroll and self._json_h_scroll and obj in (
            self.json_frame,
            self.json_editor_widget.json_editor.viewport(),
        ):
            if event.type() == QEvent.Type.Enter:
                self._json_v_scroll.set_container_has_cursor(True)
                self._json_h_scroll.set_container_has_cursor(True)
            elif event.type() == QEvent.Type.Leave:
                self._json_v_scroll.set_container_has_cursor(False)
                self._json_h_scroll.set_container_has_cursor(False)
        return super().eventFilter(obj, event)

    def _get_payload_text(self) -> str:
        return self.json_editor_widget.get_text().strip()

    def _set_payload_text(self, text: str):
        self.json_editor_widget.set_text(text)

    @staticmethod
    def _parse_payload_json(raw: str):
        """
        严格解析报文为 JSON（仅接受单个 JSON 值，不支持多段拼接）。

        Returns:
            (parsed, error_message)
        """
        try:
            return json.loads(raw), None
        except json.JSONDecodeError as e:
            return None, f"第 {e.lineno} 行，第 {e.colno} 列：{e.msg}"

    def _schedule_auto_format(self):
        self._format_timer.start()

    def _schedule_json_validation(self):
        self._validate_timer.start()

    def _refresh_json_validation_ui(self):
        raw = self._get_payload_text()
        if not raw:
            self._json_is_valid = None
            self.json_frame.setStyleSheet(_json_frame_style())
            self.json_error_label.hide()
            return

        _, err = self._parse_payload_json(raw)
        if err:
            self._json_is_valid = False
            self.json_frame.setStyleSheet(_json_frame_style(valid=False))
            self.json_error_label.setText(f"JSON 格式无效：{err}")
            self.json_error_label.show()
        else:
            self._json_is_valid = True
            self.json_frame.setStyleSheet(_json_frame_style(valid=True))
            self.json_error_label.hide()

    def _auto_format_json(self):
        raw = self._get_payload_text()
        if not raw:
            self._refresh_json_validation_ui()
            return
        parsed, err = self._parse_payload_json(raw)
        if err:
            self._refresh_json_validation_ui()
            return
        formatted = json.dumps(parsed, ensure_ascii=False, indent=2)
        if formatted != raw:
            self._set_payload_text(formatted)
        self._refresh_json_validation_ui()

    def refresh_topic_from_config(self):
        tab_title = self._current_tab_title()
        if not tab_title:
            return
        config = global_config_manager.load_config(tab_title) or {}
        topic = (config.get('topic') or '').strip()
        if topic:
            self.topic_input.setText(topic)
        if self._get_payload_text():
            self._auto_format_json()

    def _current_tab_title(self):
        if not self.tab_manager or self.tab_manager.active_tab_index >= len(self.tab_manager.tab_pages):
            return None
        return self.tab_manager.tab_pages[self.tab_manager.active_tab_index].get('title')

    def _on_send_clicked(self):
        tab_title = self._current_tab_title()
        if not tab_title:
            self._show_tip("无法获取当前页签", "error")
            return

        topic = self.topic_input.text().strip()
        if not topic:
            self._show_tip("请填写发布主题", "error")
            return

        self._auto_format_json()
        raw = self._get_payload_text()
        if not raw:
            self._show_tip("请填写报文内容", "error")
            return

        message, json_err = self._parse_payload_json(raw)
        if json_err:
            self._refresh_json_validation_ui()
            self._show_tip(f"报文内容不是有效的 JSON：{json_err}", "error")
            return

        client = global_mqtt_manager.get_client(tab_title)
        if not client or client.status != MqttConnectionStatus.CONNECTED:
            self._show_tip("当前页签 MQTT 未连接", "error")
            return

        paho_client = client.connection_manager.get_client()
        if not paho_client:
            self._show_tip("无法获取 MQTT 客户端实例", "error")
            return

        try:
            payload = json.dumps(message, ensure_ascii=False)
            result = mqtt_client_publish(
                paho_client,
                topic,
                payload,
                qos=0,
                retain=False,
                wait=False,
            )
            rc = getattr(result, "rc", 1)
            queued = getattr(result, "queued", False)
            if rc == 0:
                global_tab_logs_manager.add_log(tab_title, "publish", payload)
                if queued:
                    self._show_tip("自定义报文已入队发送", "success")
                else:
                    self._show_tip("自定义报文发送成功", "success")
                global_logger.info(f"自定义 MQTT 报文已发送: {tab_title} → {topic}")
            else:
                queue = getattr(paho_client, "_x_publish_queue", None)
                stats = queue.get_stats() if queue is not None else {}
                rc = getattr(result, "rc", 1)
                global_logger.warning(
                    "自定义 MQTT 报文发送失败: "
                    f"rc={rc}, tab={tab_title}, topic={topic}, "
                    f"payload_bytes={len(payload.encode('utf-8'))}, "
                    f"queue_depth={stats.get('queue_depth')}, "
                    f"pending={stats.get('pending')}"
                )
                self._show_tip(f"发送失败，错误码：{rc}", "error")
        except Exception as e:
            global_logger.error(f"发送自定义 MQTT 报文失败: {e}", exc_info=True)
            self._show_tip(f"发送失败：{e}", "error")

    def _show_tip(self, message, status):
        if self.tooltip:
            self.tooltip.show_tooltip(message, status=status)
