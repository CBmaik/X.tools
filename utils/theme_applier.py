"""将当前有效主题应用到主窗口及已创建的核心 UI。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QWidget

from utils.style_manager import global_style_manager
from utils.theme_palette import main_splitter_stylesheet, page_surface_stylesheet, splitter_handle_stylesheet
from utils.theme_styles import (
    _refresh_themed_registry,
    stylesheet_batch,
    themed_stylesheet,
)
from utils.theme_refresh import refresh_themed_descendants

ThemeScope = Literal["auto", "full", "shell", "mqtt"]


@dataclass(frozen=True, slots=True)
class _ThemeRefreshContext:
    add_row_style: str
    inline_search_style: str
    table_view_style: str
    status_bar_style: str
    status_bar_roles: dict[str, str]


def _refresh_themed_descendants_chunked(root, ctx, *, mode: str = "targeted") -> None:
    """分片刷新子控件主题，避免单次遍历阻塞主线程。"""
    from utils.runtime_tuning import theme_refresh_widget_budget

    budget = theme_refresh_widget_budget()
    state = {"offset": 0}

    def _step() -> None:
        try:
            offset, total = refresh_themed_descendants(
                root,
                ctx,
                mode=mode,
                widget_budget=budget,
                offset=state["offset"],
            )
        except RuntimeError:
            return
        state["offset"] = offset
        if offset < total:
            QTimer.singleShot(0, _step)

    _step()


def _build_theme_refresh_context() -> _ThemeRefreshContext:
    from components.table_core_abstract import build_table_view_stylesheet
    from utils.theme_styles import (
        status_bar_container_stylesheet,
        status_bar_muted_label_stylesheet,
        status_bar_primary_label_stylesheet,
        status_bar_secondary_label_stylesheet,
        status_bar_separator_stylesheet,
    )

    return _ThemeRefreshContext(
        add_row_style=themed_stylesheet("add_row_button"),
        inline_search_style=themed_stylesheet("inline_search_field"),
        table_view_style=build_table_view_stylesheet(),
        status_bar_style=status_bar_container_stylesheet(),
        status_bar_roles={
            "StatusBarPrimary": status_bar_primary_label_stylesheet(),
            "StatusBarSecondary": status_bar_secondary_label_stylesheet(),
            "StatusBarMuted": status_bar_muted_label_stylesheet(),
            "StatusBarSeparator": status_bar_separator_stylesheet(),
        },
    )


def _refresh_tab_bar_surfaces(tab_manager, sm) -> None:
    """刷新页签栏容器与「+」按钮样式。"""
    top = getattr(tab_manager, "top_container", None)
    if top is not None:
        top.setStyleSheet(sm.get_style("tab", "top_container"))

    tab_container = getattr(tab_manager, "tab_container", None)
    if tab_container is not None:
        tab_container.setStyleSheet(sm.get_style("tab", "bar_container"))

    add_btn = getattr(tab_manager, "add_tab_btn", None)
    if add_btn is not None:
        from utils.theme_styles import apply_themed_style

        apply_themed_style(add_btn, "tab_add_button")

    from utils.theme_styles import apply_themed_style

    for close_btn in getattr(tab_manager, "close_buttons", None) or []:
        apply_themed_style(close_btn, "tab_close_button")


def _active_tab_page_data(tab_manager):
    if tab_manager is None:
        return None
    pages = getattr(tab_manager, "tab_pages", None) or []
    idx = getattr(tab_manager, "active_tab_index", 0)
    if 0 <= idx < len(pages) and isinstance(pages[idx], dict):
        return pages[idx]
    return None


def _theme_widget_roots(main_window, scope: str) -> list[QWidget]:
    """可见工作区下用于单次主题树遍历的根节点。"""
    roots: list[QWidget] = []
    sidebar = getattr(main_window, "sidebar", None)
    if sidebar is not None:
        roots.append(sidebar)

    if scope in ("mqtt", "full"):
        mqtt_tm = getattr(main_window, "mqtt_tab_manager", None)
        if mqtt_tm is not None:
            roots.append(mqtt_tm)
        lcm = getattr(main_window, "left_container_manager", None)
        if lcm is not None:
            left = lcm.get_left_container()
            if left is not None:
                roots.append(left)

    return roots


def _apply_global_widget_style_constants() -> None:
    """更新类级 QSS 常量（与可见工作区无关，主题切换时必须执行）。"""
    add_row_style = themed_stylesheet("add_row_button")

    from components.table.points_table_ui import PointsTableUI

    PointsTableUI.ADD_BUTTON_STYLE = add_row_style
    PointsTableUI.CHECKBOX_STYLE = _checkbox_style()

    import components.common.edit_widget_styles as edit_styles

    edit_styles.EDIT_LINEEDIT_STYLE = edit_styles.get_edit_lineedit_style()
    edit_styles.EDIT_TEXTEDIT_STYLE = edit_styles.get_edit_textedit_style()
    edit_styles.EDIT_TABLE_DESCENDANT_LINEEDIT_QSS = edit_styles.get_edit_table_lineedit_qss()
    edit_styles.EDIT_TABLE_DESCENDANT_COMBOBOX_QSS = edit_styles.get_edit_table_combobox_qss()

    from components.table import checkbox_indicator

    checkbox_indicator.CHECKBOX_STYLE = checkbox_indicator.checkbox_stylesheet()
    checkbox_indicator.TABLE_VIEW_CHECKBOX_INDICATOR_QSS = (
        checkbox_indicator.table_view_checkbox_indicator_qss()
    )



def _refresh_alm_theme_caches() -> None:
    """重建 ALM 全局 QSS/绘制色缓存（须在 workspace.apply_theme 之前）。

    Checklist（新代码）：禁止模块级 color() 冻结；paint/QSS 工厂调用时读 tokens。
    Smoke：侧栏外观切换 → ALM 表/成员/筛选 → BI 卡片 → MQTT 活动页+切页签
    → 确认框/详情弹窗 → 悬停提示/小泰气泡。
    """
    try:
        from utils.app_theme_manager import global_app_theme_manager
        effective = getattr(global_app_theme_manager, "effective_theme", "dark")
    except Exception:
        effective = 'dark'
    try:
        from components.alm.http.alm_list_styles import (
            install_alm_table_tooltip_style,
            refresh_alm_theme_styles,
        )
        refresh_alm_theme_styles(effective)
        install_alm_table_tooltip_style()
    except Exception:
        pass
    try:
        from components.alm.ui.alm_table_row_paint import refresh_alm_table_row_paint_colors
        refresh_alm_table_row_paint_colors()
    except Exception:
        pass
    try:
        from components.alm.ui.alm_test_plan_percent_bar_cell import (
            refresh_test_plan_percent_bar_paint_colors,
        )
        refresh_test_plan_percent_bar_paint_colors()
    except Exception:
        pass


WorkspaceKind = Literal["mqtt", "alm", "bi", "perf", "test_mgmt", "none"]
ALL_WORKSPACE_KINDS: tuple[WorkspaceKind, ...] = ("mqtt", "alm", "bi", "perf", "test_mgmt")


def _visible_workspace_kind(main_window) -> WorkspaceKind:
    """根据 content_stack 当前页判定可见工作区。"""
    stack = getattr(main_window, "content_stack", None)
    if stack is None:
        return "none"
    try:
        current = stack.currentWidget()
    except RuntimeError:
        return "none"
    if current is None:
        return "none"
    if current is getattr(main_window, "alm_workspace", None):
        return "alm"
    if current is getattr(main_window, "bi_workspace", None):
        return "bi"
    if current is getattr(main_window, "perf_workspace", None) or current is getattr(
        main_window, "perf_panel", None
    ):
        return "perf"
    if current is getattr(main_window, "test_mgmt_workspace", None):
        return "test_mgmt"
    # index 0 = MQTT main splitter；BI placeholder 仍算 bi 未构建 → none/mqtt
    try:
        idx = stack.currentIndex()
    except RuntimeError:
        return "none"
    if idx == 0:
        return "mqtt"
    if idx == 1:
        return "perf"
    if idx == 2:
        return "alm"
    if idx == 3:
        return "bi" if getattr(main_window, "bi_workspace", None) is not None else "none"
    if idx == 4:
        return (
            "test_mgmt"
            if getattr(main_window, "test_mgmt_workspace", None) is not None
            else "none"
        )
    return "none"


def _stale_workspace_kinds(main_window) -> set[str]:
    stale = getattr(main_window, "_stale_workspace_kinds", None)
    if not isinstance(stale, set):
        stale = set()
        main_window._stale_workspace_kinds = stale
    return stale


def _apply_chrome_theme(main_window) -> None:
    """A0：窗口壳层 only（不含 ALM/BI/Perf/MQTT 工作区深刷）。"""
    sm = global_style_manager

    _refresh_alm_theme_caches()

    main_window.update_window_corner_chrome(force=True)

    sidebar = getattr(main_window, "sidebar", None)
    if sidebar is not None:
        sidebar.setStyleSheet(sm.get_style("window", "sidebar"))
        sidebar.apply_theme()

    menu_btn = getattr(sidebar, "menu_btn", None) if sidebar is not None else None
    if menu_btn is not None:
        menu_btn.setStyleSheet(sm.get_style("button", "sidebar_menu"))
        apply_theme = getattr(menu_btn, "apply_theme", None)
        if callable(apply_theme):
            apply_theme()

    right_container = getattr(main_window, "right_container", None)
    if right_container is not None:
        right_container.setStyleSheet(sm.get_style("window", "right_container"))

    splitter = getattr(main_window, "main_splitter", None)
    if splitter is not None:
        splitter.setStyleSheet(main_splitter_stylesheet())
        hover_filter = getattr(main_window, "_main_splitter_hover_filter", None)
        if hover_filter is not None:
            hover_filter.refresh_theme()


def _apply_workspace_theme(
    main_window,
    kind: WorkspaceKind,
    *,
    mode: str = "visible",
) -> None:
    """刷新指定工作区。mode=visible|full。"""
    if kind == "mqtt":
        _apply_mqtt_workspace_theme(main_window, active_tab_only=(mode != "full"))
        return
    if kind == "alm":
        ws = getattr(main_window, "alm_workspace", None)
        if ws is not None and hasattr(ws, "apply_theme"):
            try:
                ws.apply_theme(mode=mode)
            except TypeError:
                ws.apply_theme()
        return
    if kind == "bi":
        ws = getattr(main_window, "bi_workspace", None)
        if ws is not None and hasattr(ws, "apply_theme"):
            ws.apply_theme()
        return
    if kind == "perf":
        ws = getattr(main_window, "perf_workspace", None) or getattr(
            main_window, "perf_panel", None
        )
        if ws is not None and hasattr(ws, "apply_theme"):
            ws.apply_theme()
        return
    if kind == "test_mgmt":
        ws = getattr(main_window, "test_mgmt_workspace", None)
        if ws is not None and hasattr(ws, "apply_theme"):
            ws.apply_theme()


def catch_up_stale_theme(main_window) -> None:
    """侧栏/页签切换时：补刷当前可见且标记为 stale 的工作区。"""
    if main_window is None or not getattr(main_window, "_is_alive", False):
        return
    kind = _visible_workspace_kind(main_window)
    stale = _stale_workspace_kinds(main_window)
    if kind != "none" and kind in stale:
        with stylesheet_batch():
            _apply_workspace_theme(main_window, kind, mode="visible")
        stale.discard(kind)
    if kind == "mqtt":
        catch_up = getattr(main_window, "_refresh_stale_mqtt_tab_if_needed", None)
        if callable(catch_up):
            catch_up()
    if kind == "alm":
        ws = getattr(main_window, "alm_workspace", None)
        catch_up = getattr(ws, "_catch_up_stale_alm_table_theme", None)
        if callable(catch_up):
            catch_up()


def _apply_mqtt_workspace_theme(main_window, *, active_tab_only: bool) -> None:
    sm = global_style_manager

    lcm = getattr(main_window, "left_container_manager", None)
    if lcm is not None:
        left = lcm.get_left_container()
        if left is not None:
            left.setStyleSheet(sm.get_style("window", "left_container"))
        lcm.apply_theme()

        mqtt_tm = getattr(main_window, "mqtt_tab_manager", None)
        if mqtt_tm is not None:
            _refresh_tab_bar_surfaces(mqtt_tm, sm)
            mqtt_tm.update_tab_style()

    msm = getattr(main_window, "mqtt_status_manager", None)
    if msm is not None:
        msm.apply_theme()

    _refresh_mqtt_page_surfaces(main_window, active_only=active_tab_only)
    _refresh_device_detail_surfaces(main_window, active_only=active_tab_only)

    from components.table_core_abstract import refresh_table_views_under

    mqtt_tm = getattr(main_window, "mqtt_tab_manager", None)
    if mqtt_tm is not None:
        refresh_table_views_under(mqtt_tm)
        page_container = getattr(mqtt_tm, "page_container", None)
        if page_container is not None:
            refresh_table_views_under(page_container)
    lcm = getattr(main_window, "left_container_manager", None)
    if lcm is not None:
        left = lcm.get_left_container()
        refresh_table_views_under(left)


def refresh_active_mqtt_workspace(main_window) -> None:
    """仅刷新当前活动 MQTT 页签工作区（页签切换补刷，不触及窗口壳层）。"""
    if main_window is None:
        return

    with stylesheet_batch():
        ctx = _build_theme_refresh_context()
        _apply_mqtt_workspace_theme(main_window, active_tab_only=True)
        for root in _theme_widget_roots(main_window, "mqtt"):
            _refresh_themed_descendants_chunked(root, ctx, mode="targeted")


def apply_app_theme(main_window, *, scope: ThemeScope = "auto") -> None:
    """可视优先主题应用：A0 壳层 → A1 可见页 → B 隐藏区分片 → C 弹窗/AI。

    scope:
        auto/mqtt — 默认路径（MQTT 仅活动页签；隐藏工作区异步）
        full — MQTT 全页签 + 隐藏工作区也尽快补刷
        shell — 仅 A0 壳层
    """
    if main_window is None:
        return

    from utils.logger import global_logger
    from utils.rounded_tooltip import (
        dismiss_app_hover_tooltip,
        dismiss_large_hover_text,
        dismiss_table_cell_tooltip,
    )

    dismiss_app_hover_tooltip()
    dismiss_large_hover_text()
    dismiss_table_cell_tooltip()

    if scope == "auto":
        scope = "mqtt"

    gen = int(getattr(main_window, "_theme_apply_gen", 0) or 0) + 1
    main_window._theme_apply_gen = gen

    visible = _visible_workspace_kind(main_window)
    stale = _stale_workspace_kinds(main_window)
    # 非当前可见工作区标记 stale，由切页 catch-up 或 Phase B 补刷
    for kind in ALL_WORKSPACE_KINDS:
        if kind != visible:
            # 仅标记已构建的工作区
            if kind == "mqtt":
                stale.add(kind)
            elif kind == "alm" and getattr(main_window, "alm_workspace", None) is not None:
                stale.add(kind)
            elif kind == "bi" and getattr(main_window, "bi_workspace", None) is not None:
                stale.add(kind)
            elif kind == "perf" and (
                getattr(main_window, "perf_workspace", None) is not None
                or getattr(main_window, "perf_panel", None) is not None
            ):
                stale.add(kind)
            elif kind == "test_mgmt" and getattr(
                main_window, "test_mgmt_workspace", None
            ) is not None:
                stale.add(kind)

    t0 = time.perf_counter()

    # ── A0 Shell（同步、短临界区）──
    main_window.setUpdatesEnabled(False)
    try:
        with stylesheet_batch():
            _apply_global_widget_style_constants()
            _apply_chrome_theme(main_window)
    finally:
        main_window.setUpdatesEnabled(True)

    a0_ms = (time.perf_counter() - t0) * 1000
    global_logger.debug(
        f"theme.a0_shell_ms={a0_ms:.1f} visible={visible} gen={gen}"
    )

    if scope == "shell":
        _refresh_open_dialogs(main_window)
        from components.status_bar_detail_popup import refresh_status_bar_detail_theme

        refresh_status_bar_detail_theme()
        return

    ctx = _build_theme_refresh_context()
    active_only = scope != "full"

    def _alive_same_gen() -> bool:
        return (
            getattr(main_window, "_is_alive", False)
            and int(getattr(main_window, "_theme_apply_gen", 0) or 0) == gen
        )

    def _phase_a1() -> None:
        if not _alive_same_gen():
            return
        t1 = time.perf_counter()
        try:
            with stylesheet_batch():
                if visible != "none":
                    _apply_workspace_theme(
                        main_window,
                        visible,
                        mode="visible" if active_only else "full",
                    )
                    stale.discard(visible)
                # MQTT 活动页签时顺带刷 themed descendants（仅 mqtt 根）
                if visible == "mqtt":
                    for root in _theme_widget_roots(main_window, "mqtt"):
                        _refresh_themed_descendants_chunked(root, ctx, mode="targeted")
        except Exception:
            global_logger.exception(f"主题切换 A1 可见工作区失败 kind={visible}")
        a1_ms = (time.perf_counter() - t1) * 1000
        global_logger.debug(
            f"theme.a1_visible_ms={a1_ms:.1f} kind={visible} gen={gen}"
        )
        QTimer.singleShot(0, _phase_b)

    def _phase_b() -> None:
        if not _alive_same_gen():
            return
        t1 = time.perf_counter()
        try:
            # 分片补刷隐藏工作区（每次一个 kind，让出事件循环）
            pending = [k for k in ALL_WORKSPACE_KINDS if k in stale]
            if not pending:
                QTimer.singleShot(0, _phase_c)
                return

            kind = pending[0]

            def _do_one() -> None:
                if not _alive_same_gen():
                    return
                try:
                    with stylesheet_batch():
                        _apply_workspace_theme(
                            main_window,
                            kind,
                            mode="full" if scope == "full" else "visible",
                        )
                    stale.discard(kind)
                except Exception:
                    global_logger.exception(f"主题切换 B 隐藏工作区失败 kind={kind}")
                    stale.discard(kind)
                remaining = [k for k in ALL_WORKSPACE_KINDS if k in stale]
                if remaining:
                    QTimer.singleShot(0, _phase_b)
                else:
                    b_ms = (time.perf_counter() - t1) * 1000
                    global_logger.debug(f"theme.b_hidden_ms={b_ms:.1f} gen={gen}")
                    QTimer.singleShot(0, _phase_c)

            QTimer.singleShot(0, _do_one)
        except Exception:
            global_logger.exception("主题切换 Phase B 失败")
            QTimer.singleShot(0, _phase_c)

    def _phase_c() -> None:
        if not _alive_same_gen():
            return
        t2 = time.perf_counter()
        try:
            _refresh_open_dialogs(main_window)
        except Exception:
            global_logger.exception("刷新弹窗主题失败")
        try:
            from components.status_bar_detail_popup import refresh_status_bar_detail_theme

            refresh_status_bar_detail_theme()
        except Exception:
            global_logger.exception("刷新状态栏详情弹窗主题失败")
        try:
            from utils.rounded_tooltip import refresh_hover_tooltip_theme

            refresh_hover_tooltip_theme()
        except Exception:
            global_logger.exception("刷新悬停提示主题失败")
        # 小泰 / AI 页：从主窗口同步路径挪到此处
        try:
            apply_ai = getattr(main_window, "_apply_ai_page_theme", None)
            if callable(apply_ai):
                apply_ai()
        except Exception:
            global_logger.exception("刷新 AI 页主题失败")
        try:
            from utils.xiaotai_pointed_tooltip import refresh_xiaotai_pointed_tooltip_theme

            refresh_xiaotai_pointed_tooltip_theme()
        except Exception:
            global_logger.exception("刷新小泰气泡主题失败")

        c_ms = (time.perf_counter() - t2) * 1000
        total_ms = (time.perf_counter() - t0) * 1000
        global_logger.debug(
            f"theme.c_misc_ms={c_ms:.1f} total_ms={total_ms:.1f} gen={gen}"
        )

    QTimer.singleShot(0, _phase_a1)



def _refresh_mqtt_page_surfaces(main_window, *, active_only: bool = False) -> None:
    mqtt_tm = getattr(main_window, "mqtt_tab_manager", None)
    if mqtt_tm is None:
        return

    sm = global_style_manager
    surface = page_surface_stylesheet()
    other_radius = (
        "border-top-left-radius: 4px; border-top-right-radius: 4px; "
        "border-bottom-left-radius: 4px; border-bottom-right-radius: 4px;"
    )

    if active_only:
        page_items = []
        active = _active_tab_page_data(mqtt_tm)
        if active is not None:
            page_items.append(active)
    else:
        page_items = [
            p for p in (getattr(mqtt_tm, "tab_pages", []) or []) if isinstance(p, dict)
        ]

    for page_data in page_items:
        mqtt_page = page_data.get("mqtt_page")
        if isinstance(mqtt_page, QWidget):
            mqtt_page.setStyleSheet(sm.get_style("mqtt_page", "page"))

            # 优先从 page_data 取引用，避免 findChild 遍历控件树
            content = page_data.get("mqtt_main_content")
            if not isinstance(content, QWidget):
                content = mqtt_page.findChild(QWidget, "MqttMainContent")
            if content is not None:
                content.setStyleSheet(sm.get_style("mqtt_page", "right_content_container"))

            from PyQt6.QtWidgets import QLabel
            title = page_data.get("mqtt_config_title")
            if not isinstance(title, QLabel):
                title = mqtt_page.findChild(QLabel, "MqttConfigTitle")
            if title is not None:
                title.setStyleSheet(sm.get_style("mqtt_page", "config_label"))

        mqtt_form = page_data.get("mqtt_form")
        if mqtt_form is not None:
            try:
                mqtt_form.apply_theme()
            except Exception:
                from utils.logger import global_logger
                global_logger.exception("刷新 MQTT 表单主题失败")

        for key in ("content_container", "points_content", "events_content", "other_page"):
            widget = page_data.get(key)
            if isinstance(widget, QWidget):
                if key == "other_page":
                    widget.setStyleSheet(page_surface_stylesheet(radius=other_radius))
                else:
                    widget.setStyleSheet(surface)

        splitter = page_data.get("main_splitter")
        if splitter is not None:
            splitter.setStyleSheet(splitter_handle_stylesheet(vertical=True))
        hover_filter = page_data.get("splitter_hover_filter")
        if hover_filter is not None:
            hover_filter.refresh_theme()

        from utils.log.ui.log_container_ui import LogContainerUI

        LogContainerUI.apply_theme(page_data)

        toggle_style = sm.get_style("mqtt_page", "log_status_toggle")
        log_toggle = page_data.get("log_toggle")
        if log_toggle is None:
            tab_container = page_data.get("tab_container")
            if isinstance(tab_container, QWidget) and toggle_style:
                from PyQt6.QtWidgets import QPushButton

                toggles = tab_container.findChildren(QPushButton, "MqttLogToggle")
                log_toggle = toggles[0] if toggles else None
        if log_toggle is not None and toggle_style:
            try:
                from sip import isdeleted
            except ImportError:
                isdeleted = None
            if isdeleted is None or not isdeleted(log_toggle):
                try:
                    log_toggle.setStyleSheet(toggle_style)
                    from utils.log.log_panel_visibility import sync_log_toggle_ui

                    sync_log_toggle_ui(
                        log_toggle,
                        visible=bool(page_data.get("is_log_container_visible", False)),
                        ready=bool(page_data.get("log_panel_ready", False)),
                    )
                except RuntimeError:
                    pass


def _collect_other_pages(main_window) -> list:
    pages = []
    tab_manager = getattr(main_window, "mqtt_tab_manager", None)
    if tab_manager is None:
        return pages
    for page_data in getattr(tab_manager, "tab_pages", []) or []:
        if not isinstance(page_data, dict):
            continue
        other_page = page_data.get("other_page")
        if other_page is not None:
            pages.append(other_page)
    return pages


def _iter_other_pages(main_window, *, active_only: bool = False) -> list:
    if active_only:
        tab_manager = getattr(main_window, "mqtt_tab_manager", None)
        active = _active_tab_page_data(tab_manager)
        if active and active.get("other_page"):
            return [active["other_page"]]
        return []
    return _collect_other_pages(main_window)


def _refresh_device_detail_surfaces(
    main_window, *, active_only: bool = False
) -> None:
    """刷新测点/事件/服务详情页：根 surface + 注册表（无 findChildren 扫描）。"""
    from PyQt6.QtWidgets import QWidget

    from utils.theme_palette import page_surface_stylesheet

    other_radius = (
        "border-top-left-radius: 4px; border-top-right-radius: 4px; "
        "border-bottom-left-radius: 4px; border-bottom-right-radius: 4px;"
    )

    for other_page in _iter_other_pages(main_window, active_only=active_only):
        if not isinstance(other_page, QWidget):
            continue
        other_page.setStyleSheet(page_surface_stylesheet(radius=other_radius))
        # 子 surface（测点/事件/服务页 PageSurface）直接 setStyleSheet 未进注册表，单独刷新
        for surface_widget in other_page.findChildren(QWidget, "PageSurface"):
            try:
                surface_widget.setStyleSheet(page_surface_stylesheet())
            except RuntimeError:
                continue
        _refresh_themed_registry(other_page)
        _refresh_inline_edit_combos(other_page)


def _refresh_inline_edit_combos(root) -> None:
    """刷新表格内嵌下拉（ValueEdit / 服务测点选择器）箭头与胶囊色。"""
    try:
        from components.value_edit_widget import ValueEditWidget
    except Exception:
        ValueEditWidget = None  # type: ignore[misc, assignment]
    try:
        from components.service_points_multi_selector import ServicePointsMultiSelector
    except Exception:
        ServicePointsMultiSelector = None  # type: ignore[misc, assignment]

    widgets = []
    if ValueEditWidget is not None:
        try:
            widgets.extend(root.findChildren(ValueEditWidget))
        except RuntimeError:
            pass
    if ServicePointsMultiSelector is not None:
        try:
            widgets.extend(root.findChildren(ServicePointsMultiSelector))
        except RuntimeError:
            pass
    for widget in widgets:
        apply_fn = getattr(widget, "apply_theme", None)
        if not callable(apply_fn):
            continue
        try:
            apply_fn()
        except RuntimeError:
            continue


def _checkbox_style() -> str:
    from components.table.checkbox_indicator import checkbox_stylesheet

    return checkbox_stylesheet()


def _refresh_open_dialogs(main_window) -> None:
    """主题切换时刷新仍打开的弹窗。"""
    from PyQt6.QtWidgets import QApplication, QDialog

    seen_ids: set[int] = set()
    candidates: list = []

    # 优先从 topLevelWidgets 收集可见弹窗（含独立窗口）
    app = QApplication.instance()
    if app is not None:
        for w in app.topLevelWidgets():
            if isinstance(w, QDialog) and w.isVisible():
                candidates.append(w)
                seen_ids.add(id(w))

    # 兜底：主窗口内嵌弹窗（通常已被 topLevelWidgets 覆盖）
    if main_window is not None:
        for dlg in main_window.findChildren(QDialog):
            if id(dlg) not in seen_ids and dlg.isVisible():
                candidates.append(dlg)

    for dlg in candidates:
        apply_fn = getattr(dlg, "apply_theme", None)
        if not callable(apply_fn):
            continue
        try:
            apply_fn()
        except Exception:
            from utils.logger import global_logger
            global_logger.exception("刷新弹窗主题失败: %r", dlg)
