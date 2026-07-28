# 测试用例工作流 Skill 优化方案

> 范围：3 个 skill（web-test-case、doc-knowledge-base、test-case-review）+ shared 共享目录
> 深度：仅做"结构规范层 + 内容增强层"两层，不引入脚本层，不集成开源代码
> 产出：本方案文档，审核通过后执行
> 项目根：`/Users/xitongruanjianceshi/Documents/测试用例`

---

## 一、现状评估

### 1.1 成熟度评级

| 对象 | 行数 | 评级 | 依据 |
|------|------|------|------|
| web-test-case/SKILL.md | 225 | 3.5/5 | 流程最完整（8 步含知识库查询/增量模式/自检），引用 shared 合理，是核心 skill |
| test-case-review/SKILL.md | 174 | 3.0/5 | 五维评分量化、4 个 Sheet 设计清晰，但缺端到端示例 |
| doc-knowledge-base/SKILL.md | 179 | 2.0/5 | 结构已搭建但 projects.json 为空未启用，4 处 TRAE 残留，缺联动细节 |
| shared/（4 文件 415 行） | 415 | 3.5/5 | 规则完备（删除线/图文优先级/断言/冒烟/修复协议），但引用方式可优化 |
| **整体** | **1102** | **2.75/5** | 中等偏下，工作流闭环已验证有效但规范层缺失 |

### 1.2 已有优势（保留项）

1. **工作流闭环已验证**：output/ 下 4 个 xlsx（2026-07-21）证明"生成→评审→修复"跑通
2. **shared 拆分合理**：4 个文件按职责切分，避免重复定义
3. **评分标准量化**：scoring-rubric.md 五维百分制 + 风险分级，可追溯
4. **删除线处理规则**：strikethrough-rules.md 独特且实用，覆盖 4 种文档来源
5. **结构化修复协议**：linkage-protocol.md 的 action/confidence/rationale 设计精良
6. **大文档分块策略**：web-test-case 步骤 2.1 已有分块触发条件与流程
7. **渐进式存储**：doc-knowledge-base 的 `_meta.json` 摘要 + 按需加载模块文件设计符合渐进式披露

### 1.3 问题清单（已核实 + 补充）

| # | 问题 | 严重度 | 位置 | 证据 |
|---|------|--------|------|------|
| Q1 | frontmatter 缺失关键字段（version/license/compatibility/metadata） | 高 | 3 个 SKILL.md 的第 1-4 行 | 均仅 name + description |
| Q2 | 平台依赖不一致（doc-knowledge-base 残留 TRAE） | 高 | doc-knowledge-base/SKILL.md 第 8/24/62/169 行 | grep "TRAE" 命中 4 处，其他 skill 用"当前环境" |
| Q3 | 无端到端示例（输入→输出） | 中 | 3 个 SKILL.md 均无 | 无"Examples of inputs and outputs"章节 |
| Q4 | 无错误处理/异常流程 | 中 | 3 个 SKILL.md 工作流仅正常路径 | 无"Common edge cases"章节 |
| Q5 | 无 version 字段，无法追踪迭代 | 中 | 3 个 SKILL.md frontmatter | 缺 metadata.version |
| Q6 | knowledge-base 自动存储未触发 | 高（运行问题） | projects.json 为 `{"projects": []}` | web-test-case 步骤 6.5 触发条件"当用户指定了项目名称时"未实际执行 |
| Q7 | doc-knowledge-base 缺"被联动触发"完整描述 | 中 | doc-knowledge-base 步骤 1 仅单向描述 | web-test-case 引用它，但反向触发细节不足 |
| Q8 | shared 全部被两个 skill 强引用，无"按需"机制 | 低 | shared-rules.md 被引用 6+ 次 | 无加载策略标记 |
| Q9 | description 关键词密度可增强 | 低 | 3 个 description | 缺少中文关键词（利于中文触发） |

---

## 二、对标分析

### 2.1 与 Anthropic 官方 Agent Skills 规范（agentskills.io）差距矩阵

| 规范要求 | 现状 | 差距 | 改造动作 | 优先级 |
|---------|------|------|---------|--------|
| name 为 kebab-case 且匹配父目录名 | 3 个均符合 | 无 | 无需改 | - |
| description ≤1024 字符 | 最长约 350 字符 | 无 | 可扩充关键词至 ~500 字符 | P2 |
| description 含"做什么+何时使用+关键词" | 3 个均含"做什么+何时使用" | 关键词密度不足 | 补充中英文关键词 | P2 |
| license 字段（可选） | 缺失 | 有 | 新增 `license: MIT` | P1 |
| compatibility 字段（≤500 字符，可选） | 缺失 | 有 | 新增，描述环境依赖 | P1 |
| metadata 字段（key-value，可选） | 缺失 | 有 | 新增 version/author/last_updated | P0 |
| SKILL.md < 500 行 | 最长 225 行 | 无 | 可扩充示例（仍 < 500） | - |
| references/ 存放详细内容 | 已用（xlsx-spec/scoring-rubric） | 无 | 可增强 | P2 |
| 相对路径引用 | 已符合 | 无 | 无需改 | - |
| 引用深度不超过一层 | 已符合 | 无 | 无需改 | - |
| body 含"Step-by-step instructions" | 已有工作流 | 无 | 无需改 | - |
| body 含"Examples of inputs and outputs" | 缺失 | 有 | 新增端到端示例章节 | P1 |
| body 含"Common edge cases" | 缺失 | 有 | 新增边界与异常章节 | P1 |

