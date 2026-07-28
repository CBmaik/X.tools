# 前端页面性能测试工具 (frontend-perf-tester)

基于 **Playwright + Lighthouse + web-vitals** 的一键式前端页面性能测试工具，采集并评估 **Core Web Vitals**（2025-2026 行业最新标准，INP 已取代 FID），生成图表丰富的可视化 HTML 报告。

## 特性

- ✅ **Core Web Vitals 全指标**：LCP / INP / CLS / FCP / TTFB / TBT / SI
- ✅ **单浏览器架构**：Playwright 与 Lighthouse 共享同一浏览器实例（优先系统 Google Chrome，可回退 Playwright Chromium）；两套采集基于同一套网络预设分别通过 CDP 应用真实节流，网络条件一致（Lighthouse 使用 `throttlingMethod: 'devtools'` 而非模拟）
- ✅ **多网络模拟**：none / wifi / 4g / 3g（通过 CDP `Network.emulateNetworkConditions`）
- ✅ **多次取均值**：LCP/INP/CLS/FCP/TTFB 跨多次运行取均值以降噪；TBT/SI 取自单次 Lighthouse 审计
- ✅ **CDP 深度指标**：DOM 节点数、布局/样式重算、脚本耗时、JS 堆内存等
- ✅ **性能 Trace**：落盘 `*.trace.json`，可拖入 Chrome DevTools Performance 面板分析
- ✅ **图表丰富报告**：Chart.js 评分环 / 雷达图 / 柱状图，且离线自包含（无需联网）
- ✅ **CI 友好**：未达标退出码 1，`--ignore-thresholds` 可覆盖
- ✅ **高度可自定义**：URL、次数、网络、设备、阈值均可配置

## 环境要求

- Node.js >= 22.19（Lighthouse v13 要求）

## 安装

```bash
npm install
```

安装时会自动执行 `playwright install chromium` 下载备用 Chromium。若本机已安装 **Google Chrome**，默认（`browserChannel: auto`）会优先用系统 Chrome 启动；未安装时自动回退。不会挂载你的日常 Chrome 用户配置目录（使用干净临时 profile）。

## 快速开始

```bash
# 使用配置文件默认设置
npm test

# 测试指定页面
npm test -- --url https://your-site.com --open

# 多网络条件、多次取样
npm test -- --url https://your-site.com --network 4g,3g --runs 3 --open

# 桌面端测试
npm test -- --url https://your-site.com --form-factor desktop --open
```

## 命令行参数

| 参数 | 说明 | 默认 |
|------|------|------|
| `-u, --url <url>` | 目标 URL（可重复或逗号分隔） | 配置文件 |
| `-c, --config <path>` | 配置文件路径 | `config/perf-config.json` |
| `--auth-config <path>` | 鉴权配置文件路径（需登录的页面用） | `config/auth.json`（若存在） |
| `-r, --runs <n>` | 每个网络条件下的测试次数（取均值） | 3 |
| `-n, --network <preset>` | 网络条件 `none\|wifi\|4g\|3g`（可重复/逗号分隔） | 4g |
| `-f, --form-factor <type>` | 设备类型 `mobile\|desktop` | mobile |
| `-o, --out-dir <dir>` | 报告输出目录 | reports |
| `--open` | 完成后自动打开 HTML 报告 | 否 |
| `--no-lighthouse` | 关闭 Lighthouse 审计 | — |
| `--no-trace` | 关闭 CDP Trace 采集 | — |
| `--headed` | 有界面模式运行浏览器 | 无头 |
| `--browser <channel>` | 浏览器引擎 `auto\|chrome\|chromium`（auto 优先系统 Chrome） | auto |
| `--ignore-thresholds` | 未达标也返回退出码 0（CI 用） | 否 |

## 配置文件 `config/perf-config.json`

```json
{
  "urls": ["https://www.codebuddy.cn/work/"],
  "runs": 3,
  "networkConditions": ["4g"],
  "formFactor": "mobile",
  "lighthouse": true,
  "trace": true,
  "openReport": false,
  "browserChannel": "auto",
  "outputDir": "reports"
}
```

`browserChannel`：`auto`（默认，优先系统 Chrome，失败回退 Playwright Chromium）/ `chrome`（强制系统 Chrome）/ `chromium`（强制自带 Chromium）。不使用用户日常 Chrome 配置目录。

命令行参数优先级高于配置文件。

## Core Web Vitals 阈值标准

| 指标 | 良好 | 需改进 | 较差 |
|------|------|--------|------|
| **LCP** 最大内容绘制 | ≤ 2.5s | 2.5–4.0s | > 4.0s |
| **INP** 交互到下次绘制 | ≤ 200ms | 200–500ms | > 500ms |
| **CLS** 累积布局偏移 | ≤ 0.1 | 0.1–0.25 | > 0.25 |
| **TTFB** 首字节时间 | ≤ 200ms | 200–500ms | > 500ms |
| **FCP** 首次内容绘制 | ≤ 1.8s | 1.8–3.0s | > 3.0s |
| **TBT** 总阻塞时间 | ≤ 200ms | 200–600ms | > 600ms |
| **SI** 速度指数 | ≤ 3.4s | 3.4–5.8s | > 5.8s |

