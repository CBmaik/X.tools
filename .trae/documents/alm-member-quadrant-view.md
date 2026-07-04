# 点击成员卡片切换为四象限视图

## 概述

点击左侧单个成员卡片后，右侧区域（原筛选栏 + 列表区域）切换为 **四象限布局**，展示该成员的四个维度数据：工作项、缺陷、测试计划、测试用例。再次点击取消选中或点击"全部成员"恢复原有列表视图。

## 当前布局分析

- **左侧面板** (`left_stack`, 固定宽度 340px)：标题栏 + 成员卡片列表 (`AlmMemberCard`)
- **右侧面板** (`right_stack`)：
  - 顶部：页面头部（标题 + 窗口控件）
  - `AlmWorkspaceBody`：
    - 工具栏（Tab 按钮 + 搜索 + 同步 + 筛选）
    - 筛选面板 (`AlmMemberFilterPanel`，可折叠)
    - `QStackedWidget` 包含 4 个 Tab 页（工作项/缺陷/测试计划/测试用例的表格）
- **成员数据**：每个成员卡片已有 `task_count`、`defect_count`、`test_plan_exec_count`、`test_case_count` 四个计数字段
- **数据源**：`_alm_all_task_rows`、`_alm_all_defect_rows`、`_alm_all_test_plan_rows`、`_alm_all_test_case_rows` 为全量数据列表，已按成员过滤逻辑在 `_row_matches_focused_member` 中实现

## 修改方案

### 1. 新建四象限视图组件

**文件**: `components/alm_quadrant_view.py`（新建）

创建 `AlmQuadrantView(QWidget)` 组件：
- 使用 `QGridLayout` 实现 2x2 四象限布局
- 每个象限为一个 `QFrame`，包含：标题行（图标 + 类别名 + 数量 badge）、内容区（该成员对应数据的列表或摘要）
- 象限内容：
  - **左上 - 工作项**：展示该成员的工作项数量、按状态分组的小摘要
  - **右上 - 缺陷**：展示缺陷数量、按等级分组
  - **左下 - 测试计划**：展示执行数量、通过率
  - **右下 - 测试用例**：展示用例数量、通过/失败/待办分布
- 点击象限可跳转到对应 Tab（恢复列表视图并切到该 Tab）
- 样式对齐苹果设计系统 token（圆角 12px、卡片背景、分隔线）

### 2. 修改右侧面板切换逻辑

**文件**: `main_window_alm/alm_panel_ui_mixin.py`

- 在 `_build_mqtt_page()` 中，将 `AlmQuadrantView` 作为与 `_alm_content_stack` 同级的隐藏面板加入 `AlmWorkspaceBody`
- 点击成员卡片时 (`_on_alm_member_card_clicked`)：
  - 若选中某成员 → 隐藏工具栏 + 筛选面板 + `_alm_content_stack`，显示 `AlmQuadrantView`
  - 若取消选中 → 恢复显示工具栏 + `_alm_content_stack`
- 四象限视图的数据更新方法 `refresh_quadrant_data(record)` 从已有数据源过滤该成员数据

### 3. 四象限数据填充逻辑

**文件**: `main_window_alm/alm_panel_ui_mixin.py`（或新建 mixin）

- 利用已有的 `_row_matches_focused_member(row, tab_index=...)` 方法过滤数据
- 从 `_alm_all_task_rows` / `_alm_all_defect_rows` / `_alm_all_test_plan_rows` / `_alm_all_test_case_rows` 过滤出该成员的数据
- 统计状态分布并渲染为简洁的摘要列表

### 4. 四象限视图样式

**文件**: `components/http/alm_surface_styles.py`

新增四象限相关样式函数：
- `quadrant_view_style()` — 容器背景
- `quadrant_cell_style()` — 单个象限卡片（圆角、边框、背景）
- `quadrant_title_style()` — 象限标题
- `quadrant_stat_style()` — 统计数字
- `quadrant_list_style()` — 摘要列表项

### 5. 主题切换适配

**文件**: `main_window_alm/alm_panel_ui_mixin.py` 的 `_apply_alm_page_theme()` 方法

- 在主题切换时刷新 `AlmQuadrantView` 的样式

## 修改文件清单

| 文件 | 操作 | 说明 |
|---|---|---|
| `components/alm_quadrant_view.py` | 新建 | 四象限视图主组件 |
| `components/http/alm_surface_styles.py` | 追加样式 | 四象限 QSS 样式函数 |
| `main_window_alm/alm_panel_ui_mixin.py` | 修改 | 集成四象限视图到右侧面板 |
| `main_window_alm/members_mixin.py` | 修改 | 点击卡片时触发视图切换 |

## 验证步骤

1. 启动应用，点击左侧某个成员卡片
2. 确认右侧区域变为四象限布局，四个象限分别显示工作项/缺陷/测试计划/测试用例数据
3. 再次点击同一成员卡片，确认恢复原有列表视图
4. 点击"全部成员"按钮，确认恢复列表视图
5. 切换主题（深色/浅色），确认四象限视图样式正确
6. 运行现有测试：`python -m pytest tests/ -v` 确认无回归
