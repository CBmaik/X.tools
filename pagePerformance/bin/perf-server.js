#!/usr/bin/env node
'use strict';

const { createServer, PORT } = require('../src/http/server');

const server = createServer();

server.on('error', (e) => {
  if (e.code === 'EADDRINUSE') {
    console.error(`❌ 端口 ${PORT} 已被占用，请通过 PORT 环境变量指定其他端口`);
  } else {
    console.error('❌ 服务启动失败:', e.message);
  }
  process.exit(1);
});

server.listen(PORT, () => {
  console.log(`🚀 前端性能测试 API 服务已启动: http://localhost:${PORT}`);
  console.log('   POST /v1/audits             提交测试任务');
  console.log('   GET  /v1/audits             列出近期任务');
  console.log('   GET  /v1/audits/:id         查询任务状态/事件/结果');
  console.log('   GET  /v1/audits/:id/report  获取 HTML 报告');
  console.log('   GET  /v1/audits/:id/files/:name  下载产物');
  console.log('   GET  /health                健康检查 (build=5)');
  console.log('   单并发执行；已完成任务保留 2 小时');
});

let shuttingDown = false;
function shutdown(sig) {
  if (shuttingDown) return;
  shuttingDown = true;
  console.log(`\n收到 ${sig}，正在关闭服务（等待在途任务）...`);
  server.close(() => {
    console.log('服务已关闭');
    process.exit(0);
  });
  setTimeout(() => {
    console.warn('强制退出（仍有任务未完成）');
    process.exit(0);
  }, 3000).unref();
}

process.on('SIGTERM', () => shutdown('SIGTERM'));
process.on('SIGINT', () => shutdown('SIGINT'));
