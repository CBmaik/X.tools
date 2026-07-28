'use strict';

const fs = require('fs');
const path = require('path');
const { normalizeBrowserChannel } = require('./browser');

const DEFAULT_CONFIG = {
  urls: ['https://example.com'],
  runs: 3,
  networkConditions: ['4g'],
  formFactor: 'mobile',
  lighthouse: true,
  trace: true,
  openReport: false,
  headless: true,
  browserChannel: 'auto',
  authAuto: true,
  ignoreThresholds: false,
  outputDir: 'reports',
};

const API_BUILD = 5;

function loadFileConfig(configPath) {
  if (!configPath) return {};
  try {
    if (fs.existsSync(configPath)) {
      return JSON.parse(fs.readFileSync(configPath, 'utf8'));
    }
  } catch (e) {
    console.warn(`读取配置文件失败 (${configPath}): ${e.message}`);
  }
  return {};
}

/**
 * 合并配置：CLI > 文件 > 默认。
 * HTTP 任务传 skipFileAuth 时不自动读 config/auth.json。
 */
function resolveConfig(cliOptions = {}, baseDir = process.cwd()) {
  const configPath = cliOptions.config
    ? path.resolve(baseDir, cliOptions.config)
    : path.resolve(baseDir, 'config', 'perf-config.json');
  const fileCfg = loadFileConfig(configPath);
  const cli = {};
  for (const [k, v] of Object.entries(cliOptions)) {
    if (v !== undefined && v !== null && k !== 'skipFileAuth') cli[k] = v;
  }

  if (!cli.auth && !cliOptions.skipFileAuth) {
    const authPath = cliOptions.authConfig
      ? path.resolve(baseDir, cliOptions.authConfig)
      : path.resolve(baseDir, 'config', 'auth.json');
    if (fs.existsSync(authPath)) {
      try {
        cli.auth = JSON.parse(fs.readFileSync(authPath, 'utf8'));
      } catch (e) {
        console.warn(`读取鉴权配置失败 (${authPath}): ${e.message}`);
      }
    }
  }

  return {
    ...DEFAULT_CONFIG,
    ...fileCfg,
    ...cli,
    browserChannel: normalizeBrowserChannel(
      (cli.browserChannel != null ? cli.browserChannel : null)
        ?? (fileCfg.browserChannel != null ? fileCfg.browserChannel : null)
        ?? DEFAULT_CONFIG.browserChannel
    ),
  };
}

module.exports = { DEFAULT_CONFIG, API_BUILD, resolveConfig, loadFileConfig };
