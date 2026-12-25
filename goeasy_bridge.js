const GoEasy = require('goeasy-lite');
const WebSocket = require('ws');

const GOEASY_APPKEY = 'BC-1632b3a68c9f44a894e187a7adbe2e96';
const GOEASY_HOST = 'hangzhou.goeasy.io';
const LOCAL_PORT = 19000;

let channel = process.argv[2];
if (!channel) {
  console.error('缺少 channel 参数');
  process.exit(1);
}

console.log(`[bridge] 订阅频道: ${channel}, 端口: ${LOCAL_PORT}`);

const goeasy = GoEasy.getInstance({
  host: GOEASY_HOST,
  appkey: GOEASY_APPKEY,
  modules: ['pubsub']
});

const wss = new WebSocket.Server({ port: LOCAL_PORT, host: '127.0.0.1' });
let subscribed = false;

function forwardMessage(message) {
  console.log('[bridge] 收到消息:', message.content);
  wss.clients.forEach((client) => {
    if (client.readyState === WebSocket.OPEN) {
      client.send(message.content);
    }
  });
}

wss.on('connection', (ws) => {
  console.log('[bridge] 大屏端已连接');
  ws.on('message', (data) => {
    try {
      const msg = JSON.parse(data.toString());
      if (msg.cmd === 'switch' && msg.channel && msg.channel !== channel) {
        const old = channel;
        channel = msg.channel;
        console.log(`[bridge] 切换频道: ${old} -> ${channel}`);
        if (subscribed) {
          goeasy.pubsub.unsubscribe({ channel: old });
          goeasy.pubsub.subscribe({
            channel: channel,
            onMessage: forwardMessage,
            onSuccess: () => console.log('[bridge] 订阅成功:', channel),
            onFailed: (err) => console.error('[bridge] 订阅失败:', err)
          });
        }
      }
    } catch (e) {}
  });
  ws.on('close', () => console.log('[bridge] 大屏端断开'));
});

goeasy.connect({
  onSuccess: () => {
    console.log('[bridge] GoEasy 连接成功');
    goeasy.pubsub.subscribe({
      channel: channel,
      onMessage: forwardMessage,
      onSuccess: () => {
        subscribed = true;
        console.log('[bridge] 订阅成功:', channel);
      },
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
