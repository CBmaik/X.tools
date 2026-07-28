'use strict';

const { describe, it, beforeEach, afterEach } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');

const browserApi = require('../src/browser');
const { resolveSmartAuth } = require('../src/auth');
const { bootstrapAuditSession } = require('../src/audit');

function fakePage(finalUrl) {
  return {
    goto: async () => {},
    waitForTimeout: async () => {},
    url: () => finalUrl,
    evaluate: async () => false,
    close: async () => {},
  };
}

function fakeHandle(finalUrl) {
  return {
    browser: {
      newContext: async () => ({
        newPage: async () => fakePage(finalUrl),
        close: async () => {},
        addInitScript: async () => {},
      }),
    },
  };
}

describe('resolveSmartAuth launch coalescing', () => {
  let origLaunch;
  let origClose;
  let launches;

  beforeEach(() => {
    launches = 0;
    origLaunch = browserApi.launchBrowser;
    origClose = browserApi.closeBrowser;
    browserApi.launchBrowser = async () => {
      launches += 1;
      return fakeHandle('https://example.com/app');
    };
    browserApi.closeBrowser = async () => {};
  });

  afterEach(() => {
    browserApi.launchBrowser = origLaunch;
    browserApi.closeBrowser = origClose;
  });

  it('uses a single headless launch for reuse miss + unauth probe', async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perf-smart-'));
    const result = await resolveSmartAuth({
      baseDir: dir,
      warmUrls: ['https://example.com/app'],
      browserChannel: 'auto',
    });
    assert.equal(result.kind, 'none');
    assert.equal(launches, 1);
  });

  it('still one launch when stable state exists but is invalid', async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perf-smart-'));
    const authDir = path.join(dir, '.auth');
    fs.mkdirSync(authDir, { recursive: true });
    fs.writeFileSync(
      path.join(authDir, 'user.json'),
      JSON.stringify({
        cookies: [{ name: 'sid', value: 'x', domain: 'example.com', path: '/' }],
        origins: [],
      })
    );

    // Probe with storageState returns login-like URL → reuse fails, then unauth probe
    browserApi.launchBrowser = async () => {
      launches += 1;
      let call = 0;
      return {
        browser: {
          newContext: async () => {
            call += 1;
            const url = call === 1 ? 'https://example.com/login' : 'https://example.com/app';
            return {
              newPage: async () => fakePage(url),
              close: async () => {},
              addInitScript: async () => {},
            };
          },
        },
      };
    };

    const result = await resolveSmartAuth({
      baseDir: dir,
      warmUrls: ['https://example.com/app'],
      browserChannel: 'auto',
    });
    assert.equal(result.kind, 'none');
    assert.equal(launches, 1);
  });
});

describe('bootstrapAuditSession launch upper bounds', () => {
  it('authAuto reused/none: measure launches ≤2 (probe counted separately)', async () => {
    const launches = [];
    const boot = await bootstrapAuditSession({
      cfg: { authAuto: true, headless: true, browserChannel: 'auto' },
      urls: ['https://example.com/app'],
      measureHeadless: true,
      launchOpts: { browserChannel: 'auto' },
      authOptsBase: {},
      progress: () => {},
      resolveSmartAuthFn: async () => ({ kind: 'none' }),
      launchBrowserFn: async (opts) => {
        launches.push(opts);
        return fakeHandle('https://example.com/app');
      },
      closeBrowserFn: async () => {},
    });
    assert.ok(boot.handle);
    assert.equal(boot.launchCount, 1);
    assert.ok(boot.launchCount <= 2);
  });

  it('authAuto needLogin + headless measure: ≤3 measure-path launches', async () => {
    const boot = await bootstrapAuditSession({
      cfg: { authAuto: true, headless: true, browserChannel: 'auto' },
      urls: ['https://example.com/app'],
      measureHeadless: true,
      launchOpts: { browserChannel: 'auto' },
      authOptsBase: {},
      progress: () => {},
      resolveSmartAuthFn: async () => ({
        kind: 'needLogin',
        loginUrl: 'https://example.com/login',
      }),
      prepareAuthFn: async () => ({
        stateFile: '/tmp/state.json',
        cookieHeader: '',
        keepState: true,
      }),
      launchBrowserFn: async () => fakeHandle('https://example.com/app'),
      closeBrowserFn: async () => {},
    });
    // headed login + headless measure (+ probe is inside resolveSmartAuth, not counted here)
    assert.equal(boot.launchCount, 2);
    const totalWithProbe = boot.launchCount + 1;
    assert.ok(totalWithProbe <= 3);
  });

  it('authAuto reused: ≤2 total with probe', async () => {
    const boot = await bootstrapAuditSession({
      cfg: { authAuto: true, headless: true, browserChannel: 'auto' },
      urls: ['https://example.com/app'],
      measureHeadless: true,
      launchOpts: { browserChannel: 'auto' },
      authOptsBase: {},
      progress: () => {},
      resolveSmartAuthFn: async () => ({
        kind: 'reused',
        auth: { stateFile: '/tmp/state.json', keepState: true },
      }),
      launchBrowserFn: async () => fakeHandle('https://example.com/app'),
      closeBrowserFn: async () => {},
    });
    assert.equal(boot.launchCount, 1);
    assert.ok(boot.launchCount + 1 <= 2);
  });
});
