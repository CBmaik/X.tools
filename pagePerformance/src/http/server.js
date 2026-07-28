'use strict';

/**
 * 性能测试 API v1（轮询模式）。
 * - 单并发队列
 * - /health features.build = 5
 * - /v1/audits* 新路径；不再提供 /api/audits
 */

const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const { runAudit } = require('../audit');
const { API_BUILD } = require('../config');

const PORT = parseInt(process.env.PORT || '3000', 10);
const BASE_DIR = path.resolve(__dirname, '..', '..');
/** App runtime data root (X.tools sets PERF_DATA_DIR → data/pagePerformance). */
const DATA_DIR = process.env.PERF_DATA_DIR
  ? path.resolve(process.env.PERF_DATA_DIR)
  : BASE_DIR;
const REPORTS_DIR = path.resolve(DATA_DIR, 'reports');
fs.mkdirSync(REPORTS_DIR, { recursive: true });
fs.mkdirSync(path.join(DATA_DIR, '.auth'), { recursive: true });
const MAX_RUNS = 10;
const JOB_TTL_MS = 2 * 60 * 60 * 1000;
const MAX_EVENTS = 50;
const MAX_BODY_BYTES = 1e6;

const ALLOWED_NETWORKS = ['none', 'wifi', '4g', '3g'];
const ALLOWED_FORM_FACTORS = ['mobile', 'desktop'];
const ALLOWED_BROWSER_CHANNELS = ['auto', 'chrome', 'chromium'];
const ALLOWED_AUTH_MODES = ['manual', 'storageState', 'scripted'];

const jobs = new Map();
let activeJobId = null;
const pendingQueue = [];

function generateJobId() {
  return crypto.randomBytes(6).toString('hex');
}

function sweepOldJobs() {
  const cutoff = Date.now() - JOB_TTL_MS;
  for (const [id, j] of jobs) {
    const ref = j.finishedAt || j.queuedAt;
    if (ref < cutoff) jobs.delete(id);
  }
}

function makeJob(options) {
  const jobId = generateJobId();
  const job = {
    id: jobId,
    status: 'queued',
    options,
    queuedAt: Date.now(),
    startedAt: null,
    finishedAt: null,
    events: [],
    nextSeq: 1,
    result: null,
    error: null,
  };
  jobs.set(jobId, job);
  return job;
}

function pushEvent(jobId, event) {
  const job = jobs.get(jobId);
  if (!job) return;
  const seq = job.nextSeq++;
  job.events.push({ ...event, seq });
  if (job.events.length > MAX_EVENTS) {
    job.events = job.events.slice(-MAX_EVENTS);
  }
}

function computeQueuePosition(jobId) {
  if (activeJobId === jobId) return 0;
  const idx = pendingQueue.findIndex((q) => q.jobId === jobId);
  return idx < 0 ? null : idx + 1;
}

function scheduleNext() {
  if (activeJobId) return;
  const next = pendingQueue.shift();
  if (!next) return;
  const job = jobs.get(next.jobId);
  if (!job) {
    scheduleNext();
    return;
  }
  activeJobId = next.jobId;
  job.status = 'running';
  job.startedAt = Date.now();
  const onProgress = (event) => pushEvent(next.jobId, event);

  runAudit(
    { ...next.options, skipFileAuth: true, outputDir: REPORTS_DIR },
    DATA_DIR,
    { onProgress, jobId: next.jobId },
  )
    .then((result) => {
      job.status = 'done';
      job.result = {
        overallPassed: result.overallPassed,
        reportHtml: path.basename(result.reportHtml),
        reportJson: path.basename(result.reportJson),
        summary: result.summary,
      };
      job.finishedAt = Date.now();
    })
    .catch((err) => {
      job.status = 'failed';
      job.error = err && err.message ? err.message : String(err);
      job.finishedAt = Date.now();
      pushEvent(next.jobId, { type: 'job.failed', ts: Date.now(), message: job.error });
    })
    .finally(() => {
      activeJobId = null;
      scheduleNext();
    });
}

function submitJob(options) {
  sweepOldJobs();
  const job = makeJob(options);
  pendingQueue.push({ jobId: job.id, options });
  scheduleNext();
  return job;
}

