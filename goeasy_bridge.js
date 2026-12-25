// goeasy_bridge.js
// 本地桥接：Node.js 用 GoEasy SDK 订阅频道，通过本地 WebSocket 转发给 Python 大屏端
// 启动方式：node goeasy_bridge.js <channel>   例如：node goeasy_bridge.js g1_1

const GoEasyPkg = require('goeasy-sdk');
const WebSocket = require('ws');

const GOEASY_APPKEY = 'BC-1632b3a68c9f44a894e187a7adbe2e96';
const GOEASY_HOST = 'hangzhou.goeasy.io';
const LOCAL_PORT = 19000;

const channel = process.argv[2];
if (!channel) {
  console.error('缺少 channel 参数，用法：node goeasy_bridge.js g1_1');
  process.exit(1);
}

console.log(`[bridge] 订阅频道: ${channel}, 本地 WebSocket 端口: ${LOCAL_PORT}`);

// 兼容不同版本的 goeasy-sdk 导出方式
const GoEasyClass = GoEasyPkg.GoEasy || GoEasyPkg;
const goeasy = new GoEasyClass({
  host: GOEASY_HOST,
  appkey: GOEASY_APPKEY,
  modules: ['pubsub']
});

const wss = new WebSocket.Server({ port: LOCAL_PORT, host: '127.0.0.1' });

wss.on('connection', (ws) => {
  console.log('[bridge] Python 大屏端已连接');
  ws.on('close', () => console.log('[bridge] Python 大屏端断开'));
});

goeasy.connect({
  onSuccess: () => {
    console.log('[bridge] GoEasy 连接成功');
    goeasy.pubsub.subscribe({
      channel: channel,
      onMessage: (message) => {
        console.log('[bridge] 收到消息:', message.content);
        wss.clients.forEach((client) => {
          if (client.readyState === WebSocket.OPEN) {
            client.send(message.content);
          }
        });
      },
      onSuccess: () => console.log('[bridge] 订阅成功:', channel),
      onFailed: (err) => console.error('[bridge] 订阅失败:', err)
    });
  },
  onFailed: (err) => console.error('[bridge] GoEasy 连接失败:', err)
});

process.on('SIGINT', () => {
  try { goeasy.disconnect(); } catch (e) {}
  wss.close();
  process.exit(0);
});