> 整体达标判定：所有 **核心指标 (LCP / INP / CLS)** 均不为「较差」即视为通过。
> 阈值集中定义在 `src/thresholds.js`，可按需修改。

## 输出

每次运行在 `reports/` 目录生成：

- `report_<时间戳>.html` — 图表丰富的可视化报告（可双击打开，离线可用）
- `report_<时间戳>.json` — 结构化聚合数据
- `<url>_<network>_<时间戳>.lighthouse.html` / `.json` — Lighthouse 原生报告
- `<url>_<network>_<时间戳>.trace.json` — 性能 Trace（可拖入 DevTools）

## 鉴权页面测试

待测页面需要登录才能访问时，工具先完成一次鉴权 warmup，把登录态（cookie + localStorage）序列化到 state 文件；每次测量 run 新建 context 时还原登录态，HTTP 缓存仍保持冷加载。Lighthouse 那条线会自动从 state 里提取 cookie 拼成 `Cookie` 头注入。

手动登录成功后会先用短等待预热一次目标 URL（校验登录态），再进入冷缓存测量（每 run 新建 context + 再 goto）。因此登录后可见「进页两次」是预期行为，不是重复提交。

### 三种模式

| mode | 适用场景 | 说明 |
|------|----------|------|
| `manual` | **滑块 / CAPTCHA / 2FA** | 强制有头打开登录页，你人工完成登录；等到 `successSelector` / `successUrl` 后保存 state |
| `scripted` | 无验证码的账号密码表单 | 自动填表点击登录（凭据走环境变量） |
| `storageState` | 已有登录态文件 | 跳过登录，直接复用上次保存的 state（适合「登录一次、多次测」） |

### 手动登录（含滑块）— 推荐 CAPTCHA 站点

```bash
cp config/auth.example.json config/auth.json
# 编辑为 mode: "manual"，填 loginUrl + successSelector（或 successUrl）
# 目标 URL 填登录后的业务页，不是登录页本身

npm test -- --url https://your-site.com/dashboard --auth-config config/auth.json
# 弹出有头浏览器 → 人工填账号、拖滑块、点登录 → 检测到成功后自动开始测量
```

HTTP API 同样支持在 `POST /v1/audits` body 里传 `auth` 对象（见下方 API 说明）。默认 `authAuto: true`：无显式 auth 时会先探测是否需登录。

### 脚本化登录（无验证码）

```bash
cp config/auth.example.json config/auth.json
# mode: "scripted"，填 loginUrl / userSelector / passSelector / submitSelector / successSelector

export PERF_LOGIN_USER='your-username'
export PERF_LOGIN_PASS='your-password'

npm test -- --url https://your-site.com/dashboard --auth-config config/auth.json
```

### `config/auth.json` 字段

| 字段 | 必填 | 说明 |
|------|------|------|
| `mode` | 是 | `manual` / `scripted` / `storageState` |
| `loginUrl` | manual/scripted | 登录页 URL |
| `successSelector` | 与 successUrl 二选一 | 登录成功后出现的元素（推荐） |
| `successUrl` | 与 successSelector 二选一 | 登录成功后落地 URL（支持 glob，如 `"**/dashboard"`） |
| `timeoutMs` | 否 | manual 等待超时，默认 600000（10 分钟） |
| `userSelector` / `passSelector` / `submitSelector` | scripted | 表单选择器 |
| `userEnv` / `passEnv` | 否 | 凭据环境变量名（默认 `PERF_LOGIN_USER` / `PERF_LOGIN_PASS`） |
| `stateFile` | storageState | 已保存的 Playwright storageState 路径 |
| `keepState` | 否 | 是否保留 state 文件（manual/scripted 默认 `false`；storageState 默认保留源文件） |

### 安全注意事项

- 凭据走环境变量（`PERF_LOGIN_USER` / `PERF_LOGIN_PASS`），绝不进 CLI 参数或配置文件（会进 git）。`.gitignore` 已排除 `config/auth.json`、`auth-state.json`、`.auth-state.json`、`.auth/`
- 稳定登录态默认落在 `.auth/user.json`（`keepState: true`）；不要提交到 git
- 报告的 JSON `meta.config` 只记录 `auth: true/false` 布尔值，不泄露选择器与凭据

### 限制与边界

- **鉴权类型**：Cookie 注入仅对 **cookie 型鉴权** 有效。若站点把 JWT 存 `localStorage`，Playwright 测量线正常（storageState 还原 localStorage），但 Lighthouse 无法注入 localStorage，建议加 `--no-lighthouse` 只跑 web-vitals + CDP 指标
- **不自动过滑块**：不对接打码平台；带人机验证的站点请用 `manual`
- **多域名**：当前一份 auth 配置对应一个登录域，测多个跨域站点需分别配置
- **CSRF token**：scripted 模式下若服务端校验 CSRF，需在 `auth.js` 里按站点扩展
- **session 过期**：run 次数多或测得慢时，后面 run 可能因 session 过期撞回登录页；建议合理设置 `runs`，或重新执行一次 manual 登录

