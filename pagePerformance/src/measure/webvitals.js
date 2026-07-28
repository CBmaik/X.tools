'use strict';

const fs = require('fs');
const path = require('path');

function resolveWebVitalsScript() {
  let distDir = null;
  try {
    distDir = path.dirname(require.resolve('web-vitals'));
  } catch (_) {
    /* fall through */
  }

  const iifeNames = ['web-vitals.attribution.iife.js', 'web-vitals.iife.js'];
  const searchDirs = [];
  if (distDir) searchDirs.push(distDir, path.join(distDir, 'dist'));
  searchDirs.push(path.resolve(__dirname, '..', '..', 'node_modules', 'web-vitals', 'dist'));

  for (const dir of searchDirs) {
    for (const name of iifeNames) {
      const p = path.join(dir, name);
      if (fs.existsSync(p)) return p;
    }
  }
  throw new Error('无法解析 web-vitals IIFE 构建文件，请确认已安装 web-vitals ^5。');
}

let _wvSource = null;
function getWebVitalsSource() {
  if (_wvSource == null) {
    _wvSource = fs.readFileSync(resolveWebVitalsScript(), 'utf8');
  }
  return _wvSource;
}

async function installCollector(page) {
  const wvSource = getWebVitalsSource();
  const setup = `
    ;(function(){
      try {
        window.__wv = {};
        var store = function(metric){
          window.__wv[metric.name] = {
            name: metric.name, value: metric.value,
            rating: metric.rating, delta: metric.delta
          };
        };
        var wv = (typeof webVitals !== 'undefined') ? webVitals : window.webVitals;
        window.webVitals = wv;
        if (!wv) return;
        var opts = { reportAllChanges: true };
        wv.onLCP(store, opts);
        wv.onCLS(store, opts);
        wv.onINP(store, opts);
        wv.onFCP(store, opts);
        wv.onTTFB(store, opts);
      } catch (e) { window.__wvError = String(e); }
    })();
  `;
  await page.addInitScript(wvSource + '\n' + setup);
}

async function triggerInteractions(page) {
  try {
    const viewport = page.viewportSize() || { width: 800, height: 600 };
    await page.mouse.click(Math.floor(viewport.width / 2), Math.floor(viewport.height / 3));
    await page.waitForTimeout(120);
    await page.keyboard.press('Tab');
    await page.waitForTimeout(120);
    await page.mouse.click(Math.floor(viewport.width / 2), Math.floor(viewport.height / 2));
    await page.mouse.wheel(0, 600);
    await page.waitForTimeout(150);
    await page.mouse.wheel(0, -600);
  } catch (_) {
    /* ignore */
  }
}

async function readVitals(page) {
  await page.evaluate(() => {
    const doc = document;
    const ownDesc = Object.getOwnPropertyDescriptor(doc, 'visibilityState');
    try {
      Object.defineProperty(doc, 'visibilityState', { configurable: true, get: () => 'hidden' });
      doc.dispatchEvent(new Event('visibilitychange'));
    } finally {
      if (ownDesc) Object.defineProperty(doc, 'visibilityState', ownDesc);
      else delete doc.visibilityState;
    }
  }).catch(() => {});
  await page.waitForTimeout(300);

  const raw = await page.evaluate(() => window.__wv || {});
  const ms2s = (v) => (v == null ? null : v / 1000);
  return {
    LCP: raw.LCP ? ms2s(raw.LCP.value) : null,
    FCP: raw.FCP ? ms2s(raw.FCP.value) : null,
    TTFB: raw.TTFB ? ms2s(raw.TTFB.value) : null,
    CLS: raw.CLS ? raw.CLS.value : null,
    INP: raw.INP ? ms2s(raw.INP.value) : null,
  };
}

module.exports = { installCollector, triggerInteractions, readVitals };