### 2.2 开源项目方法论提炼（仅方法论，不集成代码）

| 来源 | 提炼的方法论 | 应用到 | 应用方式（写进 SKILL.md 的指令） |
|------|------------|--------|--------------------------|
| **Testify-AI** | 正向/逆向/边界/异常四类用例分类法 | web-test-case | 在"4. 设计用例"章节明确四类用例的生成要求与比例 |
| **Testify-AI** | Pydantic 结构化输出校验（100% 可解析） | web-test-case | 在"6. 自检"增加"输出结构校验"要点：字段完整性/编号唯一/步骤与预期一一对应 |
| **Testify-AI** | Few-Shot 自学习机制 | doc-knowledge-base | 知识库历史需求作为 Few-Shot 参考，增量模式复用历史用例框架 |
| **WHartTest** | 知识库与用例生成深度集成（上下文感知） | doc-knowledge-base | 强化"上下文感知"机制描述：摘要优先→按需加载→差异对比→复用标注 |
| **WHartTest** | Excel 导出对接测试管理平台 | web-test-case | xlsx-spec.md 已对接（保持不变，已满足） |
| **ai_test_agent** | 双引擎（UI+接口）思路 | web-test-case | 在适用性矩阵补充"接口层"维度说明（不强求，信息不足时不虚构） |
| **Cursor Rules** | 分层设计（alwaysApply/globs/description） | shared/ | 引入"引用契约"标记，按需加载而非全量 alwaysApply |
| **Cursor Rules** | 规则具体可执行（如"参数不超过5个"） | 全部 | 审查现有指令，确保"具体可执行"而非"假大空"（现有已较好） |
| **Cursor Rules** | 自更新机制（≥3 处复用则抽离） | shared/ | 在 shared-rules.md 顶部增加"抽离规则"说明 |

---

## 三、优化原则

1. **渐进式披露**（Progressive Disclosure）：frontmatter metadata（~100 tokens，启动加载）→ SKILL body（< 5000 tokens，触发时加载）→ references/shared（按需加载）。把详细规则留在 references/shared，SKILL.md 只放触发指令与流程骨架。
2. **单一职责**：每个 skill 只做一件事；跨 skill 协作通过 linkage-protocol.md 协议而非代码耦合。
3. **全链路可追溯**：需求 ID → 用例编号 → 评审扣分 → 修复 action → 复审对比，全链路有唯一标识。
4. **零外部依赖**：不新增 scripts/，不集成任何开源代码，仅提炼方法论写进指令。
5. **向后兼容**：不改变现有核心工作流（生成→评审→修复闭环已验证有效）。
6. **按需加载**（Cursor Rules 思路）：shared 文件标注"引用契约"，SKILL.md 按场景引用而非全量加载。
7. **可回滚**：每步改造标注"如何回退"，frontmatter 字段全部为可选字段，删除即回退。

---

## 四、分 Skill 改造方案

### 4.1 web-test-case（核心 skill，225 行）

#### 4.1.1 frontmatter 改造（替换第 1-4 行）

**现有**（第 1-4 行）：
```yaml
---
name: web-test-case
description: Design and generate structured Web application test cases from PRDs, acceptance criteria, feature descriptions, screenshots, prototypes, and flow diagrams. Use when the user asks to write, create, expand, repair, or export Web functional/UI test cases, analyze test coverage, or apply structured feedback from test-case-review. Produce traceable XLSX output when requested and never invent missing requirements.
---
```

**改为**：
```yaml
---
name: web-test-case
description: >-
  从 PRD、验收标准、功能描述、截图、原型与流程图生成可追溯、可执行的 Web 测试用例并输出 XLSX。当用户要求编写、创建、扩充、修复、导出 Web 功能或 UI 测试用例，分析测试覆盖度，或接收 test-case-review 的结构化修复建议时使用。支持正向、逆向、边界、异常四类用例，自动维护需求追溯矩阵与冒烟测试标记，支持基于知识库的增量模式。关键词：测试用例生成、Web 测试、PRD 解析、覆盖度分析、追溯矩阵、XLSX 导出、增量用例、评审修复、冒烟测试、test case generation。
license: MIT
compatibility: >-
  需要当前环境可用的电子表格能力（如 spreadsheets）用于 XLSX 输出与校验；需要文件读写能力用于知识库 JSON 读写；可选图像查看或多模态分析能力用于图片解析；可选文档（documents）、PDF、演示文稿（presentations）、lark Skill 能力用于对应格式输入。无 Python 或外部脚本依赖。
metadata:
  version: 1.0.0
  author: test-case-workflow
  last_updated: 2026-07-22
  dependencies:
    - shared/shared-rules.md
    - shared/linkage-protocol.md
    - shared/precondition-template.md
    - shared/strikethrough-rules.md
    - references/xlsx-spec.md
    - ../doc-knowledge-base/SKILL.md
---
```

