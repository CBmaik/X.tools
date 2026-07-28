'use strict';

const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const { evaluate, isPassing } = require('../src/measure/thresholds');

describe('thresholds (legacy path)', () => {
  it('evaluate LCP', () => {
    assert.equal(evaluate('LCP', 1).status, 'good');
  });
  it('isPassing', () => {
    assert.equal(
      isPassing({
        LCP: { status: 'good', core: true },
        INP: { status: 'good', core: true },
        CLS: { status: 'good', core: true },
      }),
      true
    );
  });
});
