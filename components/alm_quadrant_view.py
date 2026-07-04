"""ALM 四象限视图：点击成员卡片后展示个人工作项/缺陷/测试计划/测试用例数据。"""

from __future__ import annotations

from collections import defaultdict

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from utils.theme_manager import global_theme_manager
from components.common.cursor_helper import apply_pointer_cursor


def _t():
    from utils.theme_tokens import ThemeTokens
    return global_theme_manager.tokens


class _QuadrantCell(QFrame):
    """单个象限卡片，采用行业内现代卡片风格。"""

    clicked = pyqtSignal(int)
    item_clicked = pyqtSignal(int, str, str, str)  # tab_index, uuid, number, name

    def __init__(self, title: str, icon_text: str, tab_index: int, color_primary: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._tab_index = tab_index
        self._color_primary = color_primary
        self.setObjectName("AlmQuadrantCell")
        apply_pointer_cursor(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        # 标题行
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)

        icon_container = QFrame(self)
        icon_container.setObjectName("AlmQuadrantIconContainer")
        icon_container.setFixedSize(40, 40)
        icon_container.setStyleSheet(f"""
            QFrame#AlmQuadrantIconContainer {{
                background: {color_primary}20;
                border-radius: 12px;
            }}
        """)
        icon_layout = QVBoxLayout(icon_container)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._icon_label = QLabel(icon_text)
        self._icon_label.setObjectName("AlmQuadrantIcon")
        self._icon_label.setStyleSheet(f"color: {color_primary}; font-size: 20px;")
        icon_layout.addWidget(self._icon_label)
        header.addWidget(icon_container)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(2)

        self._title_label = QLabel(title)
        self._title_label.setObjectName("AlmQuadrantTitle")
        title_layout.addWidget(self._title_label)

        self._subtitle_label = QLabel("点击查看详情")
        self._subtitle_label.setObjectName("AlmQuadrantSubtitle")
        title_layout.addWidget(self._subtitle_label)

        header.addLayout(title_layout)

        header.addStretch(1)

        badge_container = QFrame(self)
        badge_container.setObjectName("AlmQuadrantBadgeContainer")
        badge_container.setFixedSize(36, 36)
        badge_container.setStyleSheet(f"""
            QFrame#AlmQuadrantBadgeContainer {{
                background: {color_primary};
                border-radius: 50%;
            }}
        """)
        badge_layout = QVBoxLayout(badge_container)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        badge_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._count_label = QLabel("0")
        self._count_label.setObjectName("AlmQuadrantBadge")
        badge_layout.addWidget(self._count_label)
        header.addWidget(badge_container)

        layout.addLayout(header)

        # 分隔线
        self._divider = QFrame()
        self._divider.setObjectName("AlmQuadrantDivider")
        self._divider.setFixedHeight(1)
        layout.addWidget(self._divider)

        # 进度条区域
        self._progress_bar = QFrame()
        self._progress_bar.setObjectName("AlmQuadrantProgressBar")
        self._progress_bar.setFixedHeight(4)
        layout.addWidget(self._progress_bar)

        # 摘要列表
        self._summary_host = QWidget()
        self._summary_host.setObjectName("AlmQuadrantSummaryHost")
        summary_layout = QVBoxLayout(self._summary_host)
        summary_layout.setContentsMargins(0, 0, 0, 0)
        summary_layout.setSpacing(4)
        layout.addWidget(self._summary_host, 1)

        self._status_rows: list[_StatusRow] = []
        self._apply_style()

    def mousePressEvent(self, event):
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._tab_index)
        super().mousePressEvent(event)

    def set_data(self, total_count: int, status_items: list[tuple[str, int, str, tuple | None, dict | None]]):
        """更新象限数据。status_items: [(status_label, count, fg_color_hex, click_data, extra_info), ...]
           click_data: (task_uuid, task_number, task_name) or None
           extra_info: {'priority': {...}, 'project': '', 'deadline': {...}} or None
        """
        self._count_label.setText(str(total_count))

        # 清空旧摘要行
        for sr in self._status_rows:
            sr.remove_from_layout()
        self._status_rows.clear()

        # 清空 empty label
        layout = self._summary_host.layout()
        child = self._summary_host.findChild(QLabel, "AlmQuadrantEmpty")
        if child is not None:
            layout.removeWidget(child)
            child.deleteLater()

        if not status_items:
            empty = QLabel("暂无数据")
            empty.setObjectName("AlmQuadrantEmpty")
            layout.addWidget(empty)
        else:
            for label_text, count, fg_color, click_data, extra_info in status_items:
                sr = _StatusRow(label_text, count, fg_color, click_data, self._summary_host, extra_info=extra_info, on_clicked=self._on_status_row_clicked)
                layout.addWidget(sr.widget)
                self._status_rows.append(sr)

        layout.addStretch()
        self._apply_style()

    def _on_status_row_clicked(self, click_data: tuple[str, str, str]):
        """工作项标题点击事件。"""
        item_uuid, item_number, item_name = click_data
        self.item_clicked.emit(self._tab_index, item_uuid, item_number, item_name)

    def apply_theme(self):
        self._apply_style()

    def _apply_style(self):
        t = _t()
        self.setStyleSheet(f"""
            QFrame#AlmQuadrantCell {{
                background: {t.alm_filter_field_bg};
                border: 1px solid {t.alm_filter_panel_border};
                border-radius: 16px;
                padding: 1px;
            }}
            QFrame#AlmQuadrantCell:hover {{
                background: {t.alm_filter_field_bg};
                border: 2px solid {self._color_primary};
                padding: 0px;
            }}
            QFrame#AlmQuadrantCell QLabel {{
                background: transparent;
            }}
            QFrame#AlmQuadrantCell QWidget {{
                background: transparent;
            }}
            QLabel#AlmQuadrantTitle {{
                color: {t.text_primary};
                font-size: 15px;
                font-weight: 600;
            }}
            QLabel#AlmQuadrantSubtitle {{
                color: {t.text_muted};
                font-size: 11px;
            }}
            QLabel#AlmQuadrantBadge {{
                color: white;
                font-size: 16px;
                font-weight: 700;
            }}
            QFrame#AlmQuadrantDivider {{
                background: {t.row_divider};
                border: none;
            }}
            QFrame#AlmQuadrantProgressBar {{
                background: {t.row_divider};
                border-radius: 2px;
            }}
            QLabel#AlmQuadrantEmpty {{
                color: {t.text_muted};
                font-size: 12px;
                padding: 20px 0;
            }}
        """)


