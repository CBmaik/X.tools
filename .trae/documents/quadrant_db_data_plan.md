# 四象限视图数据库数据展示优化方案

## 项目调研结论

### 当前架构分析

**四象限视图数据来源**：
- 当前 `_quadrant_rows_for_member()` 方法仅从 API 缓存（`_alm_api_task_rows`、`_alm_api_defect_rows` 等）或内存数据（`_alm_all_task_rows` 等）中获取数据
- 当 API 数据未加载或不完整时，四象限视图显示的数据不完整

**数据库访问能力**：
- `alm_task_db_load.py`：提供 `load_alm_work_item_table_rows()` 和 `load_alm_defect_table_rows()` 方法
- `alm_test_plan_db.py`：提供 `load_alm_test_plan_table_rows()` 方法  
- `alm_test_case_db.py`：提供 `load_alm_test_case_table_rows()` 方法
- `data_mixin.py`：提供各 Tab 的 `_xxx_tab_db_filter_kwargs()` 方法构建查询条件

**问题定位**：
- 四象限视图在成员卡片点击时展示个人数据，但数据来源仅依赖已加载的 API 缓存
- 未利用本地数据库的完整数据，导致展示不完整

### 技术方案

**核心修改点**：
1. **修改 `_quadrant_rows_for_member()`**：增加从数据库加载数据的逻辑
2. **异步加载机制**：利用现有的 `AlmDbAsyncLoader` 异步加载数据库数据，避免阻塞主线程
3. **数据合并策略**：优先使用数据库数据，API 缓存作为回退

## 文件与模块修改

### 修改文件清单

| 文件 | 修改类型 | 说明 |
|------|----------|------|
| `main_window_alm/members_mixin.py` | 修改 | 重写 `_quadrant_rows_for_member()` 方法，增加数据库数据加载逻辑 |
| `components/alm_quadrant_view.py` | 修改 | 增加异步数据刷新支持，优化数据展示 |
| `main_window_alm/data_mixin.py` | 新增方法 | 新增 `_quadrant_rows_for_member_from_db()` 方法 |

### 步骤说明

#### 步骤1：新增数据库加载方法（data_mixin.py）

```python
def _quadrant_rows_for_member_from_db(self) -> dict[int, list]:
    """从数据库加载四象限视图所需的各 Tab 行数据（仅包含当前聚焦成员）。"""
    result: dict[int, list] = {}
    
    # 构建聚焦成员的过滤条件
    focused_uuids, focused_names = self._focused_member_assign_scope_for_db()
    
    for tab_idx in ALM_DATA_TABS:
        if tab_idx == ALM_TAB_WORK_ITEMS:
            kwargs = self._work_item_tab_db_filter_kwargs()
            kwargs['assign_uuids'] = focused_uuids
            kwargs['assign_names'] = focused_names
            from components.http.alm_task_db_load import load_alm_work_item_table_rows
            rows = load_alm_work_item_table_rows(**kwargs)
        elif tab_idx == ALM_TAB_DEFECTS:
            kwargs = self._defect_tab_db_filter_kwargs()
            kwargs['owner_uuids'] = focused_uuids
            kwargs['owner_names'] = focused_names
            from components.http.alm_task_db_load import load_alm_defect_table_rows
            rows = load_alm_defect_table_rows(**kwargs)
        elif tab_idx == ALM_TAB_TEST_PLAN:
            kwargs = self._test_plan_tab_db_filter_kwargs()
            kwargs['owner_uuids'] = focused_uuids
            kwargs['owner_names'] = focused_names
            kwargs['assign_uuids'] = focused_uuids
            kwargs['assign_names'] = focused_names
            from components.http.alm_test_plan_db import load_alm_test_plan_table_rows
            rows = load_alm_test_plan_table_rows(**kwargs)
        elif tab_idx == ALM_TAB_TEST_CASE:
            kwargs = self._test_case_tab_db_filter_kwargs()
            kwargs['assign_uuids'] = focused_uuids
            kwargs['assign_names'] = focused_names
            from components.http.alm_test_case_db import load_alm_test_case_table_rows
            rows = load_alm_test_case_table_rows(**kwargs)
        else:
            rows = []
        result[tab_idx] = rows
    
    return result
```

#### 步骤2：修改四象限数据收集方法（members_mixin.py）

