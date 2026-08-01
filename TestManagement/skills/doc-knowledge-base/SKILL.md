---
name: doc-knowledge-base
description: >-
  管理多项目需求文档的结构化存储、查询、跨项目关联分析与版本对比，数据以本地 JSON 文件按模块拆分存储。当用户要求查看项目、查询需求、跨项目搜索、对比版本、分析关联，或在 web-test-case 生成用例时自动触发需求持久化时使用。基于摘要索引按需加载模块文件，支持版本归档与活跃度分级，增量模式下复用历史需求作为上下文参考。关键词：知识库、需求存储、版本对比、跨项目关联、JSON、增量模式、上下文感知、knowledge base、requirements storage。
license: MIT
compatibility: >-
  依赖宿主 Agent Tools：write_file / read_file / list_files（知识库 JSON 读写与检索）；与 web-test-case 联动时共享 knowledge-base/data/ 目录。不需要外部向量库或脚本。
metadata:
  version: 1.0.0
  author: test-case-workflow
  last_updated: 2026-07-22
  storage: knowledge-base/data/
  dependencies:
    - ../shared/kb-contract.md
---

# 多项目需求知识库

管理多项目需求文档的结构化存储、查询、跨项目关联分析和版本对比。数据以本地 JSON 文件存储，按模块拆分，完全依赖当前环境的原生能力。

## 上下文感知机制（借鉴 WHartTest 知识库集成方法论）

本 Skill 的核心价值是为 web-test-case 提供"跨会话记忆"，实现上下文感知的用例生成：

1. **摘要优先加载**：当前环境先读 `_meta.json`（< 5KB 摘要），判断项目是否存在、有哪些模块、版本历史，避免全量加载
2. **按需加载模块**：仅加载与新需求相关的 `req_{module}.json`，控制上下文体积
3. **差异对比**：LLM 对比新旧需求，识别新增/变更/废弃，增量模式下仅对新需求生成用例
4. **历史复用标注**：在自检阶段标注可复用的历史用例框架（Few-Shot 参考，借鉴 Testify-AI 自学习思路）
5. **跨项目关联**：读取多个项目的 `_meta.json`，用 LLM 语义分析识别 same/similar/evolution 三类关系

触发链：web-test-case 步骤 0（查询） → web-test-case 步骤 6.5（存储） → 本 Skill 自动执行

## 存储结构

```
knowledge-base/data/
├── projects.json                    ← 全局项目索引
└── {project_name}/                  ← 每个项目一个目录
    ├── _meta.json                  ← 项目元信息（摘要索引）
    ├── req_{module}.json           ← 按模块拆分的需求文件
    ├── test_cases.json             ← 已生成的测试用例索引
    ├── history/{date}/             ← 近期版本（保留最近3个）
    └── archive/                    ← 更早版本（日常不加载）
```

- 每个模块一个 JSON 文件（~10-15KB），解决大文件问题
- `_meta.json` 为摘要索引（< 5KB），当前环境 先读摘要再按需加载模块文件
- 跨项目搜索用 Grep 工具，不全量读取

## 工作流程

### 1. 自动存储（被 web-test-case 联动触发）

当 `web-test-case` 完成用例输出后，自动将需求清单存入知识库：

1. 读取 `projects.json`，检查项目是否已存在
2. 按模块将需求拆分为多个 `req_{module}.json` 文件
3. 生成/更新 `_meta.json` 摘要索引（项目名、版本、模块列表、统计）
4. 版本归档处理：
   - 项目已存在 → 当前版本移入 `history/{date}/`
   - `history/` 超过 3 个版本 → 最早的移入 `archive/`
5. 更新 `projects.json` 全局索引
6. 更新项目活跃度：`last_accessed` 设为当前时间，`status` 设为 `active`
7. 输出确认："已更新知识库：XX项目 v{version}，共 N 条需求，M 个模块"

### 2. 查询与搜索

