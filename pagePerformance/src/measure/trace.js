'use strict';

const fs = require('fs');

const TRACE_STOP_TIMEOUT_MS = 15000;

async function getPerformanceMetrics(client) {
  try {
    await client.send('Performance.enable');
  } catch (e) {
    console.warn(`   ⚠ Performance.enable 失败: ${e.message}`);
  }
  const { metrics } = await client.send('Performance.getMetrics');
  const m = Object.fromEntries(metrics.map((x) => [x.name, x.value]));
  return {
    Nodes: m.Nodes ?? null,
    Documents: m.Documents ?? null,
    JSEventListeners: m.JSEventListeners ?? null,
    LayoutCount: m.LayoutCount ?? null,
    RecalcStyleCount: m.RecalcStyleCount ?? null,
    LayoutDuration: m.LayoutDuration ?? null,
    RecalcStyleDuration: m.RecalcStyleDuration ?? null,
    ScriptDuration: m.ScriptDuration ?? null,
    TaskDuration: m.TaskDuration ?? null,
    JSHeapUsedSize: m.JSHeapUsedSize ?? null,
    JSHeapTotalSize: m.JSHeapTotalSize ?? null,
  };
}

async function startTrace(client, outPath) {
  const stream = fs.createWriteStream(outPath);
  let firstBatch = true;
  let streamError = null;
  stream.on('error', (e) => {
    streamError = e;
    console.warn(`   ⚠ Trace 写流出错: ${e.message}`);
  });

  stream.write('{"traceEvents":[');

  const onData = (payload) => {
    if (payload && Array.isArray(payload.value) && payload.value.length) {
      if (streamError) return;
      const chunk = (firstBatch ? '' : ',') + payload.value.map((e) => JSON.stringify(e)).join(',');
      firstBatch = false;
      stream.write(chunk);
    }
  };
  client.on('Tracing.dataCollected', onData);

  await client.send('Tracing.start', {
    transferMode: 'ReportEvents',
    categories: [
      'devtools.timeline',
      'disabled-by-default-devtools.timeline',
      'disabled-by-default-devtools.timeline.frame',
      'disabled-by-default-devtools.screenshot',
      'blink.user_timing',
      'latencyInfo',
    ].join(','),
  });

  return async function stop() {
    let timedOut = false;
    const done = new Promise((resolve) => {
      const timer = setTimeout(() => {
        timedOut = true;
        resolve();
      }, TRACE_STOP_TIMEOUT_MS);
      client.once('Tracing.tracingComplete', () => {
        clearTimeout(timer);
        resolve();
      });
    });
    try {
      await client.send('Tracing.end');
    } catch (e) {
      console.warn(`   ⚠ Tracing.end 失败: ${e.message}`);
    }
    await done;
    client.off('Tracing.dataCollected', onData);
    await new Promise((resolve) => {
      stream.end(']}', () => resolve());
    });
    if (timedOut) {
      console.warn(`   ⚠ Trace 停止超时（${TRACE_STOP_TIMEOUT_MS}ms），已放弃完整 trace`);
      return null;
    }
    return streamError ? null : outPath;
  };
}

module.exports = { getPerformanceMetrics, startTrace, TRACE_STOP_TIMEOUT_MS };