> **回退**：删除 license/compatibility/metadata 三行块，恢复原 description 即可。这三项均为 agentskills.io 可选字段，不影响触发。

#### 4.1.2 章节结构调整

**现有结构**（保持骨架，新增 2 个章节）：
1. 标题 + 简介（保留）
2. 输入与决策原则（保留）
3. 工具选择（保留）
4. 工作流程 0-7 步（保留，步骤 4 和 6 增强）
5. XLSX 输出规范（保留）
6. 接收评审修复（保留）
7. 与 test-case-review 联动（保留）
8. **【新增】端到端示例**（插在"约束"之前）
9. **【新增】常见边界与异常处理**（插在"端到端示例"之后）
10. 约束（保留）

#### 4.1.3 内容增强清单

**A. 步骤 4"设计用例"增强（借鉴 Testify-AI 四类用例分类法）**

在第 120 行（"采用等价类、边界值..."段落）之后，"每条用例必须具备"之前，插入：

```markdown
#### 用例四象限分类（借鉴 Testify-AI 方法论）

每个适用功能点应按以下四类设计用例，比例参考（非强制）：

| 类型 | 定义 | 何时必须生成 | 典型方法 |
|------|------|------------|---------|
| 正向验证 | 验证主要业务规则的正常操作路径 | 每个适用需求至少 1 条 | 场景法、决策表 |
| 逆向校验 | 验证非法输入、错误操作、业务规则拦截 | 涉及输入字段、状态转换时 | 错误推测、边界值 |
| 边界值 | 验证字段/数值范围的临界点 | 涉及数值、长度、数量限制时 | 边界值分析 |
| 异常恢复 | 验证外部依赖失败、中断、超时的恢复 | 涉及外部服务、网络、并发时 | 异常场景法 |

注意：纯展示页面不强制扩展为并发/幂等/异常测试；信息不足时生成"待确认测试点"，不得虚构异常场景。
```

**B. 步骤 6"自检"增强（借鉴 Testify-AI 结构化输出校验）**

在第 159 行（"10. 重复用例已合并..."）之后，插入：

```markdown
**输出结构校验（保证 100% 可解析，借鉴 Testify-AI Pydantic 校验思路）：**

16. XLSX 必填字段（用例编号/所属模块/用例标题/前置条件/测试步骤/预期结果/优先级/用例类型/确认状态/冒烟测试）无空值
17. 测试步骤与预期结果编号数量一致且一一对应（#N 格式）
18. 用例编号全局唯一，无重复
19. 需求 ID 与用例可双向追溯
20. Sheet 2 需求追溯矩阵中本期需求 100% 有覆盖状态标注
```

**C. 新增"端到端示例"章节**（插在第 213 行"与 test-case-review 联动"章节之后、第 219 行"约束"之前）

```markdown
## 端到端示例

### 示例 1：从 PRD 生成全新用例（标准模式）

**输入**：用户提供"V2.1.1 桑基图/碳排因子组件"PRD（含截图），指定项目名"能源管理"

**执行路径**：
1. 步骤 0：读取 knowledge-base/data/能源管理/_meta.json → 不存在 → 标准模式
2. 步骤 1：按章节解析需求清单（输出 REQ_001..REQ_045，含版本标记）
3. 步骤 2：图片分类分析（桑基图布局图、节点配置流程图）
4. 步骤 3：建立适用性矩阵（正向/边界/异常等维度）
5. 步骤 4：按四象限生成用例
6. 步骤 5：设置优先级（P0 主流程、P1 校验、P2 边界）
7. 步骤 6：自检 20 项检查
8. 步骤 6.5：写入 knowledge-base/data/能源管理/（req_桑基图.json 等）
9. 步骤 7：输出 XLSX

**输出样本**：`output/V2.1.1节点列表_桑基图_碳排因子组件_测试用例_20260721.xlsx`
- Sheet 1：~40 条用例
- Sheet 2：需求追溯矩阵（45 条需求，覆盖状态标注）
- Sheet 3：图片清单（若存在图片）
- Sheet 4：用例统计（优先级/类型/冒烟占比）

### 示例 2：接收评审修复（修复模式）

**输入**：评审报告 XLSX + 原始用例 XLSX（结构化修复建议含 confidence 字段）

**输出**：`output/..._测试用例_20260721_修复版.xlsx` + 修复统计（成功 N / 跳过 M / 冲突 K / 待确认 L）

> 参考真实产出物：output/ 下 4 个 xlsx 已验证此闭环有效
```