class _StatItem:
    """统计摘要项。"""

    def __init__(self, label: str, icon: str, parent: QWidget):
        self.widget = QFrame(parent)
        self.widget.setObjectName("AlmQuadrantStatItem")

        layout = QVBoxLayout(self.widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        icon_label = QLabel(icon)
        icon_label.setStyleSheet("font-size: 18px;")
        layout.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignCenter)

        self._value_label = QLabel("0")
        self._value_label.setObjectName("AlmQuadrantStatValue")
        layout.addWidget(self._value_label, 0, Qt.AlignmentFlag.AlignCenter)

        label_label = QLabel(label)
        label_label.setObjectName("AlmQuadrantStatLabel")
        layout.addWidget(label_label, 0, Qt.AlignmentFlag.AlignCenter)

    def set_value(self, value: int):
        self._value_label.setText(str(value))

    def remove_from_layout(self):
        self.widget.setParent(None)
        self.widget.deleteLater()


class _StatusRow:
    """象限内一行摘要（色点 + 标签 + 计数），支持点击工作项标题。"""

    def __init__(self, label_text: str, count: int, fg_color: str, click_data: tuple | None, parent: QWidget, extra_info=None, on_clicked=None):
        self.widget = QWidget(parent)
        self._click_data = click_data
        self._on_clicked = on_clicked

        if click_data is not None:
            apply_pointer_cursor(self.widget)
            self.widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            self.widget.setStyleSheet("background: transparent;")
        else:
            self.widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
            self.widget.setStyleSheet("background: transparent;")

        row = QHBoxLayout(self.widget)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(6)

        if count > 0:
            dot = QFrame(self.widget)
            dot.setFixedSize(8, 8)
            dot.setStyleSheet(
                f"background: {fg_color}; border: none; border-radius: 4px;"
            )
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            spacer = QWidget(self.widget)
            spacer.setFixedWidth(14)
            row.addWidget(spacer)

        name_label = QLabel(label_text, self.widget)
        if click_data is not None:
            name_label.setStyleSheet(f"color: {fg_color}; font-size: 12px; background: transparent; text-decoration: underline;")
        else:
            name_label.setStyleSheet(f"color: inherit; font-size: 13px; font-weight: 500; background: transparent;")
        name_label.setWordWrap(True)
        row.addWidget(name_label, 1)

        if extra_info and isinstance(extra_info, dict):
            info_layout = QHBoxLayout()
            info_layout.setSpacing(4)

            if extra_info.get('priority'):
                p_info = extra_info['priority']
                p_label = QLabel(f"▲ {p_info['label']}")
                p_label.setStyleSheet(f"color: {p_info['color']}; font-size: 10px; background: transparent;")
                info_layout.addWidget(p_label)

            if extra_info.get('project'):
                proj_label = QLabel(f"📁 {extra_info['project'][:12]}...")
                proj_label.setStyleSheet(f"color: {_t().text_secondary}; font-size: 10px; background: transparent;")
                info_layout.addWidget(proj_label)

            if extra_info.get('deadline'):
                d_info = extra_info['deadline']
                d_label = QLabel(f"⏰ {d_info['label']}")
                d_label.setStyleSheet(f"color: {d_info['color']}; font-size: 10px; background: transparent;")
                info_layout.addWidget(d_label)

            if info_layout.count() > 0:
                row.addLayout(info_layout)

        row.addStretch(1)

        if count > 0:
            count_label = QLabel(str(count), self.widget)
            count_label.setStyleSheet(
                f"color: {fg_color}; font-size: 13px; font-weight: 600; background: transparent;"
            )
            row.addWidget(count_label)

        self.widget.mousePressEvent = self._mouse_press_event

    def _mouse_press_event(self, event):
        if event is not None and event.button() == Qt.MouseButton.LeftButton and self._click_data and self._on_clicked:
            self._on_clicked(self._click_data)

    def remove_from_layout(self):
        self.widget.setParent(None)
        self.widget.deleteLater()


