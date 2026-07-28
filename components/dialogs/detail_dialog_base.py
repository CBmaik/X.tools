"""测点/服务详情弹窗同构壳：标题栏、表单行、内容滚动区、编辑按钮区。"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from components.custom_scroll_area import CustomScrollArea
from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import (
    DialogHeaderBar,
    apply_gateway_close_button_theme,
    install_dialog_chrome,
    make_gateway_close_button,
)
from utils.style_manager import global_style_manager
from utils.theme_palette import required_field_label_html


class DetailDialogBase(ModalDialog):
    """Point/Service 详情共用脚手架；子类实现内容填充与保存校验。"""

    data_saved = pyqtSignal(dict)

    _STYLE_GROUP = "point_detail_dialog"
    _LABEL_MIN_WIDTH = 88
    _DIALOG_TITLE = "详情"
    _THEME_ERROR_MSG = "刷新详情弹窗主题失败"

    @classmethod
    def _style(cls, name: str, fallback: str = "") -> str:
        return global_style_manager.get_style(cls._STYLE_GROUP, name, fallback)

    # 兼容旧调用名（子类历史代码 / 外部）
    _pd_style = _style
    _sd_style = _style

    def _create_field_label(self, text: str, required: bool = False) -> QLabel:
        label = QLabel(self)
        if required:
            label.setText(required_field_label_html(text))
        else:
            label.setText(text)
        label.setStyleSheet(self._style("form_label"))
        label.setMinimumWidth(self._LABEL_MIN_WIDTH)
        label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        return label

    def _create_form_row(
        self, label_text: str, widget: QWidget, required: bool = False
    ) -> QWidget:
        row = QWidget(self)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(self._create_field_label(label_text, required), 0)
        layout.addWidget(widget, 1)
        return row

    def _apply_input_style(self, widget: QWidget) -> None:
        style = self._style("form_input")
        if style:
            widget.setStyleSheet(style)

    def _section_header(self, title: str) -> QLabel:
        header = QLabel(title, self)
        header.setObjectName("PointDetailSectionHeader")
        header.setStyleSheet(self._style("section_header"))
        return header

    def _setup_detail_shell(self, title: str, *, width: int = 540, height: int = 520) -> None:
        """固定尺寸、样式与居中；子类 __init__ 在装载数据后调用。"""
        self.is_edit_mode = False
        self.setWindowTitle(title)
        self.setFixedSize(width, height)
        self.setModal(True)
        dialog_style = self._style("dialog") or global_style_manager.get_style(
            "window", "detail_dialog"
        )
        if dialog_style:
            self.setStyleSheet(dialog_style)
        self.center_on_screen()
        self.init_layout()

    def init_layout(self):
        title = self._DIALOG_TITLE
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(12)
        self.layout.setContentsMargins(0, 0, 0, 14)
        install_dialog_chrome(self, self.layout, title)

        self._chrome_header = DialogHeaderBar(title, self, show_close=False)
        self.layout.addWidget(self._chrome_header)
        self._add_custom_close_button()

        self.title_container = QWidget(self)
        title_layout = QHBoxLayout(self.title_container)
        title_layout.setContentsMargins(15, 10, 15, 5)
        title_layout.setSpacing(0)

        self.title_label = QLabel(title)
        self.title_label.setStyleSheet(self._style("title"))
        title_layout.addWidget(self.title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        title_layout.addStretch()

        self.layout.addWidget(self.title_container)

        self.content_container = QWidget(self)
        content_container_layout = QVBoxLayout(self.content_container)
        content_container_layout.setContentsMargins(15, 0, 15, 0)
        content_container_layout.setSpacing(0)

        self.content_scroll = self._create_content_area()
        content_container_layout.addWidget(self.content_scroll)

        self.layout.addWidget(self.content_container)

        separator = QFrame(self)
        separator.setObjectName("PointDetailActionSeparator")
        separator.setFixedHeight(1)
        separator.setStyleSheet(self._style("action_separator"))
        self.layout.addWidget(separator)

        self.button_container = self._create_button_area()
        self.layout.addWidget(self.button_container)

    def _add_custom_close_button(self):
        self._close_btn = make_gateway_close_button(self._dismiss_dialog, parent=self)
        self._chrome_header.layout().addWidget(
            self._close_btn, 0, Qt.AlignmentFlag.AlignVCenter
        )

    def _create_button_area(self):
        button_container = QWidget(self)
        button_layout = QHBoxLayout(button_container)
        button_layout.setContentsMargins(15, 0, 15, 0)
        button_layout.setSpacing(10)
        button_layout.addStretch()

        self.edit_toggle_btn = QPushButton("编辑")
        self.edit_toggle_btn.setFixedHeight(38)
        self.edit_toggle_btn.setMinimumWidth(88)
        self.edit_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_toggle_btn.clicked.connect(self._on_edit_toggle_clicked)
        button_layout.addWidget(self.edit_toggle_btn)

        self.close_save_btn = QPushButton("关闭")
        self.close_save_btn.setFixedHeight(38)
        self.close_save_btn.setMinimumWidth(88)
        self.close_save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_save_btn.clicked.connect(self._on_close_save_clicked)
        button_layout.addWidget(self.close_save_btn)

        self._apply_button_styles()
        return button_container

    def _apply_button_styles(self):
        if self.is_edit_mode:
            self.edit_toggle_btn.setStyleSheet(self._style("btn_link"))
            self.close_save_btn.setStyleSheet(self._style("btn_save"))
        else:
            self.edit_toggle_btn.setStyleSheet(self._style("btn_edit"))
            self.close_save_btn.setStyleSheet(self._style("btn_link"))

    def _on_edit_toggle_clicked(self):
        if not self.is_edit_mode:
            self._enter_edit_mode()
        else:
            self._cancel_edit_mode()

    def _dismiss_dialog(self) -> None:
        self.reject()

    def _on_close_save_clicked(self):
        if self.is_edit_mode:
            self._save_and_exit()
        else:
            self._dismiss_dialog()

    def _create_content_area(self):
        scroll_area = CustomScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setStyleSheet(self._style("scroll_area"))

        content_widget = QWidget()
        content_widget.setObjectName("content_widget")
        content_widget.setStyleSheet(self._style("content_panel"))
        self._content_widget = content_widget

        self.content_layout = QVBoxLayout(content_widget)
        self.content_layout.setContentsMargins(18, 16, 18, 16)
        self.content_layout.setSpacing(14)

        self.view_content_widget = QWidget()
        self.view_content_widget.setObjectName("view_content")
        self.view_layout = QVBoxLayout(self.view_content_widget)
        self.view_layout.setContentsMargins(0, 0, 0, 0)
        self.view_layout.setSpacing(12)
        self._populate_view_content()
        self.content_layout.addWidget(self.view_content_widget)

        self.edit_content_widget = QWidget()
        self.edit_content_widget.setObjectName("edit_content")
        self.edit_layout = QVBoxLayout(self.edit_content_widget)
        self.edit_layout.setContentsMargins(0, 0, 0, 0)
        self.edit_layout.setSpacing(12)
        self.edit_content_widget.setVisible(False)
        self.content_layout.addWidget(self.edit_content_widget)

        self.content_layout.addStretch()
        scroll_area.setWidget(content_widget)
        return scroll_area

    def _create_info_row(self, label_text, value_text):
        row_widget = QWidget(self)
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 3, 0, 3)
        row_layout.setSpacing(14)

        label = self._create_field_label(label_text, required=False)
        row_layout.addWidget(label, 0)

        value = QLabel(str(value_text), row_widget)
        value.setStyleSheet(self._style("info_value"))
        value.setWordWrap(True)
        value.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        row_layout.addWidget(value, 1)
        return row_widget

    def _create_info_section(self, title: str, fields: list) -> QWidget:
        section_widget = QWidget(self)
        section_layout = QVBoxLayout(section_widget)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(10)
        section_layout.addWidget(self._section_header(title))
        for label_text, value in fields:
            section_layout.addWidget(self._create_info_row(label_text, value))
        return section_widget

    @staticmethod
    def format_timestamp(ts):
        from components.common.data_formatter import format_timestamp

        return format_timestamp(ts, zero="-", on_error="str")

    def showEvent(self, event):
        self.apply_theme()
        super().showEvent(event)

    def apply_theme(self) -> None:
        try:
            sm = global_style_manager
            section_bg = "background: transparent;"
            dialog_style = self._style("dialog") or sm.get_style(
                "window", "detail_dialog"
            )
            if dialog_style:
                self.setStyleSheet(dialog_style)
            if hasattr(self, "_chrome_header"):
                self._chrome_header.apply_theme()
            if getattr(self, "_close_btn", None):
                apply_gateway_close_button_theme(self._close_btn)

            self.title_label.setStyleSheet(self._style("title"))
            for container in (
                getattr(self, "title_container", None),
                getattr(self, "content_container", None),
                getattr(self, "button_container", None),
            ):
                if container is not None:
                    container.setStyleSheet(section_bg)
            if getattr(self, "content_scroll", None):
                self.content_scroll.setStyleSheet(self._style("scroll_area"))
            if getattr(self, "_content_widget", None):
                self._content_widget.setStyleSheet(self._style("content_panel"))
            self._apply_button_styles()
            self._apply_theme_extras()
        except Exception:
            from utils.logger import global_logger

            global_logger.exception(self._THEME_ERROR_MSG)

    def _apply_theme_extras(self) -> None:
        """子类扩展主题刷新（如服务选择器）。"""

    def _populate_view_content(self):
        raise NotImplementedError

    def _enter_edit_mode(self):
        raise NotImplementedError

    def _cancel_edit_mode(self):
        raise NotImplementedError

    def _save_and_exit(self):
        raise NotImplementedError