**项目概览**：读取 `projects.json`，按活跃度分组列出项目和统计。

**需求查询**：读取 `_meta.json` 摘要，按需加载相关模块的 `req_*.json`，输出结构化需求列表。

**关键词搜索**：使用 Grep 工具在 `knowledge-base/data/` 下搜索关键词，命中后按需读取相关文件的相关行。

### 3. 版本对比

1. 读取目标版本和对比版本的 `_meta.json`
2. 按模块逐一对比 `req_*.json`
3. LLM 识别每条需求的状态：新增 / 变更 / 废弃 / 不变
4. 输出变更清单

### 4. 跨项目关联分析

1. 读取两个项目的 `_meta.json`
2. 按需加载相关模块的 `req_*.json`
3. 当前环境 用 LLM 能力对两组需求进行语义关联分析
4. 识别三类关系：
   - **same**：描述完全相同的功能（相似度 ≥ 95%）
   - **similar**：功能相似但实现细节不同（相似度 85%-95%）
   - **evolution**：同一功能在不同版本中的演进
5. 输出关联报告

### 5. 存储管理

**自动执行**（每次存储时）：
- 版本归档：`history/` 超过 3 个版本时，最早的移入 `archive/`
- 活跃度更新：当前操作的项目标记为 `active`

**用户手动触发**：
- "清理归档知识库"：检查所有项目的 `last_accessed`，超过 3 个月的标记为 `inactive`
- "恢复XX项目"：将 `inactive` 项目改回 `active`

## 数据格式

### _meta.json

```json
{
  "project_name": "项目名",
  "version": "v2.1",
  "doc_title": "PRD标题",
  "doc_source": "文档来源URL或路径",
  "status": "active",
  "created_at": "ISO时间",
  "updated_at": "ISO时间",
  "last_accessed": "ISO时间",
  "modules": [
    {"name": "模块名", "req_count": 10, "file": "req_模块名.json"}
  ],
  "statistics": {"total": 45, "current": 42, "future": 3, "unconfirmed": 0},
  "versions_history": [
    {"version": "v2.1", "date": "日期", "location": "./"},
    {"version": "v2.0", "date": "日期", "location": "history/20260701/"}
  ]
}
```

### req_{module}.json

```json
{
  "module": "模块名",
  "project_name": "项目名",
  "version": "v2.1",
  "updated_at": "ISO时间",
  "requirements": [
    {
      "req_id": "REQ_001",
      "title": "需求标题",
      "summary": "需求摘要",
      "sub_module": "子模块",
      "version_tag": "current",
      "source_section": "来源章节",
      "keywords": ["关键词1", "关键词2"],
      "has_strikethrough": false,
      "confirmed": true
    }
  ]
}
```

### projects.json

```json
{
  "projects": [
    {
      "name": "项目名",
      "status": "active",
      "current_version": "v2.1",
      "versions": ["v2.1", "v2.0"],
      "total_requirements": 45,
      "module_count": 5,
      "last_updated": "ISO时间",
      "last_accessed": "ISO时间"
    }
  ]
}
```

### test_cases.json

```json
{
  "project_name": "项目名",
  "version": "v2.1",
  "outputs": [
    {
      "file": "文件名.xlsx",
      "path": "output/",
      "case_count": 40,
      "created_at": "ISO时间",
      "reviewed": true,
      "review_file": "评审报告文件名.xlsx"
    }
  ]
}
```

## 大文件控制规则

1. **按模块拆分**：每个模块一个 `req_{module}.json`，单文件 ≤ 50 条需求（~15KB）
2. **摘要索引**：`_meta.json` 保持在 < 5KB，当前环境 先读摘要再按需加载
3. **版本归档**：活跃区仅保留最近 3 个版本，更早的移入 `archive/`
4. **活跃度分级**：超过 3 个月未访问的项目标记 `inactive`，日常不加载
5. **Grep 搜索**：跨项目搜索用 Grep 关键词匹配，命中后再按需读取

