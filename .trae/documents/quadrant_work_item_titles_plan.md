# 四象限工作项标题展示与点击弹窗方案

## 项目调研结论

### 当前问题分析

**问题1：工作项显示内容不正确**

当前 `_refresh_work_items()` 方法展示的是状态和优先级的聚合统计（如"● 进行中"、"▲ P0"），而用户期望显示具体的工作项标题列表，与工作项Tab列表中的标题一致。

**问题2：点击标题无弹窗**

当前四象限视图中的工作项标题（实际显示的是统计项）点击后不会触发工作项详情弹窗，而用户期望点击标题后弹出与列表中工作项点击相同的详情窗口。

### 数据结构确认

工作项行数据列索引：
- `row[2]` = 工作项标题（task_name）
- `row[11]` = 工作项UUID（task_uuid）
- `row[12]` = 工作项编号（task_number）
- `row[3]` = 优先级
- `row[4]` = 状态

### 技术方案

**核心修改点**：
1. 修改 `_refresh_work_items()` 方法，展示具体工作项标题列表（按状态分组）
2. 创建新的可点击行组件，支持点击触发详情弹窗
3. 在 `AlmQuadrantView` 中新增 `work_item_clicked` 信号，传递工作项UUID和编号
4. 在 `alm_panel_ui_mixin.py` 中连接该信号到工作项详情弹窗逻辑

## 文件与模块修改

### 修改文件清单

| 文件 | 修改类型 | 说明 |
|------|----------|------|
| `components/alm_quadrant_view.py` | 修改 | 修改工作项展示逻辑，增加可点击标题行 |
| `main_window_alm/alm_panel_ui_mixin.py` | 修改 | 连接四象限工作项点击信号到详情弹窗 |

### 步骤说明

#### 步骤1：修改四象限视图工作项展示（alm_quadrant_view.py）

**新增信号**：
```python
cell_clicked = pyqtSignal(int)  # tab_index，点击象限时跳转到对应 Tab
work_item_clicked = pyqtSignal(str, str, str)  # task_uuid, task_number, task_name
```

**修改 `_refresh_work_items()` 方法**：
```python
def _refresh_work_items(self, rows: list):
    status_colors = self._work_item_status_colors()
    
    # 按状态分组工作项
    grouped_rows: dict[str, list] = defaultdict(list)
    for row in rows:
        status = str(row[4] or "").strip() if len(row) > 4 else "未分类"
        grouped_rows[status].append(row)
    
    items = []
    for status, status_rows in sorted(grouped_rows.items(), key=lambda x: -len(x[1])):
        fg_color = status_colors.get(status, _t().text_muted)
        # 添加状态标题行（不可点击）
        items.append((f"● {status}", len(status_rows), fg_color, None))
        # 添加具体工作项标题行（可点击）
        for row in status_rows:
            task_name = str(row[2] if len(row) > 2 else "").strip()
            task_uuid = str(row[11] if len(row) > 11 else "").strip()
            task_number = str(row[12] if len(row) > 12 else "").strip()
            if task_name:
                items.append((task_name, 0, fg_color, (task_uuid, task_number)))
    
    self._cell_work_items.set_data(len(rows), items)
```

**修改 `_QuadrantCell.set_data()` 方法**：
```python
def set_data(self, total_count: int, status_items: list[tuple[str, int, str, tuple | None]]):
    """更新象限数据。status_items: [(label_text, count, fg_color_hex, click_data), ...]
       click_data: (task_uuid, task_number) or None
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
        for label_text, count, fg_color, click_data in status_items:
            sr = _StatusRow(label_text, count, fg_color, click_data, self._summary_host)
            sr.clicked.connect(self._on_status_row_clicked)
            layout.addWidget(sr.widget)
            self._status_rows.append(sr)
    
    layout.addStretch()
    self._apply_style()

def _on_status_row_clicked(self, click_data: tuple[str, str]):
    """工作项标题点击事件。"""
    task_uuid, task_number = click_data
    self.work_item_clicked.emit(task_uuid, task_number, "")
```

