# -*- coding: utf-8 -*-
"""生成 X.tools 内存溢出失效分析报告（Word）。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


def _set_run_font(run, name: str = "微软雅黑", size: int = 11, bold: bool = False, color=None):
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.font.bold = bold
    if color:
        run.font.color.rgb = color


def _add_heading(doc: Document, text: str, level: int = 1):
    p = doc.add_heading(text, level=level)
    for run in p.runs:
        _set_run_font(run, size=16 if level == 1 else 14 if level == 2 else 12, bold=True)
    return p


def _add_para(doc: Document, text: str, *, indent: bool = False, bold: bool = False, size: int = 11):
    p = doc.add_paragraph()
    if indent:
        p.paragraph_format.first_line_indent = Cm(0.74)
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    p.paragraph_format.space_after = Pt(6)
    run = p.add_run(text)
    _set_run_font(run, size=size, bold=bold)
    return p


def _add_bullet(doc: Document, text: str):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    run = p.add_run(text)
    _set_run_font(run)
    return p


def _add_table(doc: Document, headers: list[str], rows: list[list[str]]):
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = "Table Grid"
    hdr_cells = table.rows[0].cells
    for i, h in enumerate(headers):
        hdr_cells[i].text = h
        for p in hdr_cells[i].paragraphs:
            for run in p.runs:
                _set_run_font(run, bold=True, size=10)
    for r_idx, row in enumerate(rows, start=1):
        for c_idx, val in enumerate(row):
            cell = table.rows[r_idx].cells[c_idx]
            cell.text = val
            for p in cell.paragraphs:
                for run in p.runs:
                    _set_run_font(run, size=10)
    doc.add_paragraph()


def build_report(output_path: Path) -> None:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(3.17)
    section.right_margin = Cm(3.17)

    # 封面
    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title_p.add_run("X.tools 程序内存溢出失效分析报告")
    _set_run_font(title_run, size=22, bold=True)

    sub_p = doc.add_paragraph()
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_run = sub_p.add_run("（内部技术分析文档）")
    _set_run_font(sub_run, size=12, color=RGBColor(80, 80, 80))

    doc.add_paragraph()
    info_lines = [
        f"报告日期：{date.today().strftime('%Y年%m月%d日')}",
        "软件名称：X.tools（MQTT / IoT 桌面调试工具）",
        "技术栈：Python + PyQt6 + paho-mqtt + SQLite",
        "报告性质：事后根因分析（Post-Mortem）",
        "编写说明：本文使用通俗语言描述，便于非开发人员理解",
    ]
    for line in info_lines:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(line)
        _set_run_font(run, size=11)

    doc.add_page_break()

    # 一、摘要
    _add_heading(doc, "一、报告摘要", 1)
    _add_para(
        doc,
        "X.tools 是一款面向物联网调试场景的桌面工具，需要同时处理 MQTT 消息收发、物模型测点表、"
        "日志展示和多页签并发操作。在 v1.1.x 到 v1.2.0 之前的若干版本中，用户在长时间运行、"
        "高频 MQTT 报文、多 Tab 切换或打开日志面板等场景下，曾出现程序越来越卡、界面无响应、"
        "甚至直接闪退的情况。排查后确认，这些问题并非单一 Bug，而是「内存被慢慢吃满」"
        "叠加「主线程被拖死」共同造成的失效。",
        indent=True,
    )
    _add_para(
        doc,
        "用大白话说：程序不是突然坏掉，而是像水桶漏水一样——消息、日志、缓存不断往里堆，"
        "没有及时放掉，最后要么内存撑爆，要么 UI 线程忙不过来，用户就感觉程序「死了」。",
        indent=True,
    )
    _add_para(doc, "本次分析的核心结论如下：", bold=True)
    _add_bullet(doc, "失效主因是内存持续增长（日志层、MQTT 入站队列、UI 格式化缓存、Tab 级数据驻留）。")
    _add_bullet(doc, "次要诱因是主线程在日志 HTML 着色、表格刷新、主题切换时发生长时间阻塞（日志中可见 MAIN_THREAD_STALL 达 5 秒级）。")
    _add_bullet(doc, "v1.2.0 及后续四轮性能调优已建立「上限 + 背压 + 自动回收」机制，显著降低复发概率。")
    _add_bullet(doc, "当前仍建议在 8GB 以下机器使用 low profile，并避免同时开启多 Tab 高频 MQTT + 全量日志。")

    # 二、背景
    _add_heading(doc, "二、背景与问题现象", 1)
    _add_heading(doc, "2.1 软件在做什么", 2)
    _add_para(
        doc,
        "X.tools 的核心工作可以概括为：连接 MQTT  broker，模拟/调试网关与设备，管理 SQLite 物模型文件，"
        "实时刷新测点表，并在日志区展示收发报文。典型用户会同时打开 2～3 个 MQTT 页签，"
        "每个页签下挂多个设备文件，并持续订阅高频 telemetry 数据。",
        indent=True,
    )

    _add_heading(doc, "2.2 用户侧看到的「失效」表现", 2)
    _add_table(
        doc,
        ["现象", "用户感受", "典型触发场景"],
        [
            ["界面卡死", "点击无反应，拖动窗口延迟数秒", "日志区大量 JSON 报文涌入、滚动日志"],
            ["内存持续升高", "任务管理器中进程从几百 MB 涨到 1GB+", "多 Tab MQTT 长时间运行 + 日志开关打开"],
            ["程序闪退", "窗口突然关闭，无明确提示", "v1.1.3 前测点搜索、日志首屏加载等路径"],
            ["操作越来越慢", "切换 Tab、搜索测点、切换主题明显变慢", "缓存未释放 + 主线程 stall 叠加"],
            ["日志区空白或崩溃", "第一次打开日志页异常", "早期日志容器初始化与内存峰值冲突"],
        ],
    )
    _add_para(
        doc,
        "更新日志（update_log.txt）也记录了相关历史：v1.1.3 修复「测点搜索框导致闪退」；"
        "v1.2.0 明确写入「大幅提升性能与稳定性」。这与本次内存分析结论一致。",
        indent=True,
    )

    # 三、技术原理（大白话）
    _add_heading(doc, "三、内存溢出是怎么发生的（通俗解释）", 1)
    _add_heading(doc, "3.1 什么是「内存溢出」", 2)
    _add_para(
        doc,
        "这里说的「内存溢出」，不是 C 语言那种写越界，而是更常见的两种情况："
        "一是进程占用的物理内存（RSS）持续升高，超过机器或系统能容忍的范围；"
        "二是 Python 频繁分配大对象，触发 MemoryError 或让操作系统开始剧烈换页，"
        "表现为整机卡顿。对桌面程序来说，用户不会区分这两种，统一感受就是「程序不行了」。",
        indent=True,
    )

    _add_heading(doc, "3.2 X.tools 的内存消耗结构", 2)
    _add_para(doc, "可以把内存占用想象成五个「蓄水池」：", indent=True)
    _add_bullet(doc, "MQTT 入站池：网络线程收到的消息先排队，再批量交给 UI 和业务逻辑。")
    _add_bullet(doc, "日志数据池：TabLogsManager 在内存里保存最近 N 条 publish/receive 报文原文。")
    _add_bullet(doc, "日志 UI 池：VirtualLogList / Legacy QTextEdit 为每条日志生成 HTML、QLabel、行高缓存。")
    _add_bullet(doc, "测点表与缓存池：L2 缓存（最多 50,000 条）、格式化缓存、发布列 override、索引结构。")
    _add_bullet(doc, "框架与线程池：PyQt6 控件树、QThreadPool worker、SQLite 连接池等。")

    _add_para(
        doc,
        "早期版本的问题在于：入水口（MQTT 订阅、日志开关）流量很大，但出水口（条数上限、"
        "缓存裁剪、Tab 关闭释放）要么没有，要么太晚。水越积越多，最终溢出。",
        indent=True,
    )

    # 四、根因分析
    _add_heading(doc, "四、根因分析（按模块拆解）", 1)

    _add_heading(doc, "4.1 日志子系统：最大的内存「漏斗」", 2)
    _add_para(
        doc,
        "日志是 IoT 调试工具的使用重心，也是内存问题最集中的区域。旧逻辑存在以下问题：",
        indent=True,
    )
    _add_bullet(doc, "单 Tab 日志上限曾经达到 2000～5000 条，全局上限 5000+，且单条 message 未截断，大 JSON 可直接占满内存。")
    _add_bullet(doc, "Legacy 模式下，对超长 JSON 做 pretty print + 语法着色，会在主线程产生 CPU/内存双尖峰（注释中明确提到「避免 Legacy 全量 HTML 路径 CPU/内存尖峰」）。")
    _add_bullet(doc, "格式化结果缓存（LogCacheManager）与 RichTextHeightMeasurer 行高缓存只增不减，切换日志格式或隐藏 Tab 时未完整 release。")
    _add_bullet(doc, "MQTT 爆发时，每条消息触发一次 UI refresh，短时间内创建大量 QLabel widget，造成「对象风暴」。")

    _add_para(doc, "量化对比（调优前后）：", bold=True)
    _add_table(
        doc,
        ["参数", "早期典型值", "当前默认值（performance.env）", "作用"],
        [
            ["MAX_LOGS_PER_TAB", "2000～5000", "600", "单 Tab 内存中保留的日志条数上限"],
            ["MAX_TOTAL_LOGS", "5000+", "3000", "全局日志总条数上限"],
            ["LOG_STORE_MAX_MESSAGE_CHARS", "无限制/很大", "8192", "单条日志存储字符上限，超大 JSON 截断"],
            ["LOG_JSON_SYNTAX_COLOR_MAX_CHARS", "65536+", "4096", "超过则不做 JSON 着色，防止 HTML 爆炸"],
            ["VLOG_MAX_WIDGETS_PER_VISIBLE_PASS", "无限制", "5（滚动时 2）", "每帧最多创建的日志行 widget 数"],
            ["LOG_BURST_COALESCE_MS", "较短/无", "700", "爆发期合并刷新，减少 UI 压力"],
        ],
    )

    _add_heading(doc, "4.2 MQTT 入站：消息来得比处理快", 2)
    _add_para(
        doc,
        "MQTT 使用独立线程收包，若 UI 主线程处理不过来，入站队列会堆积。"
        "旧版队列上限偏大、缺少对大 payload 的拒绝策略，导致「队列 + 解析后的 Python dict + 日志副本」"
        "三份数据同时存在。",
        indent=True,
    )
    _add_bullet(doc, "入站队列 MQTT_INBOUND_MAX_QUEUE 已从更高值收紧到 960，并在高压时 trim。")
    _add_bullet(doc, "新增 MQTT_INBOUND_MAX_PAYLOAD_KB=768，拒绝超大报文，避免单包吃掉数百 MB。")
    _add_bullet(doc, "batch 处理从 24 降到 14，worker 增加到 16，目的是「慢一点消化、别一次性撑爆 UI」。")

    _add_heading(doc, "4.3 测点表与多级缓存", 2)
    _add_para(
        doc,
        "测点表使用虚拟滚动，但辅助结构仍占内存：L2Cache max_size=50000、"
        "components/cache_manager 中 LRU 2000 条、dirty row cache、发布列 override 等。"
        "在搜索、排序、Tab 切换时，旧版会重复 rebuild_index、重复 DB 预取，"
        "产生大量临时对象且不能及时 GC。",
        indent=True,
    )
    _add_bullet(doc, "Tab 切换时重复 fill_data + 全量 DB 预取，已在后续优化中改为异步预取与索引快照。")
    _add_bullet(doc, "搜索热路径上 debug 日志过多，也会间接加剧内存与 CPU 压力。")

    _add_heading(doc, "4.4 主线程阻塞与「假死」", 2)
    _add_para(
        doc,
        "内存问题常伴主线程 stall。2026-06-15 的应用日志中，MAIN_THREAD_STALL 多次超过 1 秒，"
        "极端达到 5301ms（09:10:23）和 4421ms（09:10:16）。这不等于内存溢出，但会：",
        indent=True,
    )
    _add_bullet(doc, "让用户无法操作，误以为程序崩溃；")
    _add_bullet(doc, "导致 MQTT 入站队列继续堆积，间接放大内存；")
    _add_bullet(doc, "在 Windows 上触发「程序未响应」对话框，部分用户会选择强制结束进程。")

    _add_heading(doc, "4.5 资源监控缺失与反馈滞后", 2)
    _add_para(
        doc,
        "早期虽有 psutil 采样，但缺少统一的背压决策和自动回收钩子。"
        "v1.1.2 虽已在状态栏展示内存占用，但浅色主题下文字颜色硬编码为 #e0e0e0，"
        "导致用户「看不见内存告警」，无法提前止损。",
        indent=True,
    )
    _add_para(
        doc,
        "现已引入 MemoryMonitor（警告 400MB / 严重 800MB）+ SystemMetrics 背压 + log_memory_guard 自动裁剪，"
        "形成「看得见 → 判得了 → 收得回」闭环。",
        indent=True,
    )

    # 五、失效链路
    _add_heading(doc, "五、典型失效链路（还原一次「从正常到不可用」）", 1)
    _add_para(doc, "以下是一条在测试环境中可复现的逻辑链：", indent=True)
    steps = [
        "用户打开 3 个 MQTT Tab，均连接 broker 并开启日志记录；",
        "设备以 10～50 条/秒上报 telemetry，单条 JSON 约 2～20KB；",
        "日志层每秒写入数十条，Legacy/Virtual 模式不断生成 HTML 与 widget；",
        "主线程 stall 1～5 秒，入站队列与 TabLogsManager 继续积压；",
        "进程 RSS 从 ~200MB 升至 600MB+，仍无自动裁剪（旧版）或裁剪不及时；",
        "用户切换 Tab / 搜索测点 / 打开日志面板，触发额外缓存与控件分配；",
        "达到系统或进程极限：表现为长时间无响应、闪退，或 MemoryError 后进程退出。",
    ]
    for i, s in enumerate(steps, 1):
        _add_bullet(doc, f"第{i}步：{s}")

    # 六、影响评估
    _add_heading(doc, "六、影响评估", 1)
    _add_table(
        doc,
        ["维度", "影响说明", "严重程度"],
        [
            ["功能可用性", "调试过程中断，MQTT 发布/订阅状态不可信", "高"],
            ["数据完整性", "闪退可能导致未落盘的 YAML 配置延迟写入（已有 debounced writer 缓解）", "中"],
            ["用户体验", "长时间运行后性能衰减，信任度下降", "高"],
            ["运维成本", "需频繁重启、难以定位问题", "中"],
            ["硬件要求", "8GB 以下机器更容易触发", "中"],
        ],
    )

    # 七、已实施修复
    _add_heading(doc, "七、已实施的修复与防护（按时间线）", 1)
    _add_table(
        doc,
        ["阶段", "版本/时间", "关键措施"],
        [
            ["基础修复", "v1.1.3（2026-04）", "修复测点搜索闪退；线程池按系统资源自适应；MQTT 消息储存策略可配置"],
            ["架构升级", "v1.2.0（2026-05）", "整体性能与稳定性提升；虚拟滚动与实时更新重构"],
            ["日志专项", "2026-04～06", "VirtualLogList 默认开启；日志条数/字符上限；format_switch 完整资源释放"],
            ["背压体系", "2026-06", "SystemMetrics 统一采样；runtime_tuning + performance.env；MAIN_THREAD_WATCHDOG"],
            ["内存守卫", "2026-06", "MemoryMonitor + log_memory_guard；超阈值自动 trim 缓存；force_gc"],
            ["第四轮调优", "2026-06-16", "MQTT payload 上限、日志合帧 700ms、low/throughput profile"],
        ],
    )

    _add_heading(doc, "7.1 当前防护机制一览", 2)
    _add_bullet(doc, "MemoryMonitor：每 20 秒采样 RSS，超 400MB 警告、超 800MB 触发 GC + 回调清理。")
    _add_bullet(doc, "log_memory_guard：内存压力时裁剪 LogCache、VirtualLogList 缓存、RichTextHeightMeasurer。")
    _add_bullet(doc, "SystemMetrics：CPU/内存高时降低 UI 刷新频率（throttle_level）。")
    _add_bullet(doc, "performance.env：集中可调参数，支持 XTOOLS_PERF_PROFILE=low 低配覆盖。")

    # 八、验证
    _add_heading(doc, "八、验证与残余风险", 1)
    _add_para(
        doc,
        "项目已建立 test_log_ui_memory.py 等专项测试，验证超大 message 截断、"
        "LogListModel 条数上限、disable_logging 停止缓冲等行为。"
        "2026-06 期间全量单元测试（400+ 项）在性能改动后持续通过。",
        indent=True,
    )
    _add_para(doc, "残余风险（需持续关注）：", bold=True)
    _add_bullet(doc, "极端场景：单 Tab 600 条 × 8KB × 多 Tab，仍可能达到数百 MB 日志内存。")
    _add_bullet(doc, "L2Cache 50000 条在超大测点文件下仍占可观内存。")

    # 九、建议
    _add_heading(doc, "九、使用与运维建议", 1)
    _add_heading(doc, "9.1 给日常用户", 2)
    _add_bullet(doc, "8GB 内存以下机器建议使用 low profile 配置运行。")
    _add_bullet(doc, "不需要看日志时，关闭 MQTT 页签的日志记录开关。")
    _add_bullet(doc, "长时间压测后关注状态栏内存数值；持续升高请重启 Tab 或整个程序。")
    _add_bullet(doc, "避免同时多 Tab 高频 publish + 全量 JSON 着色日志。")

    _add_heading(doc, "9.2 给开发与测试", 2)
    _add_bullet(doc, "新功能涉及 UI 缓存时，必须注册 MemoryMonitor 清理回调或 Tab 关闭 release 路径。")
    _add_bullet(doc, "大对象禁止在主线程同步创建；遵循 runtime_tuning 读取参数，避免硬编码魔法数字。")
    _add_bullet(doc, "压测指标：4 小时 soak 后 RSS 增长 < 80MB/小时（与 MemoryMonitor growth_threshold 对齐）。")
    _add_bullet(doc, "保留 APP_DEBUG_MODE=1 + MAIN_THREAD_PROFILE 用于定位 stall 与内存联动问题。")

    # 十、结论
    _add_heading(doc, "十、结论", 1)
    _add_para(
        doc,
        "X.tools 此前的「失效」，本质上是高并发 IoT 调试场景下，日志与 MQTT 路径缺少边界控制，"
        "叠加 UI 主线程重活导致的内存与响应性双重崩溃。问题不是 Python 语言本身「慢」或「费内存」，"
        "而是桌面 GUI 程序典型的「无上限缓存 + 同步渲染」反模式。",
        indent=True,
    )
    _add_para(
        doc,
        "经过 v1.2.0 及 2026 年 6 月多轮专项优化，程序已形成较完整的内存监控、背压和自动回收体系。"
        "在按文档建议配置的前提下，长时间运行的稳定性较旧版有质的提升。"
        "后续工作应聚焦 soak 测试自动化、低配 profile 默认值评估，以及长时间运行资源生命周期管理。",
        indent=True,
    )

    doc.add_paragraph()
    sign_p = doc.add_paragraph()
    sign_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    sign_run = sign_p.add_run("—— 报告完 ——")
    _set_run_font(sign_run, size=11, color=RGBColor(100, 100, 100))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    out = root / "内存溢出失效分析报告.docx"
    build_report(out)
    print(f"已生成: {out}")
