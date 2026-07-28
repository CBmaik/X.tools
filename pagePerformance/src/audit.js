'use strict';

const fs = require('fs');
const path = require('path');

const browserApi = require('./browser');
const { resolveConfig } = require('./config');
const { applyThrottling, getLabel } = require('./measure/network-throttle');
const { installCollector, triggerInteractions, readVitals } = require('./measure/webvitals');
const { getPerformanceMetrics, startTrace } = require('./measure/trace');
const { runLighthouse } = require('./measure/lighthouse');
const { evaluate, isPassing } = require('./measure/thresholds');
const { writeJson, writeHtml, maybeOpen } = require('./report/reporter');
const {
  prepareAuth,
  resolveSmartAuth,
  seedLocalStorageAuth,
  lighthouseExtraHeaders,
  shouldSkipLighthouseForLocalStorageAuth,
  assertAuthenticatedPage,
} = require('./auth');

function slugify(url) {
  return url
    .replace(/^https?:\/\//, '')
    .replace(/[^a-zA-Z0-9]+/g, '_')
    .replace(/_+$/g, '')
    .slice(0, 60);
}

function timestamp() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}_${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
}

function averageVitals(runsData) {
  const keys = ['LCP', 'FCP', 'TTFB', 'CLS', 'INP'];
  const out = {};
  for (const k of keys) {
    const vals = runsData.map((r) => r[k]).filter((v) => v != null && !Number.isNaN(v));
    out[k] = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
  }
  return out;
}

function stabilizeWait(network) {
  switch (network) {
    case '3g': return 3000;
    case '4g': return 1500;
    case 'wifi': return 800;
    default: return 500;
  }
}

function fmtS(v) {
  return v == null ? '—' : v.toFixed(2) + 's';
}
function fmtN(v) {
  return v == null ? '—' : v.toFixed(3);
}

function writeAuditReports(results, cfg, urls, networks, auth, outputDir) {
  const overallPassed = results.length > 0 && results.every((r) => r.passed);
  const summary = {
    meta: {
      generatedAt: new Date().toLocaleString('zh-CN'),
      nodeVersion: process.versions.node,
      config: {
        urls,
        networkConditions: networks,
        runs: cfg.runs,
        formFactor: cfg.formFactor,
        lighthouse: cfg.lighthouse,
        trace: cfg.trace,
        auth: !!cfg.auth || !!auth,
      },
    },
    results,
    overallPassed,
  };
  const reportName = `report_${timestamp()}`;
  const jsonPath = path.join(outputDir, `${reportName}.json`);
  const htmlPath = path.join(outputDir, `${reportName}.html`);
  writeJson(summary, jsonPath);
  writeHtml(summary, htmlPath);
  return { overallPassed, summary, jsonPath, htmlPath };
}

/**
 * 延迟启动测量浏览器：auth 探测/复用在独立短生命周期 headless 内完成，
 * 再按结果启动唯一测量浏览器（需登录时中间可再启 headed）。
 * @returns {Promise<{handle: object, auth: object|null, launchCount: number}>}
 */
