# 四象限视图行业风格优化与逻辑闭环方案

## 项目调研结论

### 当前问题分析

**问题1：前端展示缺乏行业风格**

当前四象限卡片使用简单的圆角矩形设计，缺少：
- 卡片阴影和悬浮效果
- 渐变背景或色彩区分
- 图标和数字的视觉层次
- 数据进度条或环形进度展示
- 悬停动画效果
- 行业内常见的卡片布局

**问题2：逻辑闭环不完整**

当前四象限视图只支持工作项点击弹窗，缺少：
- 缺陷点击弹窗功能
- 测试计划点击弹窗功能
- 测试用例点击弹窗功能
- 数据加载状态处理（Loading）
- 空数据状态友好提示
- 返回按钮/关闭按钮
- 数据刷新机制

### 数据结构确认

**AlmTaskRow 列索引**：
- row[0] = assign_name (负责人)
- row[1] = creator_name (创建人)
- row[2] = task_name (标题)
- row[3] = create_time (创建时间)
- row[4] = status_label (状态/类型)
- row[5] = status_category (状态分类)
- row[6] = project_name (项目)
- row[7] = sprint_name (迭代)
- row[8] = priority_value (优先级)
- row[9] = priority_bg (优先级背景色)
- row[10] = priority_fg (优先级前景色)
- row[11] = task_uuid (UUID)
- row[12] = task_number (编号)
- row[14] = result_raw (测试用例结果)
- row[15] = result_label (测试用例结果标签)

## 文件与模块修改

### 修改文件清单

| 文件 | 修改类型 | 说明 |
|------|----------|------|
| `components/alm_quadrant_view.py` | 修改 | 行业风格卡片设计、动画效果、进度展示 |
| `components/alm_quadrant_view.py` | 修改 | 增加返回按钮、加载状态、空数据友好提示 |
| `main_window_alm/alm_panel_ui_mixin.py` | 修改 | 连接四象限点击信号到对应详情弹窗 |
| `components/common/` | 新增 | 缺陷、测试计划、测试用例详情弹窗（如需要） |

### 步骤说明

#### 步骤1：行业风格卡片设计

**修改 `_QuadrantCell` 类**：
```python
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

        # 进度条区域（新增）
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
```

**修改 `_apply_style` 方法**：
```python
def _apply_style(self):
    t = _t()
    self.setStyleSheet(f"""
        QFrame#AlmQuadrantCell {{
            background: {t.alm_filter_field_bg};
            border: 1px solid {t.alm_filter_panel_border};
            border-radius: 16px;
            padding: 0px;
        }}
        QFrame#AlmQuadrantCell:hover {{
            background: {t.alm_filter_field_bg};
            border-color: {self._color_primary};
            box-shadow: 0 8px 24px {self._color_primary}20;
        }}
        QFrame#AlmQuadrantCell QLabel {{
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
```

#### 步骤2：增加返回按钮和加载状态

**修改 `AlmQuadrantView` 类**：
```python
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

        # 统计摘要栏（新增）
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
        grid.setSpacing(16)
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
```

**新增 `_StatItem` 类**：
```python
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
```

#### 步骤3：完善逻辑闭环

**修改 `_on_quadrant_cell_clicked` 方法**：
```python
def _on_quadrant_cell_clicked(self, tab_index: int):
    """点击四象限卡片 → 清除成员聚焦，恢复列表视图并切换到对应 Tab。"""
    self._hide_alm_quadrant_view()
    
    if self._alm_focused_member_identity:
        self._alm_focused_member_identity = None
        self._alm_focused_member_record = None
        self._update_alm_member_focus_controls()
        self._invalidate_alm_db_load_cache()
        self._sync_alm_left_member_cards()

    self._switch_alm_tab(tab_index)
    self._apply_alm_active_tab_list_display(apply_table=True)
```

**新增 `_on_quadrant_item_clicked` 方法**：
```python
def _on_quadrant_item_clicked(self, tab_index: int, item_uuid: str, item_number: str, item_name: str):
    """点击四象限中的任意项标题 → 根据类型显示对应详情弹窗。"""
    if not item_uuid:
        return

    if tab_index == 0:
        self._on_quadrant_work_item_clicked(item_uuid, item_number, item_name)
    elif tab_index == 1:
        self._on_quadrant_defect_clicked(item_uuid, item_number, item_name)
    elif tab_index == 2:
        self._on_quadrant_test_plan_clicked(item_uuid, item_number, item_name)
    elif tab_index == 3:
        self._on_quadrant_test_case_clicked(item_uuid, item_number, item_name)
```

