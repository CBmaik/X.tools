"""ALM 页面内联控件样式（随主题切换）。"""

from __future__ import annotations

from components.alm.theme_bridge import global_theme_manager
from components.alm.theme_bridge import ThemeTokens
from components.alm.support.tree_branch_qss import tree_branch_indicator_qss


def _t() -> ThemeTokens:
    return global_theme_manager.tokens


def alm_heading_style() -> str:
    t = _t()
    return f"color: {t.text_primary}; font-size: 18px; font-weight: 600;"


def alm_members_label_style() -> str:
    t = _t()
    return (
        f"color: {t.text_muted}; font-size: 12px; font-weight: 500; "
        "background: transparent;"
    )


def alm_members_count_style() -> str:
    t = _t()
    return (
        f"color: {t.text_secondary}; font-size: 12px; "
        "background: transparent; border: none;"
    )


def alm_show_all_members_btn_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: transparent;
        color: {t.alm_filter_label};
        border: none;
        font-size: 12px;
        padding: 0 4px;
    }}
    QPushButton:hover {{ color: {t.text_primary}; }}
    QPushButton:disabled {{ color: {t.alm_filter_hint}; }}
    QPushButton[active="true"] {{ color: {t.accent}; font-weight: 600; }}
    """


def alm_login_btn_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: transparent;
        color: {t.text_secondary};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 4px;
        font-size: 12px;
    }}
    QPushButton:hover {{
        background: {t.alm_member_card_hover_bg};
        border-color: {t.accent_border};
    }}
    QPushButton:pressed {{
        background: {t.alm_tab_btn_checked_bg};
    }}
    """


def alm_login_btn_loading_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: transparent;
        border: none;
        color: {t.text_secondary};
        font-size: 12px;
        padding: 0;
    }}
    QPushButton:disabled {{
        background: transparent;
        border: none;
        color: {t.text_secondary};
    }}
    """


def alm_login_btn_logged_in_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: {t.status_online_bg};
        color: {t.status_online_text};
        border: 1px solid {t.status_online_border};
        border-radius: 4px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        background: {t.status_online_bg};
        border-color: {t.status_online_text};
    }}
    """


def alm_status_online_style() -> str:
    t = _t()
    return f"""
    QLabel {{
        color: {t.status_online_text};
        background: {t.status_online_bg};
        border: 1px solid {t.status_online_border};
        border-radius: 4px;
        padding: 1px 7px;
        font-size: 11px;
        font-weight: 600;
    }}
    """


def alm_status_offline_style() -> str:
    t = _t()
    return f"""
    QLabel {{
        color: {t.status_offline_text};
        background: {t.status_offline_bg};
        border: 1px solid {t.status_offline_border};
        border-radius: 4px;
        padding: 1px 7px;
        font-size: 11px;
        font-weight: 600;
    }}
    """


def alm_status_activity_dot_style() -> str:
    t = _t()
    return f"""
    QWidget#AlmStatusActivityDot {{
        background: {t.accent};
        border-radius: 3px;
        min-width: 6px;
        max-width: 6px;
        min-height: 6px;
        max-height: 6px;
    }}
    """


def alm_page_header_style() -> str:
    t = _t()
    return f"background: {t.alm_table_header_bg}; border: none;"


def alm_page_header_label_style() -> str:
    t = _t()
    return f"color: {t.text_primary}; font-size: 14px; font-weight: 600; background: transparent;"


def alm_timeline_header_status_style(node_color: str) -> str:
    return f"""
    QLabel#AppPageHeaderTimelineStatus {{
        color: {node_color};
        font-size: 13px;
        font-weight: 600;
        background: transparent;
        padding-left: 0;
    }}
    """


def alm_timeline_header_status_strip_style(node_color: str) -> str:
    t = _t()
    return f"""
    QFrame#AppPageHeaderTimelineStrip {{
        background: transparent;
        border: none;
    }}
    QFrame#AppPageHeaderTimelineStrip:hover,
    QFrame#AppPageHeaderTimelineStrip:focus {{
        background: transparent;
        border: none;
        outline: none;
    }}
    QLabel#AppPageHeaderTimelinePrefix {{
        color: {t.text_muted};
        font-size: 12px;
        font-weight: 500;
        background: transparent;
        border: none;
    }}
    QLabel#AppPageHeaderTimelineSummary {{
        color: {node_color};
        font-size: 13px;
        font-weight: 600;
        background: transparent;
        border: none;
    }}
    QLabel#AppPageHeaderTimelinePrefix:focus,
    QLabel#AppPageHeaderTimelineSummary:focus {{
        background: transparent;
        border: none;
        outline: none;
    }}
    """


