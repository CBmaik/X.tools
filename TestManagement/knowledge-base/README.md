# 多项目需求知识库

## 说明

本目录存储多项目需求文档的结构化数据，由 `doc-knowledge-base` Skill 自动维护。

## 目录结构

```
knowledge-base/data/
├── projects.json                    全局项目索引
└── {project_name}/                  每个项目一个目录
    ├── _meta.json                  项目元信息（摘要）
    ├── req_{module}.json           按模块拆分的需求
    ├── test_cases.json             测试用例产出索引
    ├── history/{date}/             近期版本（最近3个）
    └── archive/                    更早版本
```

## 使用方式

所有操作通过自然语言触发（`doc-knowledge-base` Skill）：

- **自动存储**：生成测试用例时指定项目名，需求自动存入知识库
- **查看项目**：说"知识库中有哪些项目"
- **查询需求**：说"查询XX项目的需求清单"
- **搜索**：说"搜索关于XX的需求"
- **版本对比**：说"对比XX项目v1和v2的差异"
- **跨项目分析**：说"比较XX和YY项目的关联需求"