async function bootstrapAuditSession({
  cfg,
  urls,
  measureHeadless,
  launchOpts,
  authOptsBase,
  progress,
  launchBrowserFn = null,
  closeBrowserFn = null,
  resolveSmartAuthFn = null,
  prepareAuthFn = null,
} = {}) {
  const launch = launchBrowserFn || ((opts) => browserApi.launchBrowser(opts));
  const close = closeBrowserFn || ((h) => browserApi.closeBrowser(h));
  const smartAuth = resolveSmartAuthFn || resolveSmartAuth;
  const prepAuth = prepareAuthFn || prepareAuth;

  let handle = null;
  let auth = null;
  let launchCount = 0;
  const trackedLaunch = async (opts) => {
    launchCount += 1;
    return launch(opts);
  };

  const needsManualAuth = !!(cfg.auth && cfg.auth.mode === 'manual');

  try {
    if (cfg.auth) {
      progress('auth.probe', { mode: cfg.auth.mode || 'manual', explicit: true });
      const mode = cfg.auth.mode || 'manual';
      if (mode === 'storageState') {
        // 校验用独立 headless（prepareStorageStateAuth 内部一次 launch），再启测量浏览器
        auth = await prepAuth(null, cfg.auth, authOptsBase);
        handle = await trackedLaunch({ headless: measureHeadless, ...launchOpts });
      } else {
        const authHeadless = mode === 'manual' ? false : measureHeadless;
        handle = await trackedLaunch({ headless: authHeadless, ...launchOpts });
        auth = await prepAuth(handle, cfg.auth, {
          ...authOptsBase,
          headless: authHeadless,
        });
        if (needsManualAuth && measureHeadless) {
          console.log('   · 手动登录完成，切换为无头浏览器进行测量…');
          await close(handle);
          handle = await trackedLaunch({ headless: true, ...launchOpts });
        }
      }
    } else if (cfg.authAuto !== false) {
      console.log(`   · 智能登录：单次 headless 会话内复用校验 / 探测 ${urls[0]}`);
      progress('auth.probe', { url: urls[0] });
      const smart = await smartAuth(authOptsBase);
      if (smart.kind === 'reused') {
        auth = smart.auth;
        console.log('   · 已验证并复用稳定登录态，跳过重新登录');
        handle = await trackedLaunch({ headless: measureHeadless, ...launchOpts });
      } else if (smart.kind === 'needLogin') {
        console.log(`   · 检测到登录页，等待用户登录: ${smart.loginUrl}`);
        handle = await trackedLaunch({ headless: false, ...launchOpts });
        auth = await prepAuth(
          handle,
          {
            mode: 'manual',
            loginUrl: smart.loginUrl,
            keepState: true,
            timeoutMs: 600000,
          },
          { ...authOptsBase, headless: false }
        );
        if (measureHeadless) {
          console.log('   · 智能登录完成，切换为无头浏览器进行测量…');
          await close(handle);
          handle = await trackedLaunch({ headless: true, ...launchOpts });
        }
      } else {
        console.log('   · 探测通过：无需登录');
        progress('auth.probe', { url: urls[0], needsLogin: false, message: '探测通过：无需登录' });
        handle = await trackedLaunch({ headless: measureHeadless, ...launchOpts });
      }
    } else {
      handle = await trackedLaunch({ headless: measureHeadless, ...launchOpts });
    }

    return { handle, auth, launchCount };
  } catch (e) {
    if (handle) await close(handle).catch(() => {});
    throw e;
  }
}

/**
 * @param {object} cliOptions
 * @param {string} baseDir
 * @param {{onProgress?:function, jobId?:string}} [hooks]
 */
