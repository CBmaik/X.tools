'use strict';

const fs = require('fs');
const path = require('path');
const { toLighthouseThrottling } = require('./network-throttle');

let _lighthouse = null;
async function getLighthouse() {
  if (!_lighthouse) {
    const mod = await import('lighthouse');
    _lighthouse = mod.default || mod;
  }
  return _lighthouse;
}

async function runLighthouse(url, { port, formFactor = 'mobile', network = '4g', outputDir, name, extraHeaders } = {}) {
  const lighthouse = await getLighthouse();
  const { method: throttlingMethod, throttling } = toLighthouseThrottling(network);

  const flags = {
    port,
    output: ['json', 'html'],
    logLevel: 'error',
    onlyCategories: ['performance'],
    formFactor,
    throttlingMethod,
    throttling,
    // 保留 storage（含 Cookie）；鉴权主要靠 extraHeaders Cookie
    disableStorageReset: true,
    screenEmulation:
      formFactor === 'mobile'
        ? { mobile: true, width: 360, height: 640, deviceScaleFactor: 2, disabled: false }
        : { mobile: false, width: 1350, height: 940, deviceScaleFactor: 1, disabled: false },
  };
  if (extraHeaders && typeof extraHeaders === 'object' && Object.keys(extraHeaders).length) {
    flags.extraHeaders = extraHeaders;
  }

  const runnerResult = await lighthouse(url, flags);
  if (!runnerResult) throw new Error('Lighthouse 未返回结果');
  const { lhr, report } = runnerResult;

  const jsonReport = Array.isArray(report) ? report[0] : report;
  const htmlReport = Array.isArray(report) ? report[1] : null;

  const jsonReportPath = path.join(outputDir, `${name}.lighthouse.json`);
  const htmlReportPath = path.join(outputDir, `${name}.lighthouse.html`);
  try {
    if (jsonReport) fs.writeFileSync(jsonReportPath, jsonReport);
    if (htmlReport) fs.writeFileSync(htmlReportPath, htmlReport);
  } catch (e) {
    console.warn(`   ⚠ 写入 Lighthouse 报告失败: ${e.message}`);
  }

  const num = (k) => (lhr.audits[k] ? lhr.audits[k].numericValue : null);
  const ms2s = (v) => (v == null ? null : v / 1000);

  return {
    performanceScore: lhr.categories.performance ? lhr.categories.performance.score : null,
    LCP: ms2s(num('largest-contentful-paint')),
    FCP: ms2s(num('first-contentful-paint')),
    TBT: ms2s(num('total-blocking-time')),
    SI: ms2s(num('speed-index')),
    TTFB: ms2s(num('server-response-time')),
    CLS: num('cumulative-layout-shift'),
    INP: ms2s(num('interaction-to-next-paint')),
    opportunities: extractOpportunities(lhr),
    htmlReportPath: htmlReport ? htmlReportPath : null,
    jsonReportPath: jsonReport ? jsonReportPath : null,
  };
}

function extractOpportunities(lhr) {
  const out = [];
  for (const [id, audit] of Object.entries(lhr.audits)) {
    if (
      audit.details &&
      audit.details.type === 'opportunity' &&
      audit.numericValue &&
      audit.numericValue > 0
    ) {
      out.push({
        id,
        title: audit.title,
        savingsMs: Math.round(audit.numericValue),
        displayValue: audit.displayValue || '',
      });
    }
  }
  out.sort((a, b) => b.savingsMs - a.savingsMs);
  return out.slice(0, 5);
}

module.exports = { runLighthouse };