def alm_timeline_node_btn_style() -> str:
    t = _t()
    return f"""
    QPushButton#AppPageHeaderTimelineIcon {{
        background: {t.accent_soft};
        border: 1px solid {t.accent_border};
        border-radius: 16px;
        min-width: 32px;
        max-width: 32px;
        min-height: 32px;
        max-height: 32px;
        padding: 0;
    }}
    QPushButton#AppPageHeaderTimelineIcon:hover {{
        background: {t.alm_tab_btn_checked_bg};
        border-color: {t.accent};
    }}
    QPushButton#AppPageHeaderTimelineIcon:pressed {{
        background: {t.accent_soft};
        border-color: {t.primary_btn_hover};
    }}
    """


def alm_filter_btn_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: {t.alm_tab_btn_bg};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 6px;
    }}
    QPushButton:hover {{
        background: {t.alm_member_card_hover_bg};
        border-color: {t.accent_border};
    }}
    QPushButton:checked {{
        background: {t.alm_tab_btn_checked_bg};
        border-color: {t.alm_tab_btn_checked_border};
    }}
    """


def alm_sync_btn_style() -> str:
    return alm_filter_btn_style()


def alm_work_item_count_label_style() -> str:
    t = _t()
    return f"color: {t.text_muted}; font-size: 13px; background: transparent;"


def http_preview_card_style(*, selected: bool = False) -> str:
    t = _t()
    border = t.accent if selected else t.alm_member_card_border
    return f"""
    QFrame#HttpPreviewCard {{
        background: {t.alm_member_card_bg};
        border: 1px solid {border};
        border-radius: 8px;
    }}
    """


def http_preview_card_title_style() -> str:
    t = _t()
    return f"color: {t.text_primary}; font-size: 13px; font-weight: 600; background: transparent;"


def http_preview_card_subtitle_style() -> str:
    t = _t()
    return f"color: {t.text_muted}; font-size: 12px; background: transparent;"


def http_section_label_style() -> str:
    t = _t()
    return f"color: {t.text_secondary}; font-size: 12px; font-weight: 600; background: transparent;"


def workspace_body_style() -> str:
    t = _t()
    return f"background: {t.right_container_bg}; border: none;"


def workspace_stack_style() -> str:
    t = _t()
    return f"QStackedWidget {{ background: {t.right_container_bg}; border: none; }}"


def workspace_page_style() -> str:
    t = _t()
    return f"background: {t.right_container_bg};"


def alm_test_plan_detail_back_btn_style() -> str:
    t = _t()
    return f"""
QPushButton#AlmTestPlanDetailBackButton {{
    background: transparent;
    border: none;
    color: {t.text_primary};
    font-size: 15px;
    font-weight: 600;
    padding: 0;
    text-align: left;
}}
QPushButton#AlmTestPlanDetailBackButton:hover {{
    color: {t.link_accent};
}}
"""


def alm_test_plan_detail_subtitle_style() -> str:
    t = _t()
    return f"""
QLabel#AlmTestPlanDetailSubtitle {{
    color: {t.text_muted};
    font-size: 12px;
    background: transparent;
    border: none;
}}
"""


def alm_test_plan_detail_meta_emphasis_style() -> str:
    t = _t()
    return f"""
QLabel#AlmTestPlanDetailPassRate {{
    color: {t.text_primary};
    font-size: 12px;
    font-weight: 500;
    background: transparent;
    border: none;
}}
"""


def alm_test_plan_detail_meta_stat_style() -> str:
    t = _t()
    return f"""
QLabel#AlmTestPlanDetailTested {{
    color: {t.text_muted};
    font-size: 12px;
    background: transparent;
    border: none;
}}
"""


def alm_test_plan_detail_header_style() -> str:
    t = _t()
    return f"""
