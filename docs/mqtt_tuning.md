# MQTT 速率与连接调优

用于缓解 Broker `rc=7`（报文过大 / 速率限制 / keepalive 超时）及发布队列积压。所有变量通过进程环境变量设置，重启应用后生效。也可写入 [`config/performance.env`](../config/performance.env)，或用 profile：

```bat
set XTOOLS_PERF_PROFILE=throughput
```

## 架构结论：不迁 asyncio

发送路径是 **Paho 同步客户端 + 每 Tab 专用 `MqttPublishQueue` 线程串行 wire**，不是 Python `asyncio`。

| 层 | 实现 | 说明 |
|----|------|------|
| 调度 | Qt `QTimer` / `MqttPublishScheduler` | GUI 线程 |
| 组装 | `ThreadPoolExecutor`（`MQTT-OutBuild-*`） | 可并行 |
| Wire | 每 Tab 单线程 + `queue.Queue` | Paho `publish` 非线程安全，必须串行 |
| 网络 | Paho `loop_start()` | 库内网络线程 |

**不要**为「发送更快」改成协程 / `aiomqtt` / `gmqtt`：

- 单 TCP 连接上 flush 仍是串行，协程无法并行抬高 wire。
- 默认 `MQTT_WIRE_PUBLISH_GAP_MS` 才是吞吐上限；`await sleep` 与 `time.sleep` 等价。
- 组装是 CPU/读盘，协程无优势，仍要线程池。
- PyQt6 主循环与 asyncio 混用成本高，与吞吐目标不对齐。

有效吞吐应靠：**更少 wire 条数（max_devs / merge）+ 合适 gap + 更快组装 + 背压**，保持现有串行队列。

## 压测基线（2026-07-16）

```bat
python scripts/benchmark_mqtt_publish.py --devices 50 100 200 --gap-sweep 20 10 5 0 --max-devs 1 --json-out benchmarks/mqtt_publish_baseline_devs1.json
python scripts/benchmark_mqtt_publish.py --devices 50 100 200 --gap-sweep 20 10 5 --max-devs 4 --json-out benchmarks/mqtt_publish_baseline_devs4.json
```

| 场景 | wire 条数 | drain（约） | 结论 |
|------|-----------|-------------|------|
| 100 设备，gap=20，max_devs=1 | 100 | ~2.0s | 受 gap 限制 ≈50 msg/s |
| 100 设备，gap=20，max_devs=4 | 25 | ~0.5s | **同 gap 下设备吞吐约 4×** |
| 50 设备，gap=5 vs gap=0 | 50 | ~0.27s 相近 | gap≤5 后接近调度/写包地板，再降收益小 |

瓶颈优先看：`queue_depth` / `async_rejected` 高 → wire 跟不上；depth 低但周期发不完 → 条数太多或 gap 过大；Broker `rc=7` → 勿盲目提速，走 conservative 档。

## 连接

| 变量 | 默认 | 说明 |
|------|------|------|
| `MQTT_KEEPALIVE_SEC` | `120` | Paho `connect_async` keepalive（秒）。原固定 60s；高吞吐长会话可适当增大。 |

## Wire 发送速率

| 变量 | 默认（平衡档） | 说明 |
|------|----------------|------|
| `MQTT_WIRE_PUBLISH_GAP_MS` | `20` | 相邻 wire 发布最小间隔（毫秒）。增大可降低 Broker 侧 burst。 |
| `MQTT_WIRE_PUBLISH_GAP_MIN_MS` | `5` | 队列层 gap 下限；与上一项取较大值。 |
| `MQTT_PUBLISH_MAX_DEVS_PER_MESSAGE` | `2` | 每条 MQTT 消息设备数；`throughput` profile 为 `4`。Broker fault 强制回退 `1`。 |
| `MQTT_PUBLISH_MERGE` | `false` | 出站 merge；`throughput` profile 为 `true`。保守档 / 故障冷却期内强制关闭。 |
| `MQTT_CONSERVATIVE_MIN_POINT_BATCH` | `8` | Broker 故障后 conservative 档的最小测点组包。 |

## 队列与背压

| 变量 | 默认 | 说明 |
|------|------|------|
| `MQTT_PUBLISH_QUEUE_MAX` | `256`（平衡 env 常为 `512`） | 每 Tab publish 队列深度上限。 |
| `MQTT_PUBLISH_SKIP_ON_BACKLOG` | `true` | 队列 depth+pending ≥80% 时跳过周期发布 / defer 批量出站；组装中也会停止新 submit。 |
| `MQTT_PUBLISH_INFLIGHT` | `20` | 并发 wire 在途上限。 |
| `MQTT_PUBLISH_MAX_QUEUED` | `1000` | 异步入队总上限。 |

## 出站构建

| 变量 | 默认 | 说明 |
|------|------|------|
| `MQTT_OUTBOUND_MAX_PAYLOAD_KB` | `768` | 单条 payload 安全上限（KiB）；`0` 关闭。 |
| `MQTT_OUTBOUND_BUILD_PARALLEL` | `8` | 单轮 assemble 最大并行数。 |
| `MQTT_BUILD_PARALLEL_ADAPTIVE` | `true` | 队列积压时自动缩小并行度。 |
| `MQTT_BATCH_WIRE_ASYNC` | `true` | 分批 wire 异步入队。 |
| `MQTT_DEFER_POST_WIRE_ON_ASYNC` | `true` | 异步入队时 DB/计数延迟到 wire 成功。 |

## Profile 建议

| Profile | 适用 | 要点 |
|---------|------|------|
| （默认 `performance.env`） | 日常 | gap=20，max_devs=2，merge 关 |
| `throughput` | 高设备数、Broker 已验证 | gap=5，max_devs=4，merge 开，WAIT_FOR_ACK=0 |
| `low` | 低配机 | 更小队列/线程 |

Broker 出现 `rc=7` 时 `on_broker_fault` 会进入 conservative：max_devs=1、更大 gap、关闭 merge，无需手改。

## 运维：多日断线分布

收集 `logs/app_YYYYMMDD.log` 及轮转备份（`.1` 等），运行：

```bash
python scripts/analyze_mqtt_disconnect_times.py logs/
```

输出各日 `Broker 异常断线` / `MQTT Unexpected Disconnect` 时刻分布，便于对照 Broker 限流配置与测试启动时间。