class AlmQuadrantView(QWidget):
    """四象限视图：展示单个成员的工作项/缺陷/测试计划/测试用例数据。"""

    cell_clicked = pyqtSignal(int)
    item_clicked = pyqtSignal(int, str, str, str)  # tab_index, uuid, number, name
    back_clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("AlmQuadrantView")
        self.setStyleSheet("background: transparent;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(16)

        # 顶部栏：返回按钮 + 成员名称
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(12)

        self._back_btn = QPushButton("← 返回")
        self._back_btn.setObjectName("AlmQuadrantBackBtn")
        self._back_btn.clicked.connect(self.back_clicked.emit)
        top_bar.addWidget(self._back_btn)

        top_bar.addStretch(1)

        self._member_header = QLabel()
        self._member_header.setObjectName("AlmQuadrantMemberHeader")
        top_bar.addWidget(self._member_header)

        layout.addLayout(top_bar)

        # 统计摘要栏
        stats_bar = QHBoxLayout()
        stats_bar.setContentsMargins(0, 0, 0, 0)
        stats_bar.setSpacing(24)

        self._stats_items = []
        for i, (label, icon) in enumerate([("总工作项", "📋"), ("待处理", "⏳"), ("高优先级", "🔥")]):
            stat = _StatItem(label, icon, parent=self)
            self._stats_items.append(stat)
            stats_bar.addWidget(stat.widget)

        stats_bar.addStretch(1)
        layout.addLayout(stats_bar)

        # 2x2 网格
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(12)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(0, 1)
        grid.setRowStretch(1, 1)

        self._cell_work_items = _QuadrantCell("工作项", "📋", 0, "#007aff", self)
        self._cell_defects = _QuadrantCell("缺陷", "🐛", 1, "#ff3b30", self)
        self._cell_test_plans = _QuadrantCell("测试计划", "📊", 2, "#ff9500", self)
        self._cell_test_cases = _QuadrantCell("测试用例", "🧪", 3, "#34c759", self)

        grid.addWidget(self._cell_work_items, 0, 0)
        grid.addWidget(self._cell_defects, 0, 1)
        grid.addWidget(self._cell_test_plans, 1, 0)
        grid.addWidget(self._cell_test_cases, 1, 1)

        layout.addLayout(grid, 1)

        # 信号转发
        self._cell_work_items.clicked.connect(self.cell_clicked.emit)
        self._cell_work_items.item_clicked.connect(self.item_clicked.emit)
        self._cell_defects.clicked.connect(self.cell_clicked.emit)
        self._cell_defects.item_clicked.connect(self.item_clicked.emit)
        self._cell_test_plans.clicked.connect(self.cell_clicked.emit)
        self._cell_test_plans.item_clicked.connect(self.item_clicked.emit)
        self._cell_test_cases.clicked.connect(self.cell_clicked.emit)
        self._cell_test_cases.item_clicked.connect(self.item_clicked.emit)

        self._apply_style()

    def refresh_data(self, member_name: str, rows_by_tab: dict[int, list]):
        """
        刷新四象限数据。

        Args:
            member_name: 成员显示名称
            rows_by_tab: {tab_index: [row_tuples, ...]}
                tab 0=工作项, 1=缺陷, 2=测试计划, 3=测试用例
        """
        self._member_header.setText(member_name)

        total_work_items = len(rows_by_tab.get(0, []))

        if len(self._stats_items) >= 3:
            self._stats_items[0].set_value(total_work_items)

            pending_count = 0
            for row in rows_by_tab.get(0, []):
                status = str(row[4] or "").strip() if len(row) > 4 else ""
                if status in ("进行中", "未开始"):
                    pending_count += 1
            self._stats_items[1].set_value(pending_count)

            high_priority_count = 0
            for row in rows_by_tab.get(0, []):
                priority = str(row[8] or "").strip() if len(row) > 8 else ""
                if priority in ("P0", "P1", "高", "极高"):
                    high_priority_count += 1
            self._stats_items[2].set_value(high_priority_count)

        self._refresh_work_items(rows_by_tab.get(0, []))
        self._refresh_defects(rows_by_tab.get(1, []))
        self._refresh_test_plans(rows_by_tab.get(2, []))
        self._refresh_test_cases(rows_by_tab.get(3, []))

    def _refresh_work_items(self, rows: list):
        status_colors = self._work_item_status_colors()
        priority_colors = self._work_item_priority_colors()

        grouped_rows: dict[str, list] = defaultdict(list)
        for row in rows:
            status = str(row[4] or "").strip() if len(row) > 4 else "未分类"
            grouped_rows[status].append(row)

        items = []
        for status, status_rows in sorted(grouped_rows.items(), key=lambda x: -len(x[1])):
            fg_color = status_colors.get(status, _t().text_muted)
            items.append((f"● {status}", len(status_rows), fg_color, None, None))
            for row in status_rows:
                task_name = str(row[2] if len(row) > 2 else "").strip()
                task_uuid = str(row[11] if len(row) > 11 else "").strip()
                task_number = str(row[12] if len(row) > 12 else "").strip()
                priority = str(row[8] if len(row) > 8 else "").strip()
                project = str(row[6] if len(row) > 6 else "").strip()
                deadline = str(row[14] if len(row) > 14 else "").strip()

                if task_name:
                    priority_info = None
                    if priority:
                        priority_info = {
                            'label': priority,
                            'color': priority_colors.get(priority, "#8e8e93")
                        }

                    deadline_warning = None
                    if deadline:
                        deadline_warning = self._parse_deadline_warning(deadline)

                    items.append((task_name, 0, fg_color, (task_uuid, task_number, task_name), {
                        'priority': priority_info,
                        'project': project,
                        'deadline': deadline_warning
                    }))

        self._cell_work_items.set_data(len(rows), items)

    def _refresh_defects(self, rows: list):
        level_colors = self._defect_level_colors()
        status_colors = self._defect_status_colors()

        level_counts: dict[str, int] = defaultdict(int)
        status_counts: dict[str, int] = defaultdict(int)

        for row in rows:
            level = str(row[24] or "").strip() if len(row) > 24 else ""
            if level:
                level_counts[level] += 1
            status = str(row[4] or "").strip() if len(row) > 4 else ""
            if status:
                status_counts[status] += 1

        items = []
        for s, c in sorted(level_counts.items(), key=lambda x: -x[1]):
            items.append((f"★ {s}", c, level_colors.get(s, _t().text_muted), None, None))
        for s, c in sorted(status_counts.items(), key=lambda x: -x[1]):
            items.append((f"○ {s}", c, status_colors.get(s, _t().text_muted), None, None))

        self._cell_defects.set_data(len(rows), items)

    def _refresh_test_plans(self, rows: list):
        t = _t()

        passed = 0
        not_passed = 0
        in_progress = 0
        draft = 0
        priority_counts: dict[str, int] = defaultdict(int)

        for row in rows:
            status = str(row[4] or "").strip() if len(row) > 4 else ""
            if status in ("通过", "回归通过", "已完成", "执行完成"):
                passed += 1
            elif status in ("进行中", "执行中"):
                in_progress += 1
            elif status in ("草稿", "待提交"):
                draft += 1
            else:
                not_passed += 1
            priority = str(row[8] or "").strip() if len(row) > 8 else ""
            if priority:
                priority_counts[priority] += 1

        items = []
        if passed:
            items.append(("✓ 已通过", passed, "#34c759", None, None))
        if in_progress:
            items.append(("▶ 执行中", in_progress, "#ff9500", None, None))
        if draft:
            items.append(("📝 草稿", draft, "#007aff", None, None))
        if not_passed:
            items.append(("✗ 未通过", not_passed, "#ff3b30", None, None))
        for p, c in sorted(priority_counts.items(), key=lambda x: -x[1]):
            items.append((f"▲ {p}", c, t.accent, None, None))

        self._cell_test_plans.set_data(len(rows), items)

    def _refresh_test_cases(self, rows: list):
        t = _t()
        passed = 0
        failed = 0
        blocked = 0
        skipped = 0
        todo = 0
        priority_counts: dict[str, int] = defaultdict(int)
        module_counts: dict[str, int] = defaultdict(int)

        for row in rows:
            result_raw = str(row[14] if len(row) > 14 else "").strip()
            if result_raw == "passed" or result_raw == "通过":
                passed += 1
            elif result_raw == "failed" or result_raw == "失败":
                failed += 1
            elif result_raw == "blocked":
                blocked += 1
            elif result_raw == "skipped":
                skipped += 1
            else:
                todo += 1
            priority = str(row[8] if len(row) > 8 else "").strip()
            if priority:
                priority_counts[priority] += 1
            module = str(row[6] or "").strip() if len(row) > 6 else ""
            if module:
                module_counts[module] += 1

        items = []
        if passed:
            items.append(("✓ 通过", passed, "#34c759", None, None))
        if failed:
            items.append(("✗ 失败", failed, "#ff3b30", None, None))
        if blocked:
            items.append(("⚠ 阻塞", blocked, "#ffcc00", None, None))
        if skipped:
            items.append(("○ 跳过", skipped, "#8e8e93", None, None))
        if todo:
            items.append(("○ 待办", todo, t.accent, None, None))
        for p, c in sorted(priority_counts.items(), key=lambda x: -x[1])[:3]:
            items.append((f"▲ {p}", c, "#ffcc00", None, None))
        for m, c in sorted(module_counts.items(), key=lambda x: -x[1])[:2]:
            items.append((f"📦 {m}", c, t.text_secondary, None, None))

        self._cell_test_cases.set_data(len(rows), items)

    def apply_theme(self):
        self._apply_style()
        self._cell_work_items.apply_theme()
        self._cell_defects.apply_theme()
        self._cell_test_plans.apply_theme()
        self._cell_test_cases.apply_theme()

    def _apply_style(self):
        t = _t()
        self._member_header.setStyleSheet(f"""
            color: {t.text_primary};
            font-size: 16px;
            font-weight: 700;
            background: transparent;
        """)

        self._back_btn.setStyleSheet(f"""
            QPushButton#AlmQuadrantBackBtn {{
                color: {t.accent};
                font-size: 13px;
                font-weight: 500;
                background: transparent;
                border: none;
                padding: 4px 8px;
                border-radius: 6px;
            }}
            QPushButton#AlmQuadrantBackBtn:hover {{
                background: {t.accent}10;
            }}
            QPushButton#AlmQuadrantBackBtn:pressed {{
                background: {t.accent}20;
            }}
        """)

        for stat in self._stats_items:
            stat.widget.setStyleSheet(f"""
                QFrame#AlmQuadrantStatItem {{
                    background: {t.alm_filter_field_bg};
                    border: 1px solid {t.alm_filter_panel_border};
                    border-radius: 12px;
                    padding: 12px 16px;
                }}
                QLabel#AlmQuadrantStatValue {{
                    color: {t.text_primary};
                    font-size: 20px;
                    font-weight: 700;
                }}
                QLabel#AlmQuadrantStatLabel {{
                    color: {t.text_muted};
                    font-size: 12px;
                }}
            """)

    @staticmethod
    def _work_item_status_colors() -> dict[str, str]:
        """工作项状态到颜色映射（对齐 alm_table_helpers 的 resolve_alm_status_colors）"""
        return {
            "已完成": "#34c759",
            "进行中": "#ff9500",
            "未开始": "#007aff",
            "新建": "#007aff",
            "测试提交": "#007aff",
            "回归通过": "#34c759",
            "关闭": "#34c759",
            "待回归": "#ff9500",
            "修复中": "#ff9500",
            "待修复": "#ff9500",
            "已修复": "#34c759",
            "重新打开": "#ff9500",
        }

    @staticmethod
    def _defect_level_colors() -> dict[str, str]:
        return {
            "严重": "#ff3b30",
            "一般": "#ffcc00",
            "轻微": "#34c759",
        }

    @staticmethod
    def _work_item_priority_colors() -> dict[str, str]:
        return {
            "P0": "#ff3b30",
            "P1": "#ff9500",
            "P2": "#ffcc00",
            "P3": "#007aff",
            "紧急": "#ff3b30",
            "高": "#ff9500",
            "中": "#ffcc00",
            "低": "#007aff",
        }

    @staticmethod
    def _parse_deadline_warning(deadline_raw: str) -> dict | None:
        """解析截止日期，返回预警信息。"""
        try:
            deadline = deadline_raw.strip()
            if not deadline:
                return None

            import datetime
            if len(deadline) == 10:
                deadline_date = datetime.datetime.strptime(deadline, "%Y-%m-%d").date()
                today = datetime.date.today()
                delta = (deadline_date - today).days

                if delta < 0:
                    return {'label': f"逾期{-delta}天", 'color': "#ff3b30"}
                elif delta == 0:
                    return {'label': "今天截止", 'color': "#ff9500"}
                elif delta <= 3:
                    return {'label': f"{delta}天后截止", 'color': "#ffcc00"}
        except Exception:
            pass
        return None

    @staticmethod
    def _defect_status_colors() -> dict[str, str]:
        return {
            "待修复": "#ff9500",
            "修复中": "#ff9500",
            "已修复": "#34c759",
            "已关闭": "#34c759",
            "重新打开": "#ff3b30",
        }
