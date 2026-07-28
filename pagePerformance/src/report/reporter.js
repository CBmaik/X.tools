'use strict';

const fs = require('fs');
const path = require('path');

function getChartJsSource() {
  let distDir = null;
  try {
    distDir = path.dirname(require.resolve('chart.js'));
  } catch (_) {
    /* fall through */
  }
  const searchDirs = [];
  if (distDir) searchDirs.push(distDir);
  searchDirs.push(path.resolve(__dirname, '..', '..', 'node_modules', 'chart.js', 'dist'));

  const names = ['chart.umd.js', 'chart.umd.min.js'];
  for (const dir of searchDirs) {
    for (const name of names) {
      const p = path.join(dir, name);
      if (fs.existsSync(p)) return fs.readFileSync(p, 'utf8');
    }
  }
  throw new Error('无法解析 chart.js UMD 文件，请确认已安装 chart.js ^4。');
}

function writeJson(summary, outPath) {
  fs.writeFileSync(outPath, JSON.stringify(summary, null, 2), 'utf8');
  return outPath;
}

function writeHtml(summary, outPath) {
  const templatePath = path.join(__dirname, 'report-template.html');
  let html = fs.readFileSync(templatePath, 'utf8');

  const chartJs = getChartJsSource();
  const dataJson = JSON.stringify(summary).replace(/</g, '\\u003c');
  const chartJsSafe = chartJs.replace(/<\/script/gi, '<\\/script');

  html = html.replace('/*__CHARTJS__*/', () => chartJsSafe);
  html = html.replace('/*__DATA__*/{}', () => dataJson);

  fs.writeFileSync(outPath, html, 'utf8');
  return outPath;
}

async function maybeOpen(filePath, shouldOpen) {
  if (!shouldOpen) return;
  try {
    const mod = await import('open');
    const open = mod.default || mod;
    await open(filePath);
  } catch (e) {
    console.warn('自动打开报告失败（可手动打开）：', e.message);
  }
}

module.exports = { writeJson, writeHtml, maybeOpen };