async function runAudit(cliOptions = {}, baseDir = process.cwd(), hooks = {}) {
  const cfg = resolveConfig(cliOptions, baseDir);
  const { onProgress, jobId } = hooks || {};

  const progress = (type, data = {}) => {
    if (typeof onProgress === 'function') {
      try { onProgress({ type, ts: Date.now(), jobId: jobId || null, ...data }); } catch (_) { /* ignore */ }
    }
  };

  const urls = (Array.isArray(cfg.urls) ? cfg.urls : [cfg.urls]).filter(Boolean);
  const networks = (Array.isArray(cfg.networkConditions) ? cfg.networkConditions : [cfg.networkConditions]).filter(Boolean);

  if (!urls.length) throw new Error('未提供待测 URL，请使用 --url 或在配置文件中设置 urls。');

  const configuredOut = cfg.outputDir || 'reports';
  let outputDir;
  if (path.isAbsolute(configuredOut)) {
    outputDir = configuredOut;
  } else if (process.env.PERF_DATA_DIR) {
    outputDir = path.resolve(process.env.PERF_DATA_DIR, configuredOut === 'reports' ? 'reports' : configuredOut);
  } else {
    outputDir = path.resolve(baseDir, configuredOut);
  }
  if (jobId) outputDir = path.join(outputDir, jobId);
  fs.mkdirSync(outputDir, { recursive: true });

  console.log('\n🚀 前端性能测试开始');
  console.log(`   URL 数: ${urls.length} · 网络条件: ${networks.join(', ')} · 每组 ${cfg.runs} 次取均值`);
  console.log(`   Lighthouse: ${cfg.lighthouse ? '开' : '关'} · Trace: ${cfg.trace ? '开' : '关'} · 设备: ${cfg.formFactor}`);
  console.log(`   浏览器引擎偏好: ${cfg.browserChannel}\n`);
  progress('job.start', {
    urls,
    networks,
    runs: cfg.runs,
    formFactor: cfg.formFactor,
    lighthouse: !!cfg.lighthouse,
    trace: !!cfg.trace,
    browserChannel: cfg.browserChannel,
  });

  const measureHeadless = cfg.headless !== false;
  const launchOpts = { browserChannel: cfg.browserChannel };
  const stateFilePath = path.join(outputDir, 'auth-state.json');
  const authOptsBase = {
    stateFile: stateFilePath,
    baseDir,
    warmUrls: urls,
    browserChannel: cfg.browserChannel,
    onProgress: (ev) => progress(ev.type || 'auth', ev),
  };

  let handle = null;
  const results = [];
  let auth = null;

  try {
    const boot = await bootstrapAuditSession({
      cfg,
      urls,
      measureHeadless,
      launchOpts,
      authOptsBase,
      progress,
    });
    handle = boot.handle;
    auth = boot.auth;
  } catch (e) {
    console.error(`\n❌ 鉴权失败: ${e.message}`);
    if (handle) await browserApi.closeBrowser(handle);
    throw e;
  }

  if (!handle) {
    throw new Error('浏览器未启动');
  }

  try {
    for (const url of urls) {
      for (const network of networks) {
        console.log(`\n──▶ 测试 ${url}  [网络: ${network}]`);
        progress('measure.group_start', { url, network });
        const name = `${slugify(url)}_${network}_${timestamp()}`;

        const runsData = [];
        let cdpMetrics = null;
        let traceFile = null;
        let traceCollected = false;
        let cdpCollected = false;
        const stabilizeMs = stabilizeWait(network);

        for (let i = 0; i < cfg.runs; i++) {
          const context = await handle.browser.newContext({
            viewport: cfg.formFactor === 'mobile' ? { width: 360, height: 640 } : { width: 1350, height: 940 },
            userAgent:
              cfg.formFactor === 'mobile'
                ? 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'
                : undefined,
            storageState: auth && auth.stateFile ? auth.stateFile : undefined,
          });
          if (auth && auth.localStorageAuth) {
            await seedLocalStorageAuth(context, auth.localStorageAuth);
          }
          const page = await context.newPage();
          const client = await context.newCDPSession(page);
          await applyThrottling(client, network);
          await installCollector(page);

          let stopTrace = null;
          let keepTrace = false;
          let runVitals = null;
          let navOk = false;

          try {
            if (cfg.trace && !traceCollected) {
              const tracePath = path.join(outputDir, `${name}.trace.json`);
              try {
                stopTrace = await startTrace(client, tracePath);
              } catch (e) {
                console.warn(`   ⚠ 启动 Trace 失败: ${e.message}`);
                stopTrace = null;
              }
            }

            try {
              await page.goto(url, { waitUntil: 'load', timeout: 60000 });
              navOk = true;
            } catch (e) {
              console.warn(`   ⚠ 第 ${i + 1}/${cfg.runs} 次导航异常: ${e.message}`);
            }

            if (navOk && stopTrace && !traceCollected) {
              keepTrace = true;
            }

            if (!navOk) {
              continue;
            }

            await page.waitForTimeout(stabilizeMs);

            if (auth) {
              try {
                await assertAuthenticatedPage(page, {
                  requireToken: false,
                  context: '测量导航后',
                });
              } catch (authErr) {
                progress('auth.invalid', {
                  message: authErr.message,
                  url: page.url(),
                  network,
                });
                const err = authErr instanceof Error ? authErr : new Error(String(authErr));
                err.code = 'AUTH_LOST';
                throw err;
              }
            }

            await triggerInteractions(page);
            await page.waitForTimeout(500);
            runVitals = await readVitals(page);

            if (!cdpCollected) {
              try {
                cdpMetrics = await getPerformanceMetrics(client);
                cdpCollected = true;
              } catch (e) {
                console.warn(`   ⚠ 采集 CDP 指标失败: ${e.message}`);
              }
            }
          } catch (e) {
            if (e && e.code === 'AUTH_LOST') throw e;
            console.warn(`   ⚠ 第 ${i + 1}/${cfg.runs} 次运行异常: ${e.message}`);
          } finally {
            if (stopTrace) {
              try {
                const t = await stopTrace();
                if (keepTrace && t) {
                  traceFile = t;
                  traceCollected = true;
                }
              } catch (e) {
                console.warn(`   ⚠ 停止 Trace 失败: ${e.message}`);
              }
            }
            await client.detach().catch(() => {});
            await page.close().catch(() => {});
            await context.close().catch(() => {});
          }

          if (navOk && runVitals) {
            runsData.push(runVitals);
            console.log(
              `   · 第 ${i + 1}/${cfg.runs} 次: LCP=${fmtS(runVitals.LCP)} FCP=${fmtS(runVitals.FCP)} CLS=${fmtN(runVitals.CLS)} INP=${fmtS(runVitals.INP)} TTFB=${fmtS(runVitals.TTFB)}`
            );
            progress('measure.run', { index: i + 1, total: cfg.runs, url, network, vitals: runVitals });
          }
        }

        let lighthouse = null;
        const skipLhForAuth = shouldSkipLighthouseForLocalStorageAuth(auth);
        if (cfg.lighthouse && skipLhForAuth) {
          console.warn('   ⚠ 检测到 localStorage 鉴权，已跳过 Lighthouse');
          progress('measure.lighthouse_skipped', {
            url,
            network,
            reason: 'localStorage-auth',
            message: '已跳过 Lighthouse（站点用 localStorage token，Lighthouse 无法注入）',
          });
        } else if (cfg.lighthouse) {
          try {
            console.log('   · 运行 Lighthouse 审计...');
            progress('measure.lighthouse_start', { url, network });
            lighthouse = await runLighthouse(url, {
              port: handle.port,
              formFactor: cfg.formFactor,
              network,
              outputDir,
              name,
              extraHeaders: lighthouseExtraHeaders(auth),
            });
            const score = lighthouse.performanceScore != null ? Math.round(lighthouse.performanceScore * 100) : null;
            console.log(`   · Lighthouse 性能评分: ${score != null ? score : '—'}`);
            progress('measure.lighthouse_done', { url, network, performanceScore: lighthouse.performanceScore });
          } catch (e) {
            console.warn(`   ⚠ Lighthouse 失败: ${e.message}`);
            progress('measure.lighthouse_failed', { url, network, error: e.message });
          }
        }

        if (runsData.length === 0) {
          console.warn('   ⚠ 无有效运行数据，该组判定为 FAIL');
          results.push({
            url,
            network,
            networkLabel: getLabel(network),
            formFactor: cfg.formFactor,
            runs: 0,
            webVitals: {},
            lighthouse,
            cdpMetrics,
            traceFile: traceFile ? path.basename(traceFile) : null,
            lighthouseReport: lighthouse && lighthouse.htmlReportPath ? path.basename(lighthouse.htmlReportPath) : null,
            passed: false,
          });
          progress('measure.group_end', { url, network, passed: false });
          continue;
        }

        const avg = averageVitals(runsData);
        const merged = {
          LCP: avg.LCP,
          INP: avg.INP,
          CLS: avg.CLS,
          FCP: avg.FCP,
          TTFB: avg.TTFB,
          TBT: lighthouse ? lighthouse.TBT : null,
          SI: lighthouse ? lighthouse.SI : null,
        };
        if (lighthouse) {
          if (merged.LCP == null) merged.LCP = lighthouse.LCP;
          if (merged.CLS == null) merged.CLS = lighthouse.CLS;
          if (merged.FCP == null) merged.FCP = lighthouse.FCP;
          if (merged.TTFB == null) merged.TTFB = lighthouse.TTFB;
          if (merged.INP == null) merged.INP = lighthouse.INP;
        }

        const evaluated = {};
        for (const key of ['LCP', 'INP', 'CLS', 'FCP', 'TTFB', 'TBT', 'SI']) {
          evaluated[key] = evaluate(key, merged[key]);
        }
        const passed = isPassing(evaluated);

        results.push({
          url,
          network,
          networkLabel: getLabel(network),
          formFactor: cfg.formFactor,
          runs: runsData.length,
          webVitals: evaluated,
          lighthouse,
          cdpMetrics,
          traceFile: traceFile ? path.basename(traceFile) : null,
          lighthouseReport: lighthouse && lighthouse.htmlReportPath ? path.basename(lighthouse.htmlReportPath) : null,
          passed,
        });

        console.log(`   ✔ 结果: ${passed ? 'PASS ✅' : 'FAIL ❌'}`);
        progress('measure.group_end', { url, network, passed });
      }
    }
  } catch (e) {
    if (e && e.code === 'AUTH_LOST' && results.length) {
      const partial = writeAuditReports(results, cfg, urls, networks, auth, outputDir);
      console.warn(`   ⚠ 登录态丢失，已写入部分报告: ${partial.htmlPath}`);
      e.partialReport = partial;
    }
    throw e;
  } finally {
    if (auth && typeof auth.cleanup === 'function') {
      try { auth.cleanup(); } catch (_) { /* ignore */ }
    }
    await browserApi.closeBrowser(handle);
  }

  const { overallPassed, summary, jsonPath, htmlPath } = writeAuditReports(
    results, cfg, urls, networks, auth, outputDir
  );

  console.log('\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━');
  console.log(`📊 整体结果: ${overallPassed ? 'PASS ✅' : 'FAIL ❌'}`);
  console.log(`📄 HTML 报告: ${htmlPath}`);
  console.log(`📦 JSON 报告: ${jsonPath}`);
  console.log('━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n');

  await maybeOpen(htmlPath, cfg.openReport);

  progress('job.done', { overallPassed, reportHtml: htmlPath, reportJson: jsonPath });
  return { overallPassed, reportHtml: htmlPath, reportJson: jsonPath, summary, ignoreThresholds: cfg.ignoreThresholds };
}

module.exports = {
  runAudit,
  bootstrapAuditSession,
  resolveConfig,
  slugify,
  averageVitals,
  stabilizeWait,
  writeAuditReports,
};
