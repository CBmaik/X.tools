# 四象限工作项样式展示与功能增强方案

## 项目调研结论

### 当前问题分析

**问题1：测试计划显示为空**

从截图看，测试计划卡片显示计数为139，但内容区域为空。可能原因：
- `_refresh_test_plans()` 方法逻辑问题
- 测试计划数据结构与预期不符

**问题2：测试用例显示异常**

测试用例卡片显示了优先级（▲ 1768804561）和模块（📦 项目测试用例库），但状态统计完全缺失。原因：
- `_refresh_test_cases()` 方法中，`row[4]` 是用例类型（type_value），不是状态
- 测试用例的状态存储在 `row[14]`（result_raw）

**问题3：工作项样式需要增强**

当前工作项仅显示标题，缺少：
- 优先级标识
- 截止日期预警
- 项目信息
- 悬停高亮效果

### 数据结构确认

**AlmTaskRow 列索引**（0-11为主字段）：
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
| `components/alm_quadrant_view.py` | 修改 | 优化工作项样式、修复测试用例状态统计、修复测试计划显示 |
| `components/alm_quadrant_view.py` | 修改 | 增加工作项优先级标识、截止日期预警、项目信息 |
| `components/alm_quadrant_view.py` | 修改 | 增强 _StatusRow 样式，支持多信息展示 |

### 步骤说明

#### 步骤1：优化工作项样式与信息展示

**修改 `_refresh_work_items()` 方法**：
```python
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
```

**新增截止日期预警方法**：
```python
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
```

#### 步骤2：修复测试用例状态统计

**修改 `_refresh_test_cases()` 方法**：
```python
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
        # 测试用例的结果在 row[14]（result_raw），不在 row[4]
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
        module = str(row[6] if len(row) > 6 else "").strip()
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
```

#### 步骤3：修复测试计划显示

**修改 `_refresh_test_plans()` 方法**：
```python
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
        priority = str(row[8] if len(row) > 8 else "").strip()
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
```

#### 步骤4：增强 _StatusRow 样式

**修改 `_StatusRow` 类**：
```python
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

        # 额外信息（优先级、项目、截止日期）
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
```

#### 步骤5：更新 set_data 方法

**修改 `_QuadrantCell.set_data()` 方法**：
```python
def set_data(self, total_count: int, status_items: list[tuple[str, int, str, tuple | None, dict | None]]):
    """更新象限数据。status_items: [(status_label, count, fg_color_hex, click_data, extra_info), ...]
       click_data: (task_uuid, task_number, task_name) or None
       extra_info: {'priority': {...}, 'project': '', 'deadline': {...}} or None
    """
    self._count_label.setText(str(total_count))

    for sr in self._status_rows:
        sr.remove_from_layout()
    self._status_rows.clear()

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
            sr = _StatusRow(label_text, count, fg_color, click_data, self._summary_host, extra_info, on_clicked=self._on_status_row_clicked)
            layout.addWidget(sr.widget)
            self._status_rows.append(sr)

    layout.addStretch()
    self._apply_style()
```

## 潜在依赖与注意事项

### 依赖检查

- [x] `alm_task_db_schema.py` - 已有数据库结构定义
- [x] `alm_response_parse.py` - 已有数据解析逻辑
- [x] `alm_ui_constants.py` - 已有行数据常量定义

### 风险处理

1. **日期解析异常**：截止日期格式可能不统一，需增加异常处理
2. **数据量过大**：工作项数量多时，额外信息展示可能导致界面拥挤
3. **性能影响**：增加额外信息展示可能影响渲染速度

## 验证方案

### 单元测试

1. **测试工作项样式增强**：验证优先级、项目、截止日期正确显示
2. **测试测试用例状态统计**：验证通过/失败/阻塞/跳过/待办正确统计
3. **测试测试计划显示**：验证测试计划状态正确显示

### 功能测试

1. **查看四象限工作项**：验证优先级标识、项目信息、截止日期预警正确显示
2. **查看测试用例**：验证状态统计正确（通过/失败/阻塞/跳过/待办）
3. **查看测试计划**：验证测试计划状态正确显示
4. **悬停效果**：验证可点击行有指针光标和下划线样式

## 影响范围

| 模块 | 影响程度 | 说明 |
|------|----------|------|
| `alm_quadrant_view.py` | 高 | 修改工作项、测试用例、测试计划展示逻辑 |

## 代码审查要点

1. [ ] 工作项是否显示优先级标识、项目信息、截止日期预警
2. [ ] 测试用例状态统计是否正确（通过/失败/阻塞/跳过/待办）
3. [ ] 测试计划是否正确显示
4. [ ] 可点击行是否有指针光标和下划线样式
5. [ ] 是否符合项目现有的代码风格和命名规范