**D. 新增"常见边界与异常处理"章节**（紧接端到端示例之后）

```markdown
## 常见边界与异常处理

| 异常场景 | 处理方式 | 不得做的事 |
|---------|---------|-----------|
| PRD 文档无法解析（格式损坏/加密） | 停止并告知用户，建议转换格式 | 不得虚构需求继续生成 |
| 图片无法识别或分辨率过低 | 记录原因并标记"待确认"，文本为主继续 | 不得编造图片中的交互规则 |
| 知识库 _meta.json 损坏或 JSON 非法 | 跳过知识库查询，进入标准模式，提示用户 | 不得覆盖损坏文件，保留原文件 |
| 评审修复的 case_id 在用例中不存在 | 记录冲突，跳过该项，继续处理其余项 | 不得静默忽略，必须计入冲突统计 |
| expected_old_value 与实际不符 | 停止该项修改，记录冲突原因 | 不得强行覆盖，防止误改 |
| 分块处理时某模块图片数 > 15 | 对该模块单独分块，输出中间结果 | 不得丢弃区块数据 |
| 删除线格式在纯文本提取中丢失 | 标注"删除线信息可能丢失，建议人工确认版本范围" | 不得默认计入本期需求 |
| 用户未指定项目名 | 步骤 0/6.5 跳过知识库读写，标准模式 | 不得强制要求项目名阻断流程 |
| 输出 XLSX 能力不可用 | 说明限制，改为输出 Markdown 表格 | 不得伪造电子表格能力 |
```

#### 4.1.4 需删除/修改的旧内容

- 无需删除任何内容（向后兼容）
- 仅修改：第 1-4 行 frontmatter 替换

---

### 4.2 doc-knowledge-base（知识库，179 行）

#### 4.2.1 frontmatter 改造（替换第 1-4 行）

**改为**：
```yaml
---
name: doc-knowledge-base
description: >-
  管理多项目需求文档的结构化存储、查询、跨项目关联分析与版本对比，数据以本地 JSON 文件按模块拆分存储。当用户要求查看项目、查询需求、跨项目搜索、对比版本、分析关联，或在 web-test-case 生成用例时自动触发需求持久化时使用。基于摘要索引按需加载模块文件，支持版本归档与活跃度分级，增量模式下复用历史需求作为上下文参考。关键词：知识库、需求存储、版本对比、跨项目关联、JSON、增量模式、上下文感知、knowledge base、requirements storage。
license: MIT
compatibility: >-
  完全依赖当前环境的原生能力（LLM 语义理解 + 文件读写 + Grep 关键词搜索），不需要任何外部模型、向量数据库或脚本。与 web-test-case 联动时共享 knowledge-base/data/ 目录。
metadata:
  version: 1.0.0
  author: test-case-workflow
  last_updated: 2026-07-22
  storage: knowledge-base/data/
  dependencies:
    - ../web-test-case/SKILL.md
---
```

#### 4.2.2 TRAE 残留修复（P0，4 处）

| 行号 | 现有 | 改为 |
|------|------|------|
| 第 8 行 | `完全依赖 TRAE 原生能力。` | `完全依赖当前环境的原生能力。` |
| 第 24 行 | `TRAE 先读摘要再按需加载模块文件` | `当前环境先读摘要再按需加载模块文件` |
| 第 62 行 | `TRAE 用 LLM 能力对两组需求进行语义关联分析` | `当前环境用 LLM 能力对两组需求进行语义关联分析` |
| 第 169 行 | `TRAE 先读摘要再按需加载` | `当前环境先读摘要再按需加载` |

> **回退**：搜索"当前环境"还原为"TRAE"即可（但建议保留统一表述）。

#### 4.2.3 章节结构调整

**现有结构**（保留，新增 3 个章节）：
1. 标题 + 简介（保留，强化"上下文感知"描述）
2. 存储结构（保留）
3. 工作流程 1-5 步（保留）
4. 数据格式（保留）
5. 大文件控制规则（保留）
6. **【新增】与 web-test-case 联动详解**（插在"约束"之前）
7. **【新增】端到端示例**
8. **【新增】常见边界与异常处理**
9. 约束（保留）

#### 4.2.4 内容增强清单

**A. 简介增强"上下文感知"机制描述（借鉴 WHartTest）**

第 8 行修改后，在第 8 行后追加一段：

