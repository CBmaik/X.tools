'use strict';

const net = require('net');
const { chromium } = require('playwright');

function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

const LAUNCH_ARGS = [
  '--remote-allow-origins=*',
  '--disable-gpu',
  '--no-first-run',
  '--no-default-browser-check',
  '--disable-dev-shm-usage',
  '--disable-background-networking',
];

function normalizeBrowserChannel(value) {
  const v = String(value || 'auto').toLowerCase().trim();
  if (v === 'chrome' || v === 'chromium' || v === 'auto') return v;
  return 'auto';
}

/**
 * 启动共享浏览器（Playwright + remote debugging port，供 Lighthouse 接入）。
 * browserChannel=auto：优先系统 Chrome，失败回退 Playwright Chromium。
 */
async function launchBrowser({ headless = true, browserChannel = 'auto' } = {}) {
  const port = await getFreePort();
  const mode = normalizeBrowserChannel(browserChannel);
  const base = {
    headless,
    args: [`--remote-debugging-port=${port}`, ...LAUNCH_ARGS],
  };

  const tryChrome = mode === 'auto' || mode === 'chrome';
  if (tryChrome) {
    try {
      const browser = await chromium.launch({ ...base, channel: 'chrome' });
      console.log('   · 浏览器引擎：系统 Google Chrome');
      return { browser, port, channel: 'chrome' };
    } catch (e) {
      if (mode === 'chrome') {
        throw new Error(`无法启动系统 Google Chrome（请确认已安装）。原始错误: ${e.message || e}`);
      }
      console.warn(`   ⚠ 未找到系统 Chrome，回退 Playwright Chromium（${e.message || e}）`);
    }
  }

  const browser = await chromium.launch(base);
  console.log('   · 浏览器引擎：Playwright Chromium');
  return { browser, port, channel: 'chromium' };
}

async function closeBrowser({ browser }) {
  try {
    if (browser) await browser.close();
  } catch (_) {
    /* ignore */
  }
}

module.exports = { launchBrowser, closeBrowser, normalizeBrowserChannel };