**新增各类型详情弹窗处理方法**：
```python
def _on_quadrant_defect_clicked(self, defect_uuid: str, defect_number: str, defect_name: str):
    """点击四象限中的缺陷 → 显示缺陷详情弹窗。"""
    # 查找缺陷详情弹窗实现
    popup = self._ensure_alm_defect_detail_popup()
    popup.set_loading(defect_number=defect_number, defect_name=defect_name)
    popup.present()
    self._fetch_alm_defect_detail(defect_uuid)

def _on_quadrant_test_plan_clicked(self, plan_uuid: str, plan_number: str, plan_name: str):
    """点击四象限中的测试计划 → 显示测试计划详情弹窗。"""
    popup = self._ensure_alm_test_plan_detail_popup()
    popup.set_loading(plan_number=plan_number, plan_name=plan_name)
    popup.present()
    self._fetch_alm_test_plan_detail(plan_uuid)

def _on_quadrant_test_case_clicked(self, case_uuid: str, case_number: str, case_name: str):
    """点击四象限中的测试用例 → 显示测试用例详情弹窗。"""
    popup = self._ensure_alm_test_case_detail_popup()
    popup.set_loading(case_number=case_number, case_name=case_name)
    popup.present()
    self._fetch_alm_test_case_detail(case_uuid)
```

#### 步骤4：更新数据刷新方法

**修改 `refresh_data` 方法**：
```python
def refresh_data(self, member_name: str, rows_by_tab: dict[int, list]):
    """刷新四象限数据。"""
    self._member_header.setText(member_name)
    
    # 更新统计摘要
    total_work_items = len(rows_by_tab.get(0, []))
    total_defects = len(rows_by_tab.get(1, []))
    total_plans = len(rows_by_tab.get(2, []))
    total_cases = len(rows_by_tab.get(3, []))
    
    if len(self._stats_items) >= 3:
        self._stats_items[0].set_value(total_work_items)
        
        # 待处理数量（进行中+未开始）
        pending_count = 0
        for row in rows_by_tab.get(0, []):
            status = str(row[4] or "").strip() if len(row) > 4 else ""
            if status in ("进行中", "未开始"):
                pending_count += 1
        self._stats_items[1].set_value(pending_count)
        
        # 高优先级数量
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
```

## 潜在依赖与注意事项

### 依赖检查

- [x] `theme_tokens.py` - 已有主题令牌定义
- [x] `work_item_detail_mixin.py` - 已有工作项详情弹窗逻辑
- [ ] 缺陷、测试计划、测试用例详情弹窗 - 需要确认是否存在

### 风险处理

1. **弹窗实现缺失**：如果缺陷、测试计划、测试用例详情弹窗不存在，需要先实现
2. **性能影响**：增加动画效果可能影响性能，需优化
3. **数据量过大**：统计摘要和进度条需要优化

## 验证方案

### 单元测试

1. **测试行业风格卡片**：验证卡片样式、阴影、动画效果
2. **测试逻辑闭环**：验证返回按钮、各类型点击弹窗
3. **测试统计摘要**：验证统计数据正确显示

### 功能测试

1. **查看四象限视图**：验证行业风格卡片设计
2. **点击返回按钮**：验证返回列表视图
3. **点击各类型项**：验证对应详情弹窗
4. **查看统计摘要**：验证统计数据正确

## 影响范围

| 模块 | 影响程度 | 说明 |
|------|----------|------|
| `alm_quadrant_view.py` | 高 | 行业风格设计、动画效果、统计摘要 |
| `alm_panel_ui_mixin.py` | 中 | 各类型详情弹窗逻辑 |

## 代码审查要点

1. [ ] 卡片样式是否符合行业风格（阴影、圆角、渐变）
2. [ ] 动画效果是否流畅
3. [ ] 统计摘要是否正确显示
4. [ ] 各类型点击是否触发对应详情弹窗
5. [ ] 返回按钮是否正常工作
6. [ ] 是否符合项目现有的代码风格和命名规范