```markdown
## 上下文感知机制（借鉴 WHartTest 知识库集成方法论）

本 Skill 的核心价值是为 web-test-case 提供"跨会话记忆"，实现上下文感知的用例生成：

1. **摘要优先加载**：当前环境先读 `_meta.json`（< 5KB 摘要），判断项目是否存在、有哪些模块、版本历史，避免全量加载
2. **按需加载模块**：仅加载与新需求相关的 `req_{module}.json`，控制上下文体积
3. **差异对比**：LLM 对比新旧需求，识别新增/变更/废弃，增量模式下仅对新需求生成用例
4. **历史复用标注**：在自检阶段标注可复用的历史用例框架（Few-Shot 参考，借鉴 Testify-AI 自学习思路）
5. **跨项目关联**：读取多个项目的 `_meta.json`，用 LLM 语义分析识别 same/similar/evolution 三类关系

触发链：web-test-case 步骤 0（查询） → web-test-case 步骤 6.5（存储） → 本 Skill 自动执行
```

**B. 新增"与 web-test-case 联动详解"章节**

```markdown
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
```

**C. 新增"端到端示例"章节**

```markdown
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
```

**D. 新增"常见边界与异常处理"章节**

```markdown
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
```

---

### 4.3 test-case-review（评审，174 行）

#### 4.3.1 frontmatter 改造（替换第 1-4 行）

**改为**：
```yaml
---
name: test-case-review
description: >-
  对 Web 测试用例进行独立评审、五维百分制评分、结构化修复建议并输出评审报告 XLSX。当用户要求评审、审计、评估、打分、准备评审会，或接收 web-test-case 生成的用例进行质量审核时使用。支持全量与增量评审、删除线内容检查、批量问题识别、工作量预估，修复建议遵循结构化协议供 web-test-case 自动解析。关键词：测试用例评审、五维评分、修复建议、覆盖度、评审报告、增量评审、删除线检查、test case review、scoring。
license: MIT
compatibility: >-
  需要当前环境可用的电子表格能力（如 spreadsheets）用于读取用例与输出评审报告 XLSX；需要文件读取能力访问测试用例文件与 PRD；可选文档（documents）、lark Skill 能力用于读取源文件。无 Python 或外部脚本依赖。
metadata:
  version: 1.0.0
  author: test-case-workflow
  last_updated: 2026-07-22
  dependencies:
    - shared/shared-rules.md
    - shared/linkage-protocol.md
    - shared/precondition-template.md
    - shared/strikethrough-rules.md
    - references/scoring-rubric.md
    - ../web-test-case/SKILL.md
---
```

#### 4.3.2 章节结构调整

**现有结构**（保留，新增 2 个章节）：
1. 标题 + 简介（保留）
2. 工具选择（保留）
3. 工作流程 1-7 步（保留）
4. 增量评审（保留）
5. **【新增】端到端示例**
6. **【新增】常见边界与异常处理**
7. 约束（保留）

#### 4.3.3 内容增强清单

**A. 新增"端到端示例"章节**（插在第 166 行"约束"之前）

```markdown
## 端到端示例

### 示例 1：全量评审

**输入**：web-test-case 生成的 `V2.1.1..._测试用例_20260721.xlsx`（40 条用例）+ 原始 PRD

**执行**：
1. 读取用例 XLSX，解析 Sheet 1 用例 + Sheet 2 追溯矩阵 + Sheet 3 图片清单
2. 逐条五维评分（逻辑完整性 25 / 预期明确性 20 / 前置条件 15 / 需求覆盖 25 / 边界异常 15）
3. 删除线内容检查（对照追溯矩阵"后续版本"需求）
4. 批量问题识别（重复/模糊断言/前置模板化等 12 类）
5. 输出 4-Sheet 评审报告

**输出样本**：`output/V2.1.1..._评审报告_20260721.xlsx`
- Sheet 1：用例评审明细（40 条 × 12 字段，含修复建议）
- Sheet 2：评审统计（总体结论 + 统计数据 + 工作量预估）
- Sheet 3：批量问题清单
- Sheet 4：需求覆盖度矩阵

### 示例 2：增量评审（修复后复审）

**输入**：修复版用例 + 原始评审报告

**执行**：仅评审变更/新增/受影响用例，输出"旧分→新分→变化原因"对比
**输出**：更新后的总体结论 + 对比表

> 参考真实产出物：output/ 下同时存在"测试用例""评审报告""修复版"3 个 xlsx，验证闭环有效
```

**B. 新增"常见边界与异常处理"章节**

```markdown
## 常见边界与异常处理

| 异常场景 | 处理方式 | 不得做的事 |
|---------|---------|-----------|
| 用例文件无 Sheet 2 追溯矩阵 | 需求覆盖度维度记 0 分并注明"缺追溯矩阵" | 不得虚构需求 ID |
| 用例编号不唯一 | 记为批量问题"编号重复"，影响逻辑完整性评分 | 不得自动重编号 |
| 用例字段缺失（如无优先级） | 对应维度扣分并记修复建议 | 不得跳过该用例 |
| 评审报告能力不可用 | 改为输出 Markdown 表格评审报告 | 不得伪造电子表格能力 |
| 删除线需求被用例覆盖 | 标记"覆盖了非本期需求"，不计入覆盖率分母 | 不得扣需求覆盖度分 |
| 修复建议 confidence 字段缺失 | 标记为 manual_review，交用户确认 | 不得默认 high 自动执行 |
| 用例数为 0 或极少（< 5 条） | 提示用户检查输入，不强行评审 | 不得编造用例 |
| 图文矛盾未在用例中标注 | 记批量问题"图文矛盾未标记" | 不得自行判定正确性 |
| 复审时原评审报告丢失 | 提示用户提供，无法对比则改为全量评审 | 不得编造旧分 |
```

