'use strict';

const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');

const { evaluate, isPassing, THRESHOLDS } = require('../src/measure/thresholds');
const {
  resolveStableStatePath,
  STABLE_STATE_REL,
  leftLoginPage,
  matchesSuccessUrl,
  readLocalStorageAuth,
  seedLocalStorageAuth,
} = require('../src/auth/storage');
const { buildOptions, validateAuth, API_BUILD } = require('../src/http/server');
const { TRACE_STOP_TIMEOUT_MS } = require('../src/measure/trace');

describe('thresholds', () => {
  it('has core CWV keys', () => {
    assert.ok(THRESHOLDS.LCP.core);
    assert.ok(THRESHOLDS.INP.core);
    assert.ok(THRESHOLDS.CLS.core);
  });

  it('evaluate status bands', () => {
    assert.equal(evaluate('LCP', 2.0).status, 'good');
    assert.equal(evaluate('LCP', 3.0).status, 'ni');
    assert.equal(evaluate('LCP', 5.0).status, 'poor');
    assert.equal(evaluate('LCP', null).status, 'na');
  });

  it('isPassing ignores non-core poor', () => {
    const ok = {
      LCP: { status: 'good', core: true },
      INP: { status: 'ni', core: true },
      CLS: { status: 'good', core: true },
      TBT: { status: 'poor', core: false },
    };
    assert.equal(isPassing(ok), true);
    const fail = { ...ok, LCP: { status: 'poor', core: true } };
    assert.equal(isPassing(fail), false);
  });
});

describe('auth storage helpers', () => {
  it('stable path is .auth/user.json', () => {
    const p = resolveStableStatePath('/tmp/addon');
    assert.ok(p.replace(/\\/g, '/').endsWith('.auth/user.json'));
    assert.equal(STABLE_STATE_REL.replace(/\\/g, '/'), '.auth/user.json');
  });

  it('leftLoginPage detects leaving login', () => {
    assert.equal(leftLoginPage('https://a.com/app', 'https://a.com/login'), true);
    assert.equal(leftLoginPage('https://a.com/login', 'https://a.com/login'), false);
    assert.equal(leftLoginPage('https://a.com/signin', 'https://a.com/login'), false);
  });

  it('matchesSuccessUrl supports prefix and glob', () => {
    assert.equal(matchesSuccessUrl('https://a.com/dash/home', 'https://a.com/dash'), true);
    assert.equal(matchesSuccessUrl('https://a.com/x/y', 'https://a.com/*/y'), true);
  });

  it('readLocalStorageAuth returns null on corrupt json', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perf-auth-'));
    const file = path.join(dir, 'bad.json');
    fs.writeFileSync(file, '{not-json');
    assert.equal(readLocalStorageAuth(file), null);
  });

  it('readLocalStorageAuth aggregates origins', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perf-auth-'));
    const file = path.join(dir, 'state.json');
    fs.writeFileSync(
      file,
      JSON.stringify({
        cookies: [],
        origins: [
          {
            origin: 'https://a.com',
            localStorage: [{ name: 'token', value: 't1' }],
          },
          {
            origin: 'https://b.com',
            localStorage: [{ name: 'x', value: '1' }],
          },
        ],
      })
    );
    const ls = readLocalStorageAuth(file);
    assert.ok(ls);
    assert.equal(ls.origin, 'https://a.com');
    assert.equal(ls.token, 't1');
    assert.equal(ls.origins.length, 2);
  });

  it('seedLocalStorageAuth is a function (origin-guarded)', () => {
    assert.equal(typeof seedLocalStorageAuth, 'function');
  });
});

describe('HTTP buildOptions / validateAuth', () => {
  it('API_BUILD is 5', () => {
    assert.equal(API_BUILD, 5);
  });

  it('rejects plaintext credentials', () => {
    assert.throws(
      () => validateAuth({ mode: 'manual', loginUrl: 'https://a.com/login', username: 'u' }),
      /明文/
    );
  });

  it('builds options from body', () => {
    const opts = buildOptions({
      urls: ['https://example.com'],
      runs: 2,
      network: '4g',
      formFactor: 'desktop',
      authAuto: true,
    });
    assert.deepEqual(opts.urls, ['https://example.com']);
    assert.equal(opts.runs, 2);
    assert.deepEqual(opts.networkConditions, ['4g']);
    assert.equal(opts.formFactor, 'desktop');
    assert.equal(opts.authAuto, true);
    assert.equal(opts.openReport, false);
  });

  it('rejects non-http urls', () => {
    assert.throws(() => buildOptions({ url: 'file:///etc/passwd' }), /非法 URL/);
  });
});

describe('navOk gating helper', () => {
  it('only accepts vitals when navOk', () => {
    function shouldRecord(navOk, runVitals) {
      return !!(navOk && runVitals);
    }
    assert.equal(shouldRecord(false, { LCP: 1 }), false);
    assert.equal(shouldRecord(true, null), false);
    assert.equal(shouldRecord(true, { LCP: 1 }), true);
  });
});

describe('event seq cursor', () => {
  it('filters by last seq after ring trim', () => {
    const events = [
      { seq: 48, type: 'a' },
      { seq: 49, type: 'b' },
      { seq: 50, type: 'c' },
    ];
    let last = 48;
    const fresh = events.filter((e) => e.seq > last);
    assert.deepEqual(fresh.map((e) => e.seq), [49, 50]);
    last = Math.max(...fresh.map((e) => e.seq));
    assert.equal(last, 50);
  });
});

describe('trace timeout constant', () => {
  it('is 15s', () => {
    assert.equal(TRACE_STOP_TIMEOUT_MS, 15000);
  });
});
