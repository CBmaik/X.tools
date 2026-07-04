# 前端主线程异步优化方案

## 一、当前架构分析

### 1.1 现有异步机制

项目已采用以下异步机制：
- **网络请求**：`AlmRequestTask` (QRunnable) + `QThreadPool`
- **数据库加载**：`AlmDbTableLoadTask` (QRunnable)
- **快照持久化**：`AlmSnapshotPersistTask` (QRunnable)
- **UI 防抖**：`UiDebounceTimer`

### 1.2 主线程阻塞瓶颈

通过代码审查，发现以下关键阻塞点：

| 阻塞点 | 文件 | 问题描述 | 影响程度 |
|--------|------|----------|----------|
| `_hydrate_alm_tab_memory_from_database` | `data_mixin.py` | 主线程直接调用数据库读取 | **高** |
| `_ensure_member_card_db_counts_loaded` | `data_mixin.py` | 主线程同步执行多表联合查询 | **高** |
| `_hydrate_all_alm_tabs_memory_from_database` | `data_mixin.py` | 主线程遍历所有 Tab 同步加载 | **高** |
| `_apply_test_plan_list_display` | `data_mixin.py` | 主线程执行数据处理和排序 | **中** |
| `_store_alm_api_test_plan_rows` | `data_mixin.py` | 主线程执行数据处理和排序 | **中** |
| `_apply_member_cards_disk_cache` | `data_mixin.py` | 主线程处理大量成员记录 | **中** |

### 1.3 异步机制缺陷

1. **缺乏统一任务调度**：各模块独立管理后台任务，无法协调优先级和并发度
2. **数据库加载不完整**：部分读库操作仍在主线程同步执行
3. **任务取消机制缺失**：用户操作无法中断正在进行的后台任务
4. **无请求合并**：相同请求可能被重复触发
5. **缺乏优先级控制**：所有任务同等对待，关键操作可能被延迟

---

## 二、优化方案

### 2.1 架构设计

```
┌─────────────────────────────────────────────────────────────────┐
│                      主线程 (UI Thread)                        │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐ │
│  │ UI 渲染层   │  │ 状态管理层  │  │ 任务调度中心           │ │
│  └──────┬──────┘  └──────┬──────┘  └──────────┬──────────────┘ │
│         │                 │                    │                 │
│         │ 信号/槽         │ 信号/槽            │ 信号/槽         │
└─────────┼────────────────┼────────────────────┼─────────────────┘
          │                │                    │
          ▼                ▼                    ▼
┌─────────────────────────────────────────────────────────────────┐
│                    后台线程池 (QThreadPool)                      │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐ │
│  │ 网络请求池  │  │ 数据库加载池│  │ 数据处理池             │ │
│  │ (2 threads)│  │ (2 threads)│  │ (2 threads)             │ │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

### 2.2 核心模块设计

#### 模块 1：统一任务调度器 (`alm_task_scheduler.py`)

**功能**：
- 统一管理所有后台任务
- 支持任务优先级（高/中/低）
- 支持任务取消和合并
- 控制并发度，避免资源竞争

**设计要点**：
```python
class TaskPriority(Enum):
    HIGH = 0      # 界面交互相关（搜索、筛选、列表刷新）
    MEDIUM = 1    # 后台同步、数据持久化
    LOW = 2       # 预加载、缓存更新

class AlmTaskScheduler:
    def schedule(self, task, priority=TaskPriority.MEDIUM):
        """调度后台任务"""
    
    def cancel_tasks(self, task_type):
        """取消指定类型的所有任务"""
    
    def merge_requests(self, request_key, request_fn):
        """合并相同请求，避免重复"""
```

#### 模块 2：数据库异步加载器 (`alm_db_async_loader.py`)

**功能**：
- 将所有数据库读取操作移到后台线程
- 支持批量加载多个 Tab 的数据
- 通过信号将结果传回主线程

**设计要点**：
```python
class AlmDbAsyncLoader(QObject):
    tab_data_loaded = pyqtSignal(int, list)  # tab_index, rows
    
    def load_tab_data(self, tab_index, filter_kwargs):
        """后台加载指定 Tab 的数据"""
    
    def load_all_tabs_data(self, tab_indices, filter_kwargs_map):
        """后台批量加载多个 Tab 的数据"""
```

#### 模块 3：成员卡片异步刷新器 (`alm_member_cards_async.py`)

**功能**：
- 异步计算成员卡片统计数据
- 支持增量更新，避免全量刷新
- 通过信号将计算结果传回主线程

**设计要点**：
```python
class AlmMemberCardsAsync(QObject):
    counts_updated = pyqtSignal(dict, dict, dict, dict)  # 四类统计
    
    def refresh_member_counts(self, filter_signature):
        """后台计算成员统计数据"""
    
    def apply_cached_counts(self):
        """使用缓存数据快速更新界面"""
```

#### 模块 4：数据处理后台工作器 (`alm_data_processor.py`)

**功能**：
- 将复杂的数据处理（排序、过滤、聚合）移到后台
- 包括测试计划列表的步骤统计和排序
- 通过信号将处理结果传回主线程

**设计要点**：
```python
class AlmDataProcessor(QObject):
    data_processed = pyqtSignal(int, list)  # tab_index, processed_rows
    
    def process_test_plan_rows(self, rows):
        """后台处理测试计划数据（排序、统计）"""