```python
def _quadrant_rows_for_member(self) -> dict[int, list]:
    """收集四象限视图所需的各 Tab 行数据（优先从数据库加载）。"""
    # 尝试从数据库加载完整数据
    if self._alm_focused_member_record:
        try:
            db_rows = self._quadrant_rows_for_member_from_db()
            # 检查数据库是否有数据
            has_db_data = any(len(rows) > 0 for rows in db_rows.values())
            if has_db_data:
                return db_rows
        except Exception as exc:
            global_logger.warning("[ALM] quadrant db load failed: %s", exc)
    
    # 回退到原有逻辑：从 API 缓存加载
    result: dict[int, list] = {}
    tab_row_attrs = {
        ALM_TAB_WORK_ITEMS: "_alm_api_task_rows",
        ALM_TAB_DEFECTS: "_alm_api_defect_rows",
        ALM_TAB_TEST_PLAN: "_alm_api_test_plan_rows",
        ALM_TAB_TEST_CASE: "_alm_api_test_case_rows",
    }
    all_row_attrs = {
        ALM_TAB_WORK_ITEMS: "_alm_all_task_rows",
        ALM_TAB_DEFECTS: "_alm_all_defect_rows",
        ALM_TAB_TEST_PLAN: "_alm_all_test_plan_rows",
        ALM_TAB_TEST_CASE: "_alm_all_test_case_rows",
    }
    for tab_idx in ALM_DATA_TABS:
        api_rows = getattr(self, tab_row_attrs.get(tab_idx, ""), None)
        source = list(api_rows) if api_rows else list(getattr(self, all_row_attrs.get(tab_idx, ""), []) or [])
        filtered = [r for r in source if self._row_matches_focused_member(r, tab_index=tab_idx)]
        result[tab_idx] = filtered
    return result
```

#### 步骤3：异步加载优化（可选）

为避免数据库查询阻塞主线程，增加异步加载机制：

```python
def _async_quadrant_rows_for_member(self, on_loaded):
    """异步从数据库加载四象限数据。"""
    from components.http.alm_db_async_loader import AlmDbAsyncLoader
    
    async_loader = AlmDbAsyncLoader(parent=self)
    async_loader.all_tabs_loaded.connect(lambda results: self._on_quadrant_db_loaded(results, on_loaded))
    
    # 构建聚焦成员的过滤条件
    focused_uuids, focused_names = self._focused_member_assign_scope_for_db()
    
    filter_kwargs = {}
    for tab_idx in ALM_DATA_TABS:
        if tab_idx == ALM_TAB_WORK_ITEMS:
            kwargs = self._work_item_tab_db_filter_kwargs()
            kwargs['assign_uuids'] = focused_uuids
            kwargs['assign_names'] = focused_names
            filter_kwargs[tab_idx] = kwargs
        elif tab_idx == ALM_TAB_DEFECTS:
            kwargs = self._defect_tab_db_filter_kwargs()
            kwargs['owner_uuids'] = focused_uuids
            kwargs['owner_names'] = focused_names
            filter_kwargs[tab_idx] = kwargs
        elif tab_idx == ALM_TAB_TEST_PLAN:
            kwargs = self._test_plan_tab_db_filter_kwargs()
            kwargs['owner_uuids'] = focused_uuids
            kwargs['owner_names'] = focused_names
            kwargs['assign_uuids'] = focused_uuids
            kwargs['assign_names'] = focused_names
            filter_kwargs[tab_idx] = kwargs
        elif tab_idx == ALM_TAB_TEST_CASE:
            kwargs = self._test_case_tab_db_filter_kwargs()
            kwargs['assign_uuids'] = focused_uuids
            kwargs['assign_names'] = focused_names
            filter_kwargs[tab_idx] = kwargs
    
    async_loader.load_all_tabs(filter_kwargs)
```

## 潜在依赖与注意事项

### 依赖检查

- [x] `alm_task_db_load.py` - 工作项和缺陷数据库加载
- [x] `alm_test_plan_db.py` - 测试计划数据库加载
- [x] `alm_test_case_db.py` - 测试用例数据库加载
- [x] `data_mixin.py` - 已有 `_focused_member_assign_scope_for_db()` 方法

### 风险处理

1. **数据库查询性能**：数据库查询可能耗时，需确保异步执行
2. **数据一致性**：数据库数据可能与 API 数据不同步，需提示用户数据来源
3. **错误处理**：数据库查询失败时应优雅回退到 API 缓存
4. **线程安全**：确保 Qt 信号槽连接正确，避免线程问题

## 验证方案

### 单元测试

1. **测试数据库数据加载**：模拟数据库有数据时，验证四象限视图正确展示
2. **测试回退逻辑**：模拟数据库无数据时，验证回退到 API 缓存
3. **测试错误处理**：模拟数据库连接失败，验证程序不崩溃

### 功能测试

1. **点击成员卡片**：验证四象限视图显示完整数据
2. **切换成员**：验证数据正确刷新
3. **离线模式**：验证无网络时仍能显示数据库数据

## 影响范围

| 模块 | 影响程度 | 说明 |
|------|----------|------|
| `members_mixin.py` | 高 | 修改核心数据加载逻辑 |
| `data_mixin.py` | 中 | 新增数据库加载方法 |
| `alm_quadrant_view.py` | 低 | 可能需要增加异步刷新支持 |

## 代码审查要点

1. [ ] 数据库查询是否在后台线程执行
2. [ ] 错误处理是否完整，是否有回退机制
3. [ ] 内存使用是否合理，是否有数据缓存策略
4. [ ] 是否符合项目现有的代码风格和命名规范
5. [ ] 是否破坏现有功能，是否需要回归测试