## 与 web-test-case 联动详解

### 被联动触发（web-test-case → 本 Skill）

**触发点 1：步骤 0 知识库查询（前置）**
- 触发条件：用户在 web-test-case 中指定了项目名称
- 执行：读取 `knowledge-base/data/{project_name}/_meta.json`
- 返回：项目是否存在、历史需求摘要、可复用模块清单

**触发点 2：步骤 6.5 自动存储（后置）**
- 触发条件：web-test-case 用例输出完成 + 用户指定了项目名
- 执行：按模块拆分需求写入 `req_{module}.json`，更新 `_meta.json` 与 `projects.json`
- 关键：此步骤是 projects.json 填充的唯一入口，未指定项目名则跳过（这是当前 projects.json 为空的原因）

### 反向触发（本 Skill → web-test-case）

当用户主动查询知识库发现历史需求时，可建议用户调用 web-test-case 的增量模式：
- 提供历史版本路径
- 标注可复用的用例框架
- 建议用户"基于历史版本生成增量用例"

### 自动存储未触发的排查

当前 projects.json 为 `{"projects": []}` 的原因：7-21 生成用例时未指定项目名，步骤 6.5 被跳过。
修复方式：生成用例时明确指定项目名（如"项目名是能源管理"），步骤 6.5 将自动写入。

## 端到端示例

### 示例 1：自动存储（被 web-test-case 触发）

**输入**：web-test-case 完成用例生成，项目名="能源管理"，版本=v2.1，45 条需求，5 个模块

**执行**：
1. 检查 projects.json → 不存在"能源管理"
2. 创建 knowledge-base/data/能源管理/ 目录
3. 按模块写入 req_新建场站.json、req_桑基图.json 等 5 个文件
4. 生成 _meta.json（摘要索引，< 5KB）
5. 更新 projects.json（新增项目条目）
6. 输出："已更新知识库：能源管理 v2.1，共 45 条需求，5 个模块"

**输出样本**：
- knowledge-base/data/能源管理/_meta.json
- knowledge-base/data/能源管理/req_*.json（5 个）
- knowledge-base/data/projects.json（projects 数组新增 1 条）

### 示例 2：版本对比

**输入**：用户"对比能源管理 v2.1 和 v2.2 的差异"

**执行**：读取两个版本 _meta.json → 按模块对比 req_*.json → LLM 识别变更
**输出**：变更清单（新增 N 条 / 变更 M 条 / 废弃 K 条 / 不变 L 条）

## 常见边界与异常处理

| 异常场景 | 处理方式 | 不得做的事 |
|---------|---------|-----------|
| _meta.json 损坏或 JSON 非法 | 跳过该项目，提示用户修复，不影响其他项目 | 不得覆盖损坏文件 |
| req_{module}.json 单文件超 50 条需求 | 按子模块进一步拆分为 req_{module}_{sub}.json | 不得截断需求 |
| projects.json 被意外清空 | 不自动恢复，提示用户从 history/ 重建 | 不得静默重置 |
| history/ 超过 3 个版本 | 最早的自动移入 archive/ | 不得物理删除任何版本 |
| 项目名包含特殊字符（/ \ : * ?） | 替换为下划线后作为目录名 | 不得直接用于路径 |
| 跨项目关联相似度处于 85%-95% 区间 | 标记为 similar 并附说明，交用户确认 | 不得自动判定为 same |
| Grep 搜索无命中 | 返回空结果并建议调整关键词 | 不得虚构匹配 |
| 版本号无法从文档推断 | 询问用户，不得自行编造版本号 | 不得默认 v1.0 |

## 约束

- 不虚构需求或补充 PRD 中未描述的业务规则
- 模块名从 PRD 章节结构中提取，保持与文档一致
- 版本号由用户指定或从文档中推断
- 项目名由用户在生成测试用例时指定