QWidget#AlmTestPlanDetailHeader {{
    background: {t.right_container_bg};
    border-bottom: 1px solid {t.alm_member_card_border};
}}
"""


def alm_test_plan_module_tree_panel_style() -> str:
    t = _t()
    branch_qss = tree_branch_indicator_qss(
        selector="QTreeWidget#AlmTestPlanModuleTree::branch",
        color_css=t.text_primary,
        size=16,
    )
    return f"""
QWidget#AlmTestPlanModuleTreePanel {{
    background: {t.alm_table_bg};
    border: none;
    border-right: 1px solid {t.alm_table_border};
}}
QLabel#AlmTestPlanModuleTreeTitle {{
    color: {t.text_primary};
    font-size: 13px;
    font-weight: 600;
    background: transparent;
    border: none;
    border-bottom: 1px solid {t.alm_table_border};
    padding: 10px 12px 8px 12px;
}}
QTreeWidget#AlmTestPlanModuleTree {{
    background: transparent;
    border: none;
    outline: none;
    color: {t.text_primary};
    font-size: 12px;
    padding: 6px 8px 10px 6px;
    show-decoration-selected: 1;
}}
QTreeWidget#AlmTestPlanModuleTree::item {{
    min-height: 28px;
    padding: 4px 6px;
    border-radius: 4px;
}}
QTreeWidget#AlmTestPlanModuleTree::item:hover {{
    background: {t.alm_member_card_hover_bg};
}}
QTreeWidget#AlmTestPlanModuleTree::item:selected {{
    background: {t.alm_tab_btn_checked_bg};
    color: {t.alm_tab_btn_checked_text};
}}
QTreeWidget#AlmTestPlanModuleTree::item:selected:hover {{
    background: {t.alm_tab_btn_checked_bg};
    color: {t.alm_tab_btn_checked_text};
}}
QTreeWidget#AlmTestPlanModuleTree::branch {{
    background: transparent;
    border: none;
}}
QTreeWidget#AlmTestPlanModuleTree::branch:has-siblings:!adjoins-item,
QTreeWidget#AlmTestPlanModuleTree::branch:has-siblings:adjoins-item {{
    border-image: none;
    image: none;
}}
{branch_qss}
"""


def alm_test_plan_case_detail_popup_style() -> str:
    t = _t()
    panel_bg = t.alm_member_card_bg
    body_bg = t.right_container_bg
    border = t.alm_member_card_border
    return f"""
