"""统一内联搜索框：放大镜 + 清除按钮 + 左对齐提示/输入。

所有主界面搜索框应通过本模块创建或 setup，保证样式与清除行为一致。

使用方式:
    from components.common.inline_search_field import (
        create_inline_search_field,
        setup_inline_search_field,
        refresh_inline_search_field,
    )

    edit = create_inline_search_field(parent, placeholder="搜索…")
    # 或对已有 QLineEdit：
    setup_inline_search_field(edit, on_clear=..., block_text_changed=True)
"""
from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLineEdit, QWidget

from components.common.inline_search_clear import attach_inline_clear, refresh_inline_clear
from components.common.search_icon_helper import add_search_icon, refresh_search_icon


def setup_inline_search_field(
    line_edit: QLineEdit,
    *,
    placeholder: str | None = None,
    height: int | None = 30,
    min_width: int | None = 150,
    style_key: str | None = "inline_search_field",
    apply_style: bool = True,
    add_icon: bool = True,
    clear: bool = True,
    on_clear: Callable[[], None] | None = None,
    block_text_changed: bool = False,
) -> QLineEdit:
    """为已有 QLineEdit 安装统一搜索样式、左对齐、图标与清除按钮。"""
    if placeholder is not None:
        line_edit.setPlaceholderText(placeholder)
    if height is not None:
        line_edit.setFixedHeight(int(height))
    if min_width is not None:
        line_edit.setMinimumWidth(int(min_width))

    # 提示文案与输入正文均靠左（垂直居中）
    line_edit.setAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    )

    if apply_style and style_key:
        line_edit.setProperty("_theme_style_key", style_key)
        try:
            from utils.theme_styles import apply_themed_style

            apply_themed_style(line_edit, style_key)
        except Exception:
            pass

    if add_icon and getattr(line_edit, "_search_icon_filter", None) is None:
        add_search_icon(line_edit)

    if clear:
        attach_inline_clear(
            line_edit,
            on_clear=on_clear,
            block_text_changed=block_text_changed,
        )

    line_edit.setProperty("_inline_search_field", True)
    return line_edit


def create_inline_search_field(
    parent: QWidget | None = None,
    *,
    placeholder: str = "",
    height: int | None = 30,
    min_width: int | None = 150,
    style_key: str | None = "inline_search_field",
    apply_style: bool = True,
    add_icon: bool = True,
    clear: bool = True,
    on_clear: Callable[[], None] | None = None,
    block_text_changed: bool = False,
) -> QLineEdit:
    """创建统一样式的内联搜索框。"""
    edit = QLineEdit(parent)
    return setup_inline_search_field(
        edit,
        placeholder=placeholder,
        height=height,
        min_width=min_width,
        style_key=style_key,
        apply_style=apply_style,
        add_icon=add_icon,
        clear=clear,
        on_clear=on_clear,
        block_text_changed=block_text_changed,
    )


def refresh_inline_search_field(line_edit: QLineEdit) -> None:
    """主题切换后刷新图标与清除按钮。"""
    refresh_search_icon(line_edit)
    refresh_inline_clear(line_edit)