## API 服务化

工具内置一个零新增依赖的 HTTP 服务层，便于把性能测试能力嵌入其他前端工具或后台面板：提交 URL → 轮询拿进度 → 拉取 HTML 报告（可直接 iframe 嵌入）。

### 启动服务

```bash
# 默认端口 3000
npm run server

# 自定义端口
PORT=8080 npm run server
```

### 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET`  | `/health` | `{ ok, features: { auth, build: 5 }, activeJob, queued }` |
| `GET`  | `/v1/audits` | 列出最近 20 个任务 |
| `POST` | `/v1/audits` | 提交测试任务，返回 `202 + jobId` |
| `GET`  | `/v1/audits/:id` | 查询任务状态、`events`（含单调 `seq`）、结果 |
| `GET`  | `/v1/audits/:id/report` | 获取 HTML 报告 |
| `GET`  | `/v1/audits/:id/files/:name` | 下载产物 |

### 请求体（POST /v1/audits）

```json
{
  "urls": ["https://example.com/dashboard"],
  "runs": 1,
  "network": "4g",
  "formFactor": "desktop",
  "lighthouse": true,
  "trace": true,
  "headless": true,
  "browserChannel": "auto",
  "authAuto": true,
  "ignoreThresholds": false,
  "auth": {
    "mode": "manual",
    "loginUrl": "https://example.com/login",
    "successSelector": ".user-avatar",
    "keepState": true,
    "timeoutMs": 600000
  }
}
```

字段说明：`urls`（或 `url`）必填；`network` / `formFactor` 走白名单；`runs` 上限 10；`browserChannel` 可选 `auto` / `chrome` / `chromium`；服务化模式下 `openReport` 强制为 `false`。HTTP 任务**不会**静默读取 `config/auth.json`。

鉴权（可选）：
- 传 `auth` 对象：`mode` 为 `manual` / `storageState` / `scripted`
- 或不传 `auth` 且 `authAuto: true`（默认）：单次 headless 会话内完成复用校验 + 无态探测；需登录则弹 headed，测完可切回无头测量（`launchBrowser` 上界：无登录/复用成功 ≤2，需登录 ≤3）
- **不得**在 body 中传明文账号密码
- 关键事件：`auth.waiting` / `auth.ready` / `auth.reused` / `auth.invalid` / `measure.lighthouse_skipped` / `job.done`（均带 `seq`）

### 提交 + 轮询示例

```bash
# 1. 提交任务
curl -X POST http://localhost:3000/v1/audits \
  -H 'content-type: application/json' \
  -d '{"urls":["https://example.com"],"runs":1,"network":"4g","formFactor":"desktop"}'
# => {"jobId":"0e6be173d6c1","status":"queued","queuePosition":1,...}

# 2. 轮询状态（events 保留最近 50 条，用 seq 增量读取）
curl http://localhost:3000/v1/audits/0e6be173d6c1
# => {"id":"...","status":"done","events":[{"seq":1,"type":"job.start",...}],"result":{...}}

# 3. 拉取 HTML 报告
curl http://localhost:3000/v1/audits/0e6be173d6c1/report
```

### 设计说明与边界

- 单并发执行：一次只跑一个任务，其余排队。
- 任务级输出：`reports/<jobId>/`。
- 安全校验：URL 必须 `http(s)`、`runs` 上限、白名单、文件路径防穿越。
- 任务保留 2 小时；进度事件最多 50 条（客户端按 `seq` 增量消费）。
- 登录探测使用独立 headless 浏览器，避免有头测量窗口闪登录页。

## 项目结构

```
├── bin/perf-test.js / perf-server.js
├── src/
│   ├── audit.js                 # 编排
│   ├── browser.js / config.js
│   ├── auth/                    # probe / manual / storage
│   ├── measure/                 # vitals / lighthouse / trace / thresholds
│   ├── report/                  # reporter + template
│   └── http/server.js           # /v1 API
├── test/                        # 单元测试
├── config/                      # perf-config + auth*.example.json
└── .auth/user.json              # 稳定登录态（gitignore）
```

## 单元测试

```bash
npm run test:unit
```

## 技术栈版本

| 包 | 版本 |
|----|------|
| lighthouse | ^13.4.0 |
| playwright | ^1.61.1 |
| web-vitals | ^5.3.0 |
| chart.js | ^4.4.7 |
| commander | ^13.0.0 |

## 作为 X.tools 外挂分发

页面性能模块**不打进**主程序 EXE。发布时用仓库脚本打独立压缩包：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_perf_addon.ps1
```

产物：`pack/dist/pagePerformance-addon.zip`（与主程序 EXE 同目录）。用户解压到 `X.tools.exe` 同级目录下的 `addons/`。

主程序侧栏「页面性能」会探测该目录并用子进程启动 `perf-server`（`PORT` 默认 17890）。

运行期数据（报告、登录态）写入应用根目录：`data/pagePerformance/`（`reports/`、`.auth/`），不写进外挂源码目录。

开发联调：仓库内 `pagePerformance/` 存在且本机有 `node` 时，主程序也会识别为 `source=dev`。

## License

MIT
