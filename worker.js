// shout-server —— 教室远程喊话中转服务（Cloudflare Worker + Durable Objects）
// 协议与原 Sealos 中转保持一致：
//   大屏端 WebSocket 连接 /ws，发送 {"action":"room_hello","room_id":"高一1班"}
//   服务端回复 {"type":"room_ok","room_id":"..."}
//   老师端 POST /shout {"key":"...","rooms":["高一1班",...],"text":"...","sender":"..."}
//   对应班级大屏收到 {"type":"shout","text":"...","sender":"..."}

const SEND_KEY = "435e8ed086c8f96b7a16c04a543f0eab"; // 老师端发送密钥，与 teacher.py 保持一致
const MAX_TEXT_LEN = 500; // 喊话文本最大长度
const MAX_ROOMS = 64; // 单次最多发送班级数

// 全校共用一个 Durable Object 实例，内部按 room_id 区分大屏连接
export class ShoutRoom {
  constructor(ctx, env) {
    this.ctx = ctx;
    this.env = env;
  }

  async fetch(request) {
    const url = new URL(request.url);

    // 大屏端 WebSocket 接入
    if (url.pathname === "/ws") {
      if (request.headers.get("Upgrade") !== "websocket") {
        return new Response("expected websocket", { status: 426 });
      }
      const pair = new WebSocketPair();
      // 使用 Hibernation API，空闲时不计费
      this.ctx.acceptWebSocket(pair[1]);
      return new Response(null, { status: 101, webSocket: pair[0] });
    }

    // 老师端喊话广播（仅 Worker 内部调用）
    if (url.pathname === "/broadcast" && request.method === "POST") {
      const { rooms, text, sender } = await request.json();
      const payload = JSON.stringify({ type: "shout", text, sender: sender || "" });
      const roomSet = new Set(rooms);
      const delivered = {};
      for (const ws of this.ctx.getWebSockets()) {
        let att = null;
        try { att = ws.deserializeAttachment(); } catch (e) {}
        const room = att && att.room;
        if (room && roomSet.has(room)) {
          try {
            ws.send(payload);
            delivered[room] = (delivered[room] || 0) + 1;
          } catch (e) {}
        }
      }
      return Response.json({ ok: true, delivered });
    }

    return new Response("not found", { status: 404 });
  }

  async webSocketMessage(ws, message) {
    try {
      const msg = JSON.parse(message);
      if (msg.action === "room_hello" && msg.room_id) {
        ws.serializeAttachment({ room: String(msg.room_id) });
        ws.send(JSON.stringify({ type: "room_ok", room_id: msg.room_id }));
      } else if (msg.action === "ping") {
        ws.send(JSON.stringify({ type: "pong" }));
      }
    } catch (e) {}
  }

  async webSocketClose(ws, code, reason, wasClean) {
    try { ws.close(code, reason); } catch (e) {}
  }

  async webSocketError(ws, error) {
    try { ws.close(1011, "error"); } catch (e) {}
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/healthz") {
      return new Response("ok");
    }

    // 大屏端 WebSocket 入口
    if (url.pathname === "/ws") {
      const stub = env.ROOMS.get(env.ROOMS.idFromName("global"));
      return stub.fetch(new Request("https://do/ws", { headers: request.headers }));
    }

    // 老师端发送喊话
    if (url.pathname === "/shout" && request.method === "POST") {
      let body;
      try { body = await request.json(); } catch (e) {
        return Response.json({ ok: false, error: "invalid json" }, { status: 400 });
      }
      if (body.key !== SEND_KEY) {
        return Response.json({ ok: false, error: "forbidden" }, { status: 403 });
      }
      const rooms = Array.isArray(body.rooms) ? body.rooms.map(String) : [];
      const text = typeof body.text === "string" ? body.text.trim() : "";
      const sender = typeof body.sender === "string" ? body.sender : "";
      if (!rooms.length || rooms.length > MAX_ROOMS) {
        return Response.json({ ok: false, error: "rooms invalid" }, { status: 400 });
      }
      if (!text || text.length > MAX_TEXT_LEN) {
        return Response.json({ ok: false, error: "text invalid" }, { status: 400 });
      }
      const stub = env.ROOMS.get(env.ROOMS.idFromName("global"));
      const res = await stub.fetch("https://do/broadcast", {
        method: "POST",
        body: JSON.stringify({ rooms, text, sender }),
      });
      const result = await res.json();
      return Response.json({ ok: true, delivered: result.delivered });
    }

    return new Response("shout-server is running");
  },
};