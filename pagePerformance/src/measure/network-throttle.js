'use strict';

const MBPS_TO_BPS = (mbps) => (mbps * 1e6) / 8;
const KBPS_TO_BPS = (kbps) => (kbps * 1e3) / 8;
const BPS_TO_KBPS = (bps) => (bps * 8) / 1e3;

const PRESETS = {
  none: {
    label: '不限速 (原始网络)',
    conditions: { offline: false, downloadThroughput: -1, uploadThroughput: -1, latency: 0 },
  },
  wifi: {
    label: 'WiFi (30Mbps)',
    conditions: {
      offline: false,
      downloadThroughput: MBPS_TO_BPS(30),
      uploadThroughput: MBPS_TO_BPS(15),
      latency: 20,
    },
  },
  '4g': {
    label: '快速 4G (1.6Mbps)',
    conditions: {
      offline: false,
      downloadThroughput: MBPS_TO_BPS(1.6),
      uploadThroughput: KBPS_TO_BPS(750),
      latency: 150,
    },
  },
  '3g': {
    label: '慢速 3G (400Kbps)',
    conditions: {
      offline: false,
      downloadThroughput: KBPS_TO_BPS(400),
      uploadThroughput: KBPS_TO_BPS(400),
      latency: 400,
    },
  },
};

async function applyThrottling(client, presetName) {
  const preset = PRESETS[presetName] || PRESETS.none;
  await client.send('Network.enable');
  await client.send('Network.emulateNetworkConditions', preset.conditions);
}

function toLighthouseThrottling(presetName) {
  const preset = PRESETS[presetName] || PRESETS.none;
  if (presetName === 'none' || !preset) {
    return { method: 'provided', throttling: {} };
  }
  const c = preset.conditions;
  return {
    method: 'devtools',
    throttling: {
      requestLatencyMs: c.latency,
      downloadThroughputKbps: c.downloadThroughput > 0 ? BPS_TO_KBPS(c.downloadThroughput) : -1,
      uploadThroughputKbps: c.uploadThroughput > 0 ? BPS_TO_KBPS(c.uploadThroughput) : -1,
      cpuSlowdownMultiplier: 1,
    },
  };
}

function getLabel(presetName) {
  return (PRESETS[presetName] || PRESETS.none).label;
}

module.exports = { PRESETS, applyThrottling, toLighthouseThrottling, getLabel };