QDialog#AlmTestPlanCaseDetailPopup {{
    background: {t.dialog_bg};
    border: 1px solid {t.dialog_border};
    border-radius: 10px;
}}
QWidget#AlmTestPlanCaseDetailToolbar {{
    background: {body_bg};
    border-bottom: 1px solid {border};
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    max-height: 40px;
}}
QLabel#AlmTestPlanCaseDetailPlanHint {{
    color: {t.text_secondary};
    font-size: 12px;
    background: transparent;
}}
QLabel#AlmTestPlanCaseDetailCaseTitle {{
    color: {t.text_primary};
    font-size: 18px;
    font-weight: 600;
    background: transparent;
}}
QLabel#AlmTestPlanCaseDetailCaseIdBadge {{
    color: {t.accent};
    font-size: 12px;
    font-weight: 700;
    background: {t.accent_soft};
    border: 1px solid {t.accent_border};
    border-radius: 4px;
    padding: 4px 10px;
}}
QFrame#AlmTestPlanCaseDetailMetaCard {{
    background: {panel_bg};
    border: 1px solid {border};
    border-radius: 8px;
}}
QLabel#AlmTestPlanCaseDetailMetaLabel {{
    color: {t.text_muted};
    font-size: 12px;
    font-weight: 500;
    background: transparent;
    min-width: 88px;
}}
QLabel#AlmTestPlanCaseDetailMetaValue {{
    color: {t.text_primary};
    font-size: 13px;
    font-weight: 500;
    background: transparent;
}}
QLabel#AlmTestPlanCaseDetailSectionTitle {{
    color: {t.text_primary};
    font-size: 14px;
    font-weight: 600;
    background: transparent;
    padding-top: 6px;
}}
QFrame#AlmTestPlanCaseDetailContentBox {{
    background: {panel_bg};
    border: 1px solid {border};
    border-radius: 8px;
}}
QTextEdit#AlmTestPlanCaseDetailContentEdit {{
    background: transparent;
    color: {t.text_primary};
    border: none;
    font-size: 13px;
    padding: 10px 12px;
    selection-background-color: {t.accent};
}}
QTextEdit#AlmTestPlanCaseDetailContentEdit[empty="true"] {{
    color: {t.text_muted};
    font-style: italic;
}}
QWidget#AlmTestPlanCaseDetailSidePanel {{
    background: {panel_bg};
    border-left: 1px solid {border};
}}
QFrame#AlmTestPlanCaseDetailSideBlock {{
    background: {body_bg};
    border: 1px solid {border};
    border-radius: 8px;
}}
QLabel#AlmTestPlanCaseDetailSideLabel {{
    color: {t.text_muted};
    font-size: 12px;
    font-weight: 500;
    background: transparent;
}}
QLabel#AlmTestPlanCaseDetailSideValue {{
    color: {t.text_primary};
    font-size: 13px;
    font-weight: 500;
    background: transparent;
}}
QLabel#AlmTestPlanCaseDetailNavIndex {{
    color: {t.text_primary};
    font-size: 12px;
    font-weight: 600;
    background: {body_bg};
    border: 1px solid {border};
    border-radius: 10px;
    padding: 2px 10px;
    min-width: 48px;
    max-height: 26px;
}}
QLabel#AlmTestPlanCaseDetailResultBadge {{
    border-radius: 4px;
    padding: 2px 4px;
    font-size: 11px;
    font-weight: 600;
    min-height: 24px;
    max-height: 24px;
}}
QLabel#AlmTestPlanCaseDetailStatusLine {{
    color: {t.text_muted};
    font-size: 12px;
    background: {body_bg};
    border-top: 1px solid {border};
    border-bottom-left-radius: 10px;
    border-bottom-right-radius: 10px;
    padding: 8px 16px;
}}
QPushButton#AlmTestPlanCaseDetailNavButton {{
    background: {body_bg};
    border: 1px solid {border};
    border-radius: 4px;
    color: {t.text_primary};
    padding: 2px 10px;
    font-size: 12px;
    min-height: 0px;
    max-height: 28px;
}}
QPushButton#AlmTestPlanCaseDetailNavButton:hover:enabled {{
    background: {t.alm_member_card_hover_bg};
    border-color: {t.accent_border};
    color: {t.accent};
}}
QPushButton#AlmTestPlanCaseDetailNavButton:disabled {{
    color: {t.text_muted};
    background: {panel_bg};
}}
QPushButton#AlmTestPlanCaseDetailCloseButton {{
    background: {t.accent};
    border: none;
    border-radius: 4px;
    color: #ffffff;
    padding: 2px 12px;
    font-size: 12px;
    font-weight: 600;
    min-height: 0px;
    max-height: 28px;
}}
QPushButton#AlmTestPlanCaseDetailCloseButton:hover {{
    background: {t.link_accent};
}}
QScrollArea#AlmTestPlanCaseDetailScroll {{
    background: transparent;
    border: none;
}}
QWidget#AlmTestPlanCaseDetailScrollBody {{
    background: transparent;
}}
QFrame#AlmTestPlanCaseDetailStepsFrame {{
    background: {panel_bg};
    border: 1px solid {border};
    border-radius: 8px;
}}
QTableWidget#AlmTestPlanCaseDetailStepsTable {{
    background: transparent;
    color: {t.table_text_primary};
    border: none;
    font-size: 13px;
    outline: none;
    show-decoration-selected: 0;
    gridline-color: {border};
    selection-background-color: transparent;
}}
QTableWidget#AlmTestPlanCaseDetailStepsTable::item {{
    color: {t.table_text_primary};
    padding: 6px 8px;
    border: none;
    outline: none;
}}
QTableWidget#AlmTestPlanCaseDetailStepsTable::item:focus,
QTableWidget#AlmTestPlanCaseDetailStepsTable::item:selected,
QTableWidget#AlmTestPlanCaseDetailStepsTable::item:selected:focus {{
    background: transparent;
    border: none;
    border-left: none;
    outline: none;
}}
QTableWidget#AlmTestPlanCaseDetailStepsTable QHeaderView::section {{
    background: {t.alm_table_header_bg};
    color: {t.alm_table_header_text};
    border: none;
    border-bottom: 1px solid {t.alm_table_header_border};
    border-right: 1px solid {border};
    padding: 6px 8px;
    font-size: 12px;
    font-weight: 600;
    min-height: 28px;
}}
QTableWidget#AlmTestPlanCaseDetailStepsTable QHeaderView::section:first {{
    padding-left: 4px;
    padding-right: 4px;
}}
QTableWidget#AlmTestPlanCaseDetailStepsTable QHeaderView::section:last {{
    border-right: none;
}}
"""


def alm_work_item_detail_popup_style() -> str:
    t = _t()
    border = t.alm_member_card_border
    body_bg = t.right_container_bg
    panel_bg = t.alm_member_card_bg
    section_bg = t.alm_table_bg
    row_alt = t.alm_member_card_hover_bg
    return f"""