---

## 五、Shared 目录优化方案

### 5.1 设计原则：按需引用（借鉴 Cursor Rules 分层设计）

**问题**：当前 shared/ 的 4 个文件被两个 skill 全量引用，启动时可能加载过多 token。
**方案**：不拆分、不删除任何文件，在每个 shared 文件顶部增加"引用契约"块，并在 SKILL.md 中按场景精确引用章节。

### 5.2 引用契约设计（每个 shared 文件顶部新增）

在每个 shared 文件第 1 行标题之后，插入引用契约块：

**shared-rules.md 顶部新增**（第 2 行后）：
```markdown
> **引用契约**
> - 适用 Skill：web-test-case, test-case-review
> - 章节索引：0 图文优先级 / 1 断言判断 / 2 用例优先级 / 3 版本标注 / 4 适用性矩阵 / 5 前置条件引用 / 6 冒烟测试 / 7 删除线引用
> - 加载策略：按需（SKILL.md 在具体步骤处引用对应章节，而非全量加载）
> - 抽离规则（借鉴 Cursor Rules）：当某规则在 3+ 处重复出现时，抽离到本文件并在 SKILL.md 用相对路径引用
```

**linkage-protocol.md 顶部新增**：
```markdown
> **引用契约**
> - 适用 Skill：web-test-case, test-case-review
> - 章节索引：1 闭环流程 / 2 数据传递接口 / 3 结构化修复协议 / 4 复审对比 / 5 自动化模式
> - 加载策略：按需（生成→评审时引用第 1-2 节；评审→修复时引用第 3 节；复审时引用第 4 节；自动化模式引用第 5 节）
```

**precondition-template.md 顶部新增**：
```markdown
> **引用契约**
> - 适用 Skill：web-test-case（设计用例时）, test-case-review（前置条件完备性评分时）
> - 加载策略：按需（仅在涉及前置条件设计/评审时引用）
```

**strikethrough-rules.md 顶部新增**：
```markdown
> **引用契约**
> - 适用 Skill：web-test-case（需求解析时）, test-case-review（删除线检查时）
> - 加载策略：按需（仅在文档含删除线内容时引用）
```

### 5.3 SKILL.md 引用精确化（现有引用已较好，微调）

现有引用方式（如 `> 详见 [shared-rules.md — 图文优先级判断](../shared/shared-rules.md)`）已符合按需引用，**保持不变**。仅补充：

- web-test-case 步骤 4 引用 precondition-template.md 时，标注"仅 P0/P1 用例必读"
- test-case-review 维度 3 评分引用 precondition-template.md 时，标注"评审前置条件完备性时加载"

### 5.4 不做的事

- 不删除 shared/ 下任何文件（用户约束）
- 不拆分 shared-rules.md 为多个文件（保持引用深度一层）
- 不新增 shared 文件（当前 4 个已覆盖所有共享规则）

---

## 六、跨 Skill 联动增强

### 6.1 三 Skill 数据流图（新增到 linkage-protocol.md 顶部）

```markdown
## 0. 三 Skill 数据流总览

\`\`\`
用户输入 PRD
     │
     ▼
┌─────────────────┐     步骤0: 查询知识库      ┌──────────────────┐
│  web-test-case   │ ──────────────────────▶ │ doc-knowledge-base│
│  生成测试用例     │ ◀────────────────────── │  返回历史需求摘要  │
│  输出: XLSX      │     步骤6.5: 存储需求     └──────────────────┘
└────────┬────────┘ ──────────────────────▶        ▲
         │ XLSX 路径                                  │ 读取历史
         ▼                                           │
┌────────────────────┐                               │
│ test-case-review   │                               │
│ 评审用例质量        │                               │
│ 输出: 评审报告 XLSX│                               │
└────────┬───────────┘                               │
         │ 评审报告路径                                │
         ▼                                           │
┌─────────────────┐                                  │
│  web-test-case  │ ─── 步骤6.5: 存储修复后需求 ────┘
│  接收评审修复    │
│  输出: 修复版XLSX│
└─────────────────┘
         │ 修复版路径
         ▼（用户同意后）
┌────────────────────┐
│ test-case-review   │  复审（增量评审）
│ 输出: 复审报告      │
└────────────────────┘
\`\`\`
```

### 6.2 修复 projects.json 未触发问题（文档层修复，非代码）

**根因**：web-test-case 步骤 6.5 触发条件是"当用户指定了项目名称时"，但 7-21 生成时未指定项目名，导致跳过。

