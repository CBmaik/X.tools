"""BI 指标卡片样式。"""

from __future__ import annotations

from components.alm.theme_bridge import global_theme_manager
from components.alm.theme_bridge import ThemeTokens


def _tokens() -> ThemeTokens:
    return global_theme_manager.tokens


def bi_metric_card_stylesheet() -> str:
    t = _tokens()
    from utils.design_tokens import color as token_color

    bg = t.alm_filter_field_bg
    good = token_color("status-success")
    warn = token_color("status-warning")
    bad = token_color("status-danger")
    return f"""
    QFrame#BiMetricCard {{
        background-color: {bg};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 8px;
        min-height: 72px;
    }}
    QLabel#BiMetricCardTitle {{
        color: {t.text_primary};
        font-size: 14px;
        font-weight: 600;
        background: transparent;
        border: none;
        padding: 0;
    }}
    QLabel#BiMetricCardHint {{
        color: {t.alm_filter_label};
        font-size: 12px;
        font-weight: 400;
        background: transparent;
        border: none;
        padding: 0;
    }}
    QLabel#BiMetricCardValue {{
        color: {t.text_primary};
        font-size: 36px;
        font-weight: 700;
        background: transparent;
        border: none;
        padding: 0;
        margin-top: 2px;
    }}
    QLabel#BiMetricCardValue[status="good"] {{
        color: {good};
    }}
    QLabel#BiMetricCardValue[status="warning"] {{
        color: {warn};
    }}
    QLabel#BiMetricCardValue[status="bad"] {{
        color: {bad};
    }}
    QLabel#BiMetricCardValue[pending="true"] {{
        color: {t.alm_filter_hint};
        font-size: 32px;
        font-weight: 600;
    }}
    """


def bi_metric_grid_stylesheet() -> str:
    return "background: transparent; border: none;"


def _bi_metric_ai_summary_badge_style(*, compact: bool = False) -> str:
    t = _tokens()
    is_dark = global_theme_manager.is_dark
    fg = t.icon_default
    hover_fg = t.icon_hover
    hover_bg = t.icon_btn_hover_bg
    from utils.design_tokens import color, primary_rgba

    accent = t.accent
    accent_soft = color("primary-hover", dark=is_dark)
    accent_bg = primary_rgba(0.16 if is_dark else 0.12)
    size = 16
    font_size = 8 if compact else 9
    radius = size // 2
    return f"""
    QPushButton#BiMetricAiSummaryBadge {{
        color: {fg};
        font-size: {font_size}px;
        font-weight: 600;
        background: transparent;
        border: 1px solid {fg};
        border-radius: {radius}px;
        min-width: {size}px;
        max-width: {size}px;
        min-height: {size}px;
        max-height: {size}px;
        padding: 0;
    }}
    QPushButton#BiMetricAiSummaryBadge:hover {{
        color: {hover_fg};
        border-color: {hover_fg};
        background: {hover_bg};
    }}
    QPushButton#BiMetricAiSummaryBadge:pressed {{
        background: {t.icon_btn_pressed_bg};
    }}
    QPushButton#BiMetricAiSummaryBadge[generating="true"][blink="on"] {{
        color: {accent};
        border-color: {accent};
        background: {accent_bg};
    }}
    QPushButton#BiMetricAiSummaryBadge[generating="true"][blink="off"] {{
        color: {accent_soft};
        border-color: {accent_soft};
        background: transparent;
    }}
    QPushButton#BiMetricAiSummaryBadge[generating="true"]:hover {{
        color: {accent};
        border-color: {accent};
        background: {accent_bg};
    }}
    """


def bi_metric_ai_summary_stylesheet() -> str:
    t = _tokens()
    bg = t.alm_filter_field_bg
    accent = t.accent
    return f"""
    QFrame#BiMetricAiSummaryCard {{
        background-color: {bg};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 10px;
    }}
    QLabel#BiMetricAiSummaryTitle {{
        color: {accent};
        font-size: 14px;
        font-weight: 600;
        background: transparent;
        border: none;
        padding: 0;
    }}
    QLabel#BiMetricAiSummaryStatus {{
        color: {t.alm_filter_label};
        font-size: 12px;
        font-weight: 400;
        background: transparent;
        border: none;
        padding: 0;
    }}
    QLabel#BiMetricAiSummaryBody {{
        color: {t.text_primary};
        font-size: 14px;
        font-weight: 400;
        line-height: 1.55;
        background: transparent;
        border: none;
        padding: 0;
    }}
    {_bi_metric_ai_summary_badge_style(compact=False)}
    """


def bi_metric_ai_summary_inline_stylesheet() -> str:
    t = _tokens()
    accent = t.accent
    return f"""
    QFrame#BiMetricAiSummaryInline {{
        background: transparent;
        border: none;
    }}
    QLabel#BiMetricAiSummaryTitle {{
        color: {accent};
        font-size: 12px;
        font-weight: 600;
        background: transparent;
        border: none;
        padding: 0;
    }}
    QLabel#BiMetricAiSummaryStatus {{
        color: {t.alm_filter_label};
        font-size: 11px;
        font-weight: 400;
        background: transparent;
        border: none;
        padding: 0;
    }}
    QLabel#BiMetricAiSummaryBody {{
        color: {t.text_muted};
        font-size: 12px;
        font-weight: 400;
        line-height: 1.5;
        background: transparent;
        border: none;
        padding: 0;
    }}
    {_bi_metric_ai_summary_badge_style(compact=True)}
    """