function jobPublicView(job) {
  return {
    id: job.id,
    status: job.status,
    queuedAt: job.queuedAt,
    startedAt: job.startedAt,
    finishedAt: job.finishedAt,
    options: job.options,
    queuePosition: computeQueuePosition(job.id),
    events: job.events,
    result: job.result,
    error: job.error,
  };
}

function sendJson(res, status, body) {
  const data = JSON.stringify(body);
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': Buffer.byteLength(data),
    'access-control-allow-origin': '*',
    'access-control-allow-headers': 'content-type',
    'access-control-allow-methods': 'GET, POST, OPTIONS',
  });
  res.end(data);
}

function sendError(res, status, message) {
  sendJson(res, status, { error: message });
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    let tooBig = false;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > MAX_BODY_BYTES) {
        tooBig = true;
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      if (tooBig) return reject(new Error('请求体过大（上限 1MB）'));
      const raw = Buffer.concat(chunks).toString('utf8');
      if (!raw) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch (_) {
        reject(new Error('JSON 解析失败'));
      }
    });
    req.on('error', reject);
  });
}

function isUrlAllowed(u) {
  try {
    const parsed = new URL(u);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch (_) {
    return false;
  }
}

function validateAuth(auth) {
  if (auth == null) return null;
  if (typeof auth !== 'object' || Array.isArray(auth)) {
    throw new Error('auth 必须为对象');
  }
  if (auth.username != null || auth.password != null) {
    throw new Error('禁止在请求体中传递明文 username/password，请使用环境变量或手动登录');
  }
  const mode = auth.mode || 'manual';
  if (!ALLOWED_AUTH_MODES.includes(mode)) {
    throw new Error(`auth.mode 无效（允许: ${ALLOWED_AUTH_MODES.join('|')}）`);
  }
  const out = { ...auth, mode };
  if (mode === 'manual' && !out.loginUrl) {
    throw new Error('auth.mode=manual 时 loginUrl 必填');
  }
  if (out.loginUrl && !isUrlAllowed(out.loginUrl)) {
    throw new Error('auth.loginUrl 必须为 http(s) URL');
  }
  return out;
}

function buildOptions(body) {
  const urls = [];
  if (body.url) urls.push(String(body.url));
  if (Array.isArray(body.urls)) urls.push(...body.urls.map(String));
  const cleaned = [...new Set(urls.map((u) => u.trim()).filter(Boolean))];
  if (!cleaned.length) throw new Error('缺少 url / urls');
  for (const u of cleaned) {
    if (!isUrlAllowed(u)) throw new Error(`非法 URL: ${u}`);
  }

  let runs = body.runs != null ? parseInt(body.runs, 10) : 1;
  if (Number.isNaN(runs) || runs < 1) runs = 1;
  if (runs > MAX_RUNS) throw new Error(`runs 上限为 ${MAX_RUNS}`);

  const network = String(body.network || '4g');
  if (!ALLOWED_NETWORKS.includes(network)) {
    throw new Error(`network 无效（允许: ${ALLOWED_NETWORKS.join('|')}）`);
  }

  const formFactor = String(body.formFactor || 'mobile');
  if (!ALLOWED_FORM_FACTORS.includes(formFactor)) {
    throw new Error(`formFactor 无效（允许: ${ALLOWED_FORM_FACTORS.join('|')}）`);
  }

  const browserChannel = String(body.browserChannel || 'auto');
  if (!ALLOWED_BROWSER_CHANNELS.includes(browserChannel)) {
    throw new Error(`browserChannel 无效（允许: ${ALLOWED_BROWSER_CHANNELS.join('|')}）`);
  }

  const auth = validateAuth(body.auth);

  return {
    urls: cleaned,
    runs,
    networkConditions: [network],
    formFactor,
    lighthouse: body.lighthouse !== false,
    trace: body.trace !== false,
    headless: body.headless !== false,
    browserChannel,
    authAuto: body.authAuto !== false,
    ignoreThresholds: !!body.ignoreThresholds,
    openReport: false,
    auth: auth || undefined,
  };
}

function safeJobFile(jobId, name) {
  if (!name || name.includes('..') || name.includes('/') || name.includes('\\')) {
    return null;
  }
  const dir = path.join(REPORTS_DIR, jobId);
  const full = path.join(dir, name);
  if (!full.startsWith(dir + path.sep) && full !== dir) return null;
  return full;
}

function createServer() {
  return http.createServer(async (req, res) => {
    if (req.method === 'OPTIONS') {
      res.writeHead(204, {
        'access-control-allow-origin': '*',
        'access-control-allow-headers': 'content-type',
        'access-control-allow-methods': 'GET, POST, OPTIONS',
      });
      return res.end();
    }

    const url = new URL(req.url || '/', `http://${req.headers.host || 'localhost'}`);
    const pathname = url.pathname;

    try {
      if (req.method === 'GET' && pathname === '/health') {
        return sendJson(res, 200, {
          ok: true,
          activeJob: activeJobId,
          queued: pendingQueue.length,
          jobsTotal: jobs.size,
          features: { auth: true, build: API_BUILD },
        });
      }

      if (req.method === 'GET' && pathname === '/v1/audits') {
        const list = [...jobs.values()]
          .sort((a, b) => b.queuedAt - a.queuedAt)
          .slice(0, 20)
          .map((j) => ({
            id: j.id,
            status: j.status,
            queuedAt: j.queuedAt,
            startedAt: j.startedAt,
            finishedAt: j.finishedAt,
            url: (j.options && j.options.urls && j.options.urls[0]) || null,
            overallPassed: j.result ? j.result.overallPassed : null,
          }));
        return sendJson(res, 200, { jobs: list });
      }

      if (req.method === 'POST' && pathname === '/v1/audits') {
        const body = await readJsonBody(req);
        let options;
        try {
          options = buildOptions(body);
        } catch (e) {
          return sendError(res, 400, e.message);
        }
        const job = submitJob(options);
        return sendJson(res, 202, {
          jobId: job.id,
          status: job.status,
          queuePosition: computeQueuePosition(job.id),
          message: '任务已入队',
        });
      }

      const jobMatch = pathname.match(/^\/v1\/audits\/([^/]+)$/);
      if (req.method === 'GET' && jobMatch) {
        const job = jobs.get(jobMatch[1]);
        if (!job) return sendError(res, 404, '任务不存在');
        return sendJson(res, 200, jobPublicView(job));
      }

      const reportMatch = pathname.match(/^\/v1\/audits\/([^/]+)\/report$/);
      if (req.method === 'GET' && reportMatch) {
        const job = jobs.get(reportMatch[1]);
        if (!job) return sendError(res, 404, '任务不存在');
        if (job.status !== 'done' || !job.result || !job.result.reportHtml) {
          return sendError(res, 404, '报告尚未就绪');
        }
        const filePath = safeJobFile(job.id, job.result.reportHtml);
        if (!filePath || !fs.existsSync(filePath)) {
          return sendError(res, 404, '报告文件不存在');
        }
        const html = fs.readFileSync(filePath);
        res.writeHead(200, {
          'content-type': 'text/html; charset=utf-8',
          'content-length': html.length,
          'access-control-allow-origin': '*',
        });
        return res.end(html);
      }

      const fileMatch = pathname.match(/^\/v1\/audits\/([^/]+)\/files\/([^/]+)$/);
      if (req.method === 'GET' && fileMatch) {
        const jobId = fileMatch[1];
        const name = decodeURIComponent(fileMatch[2]);
        if (!jobs.has(jobId)) return sendError(res, 404, '任务不存在');
        const filePath = safeJobFile(jobId, name);
        if (!filePath || !fs.existsSync(filePath)) {
          return sendError(res, 404, '文件不存在');
        }
        const buf = fs.readFileSync(filePath);
        const ext = path.extname(name).toLowerCase();
        const ctype =
          ext === '.html' ? 'text/html; charset=utf-8'
            : ext === '.json' ? 'application/json; charset=utf-8'
              : 'application/octet-stream';
        res.writeHead(200, {
          'content-type': ctype,
          'content-length': buf.length,
          'access-control-allow-origin': '*',
        });
        return res.end(buf);
      }

      return sendError(res, 404, 'Not Found');
    } catch (e) {
      console.error('HTTP handler error:', e);
      return sendError(res, 500, e.message || 'Internal Server Error');
    }
  });
}

module.exports = {
  createServer,
  PORT,
  buildOptions,
  validateAuth,
  API_BUILD,
};
