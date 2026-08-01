# 知识库联动契约（web-test-case ↔ doc-knowledge-base）

> 短契约：打断 skill 循环依赖打包。完整存储/查询流程见 `doc-knowledge-base`；用例工作流见 `web-test-case`。

## 共享路径

```
knowledge-base/data/
├── projects.json
└── {project_name}/
    ├── _meta.json
    ├── req_{module}.json
    ├── history/
    └── archive/
```

## 触发点

| 方向 | 时机 | 条件 | 动作 |
|------|------|------|------|
| web-test-case → KB | 步骤 0（前置） | 用户指定了项目名 | 读 `_meta.json`；有历史则增量模式 |
| web-test-case → KB | 步骤 6.5（后置） | 用例输出完成且指定了项目名 | 按模块写 `req_*.json`，更新 `_meta.json` / `projects.json` |
| KB → web-test-case | 用户查询命中历史 | 可选建议 | 提示增量模式生成用例 |

未指定项目名：步骤 0 / 6.5 跳过，不更新 `projects.json`。

## 宿主工具

`write_file` / `read_file` / `list_files`（知识库 JSON）；用例表仍用 `write_workbook`。
