# 系统测试反馈邮件 - 创建人筛选功能实现计划

## 需求分析
用户要求在"系统测试反馈邮件"页面增加一个"创建人"筛选功能：
- 样式与迭代相同（多选）
- 数据来源为数据库（缺陷快照表中的 owner_uuid/owner_name）

## 技术方案

### 1. 数据库层 - 添加创建人选项加载函数
在 `components/http/alm_task_db_load.py` 中添加：
- `load_defect_creator_options()` - 从缺陷快照表加载创建人列表

### 2. 筛选控制器层 - 添加创建人状态管理
在 `components/bi/bi_scope_filter.py` 中修改：
- 在 `BiScopeFilterController` 中添加创建人状态管理
- 在 `BiScopeFilterBar` 中添加 `include_creator_filter` 参数
- 添加创建人多选组件（SearchableMultiFilterCombo）

### 3. 状态持久化 - 添加创建人筛选状态保存
在 `components/http/bi_filter_store.py` 中添加：
- 保存/加载创建人筛选状态的函数

### 4. 指标查询层 - 集成创建人筛选条件
在 `components/http/alm_task_db_load.py` 的 `_bi_defect_scope_where_clause` 中添加创建人筛选条件

### 5. 页面层 - 启用创建人筛选
在 `components/bi/bi_workspace_page.py` 中启用创建人筛选

## 文件修改清单

| 文件 | 修改类型 | 说明 |
|------|----------|------|
| `components/http/alm_task_db_load.py` | 新增函数 | 添加 `load_defect_creator_options` 和更新 `_bi_defect_scope_where_clause` |
| `components/http/bi_filter_store.py` | 新增函数 | 添加创建人状态保存/加载函数 |
| `components/bi/bi_scope_filter.py` | 修改类 | 添加创建人筛选组件和状态管理 |
| `components/bi/bi_workspace_page.py` | 修改调用 | 启用 `include_creator_filter=True` |

## 实现步骤

1. **Step 1**: 添加数据库加载函数
2. **Step 2**: 添加状态持久化函数
3. **Step 3**: 修改筛选控制器
4. **Step 4**: 修改筛选条组件
5. **Step 5**: 更新指标查询条件
6. **Step 6**: 启用页面筛选
7. **Step 7**: 测试验证

## 依赖关系

- 使用现有 `SearchableMultiFilterCombo` 组件（与迭代多选相同）
- 数据来源：`alm_defect_snapshots` 表的 `owner_uuid` 和 `owner_name` 字段
- 状态持久化：使用现有的 `bi_filter.json` 配置文件

## 风险评估

- 低风险：基于现有模式扩展，不修改核心逻辑
- 需确保创建人筛选与其他筛选条件正确组合
- 需验证数据库查询性能