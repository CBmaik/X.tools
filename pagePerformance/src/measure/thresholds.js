'use strict';

const THRESHOLDS = {
  LCP: { good: 2.5, poor: 4.0, unit: 's', label: '最大内容绘制 (LCP)', core: true },
  INP: { good: 0.2, poor: 0.5, unit: 's', label: '交互到下次绘制 (INP)', core: true },
  CLS: { good: 0.1, poor: 0.25, unit: '', label: '累积布局偏移 (CLS)', core: true },
  TTFB: { good: 0.2, poor: 0.5, unit: 's', label: '首字节时间 (TTFB)', core: false },
  FCP: { good: 1.8, poor: 3.0, unit: 's', label: '首次内容绘制 (FCP)', core: false },
  TBT: { good: 0.2, poor: 0.6, unit: 's', label: '总阻塞时间 (TBT)', core: false },
  SI: { good: 3.4, poor: 5.8, unit: 's', label: '速度指数 (SI)', core: false },
};

function evaluate(name, value) {
  const t = THRESHOLDS[name];
  if (!t) {
    return { name, label: name, value, unit: '', good: null, poor: null, status: 'na', core: false };
  }
  if (value == null || Number.isNaN(value)) {
    return { name, label: t.label, value: null, unit: t.unit, good: t.good, poor: t.poor, status: 'na', core: t.core };
  }
  let status = 'good';
  if (value > t.poor) status = 'poor';
  else if (value > t.good) status = 'ni';
  return {
    name,
    label: t.label,
    value,
    unit: t.unit,
    good: t.good,
    poor: t.poor,
    status,
    core: t.core,
  };
}

function isPassing(evaluated) {
  return Object.values(evaluated).every((m) => {
    if (!m.core) return true;
    return m.status !== 'poor';
  });
}

module.exports = { THRESHOLDS, evaluate, isPassing };