```

---

## 三、文件修改清单

### 3.1 新增文件

| 文件路径 | 说明 |
|----------|------|
| `components/http/alm_task_scheduler.py` | 统一任务调度器 |
| `components/http/alm_db_async_loader.py` | 数据库异步加载器 |
| `components/http/alm_member_cards_async.py` | 成员卡片异步刷新器 |
| `components/http/alm_data_processor.py` | 数据处理后台工作器 |

### 3.2 修改文件

| 文件路径 | 修改内容 |
|----------|----------|
| `main_window.py` | 初始化任务调度器，替换直接数据库调用 |
| `main_window_alm/data_mixin.py` | 用异步加载替换同步数据库调用 |
| `main_window_alm/refresh_mixin.py` | 使用任务调度器管理刷新任务 |
| `main_window_alm/perf_mixin.py` | 优化缓存刷新机制 |

---

## 四、详细修改步骤

### 步骤 1：创建统一任务调度器

**文件**：`components/http/alm_task_scheduler.py`

**核心功能**：
- 维护任务队列，按优先级排序
- 控制并发执行数量
- 支持任务取消和合并
- 提供任务状态查询

### 步骤 2：创建数据库异步加载器

**文件**：`components/http/alm_db_async_loader.py`

**核心功能**：
- 将 `_hydrate_alm_tab_memory_from_database` 改为异步
- 将 `_hydrate_all_alm_tabs_memory_from_database` 改为异步批量加载
- 将 `_ensure_member_card_db_counts_loaded` 改为异步

### 步骤 3：创建成员卡片异步刷新器

**文件**：`components/http/alm_member_cards_async.py`

**核心功能**：
- 异步执行多表联合查询
- 缓存查询结果
- 支持增量更新

### 步骤 4：创建数据处理后台工作器

**文件**：`components/http/alm_data_processor.py`

**核心功能**：
- 后台执行测试计划数据处理
- 后台执行排序操作
- 后台执行统计计算

### 步骤 5：修改 data_mixin.py

**关键修改点**：

1. **`_hydrate_alm_tab_memory_from_database`**：改为调用异步加载器
2. **`_hydrate_all_alm_tabs_memory_from_database`**：改为异步批量加载
3. **`_ensure_member_card_db_counts_loaded`**：改为调用异步刷新器
4. **`_apply_test_plan_list_display`**：数据处理移到后台
5. **`_store_alm_api_test_plan_rows`**：数据处理移到后台

### 步骤 6：修改 refresh_mixin.py

**关键修改点**：

1. **`_start_alm_refresh_batch`**：使用任务调度器管理刷新任务
2. **`_apply_alm_ui_after_background_persist`**：使用异步加载器刷新内存
3. **添加任务取消机制**：用户操作时取消正在进行的刷新任务

### 步骤 7：修改 perf_mixin.py

**关键修改点**：

1. **优化缓存刷新**：使用异步刷新器
2. **添加任务去重**：避免重复刷新

---

## 五、风险评估与应对

### 5.1 风险列表

| 风险 | 等级 | 应对措施 |
|------|------|----------|
| 异步引入的状态一致性问题 | 高 | 使用信号/槽机制，确保主线程更新状态 |
| 任务并发导致的数据竞争 | 高 | 使用任务合并和取消机制 |
| 代码改动范围大，引入回归问题 | 中 | 编写单元测试，验证核心功能 |
| 信号/槽连接错误 | 中 | 使用类型检查和错误处理 |
| 内存泄漏（任务对象未清理） | 中 | 确保任务完成后正确清理 |

### 5.2 测试策略

1. **单元测试**：为新增模块编写单元测试
2. **集成测试**：验证异步加载流程
3. **性能测试**：测量优化前后的响应时间
4. **回归测试**：运行现有测试套件，确保功能不受影响

---

## 六、预期效果

### 6.1 性能提升

| 指标 | 优化前 | 优化后 |
|------|--------|--------|
| 页面切换响应时间 | 500-1000ms | < 100ms |
| 筛选操作响应时间 | 300-500ms | < 50ms |
| 成员卡片刷新时间 | 200-400ms | < 30ms |
| 数据库加载阻塞 | 同步阻塞 | 异步不阻塞 |

### 6.2 用户体验改善

1. **界面流畅**：所有操作不再卡顿
2. **即时响应**：按钮点击立即反馈
3. **后台同步**：数据刷新不影响用户操作
4. **智能取消**：重复操作自动取消前序任务

---

## 七、实施计划

### 阶段 1：基础架构（1-2 天）
- 创建任务调度器
- 创建数据库异步加载器
- 创建成员卡片异步刷新器

### 阶段 2：核心修改（2-3 天）
- 修改 data_mixin.py
- 修改 refresh_mixin.py
- 修改 perf_mixin.py

### 阶段 3：测试验证（1-2 天）
- 编写单元测试
- 运行回归测试
- 性能测试验证

### 阶段 4：优化调整（1 天）
- 根据测试结果调整并发度
- 优化任务优先级策略

---

## 八、代码规范与约束

1. **遵循项目约定**：Qt 信号连接使用嵌套函数工厂，避免 lambda
2. **线程安全**：所有 UI 更新必须在主线程执行
3. **异常处理**：所有后台任务必须有完整的异常处理
4. **资源清理**：任务完成后必须清理引用，避免内存泄漏
5. **日志记录**：关键操作必须记录日志，便于调试
