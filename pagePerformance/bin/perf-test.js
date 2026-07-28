#!/usr/bin/env node
'use strict';

const path = require('path');
const { program } = require('commander');
const { runAudit } = require('../src/audit');

const PROJECT_ROOT = path.resolve(__dirname, '..');

function collect(value, previous) {
  const parts = String(value)
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
  return (previous || []).concat(parts);
}

program
  .name('perf-test')
  .description('前端页面性能测试工具 (Playwright + Lighthouse + Core Web Vitals)')
  .version('2.0.0')
  .option('-u, --url <url>', '目标 URL（可重复或逗号分隔）', collect, undefined)
  .option('-c, --config <path>', '配置文件路径（默认 config/perf-config.json）')
  .option('--auth-config <path>', '鉴权配置文件路径（默认 config/auth.json 若存在）')
  .option('-r, --runs <n>', '每个网络条件下的测试次数（取均值）', (v) => parseInt(v, 10))
  .option('-n, --network <preset>', '网络条件 none|wifi|4g|3g', collect, undefined)
  .option('-f, --form-factor <type>', '设备类型 mobile|desktop')
  .option('-o, --out-dir <dir>', '报告输出目录')
  .option('--open', '测试完成后自动打开 HTML 报告')
  .option('--no-lighthouse', '关闭 Lighthouse 审计')
  .option('--no-trace', '关闭 CDP Trace 采集')
  .option('--no-auth-auto', '关闭智能登录探测')
  .option('--headed', '以有界面模式运行浏览器')
  .option('--browser <channel>', '浏览器引擎 auto|chrome|chromium')
  .option('--ignore-thresholds', '即使未达标也返回退出码 0');

program.parse(process.argv);
const opts = program.opts();

const cliConfig = {};
if (opts.url) cliConfig.urls = opts.url;
if (opts.config) cliConfig.config = opts.config;
if (opts.authConfig) cliConfig.authConfig = opts.authConfig;
if (opts.runs != null && !Number.isNaN(opts.runs)) cliConfig.runs = opts.runs;
if (opts.network) cliConfig.networkConditions = opts.network;
if (opts.formFactor) cliConfig.formFactor = opts.formFactor;
if (opts.outDir) cliConfig.outputDir = opts.outDir;
if (opts.open) cliConfig.openReport = true;
if (opts.lighthouse === false) cliConfig.lighthouse = false;
if (opts.trace === false) cliConfig.trace = false;
if (opts.authAuto === false) cliConfig.authAuto = false;
if (opts.headed) cliConfig.headless = false;
if (opts.browser) cliConfig.browserChannel = opts.browser;
if (opts.ignoreThresholds) cliConfig.ignoreThresholds = true;

(async () => {
  try {
    const { overallPassed, ignoreThresholds } = await runAudit(cliConfig, PROJECT_ROOT);
    if (!overallPassed && !ignoreThresholds) {
      process.exit(1);
    }
    process.exit(0);
  } catch (err) {
    console.error('\n❌ 执行失败:', err && err.stack ? err.stack : err);
    process.exit(2);
  }
})();
