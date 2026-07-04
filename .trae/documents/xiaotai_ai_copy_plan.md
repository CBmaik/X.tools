# 系统测试反馈邮件统计排除"关闭"状态缺陷

## 需求分析

用户要求在系统测试反馈邮件页面的统计中去除状态为"关闭"的缺陷。根据提供的截图：

* 图二显示缺陷列表中有"关闭"状态的记录（红色标注）

* 用户希望这些"关闭"状态的缺陷不参与统计计算

* 注意："关闭"是状态名称（`status_name`），不是状态分类（`status_category`）

## 代码分析

### 涉及的关键文件

1. **components/http/alm\_task\_db\_load.py**

   * `load_bi_scope_metric_bundle()`: 主要的指标统计函数

   * `_bi_defect_scope_where_clause()`: 构建 SQL WHERE 条件

2. **数据库表结构**

   * `alm_defect_snapshots` 表包含 `status_name` 字段存储状态名称

### 当前逻辑

当前统计逻辑：

1. 查询所有缺陷快照
2. 根据 `status_category` 字段区分已完成（done）和未完成缺陷
3. 用户要求排除的是 `status_name = '关闭'` 的缺陷，这与 `status_category = 'done'` 是不同的概念

## 实现方案

### 方案一：在 WHERE 条件中排除状态名称为"关闭"的缺陷（推荐）

修改 `_bi_defect_scope_where_clause()` 函数，添加对 `status_name` 的过滤条件。

### 方案二：修改 `load_bi_scope_metric_bundle()` 函数

在主查询中添加排除条件。

### 选择方案一的原因

* 方案一更通用，可以被其他调用 `_bi_defect_scope_where_clause()` 的函数复用

* 保持代码一致性

* 便于未来扩展其他状态过滤需求

## 实施步骤

### 步骤 1：修改 `_bi_defect_scope_where_clause()` 函数

添加参数 `exclude_status_names` 用于排除指定状态名称的缺陷：

```python
def _bi_defect_scope_where_clause(
    *,
    # ... 现有参数 ...
    exclude_status_names: list[str] | None = None,  # 新增参数
) -> tuple[str, list[Any]]:
    # ... 现有逻辑 ...
    # 添加状态名称排除条件
    if exclude_status_names:
        placeholders = ", ".join("?" * len(exclude_status_names))
        clauses.append(f"TRIM(COALESCE(status_name, '')) NOT IN ({placeholders})")
        params.extend(exclude_status_names)
```

### 步骤 2：更新 `load_bi_scope_metric_bundle()` 函数

调用 `_bi_defect_scope_where_clause()` 时传入排除条件：

```python
where_clause, params = _bi_defect_scope_where_clause(
    # ... 现有参数 ...
    exclude_status_names=["关闭"],  # 排除"关闭"状态
)
```

### 步骤 3：验证修改

确保修改后：

* 统计指标（缺陷数量、完成缺陷闭环、未闭环缺陷等）不再包含状态为"关闭"的缺陷

* 不影响其他页面的统计逻辑

## 风险评估

| 风险点             | 风险等级 | 应对措施                                                |
| :-------------- | :--- | :-------------------------------------------------- |
| 可能影响其他使用该函数的地方  | 中    | 仅在 `load_bi_scope_metric_bundle()` 中传入排除条件，其他调用保持不变 |
| "关闭"状态名称可能有不同写法 | 低    | 使用精确匹配，确保与数据库存储一致                                   |
| 性能影响            | 低    | 添加索引或使用现有索引                                         |

## 预期效果

修改后，系统测试反馈邮件页面的统计将：

* 排除状态名称为"关闭"的缺陷

* 缺陷数量统计更准确反映实际需要关注的缺陷

* "完成缺陷闭环"指标只统计真正完成的缺陷（如"回归通过"），不包含"关闭"状态的缺陷

