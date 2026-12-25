const GoEasy = require('goeasy-lite');
const WebSocket = require('ws');
const fs = require('fs');
const path = require('path');

const GOEASY_APPKEY = 'BC-1632b3a68c9f44a894e187a7adbe2e96';
const GOEASY_HOST = 'hangzhou.goeasy.io';

const channel = process.argv[2];
const startPort = parseInt(process.argv[3] || '19000', 10);
const portFile = process.argv[4] || path.join(process.cwd(), 'bridge_port.txt');

if (!channel) {
  console.error('缺少 channel 参数');
  process.exit(1);
}

function listenOnPort(port, maxTry = 100) {
  return new Promise((resolve, reject) => {
    let attempt = 0;
    const tryListen = (p) => {
      const wss = new WebSocket.Server({ port: p, host: '127.0.0.1' });
      wss.once('listening', () => resolve({ wss, port: p }));
      wss.once('error', (err) => {
        if (err.code === 'EADDRINUSE' && attempt < maxTry) {
          attempt++;
          tryListen(p + 1);
        } else {
          reject(err);
        }
      });
    };
    tryListen(port);
  });
}

(async () => {
  try {
    const { wss, port } = await listenOnPort(startPort);
    try {
      fs.writeFileSync(portFile, String(port), 'utf8');
    } catch (e) {}
    console.log(`[bridge] 订阅频道: ${channel}, 端口: ${port}`);

    const goeasy = GoEasy.getInstance({
      host: GOEASY_HOST,
      appkey: GOEASY_APPKEY,
      modules: ['pubsub']
    });

    let subscribed = false;
    let currentChannel = channel;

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
          if (msg.cmd === 'switch' && msg.channel && msg.channel !== currentChannel) {
            const old = currentChannel;
            currentChannel = msg.channel;
            console.log(`[bridge] 切换频道: ${old} -> ${currentChannel}`);
            if (subscribed) {
              goeasy.pubsub.unsubscribe({ channel: old });
              goeasy.pubsub.subscribe({
                channel: currentChannel,
                onMessage: forwardMessage,
                onSuccess: () => console.log('[bridge] 订阅成功:', currentChannel),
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
          channel: currentChannel,
          onMessage: forwardMessage,
          onSuccess: () => {
            subscribed = true;
            console.log('[bridge] 订阅成功:', currentChannel);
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
  } catch (err) {
    console.error('[bridge] 启动失败:', err);
    process.exit(1);
  }
})();