**文档修复**（在 web-test-case 步骤 6.5 增加醒目提示）：

在第 170-172 行（步骤 6.5）的引用块后，追加：

```markdown
**触发检查（重要）**：
- 若用户未指定项目名：步骤 0 和 6.5 跳过，标准模式运行，projects.json 不更新（这是 projects.json 为空的正常原因）
- 若用户指定了项目名：步骤 6.5 必须执行，否则知识库无法积累
- 提示用户：如需启用知识库跨会话记忆，请在生成时明确指定项目名（如"项目名是 XX"）
```

### 6.3 doc-knowledge-base 反向联动完善

已在 4.2.4 B 节"与 web-test-case 联动详解"中补全双向触发描述。

---

## 七、实施清单（按优先级排序）

### P0（必做，影响规范合规与一致性）

| # | 任务 | 文件 | 具体位置 | 影响范围 | 回退方式 |
|---|------|------|---------|---------|---------|
| P0-1 | web-test-case frontmatter 改造 | skills/web-test-case/SKILL.md | 第 1-4 行 | 触发元数据 | 恢复原 4 行 |
| P0-2 | doc-knowledge-base frontmatter 改造 | skills/doc-knowledge-base/SKILL.md | 第 1-4 行 | 触发元数据 | 恢复原 4 行 |
| P0-3 | test-case-review frontmatter 改造 | skills/test-case-review/SKILL.md | 第 1-4 行 | 触发元数据 | 恢复原 4 行 |
| P0-4 | doc-knowledge-base 4 处 TRAE 替换 | skills/doc-knowledge-base/SKILL.md | 第 8/24/62/169 行 | 平台一致性 | 搜索"当前环境"还原 |
| P0-5 | web-test-case 步骤 6.5 触发条件明确化 | skills/web-test-case/SKILL.md | 第 170 行后 | 知识库触发 | 删除追加段 |

### P1（应做，影响可用性与完整性）