QDialog#AlmWorkItemDetailPopup {{
    background: {t.dialog_bg};
    border: 1px solid {t.dialog_border};
    border-radius: 10px;
}}
QWidget#AlmWorkItemDetailHost {{
    background: {body_bg};
    border-radius: 10px;
}}
QWidget#AlmWorkItemDetailHeader {{
    background: {body_bg};
    border-bottom: 1px solid {border};
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
}}
QLabel#AlmWorkItemDetailTitle {{
    color: {t.text_primary};
    font-size: 16px;
    font-weight: 600;
    line-height: 1.45;
    background: transparent;
}}
QLabel#AlmWorkItemDetailNumber {{
    color: {t.accent};
    font-size: 13px;
    font-weight: 700;
    background: transparent;
    padding-right: 4px;
}}
QPushButton#AlmWorkItemDetailCloseButton {{
    background: {panel_bg};
    color: {t.text_secondary};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 4px 14px;
    min-height: 28px;
    font-size: 12px;
}}
QPushButton#AlmWorkItemDetailCloseButton:hover {{
    color: {t.text_primary};
    border-color: {t.accent_border};
    background: {t.alm_member_card_hover_bg};
}}
QLabel#AlmWorkItemDetailMetaLabel {{
    color: {t.text_muted};
    font-size: 11px;
    background: transparent;
}}
QLabel#AlmWorkItemDetailMetaValue {{
    color: {t.text_primary};
    font-size: 12px;
    font-weight: 500;
    background: transparent;
}}
QFrame#AlmWorkItemDetailMetaChip {{
    background: {section_bg};
    border: 1px solid {border};
    border-radius: 8px;
}}
QPushButton#AlmWorkItemDetailTabBtn {{
    background: transparent;
    color: {t.text_secondary};
    border: none;
    border-bottom: 2px solid transparent;
    padding: 10px 12px 8px 12px;
    font-size: 12px;
    min-height: 36px;
}}
QPushButton#AlmWorkItemDetailTabBtn:hover {{
    color: {t.text_primary};
    background: {row_alt};
}}
QPushButton#AlmWorkItemDetailTabBtn:checked {{
    color: {t.accent};
    border-bottom: 2px solid {t.accent};
    font-weight: 600;
    background: transparent;
}}
QWidget#AlmWorkItemDetailTabBar {{
    background: {body_bg};
    border-bottom: 1px solid {border};
}}
QFrame#AlmWorkItemDetailSectionCard {{
    background: {section_bg};
    border: 1px solid {border};
    border-radius: 8px;
}}
QLabel#AlmWorkItemDetailSectionTitle {{
    color: {t.text_primary};
    font-size: 13px;
    font-weight: 600;
    background: transparent;
    padding: 0;
    margin: 0;
}}
QLabel#AlmWorkItemDetailFieldLabel {{
    color: {t.text_muted};
    font-size: 12px;
    background: transparent;
    padding: 6px 8px 6px 0;
    min-width: 108px;
    max-width: 132px;
}}
QLabel#AlmWorkItemDetailFieldValue {{
    color: {t.text_primary};
    font-size: 12px;
    font-weight: 500;
    background: transparent;
    padding: 6px 0;
}}
QFrame#AlmWorkItemDetailFieldRow[altRow="true"] {{
    background: {row_alt};
    border-radius: 4px;
}}
QFrame#AlmWorkItemDetailFieldRow {{
    background: transparent;
    border-radius: 4px;
}}
QTextEdit#AlmWorkItemDetailDescription {{
    background: {body_bg};
    border: none;
    border-radius: 4px;
    color: {t.text_primary};
    font-size: 12px;
    line-height: 1.5;
    padding: 4px 2px;
}}
QWidget#AlmWorkItemDetailSidePanel {{
    background: {section_bg};
    border-left: 1px solid {border};
}}
QLabel#AlmWorkItemDetailSideTitle {{
    color: {t.text_primary};
    font-size: 13px;
    font-weight: 600;
    background: transparent;
    padding-bottom: 4px;
}}
QFrame#AlmWorkItemDetailWatcherChip {{
    background: {body_bg};
    border: 1px solid {border};
    border-radius: 6px;
}}
QFrame#AlmWorkItemDetailWatcherChip QLabel#MemberNameLabel,
QWidget#AlmWorkItemDetailMetaHost QLabel#MemberNameLabel,
QFrame#AlmWorkItemDetailFieldRow QLabel#MemberNameLabel {{
    color: {t.text_primary};
    font-size: 12px;
    font-weight: 600;
    background: transparent;
}}
QLabel#AlmWorkItemDetailWatcherName {{
    color: {t.text_primary};
    font-size: 12px;
    background: transparent;
    padding: 8px 10px;
}}
QLabel#AlmWorkItemDetailPlaceholder {{
    color: {t.text_muted};
    font-size: 13px;
    background: transparent;
}}
QLabel#AlmWorkItemDetailLoading {{
    color: {t.text_muted};
    font-size: 13px;
    background: transparent;
}}
QLabel#AlmWorkItemDetailError {{
    color: #e5484d;
    font-size: 13px;
    background: transparent;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