def bi_metric_trend_prefix_stylesheet() -> str:
    t = _tokens()
    return f"""
    QLabel#BiMetricTrendPrefix {{
        color: {t.text_primary};
        font-size: 20px;
        font-weight: 700;
        background: transparent;
        border: none;
        padding: 6px 0 12px 0;
    }}
    """


def bi_escape_filter_summary_stylesheet() -> str:
    t = _tokens()
    chip_bg = t.alm_filter_field_bg
    return f"""
    QFrame#BiEscapeFilterSummaryBar {{
        background: transparent;
        border: none;
        padding: 0;
    }}
    QFrame#BiEscapeFilterChip {{
        background-color: {chip_bg};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 7px;
    }}
    QLabel#BiEscapeFilterChipKey {{
        color: {t.text_secondary};
        font-size: 12px;
        font-weight: 500;
        background: transparent;
        border: none;
        padding: 0;
    }}
    QLabel#BiEscapeFilterChipValue {{
        color: {t.text_primary};
        font-size: 12px;
        font-weight: 600;
        background: transparent;
        border: none;
        padding: 0;
    }}
    """


def bi_escape_filter_shell_stylesheet() -> str:
    """逃逸率顶栏筛选壳：与指标卡同表面，紧凑内边距。"""
    t = _tokens()
    return f"""
    QFrame#BiEscapeFilterShell {{
        background-color: {t.alm_filter_field_bg};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 8px;
        padding: 0;
        margin: 0;
    }}
    """


def bi_scope_filter_bar_stylesheet(*, escape_layout: bool = False) -> str:
    """BI 筛选条外壳：对齐指标卡表面；escape 档位保持透明以免双层壳。"""
    t = _tokens()
    if escape_layout:
        return """
        QWidget#BiScopeFilterBar {
            background: transparent;
            border: none;
            border-radius: 0;
        }
        """
    return f"""
    QWidget#BiScopeFilterBar {{
        background-color: {t.alm_filter_field_bg};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 8px;
    }}
    """


def bi_metric_visibility_popup_stylesheet() -> str:
    t = _tokens()
    return f"""
    QFrame#BiMetricVisibilityPopup {{
        background: transparent;
        border: none;
    }}
    QLabel#BiMetricVisibilityHeader {{
        color: {t.text_primary};
        font-size: 13px;
        font-weight: 600;
        background: transparent;
        border: none;
        padding: 0;
    }}
    QFrame#CheckboxReorderRow {{
        background: transparent;
        border: none;
        border-radius: 6px;
    }}
    QFrame#CheckboxReorderRow:hover {{
        background: {t.popup_item_hover};
    }}
    QFrame#CheckboxReorderRow[drag_target="true"] {{
        background: {t.popup_item_hover};
    }}
    QFrame#CheckboxReorderRow[dragging="true"] {{
        background: {t.popup_item_hover};
        border-left: 2px solid {t.accent};
        border-radius: 6px;
    }}
    QFrame#CheckboxReorderRow[dragging="true"] QLabel#CheckboxReorderTitle {{
        color: {t.alm_filter_label};
    }}
    QFrame#CheckboxReorderDropIndicator {{
        background: {t.accent};
        border: none;
        border-radius: 1px;
    }}
    QLabel#CheckboxReorderDragGhost {{
        background: {t.popup_bg};
        border: 1px solid {t.accent};
        border-radius: 6px;
        padding: 4px 10px;
        color: {t.text_primary};
        font-size: 13px;
        font-weight: 600;
    }}
    QLabel#CheckboxReorderTitle {{
        color: {t.text_primary};
        font-size: 14px;
        font-weight: 600;
        background: transparent;
        border: none;
        padding: 0;
    }}
    QScrollArea#BiMetricVisibilityScroll {{
        background: transparent;
        border: none;
    }}
    QWidget#BiMetricVisibilityListHost,
    QWidget#CheckboxReorderListHost {{
        background: transparent;
    }}
    """


def bi_metric_trend_chart_stylesheet() -> str:
    t = _tokens()
    bg = t.alm_filter_field_bg
    return f"""
    QFrame#BiMetricLineChart {{
        background-color: {bg};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 10px;
    }}
    QWidget#BiMetricChartHeader {{
        background: transparent;
        border: none;
    }}
    """


def bi_formula_panel_stylesheet() -> str:
    t = _tokens()
    bg = t.alm_filter_field_bg
    bullet = t.accent
    return f"""
    QFrame#BiFormulaPanel {{
        background-color: {bg};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 10px;
    }}
    QLabel#BiFormulaPanelTitle {{
        color: {t.text_primary};
        font-size: 15px;
        font-weight: 600;
        background: transparent;
        border: none;
        padding: 0 0 2px 0;
    }}
    QLabel#BiFormulaPanelBullet {{
        color: {bullet};
        font-size: 10px;
        background: transparent;
        border: none;
        padding: 2px 0 0 0;
    }}
    QLabel#BiFormulaPanelLine {{
        color: {t.text_primary};
        font-size: 13px;
        font-weight: 400;
        line-height: 1.45;
        background: transparent;
        border: none;
        padding: 0;
    }}
    """
