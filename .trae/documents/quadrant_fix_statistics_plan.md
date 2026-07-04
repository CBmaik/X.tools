# 四象限视图修复与数据统计增强方案

## 项目调研结论

### 当前问题分析

**问题1：点击四象限卡片返回列表页面异常**

当前 `_on_quadrant_cell_clicked()` 方法（`alm_panel_ui_mixin.py` 第407行）：
- 仅隐藏四象限视图并切换Tab
- **未清除成员聚焦状态**（`_alm_focused_member_identity` 仍保留）
- **未调用 `_apply_alm_active_tab_list_display()`** 恢复列表显示
- 导致列表页面显示异常或数据不完整

**问题2：数据统计维度不足**

当前四象限视图统计维度：
| 象限 | 当前统计维度 | 缺失维度 |
|------|--------------|----------|
| 工作项 | 状态（进行中） | 优先级、截止日期预警 |
| 缺陷 | 严重程度（一般、轻微） | 状态（待修复、已修复）、优先级 |
| 测试计划 | 通过率（已通过、未通过） | 执行进度、优先级 |
| 测试用例 | 状态（通过、失败、待办） | 优先级、模块分布 |

**问题3：图标展示简单**

当前使用单字母标识（W/D/T/C），缺乏视觉吸引力。

### 技术方案

**修复方案**：
1. 修改 `_on_quadrant_cell_clicked()` 清除成员聚焦状态，完整恢复列表视图
2. 增强四象限视图，增加更多统计维度
3. 使用 Unicode 图标或自定义图标替代单字母标识

## 文件与模块修改

### 修改文件清单

| 文件 | 修改类型 | 说明 |
|------|----------|------|
| `main_window_alm/alm_panel_ui_mixin.py` | 修改 | 修复 `_on_quadrant_cell_clicked()` 方法 |
| `components/alm_quadrant_view.py` | 修改 | 增强统计维度和图标展示 |
| `main_window_alm/members_mixin.py` | 修改 | 增加清除聚焦状态的辅助方法 |

### 步骤说明

#### 步骤1：修复点击四象限返回列表页面（alm_panel_ui_mixin.py）

```python
def _on_quadrant_cell_clicked(self, tab_index: int):
    """点击四象限卡片 → 清除成员聚焦，恢复列表视图并切换到对应 Tab。"""
    # 清除成员聚焦状态
    if self._alm_focused_member_identity:
        self._alm_focused_member_identity = None
        self._alm_focused_member_record = None
        self._update_alm_member_focus_controls()
        self._invalidate_alm_db_load_cache()
        self._sync_alm_left_member_cards()
    
    # 隐藏四象限视图，恢复列表显示
    self._hide_alm_quadrant_view()
    
    # 切换到对应 Tab
    self._switch_alm_tab(tab_index)
    
    # 应用列表显示
    self._apply_alm_active_tab_list_display(apply_table=True)
```

#### 步骤2：增强四象限视图数据统计（alm_quadrant_view.py）

**工作项增强**：增加优先级统计
```python
def _refresh_work_items(self, rows: list):
    status_colors = self._work_item_status_colors()
    priority_colors = self._work_item_priority_colors()
    
    status_counts: dict[str, int] = defaultdict(int)
    priority_counts: dict[str, int] = defaultdict(int)
    
    for row in rows:
        status = str(row[4] or "").strip() if len(row) > 4 else ""
        if status:
            status_counts[status] += 1
        priority = str(row[3] or "").strip() if len(row) > 3 else ""
        if priority:
            priority_counts[priority] += 1
    
    # 合并状态和优先级统计
    items = []
    for s, c in sorted(status_counts.items(), key=lambda x: -x[1]):
        items.append((f"● {s}", c, status_colors.get(s, _t().text_muted)))
    for p, c in sorted(priority_counts.items(), key=lambda x: -x[1]):
        items.append((f"▲ {p}", c, priority_colors.get(p, _t().text_muted)))
    
    self._cell_work_items.set_data(len(rows), items)
```

**缺陷增强**：增加状态统计
```python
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
        items.append((f"★ {s}", c, level_colors.get(s, _t().text_muted)))
    for s, c in sorted(status_counts.items(), key=lambda x: -x[1]):
        items.append((f"○ {s}", c, status_colors.get(s, _t().text_muted)))
    
    self._cell_defects.set_data(len(rows), items)
```