**修改 `_StatusRow` 类**：
```python
class _StatusRow:
    """象限内一行摘要（色点 + 标签 + 计数），支持点击工作项标题。"""
    
    clicked = pyqtSignal(tuple)  # (task_uuid, task_number)
    
    def __init__(self, label_text: str, count: int, fg_color: str, click_data: tuple | None, parent: QWidget):
        self.widget = QWidget(parent)
        self._click_data = click_data
        
        # 如果有点击数据，设置指针光标
        if click_data is not None:
            apply_pointer_cursor(self.widget)
            self.widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            self.widget.setStyleSheet("background: transparent;")
        
        row = QHBoxLayout(self.widget)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(6)
        
        # 只有状态标题行显示色点
        if count > 0:
            dot = QFrame(self.widget)
            dot.setFixedSize(8, 8)
            dot.setStyleSheet(f"background: {fg_color}; border: none; border-radius: 4px;")
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            # 工作项标题行缩进显示
            spacer = QWidget(self.widget)
            spacer.setFixedWidth(14)
            row.addWidget(spacer)
        
        name_label = QLabel(label_text, self.widget)
        if click_data is not None:
            # 可点击标题显示为链接样式
            name_label.setStyleSheet(f"color: {fg_color}; font-size: 12px; background: transparent; text-decoration: underline;")
        else:
            name_label.setStyleSheet(f"color: inherit; font-size: 12px; background: transparent;")
        row.addWidget(name_label)
        
        row.addStretch(1)
        
        # 只有状态标题行显示计数
        if count > 0:
            count_label = QLabel(str(count), self.widget)
            count_label.setStyleSheet(f"color: {fg_color}; font-size: 12px; font-weight: 600; background: transparent;")
            row.addWidget(count_label)
    
    def mousePressEvent(self, event):
        if event is not None and event.button() == Qt.MouseButton.LeftButton and self._click_data:
            self.clicked.emit(self._click_data)
        super().mousePressEvent(event)
    
    def remove_from_layout(self):
        self.widget.setParent(None)
        self.widget.deleteLater()
```

#### 步骤2：连接点击信号到详情弹窗（alm_panel_ui_mixin.py）

在初始化四象限视图的位置添加信号连接：
```python
self._alm_quadrant_view.cell_clicked.connect(self._on_quadrant_cell_clicked)
self._alm_quadrant_view.work_item_clicked.connect(self._on_quadrant_work_item_clicked)
```

新增点击处理方法：
```python
def _on_quadrant_work_item_clicked(self, task_uuid: str, task_number: str, task_name: str):
    """点击四象限中的工作项标题 → 显示工作项详情弹窗。"""
    if not task_uuid:
        return
    
    task_key = self._resolve_work_item_task_key(task_uuid)
    if not task_key:
        popup = self._ensure_alm_work_item_detail_popup()
        popup.set_loading(task_number=task_number, task_name=task_name)
        popup.apply_detail(None, error_text="未找到工作项 task_key，请先同步工作项数据")
        popup.present()
        return
    
    popup = self._ensure_alm_work_item_detail_popup()
    popup.set_loading(task_number=task_number, task_name=task_name)
    popup.present()
    self._fetch_alm_work_item_detail(
        task_key,
        preview_number=task_number,
        preview_name=task_name,
    )
```

## 潜在依赖与注意事项

### 依赖检查

- [x] `work_item_detail_mixin.py` - 已有 `_resolve_work_item_task_key()` 和 `_fetch_alm_work_item_detail()` 方法
- [x] `alm_work_item_detail_popup.py` - 已有工作项详情弹窗实现
- [x] `alm_quadrant_view.py` - 已有基础四象限视图框架

### 风险处理

1. **数据量过大**：如果工作项数量太多，列表会过长，需限制显示数量
2. **性能影响**：增加点击事件处理可能影响渲染速度，需优化
3. **行数据结构**：依赖固定列索引，需确保数据结构一致
4. **信号冲突**：四象限卡片点击和工作项标题点击需要区分

## 验证方案

### 单元测试

1. **测试工作项标题显示**：验证四象限工作项显示具体标题
2. **测试点击弹窗**：验证点击标题后弹出工作项详情窗口
3. **测试状态分组**：验证工作项按状态分组显示

### 功能测试

1. **查看四象限工作项**：验证显示具体工作项标题列表
2. **点击工作项标题**：验证弹出详情弹窗
3. **切换成员**：验证工作项列表正确更新

## 影响范围

| 模块 | 影响程度 | 说明 |
|------|----------|------|
| `alm_quadrant_view.py` | 高 | 修改工作项展示逻辑和点击处理 |
| `alm_panel_ui_mixin.py` | 中 | 增加信号连接和点击处理方法 |

## 代码审查要点

1. [ ] 工作项标题是否正确显示，按状态分组
2. [ ] 点击标题是否触发工作项详情弹窗
3. [ ] 工作项标题是否有链接样式和指针光标
4. [ ] 状态标题和工作项标题是否区分明显
5. [ ] 是否符合项目现有的代码风格和命名规范