| # | 任务 | 文件 | 具体位置 | 影响范围 | 回退方式 |
|---|------|------|---------|---------|---------|
| P1-1 | web-test-case 新增端到端示例 | skills/web-test-case/SKILL.md | 第 213 行后 | 可用性 | 删除章节 |
| P1-2 | web-test-case 新增边界与异常处理 | skills/web-test-case/SKILL.md | 端到端示例后 | 异常路径 | 删除章节 |
| P1-3 | web-test-case 步骤 4 增四象限分类 | skills/web-test-case/SKILL.md | 第 120 行后 | 用例质量 | 删除插入段 |
| P1-4 | web-test-case 步骤 6 增结构校验 | skills/web-test-case/SKILL.md | 第 159 行后 | 输出可解析 | 删除 16-20 项 |
| P1-5 | doc-knowledge-base 新增联动详解 | skills/doc-knowledge-base/SKILL.md | 约束前 | 联动完整性 | 删除章节 |
| P1-6 | doc-knowledge-base 新增端到端示例 | skills/doc-knowledge-base/SKILL.md | 联动详解后 | 可用性 | 删除章节 |
| P1-7 | doc-knowledge-base 新增边界与异常 | skills/doc-knowledge-base/SKILL.md | 端到端示例后 | 异常路径 | 删除章节 |
| P1-8 | doc-knowledge-base 增上下文感知段 | skills/doc-knowledge-base/SKILL.md | 第 8 行后 | 机制清晰 | 删除段落 |
| P1-9 | test-case-review 新增端到端示例 | skills/test-case-review/SKILL.md | 第 166 行前 | 可用性 | 删除章节 |
| P1-10 | test-case-review 新增边界与异常 | skills/test-case-review/SKILL.md | 端到端示例后 | 异常路径 | 删除章节 |
| P1-11 | shared 4 文件增引用契约块 | skills/shared/*.md | 各文件第 2 行后 | 按需加载 | 删除引用契约块 |

### P2（可做，增强触发率与体验）

| # | 任务 | 文件 | 具体位置 | 影响范围 | 回退方式 |
|---|------|------|---------|---------|---------|
| P2-1 | linkage-protocol 增三 Skill 数据流图 | skills/shared/linkage-protocol.md | 顶部 | 联动可视化 | 删除图块 |
| P2-2 | description 关键词增强（中英文） | 3 个 SKILL.md frontmatter | description 行 | 中文触发率 | 恢复原 description |
| P2-3 | SKILL.md 引用精确化标注 | skills/web-test-case/SKILL.md 等 | 引用块 | token 优化 | 删除标注 |
| P2-4 | shared-rules.md 增抽离规则说明 | skills/shared/shared-rules.md | 引用契约后 | 可维护性 | 删除说明 |

---

## 八、验证方法

### 8.1 规范合规验证

| 验证项 | 方法 | 通过标准 |
|--------|------|---------|
| frontmatter YAML 合法性 | 用 YAML 解析器校验 3 个 SKILL.md | 无语法错误 |
| name 匹配父目录 | 检查 name 值与目录名一致 | 3 个均匹配 |
| description ≤1024 字符 | 字符计数 | 均 < 1024 |
| compatibility ≤500 字符 | 字符计数 | 均 < 500 |
| TRAE 残留检查 | grep "TRAE" skills/ | 0 命中 |
| 相对路径引用 | 检查所有 [xxx](路径) | 均为相对路径，深度 ≤1 |
| SKILL.md < 500 行 | wc -l | 均 < 500（预估最长 web-test-case ~290 行） |

### 8.2 端到端工作流冒烟测试（用现有产出物回放）

| 测试场景 | 输入 | 预期输出 | 验证点 |
|---------|------|---------|--------|
| 标准模式生成 | V2.1.1 PRD | 测试用例 XLSX | 与 output/ 现有文件结构一致 |
| 全量评审 | 现有用例 XLSX | 评审报告 XLSX | 4-Sheet 结构完整 |
| 修复模式 | 评审报告 + 原用例 | 修复版 XLSX | 修复统计含成功/跳过/冲突数 |
| 知识库自动存储 | 指定项目名生成 | projects.json 非空 | _meta.json + req_*.json 生成 |

### 8.3 异常路径验证

| 异常场景 | 预期行为 |
|---------|---------|
| 未指定项目名 | 步骤 0/6.5 跳过，标准模式，提示用户 |
| PRD 无法解析 | 停止并告知，不虚构需求 |
| 知识库 JSON 损坏 | 跳过该文件，不影响其他项目 |
| 评审修复 case_id 不匹配 | 记录冲突，继续其余项 |

### 8.4 联动验证

- 生成→评审：web-test-case 输出路径可被 test-case-review 读取
- 评审→修复：评审报告结构化建议可被 web-test-case 解析
- 修复→复审：修复版可被 test-case-review 增量评审
- 知识库读写：web-test-case 步骤 6.5 写入后，步骤 0 可读取

---

## 九、风险与回滚

### 9.1 风险评估

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|---------|
| frontmatter 字段不被当前平台识别 | 中 | 低 | 全部为 agentskills.io 可选字段，平台忽略不影响触发 |
| 新增章节导致 SKILL.md 超 500 行 | 低 | 低 | 预估最长 web-test-case ~290 行，远低于上限 |
| TRAE 替换后某些指令失效 | 低 | 中 | "当前环境"是更通用的表述，能力等价 |
| 端到端示例与实际产出物不符 | 低 | 中 | 示例基于 output/ 真实文件，审核时核对 |
| 知识库自动存储仍未触发 | 中 | 中 | 文档已明确触发条件，需用户生成时指定项目名 |

### 9.2 回滚策略

**整体回滚**：所有改造均为"新增"或"替换 frontmatter"，无删除原有工作流内容。

- **frontmatter 回滚**：3 个 SKILL.md 恢复原 4 行 frontmatter（git diff 可逆）
- **TRAE 回滚**：搜索"当前环境"还原为"TRAE"（4 处）
- **新增章节回滚**：删除"端到端示例""常见边界与异常处理""联动详解""上下文感知"等新增章节
- **shared 引用契约回滚**：删除各文件顶部的引用契约块
- **步骤增强回滚**：删除四象限分类、结构校验 16-20 项、触发条件提示等插入段

**回滚优先级**：P0 改造可独立回滚不影响 P1/P2；P1/P2 新增章节删除不影响 P0。

### 9.3 不变性保证（改造后必须保持）

1. 核心工作流不变：生成（8 步）→ 评审（7 步）→ 修复→ 复审
2. shared/ 4 个文件不删除、不拆分
3. references/ 2 个文件（xlsx-spec.md、scoring-rubric.md）内容不变
4. 不新增 scripts/ 目录
5. 不集成任何开源项目代码
6. output/ 现有 4 个 xlsx 仍可作为有效参考

---

## 附：改造后文件清单与预估行数

| 文件 | 现有行数 | 预估改造后 | 增量 | 是否超 500 |
|------|---------|-----------|------|-----------|
| skills/web-test-case/SKILL.md | 225 | ~290 | +65 | 否 |
| skills/doc-knowledge-base/SKILL.md | 179 | ~260 | +81 | 否 |
| skills/test-case-review/SKILL.md | 174 | ~220 | +46 | 否 |
| skills/shared/shared-rules.md | 192 | ~200 | +8 | 否 |
| skills/shared/linkage-protocol.md | 115 | ~135 | +20 | 否 |
| skills/shared/precondition-template.md | 64 | ~68 | +4 | 否 |
| skills/shared/strikethrough-rules.md | 44 | ~48 | +4 | 否 |
| **合计** | **993** | **~1221** | **+228** | - |

> 所有文件改造后均远低于 500 行上限，符合 agentskills.io 渐进式披露要求。