**测试计划增强**：增加优先级和执行进度
```python
def _refresh_test_plans(self, rows: list):
    t = _t()
    
    passed = 0
    not_passed = 0
    in_progress = 0
    priority_counts: dict[str, int] = defaultdict(int)
    
    for row in rows:
        status = str(row[4] or "").strip() if len(row) > 4 else ""
        if status in ("通过", "回归通过", "已完成"):
            passed += 1
        elif status in ("进行中", "执行中"):
            in_progress += 1
        else:
            not_passed += 1
        priority = str(row[3] or "").strip() if len(row) > 3 else ""
        if priority:
            priority_counts[priority] += 1
    
    items = []
    if passed:
        items.append(("✓ 已通过", passed, "#34c759"))
    if in_progress:
        items.append(("▶ 执行中", in_progress, "#ff9500"))
    if not_passed:
        items.append(("✗ 未通过", not_passed, "#ff3b30"))
    for p, c in sorted(priority_counts.items(), key=lambda x: -x[1]):
        items.append((f"▲ {p}", c, t.accent))
    
    self._cell_test_plans.set_data(len(rows), items)
```

**测试用例增强**：增加优先级和模块分布
```python
def _refresh_test_cases(self, rows: list):
    t = _t()
    passed = 0
    failed = 0
    todo = 0
    priority_counts: dict[str, int] = defaultdict(int)
    module_counts: dict[str, int] = defaultdict(int)
    
    for row in rows:
        status = str(row[4] or "").strip() if len(row) > 4 else ""
        if status == "passed" or status == "通过":
            passed += 1
        elif status == "failed" or status == "失败":
            failed += 1
        else:
            todo += 1
        priority = str(row[3] or "").strip() if len(row) > 3 else ""
        if priority:
            priority_counts[priority] += 1
        module = str(row[6] or "").strip() if len(row) > 6 else ""
        if module:
            module_counts[module] += 1
    
    items = []
    if passed:
        items.append(("✓ 通过", passed, "#34c759"))
    if failed:
        items.append(("✗ 失败", failed, "#ff3b30"))
    if todo:
        items.append(("○ 待办", todo, t.accent))
    for p, c in sorted(priority_counts.items(), key=lambda x: -x[1])[:3]:
        items.append((f"▲ {p}", c, "#ffcc00"))
    for m, c in sorted(module_counts.items(), key=lambda x: -x[1])[:2]:
        items.append((f"📦 {m}", c, t.text_secondary))
    
    self._cell_test_cases.set_data(len(rows), items)
```

#### 步骤3：增强图标展示（alm_quadrant_view.py）

使用更直观的图标替代单字母：
```python
self._cell_work_items = _QuadrantCell("工作项", "📋", 0, self)
self._cell_defects = _QuadrantCell("缺陷", "🐛", 1, self)
self._cell_test_plans = _QuadrantCell("测试计划", "📊", 2, self)
self._cell_test_cases = _QuadrantCell("测试用例", "🧪", 3, self)
```

#### 步骤4：新增颜色映射方法（alm_quadrant_view.py）

```python
@staticmethod
def _work_item_priority_colors() -> dict[str, str]:
    """工作项优先级到颜色映射"""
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
def _defect_status_colors() -> dict[str, str]:
    """缺陷状态到颜色映射"""
    return {
        "待修复": "#ff9500",
        "修复中": "#ff9500",
        "已修复": "#34c759",
        "已关闭": "#34c759",
        "重新打开": "#ff3b30",
    }
```

## 潜在依赖与注意事项

### 依赖检查

- [x] `alm_panel_ui_mixin.py` - 已有 `_hide_alm_quadrant_view()` 和 `_switch_alm_tab()` 方法
- [x] `members_mixin.py` - 已有成员聚焦状态管理方法
- [x] `alm_quadrant_view.py` - 已有基础四象限视图框架

### 风险处理

1. **数据列索引变化**：统计逻辑依赖固定列索引，需确保数据结构一致
2. **性能影响**：增加统计维度可能影响渲染速度，需控制显示数量
3. **图标兼容性**：Unicode 图标在部分系统可能显示异常，需提供回退方案
4. **状态颜色冲突**：新增统计项需使用不同颜色标识，避免混淆

## 验证方案

### 单元测试

1. **测试点击返回列表**：验证点击四象限卡片后正确恢复列表视图
2. **测试成员聚焦清除**：验证点击后成员聚焦状态被清除
3. **测试数据统计增强**：验证新增统计项正确显示

### 功能测试

1. **点击四象限卡片**：验证正确返回列表并切换到对应Tab
2. **切换成员**：验证统计数据正确更新
3. **查看统计详情**：验证新增的优先级、状态等统计项显示正确

## 影响范围

| 模块 | 影响程度 | 说明 |
|------|----------|------|
| `alm_panel_ui_mixin.py` | 高 | 修改核心交互逻辑 |
| `alm_quadrant_view.py` | 高 | 修改数据展示和样式 |
| `members_mixin.py` | 低 | 可能需要增加辅助方法 |

## 代码审查要点

1. [ ] 点击四象限卡片后成员聚焦状态是否正确清除
2. [ ] 列表视图是否完整恢复（工具栏、过滤器、表格）
3. [ ] 新增统计维度是否准确，颜色是否区分明显
4. [ ] 图标显示是否正常，是否有回退方案
5. [ ] 是否符合项目现有的代码风格和命名规范