"""


def alm_timeline_popup_style() -> str:
    """迭代时间节点弹窗：与 ALM 主窗口同主题。"""
    t = _t()
    border = t.alm_member_card_border
    panel_bg = t.alm_member_card_bg
    chart_bg = t.right_container_bg
    return f"""
QDialog#AlmTimelinePopup {{
    background: {t.dialog_bg};
    border: 1px solid {t.dialog_border};
    border-radius: 10px;
}}
QWidget#AlmTimelinePopupHeader {{
    background: {t.dialog_bg};
    border-bottom: 1px solid {border};
}}
QLabel#AlmTimelinePopupTitle {{
    color: {t.text_primary};
    font-size: 15px;
    font-weight: 600;
    background: transparent;
}}
QLabel#AlmTimelinePopupLegend {{
    color: {t.text_muted};
    font-size: 11px;
    background: transparent;
}}
QPushButton#AlmTimelinePopupClose {{
    background: {panel_bg};
    color: {t.text_secondary};
    border: 1px solid {border};
    border-radius: 6px;
    font-size: 13px;
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
}}
QPushButton#AlmTimelinePopupClose:hover {{
    color: {t.text_primary};
    border-color: {t.accent_border};
    background: {t.alm_member_card_hover_bg};
}}
QFrame#AlmTimelineFocusCard {{
    background: {panel_bg};
    border: 1px solid {border};
    border-left: 3px solid {t.accent};
    border-radius: 8px;
}}
QLabel#AlmTimelineFocusTitle {{
    color: {t.text_primary};
    font-size: 18px;
    font-weight: 700;
    background: transparent;
}}
QLabel#AlmTimelineFocusSubtitle {{
    color: {t.accent};
    font-size: 13px;
    font-weight: 600;
    background: transparent;
}}
QWidget#AlmTimelineFocusNodeRow {{
    background: transparent;
}}
QLabel#AlmTimelineFocusChildChip {{
    color: {t.text_primary};
    background: {panel_bg};
    border: 1px solid {t.accent_border};
    border-radius: 5px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#AlmTimelineFocusChildChipPrep {{
    color: {t.text_secondary};
    background: {panel_bg};
    border: 1px solid {t.accent_border};
    border-radius: 5px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#AlmTimelineFocusHint {{
    color: {t.text_secondary};
    font-size: 11px;
    line-height: 1.35;
    background: transparent;
}}
QFrame#AlmTimelineChartPanel {{
    background: {chart_bg};
    border: 1px solid {t.alm_table_border};
    border-radius: 8px;
}}
QScrollArea#AlmTimelinePanScroll {{
    background: transparent;
    border: none;
}}
QScrollArea#AlmTimelinePanScroll > QWidget > QWidget {{
    background: {chart_bg};
}}
QLabel#AlmTimelinePanHint {{
    color: {t.text_muted};
    font-size: 11px;
    background: transparent;
}}
"""
