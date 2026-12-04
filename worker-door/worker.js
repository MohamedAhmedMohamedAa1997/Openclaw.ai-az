// museclaw-door: Cloudflare Worker front door for the Muse-Claw bridge.
//
// TRANSPORT: a Cloudflare Durable Object (SQLite-backed, WebSocket
// hibernation) holds ONE persistent WebSocket from a small relay client on
// the VM. Every app request goes through the relay FIRST; if no VM is
// connected (or the relay fails before the bridge sees the request) it falls
// back to the serveo tunnel (see SERVEO FALLBACK below). The relay carries
// full HTTP (method/path/headers/body, incl. the app's auth header) AND the
// desktop WebSocket (/desktop/ws/<ticket>) — noVNC frames are piped through
// the DO to the VM and on to the bridge's WS proxy.
//
// GitHub: the RELAY path never touches GitHub. The ONLY GitHub user left is
// the serveo fallback (live.json). At cutover: (1) rebuild the app once with
// this Worker URL baked in (no pointer fetch), (2) delete serveoFetch() +
// fetchPointer/resolveUrl + the fallback call in fetch(), (3) make the repo
// private. Until then serveo stays as the fallback.
//
// Auth: the VM relay client proves itself with X-Relay-Secret ==
// env.RELAY_SECRET (a Worker secret; value = the bridge token, set via API,
// never in this file). The bridge token itself is never logged.
import { DurableObject } from "cloudflare:workers";

const POINTER_API =
  "https://api.github.com/repos/MohamedAhmedMohamedAa1997/Openclaw.ai-az/contents/live.json";
const POINTER_RAW =
  "https://raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/live.json";
const CACHE_TTL_MS = 60_000;
const RELAY_ID_NAME = "relay";
const ACK_TIMEOUT_MS = 3000; // VM must ack a request within this long
const RESP_TIMEOUT_MS = 35000; // bridge terminal calls cap at 30 s

let cached = { url: null, at: 0 };

// ---------------------------------------------------------------- base64 --
function b64encode(buf) {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  let s = "";
  const CHUNK = 0x8000;
  for (let i = 0; i < bytes.length; i += CHUNK) {
    s += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
  }
  return btoa(s);
}
function b64decode(b64) {
  if (!b64) return new ArrayBuffer(0);
  const s = atob(b64);
  const bytes = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) bytes[i] = s.charCodeAt(i);
  return bytes.buffer;
}

// ================================================== SERVEO FALLBACK =======
// Everything GitHub-related lives in this block. It is the pre-relay
// behaviour, kept verbatim, and is ONLY used when the relay has no VM.
// DELETE AT CUTOVER (with the fallback call in fetch() below): the relay
// path above never calls any of this, so after deletion the Worker makes
// zero GitHub requests and the repo can go private.
async function fetchPointer() {
  // GitHub Contents API: fresh (not raw-CDN-cached). Unauthenticated limit
  // is 60/hr; we only call it when the cache is stale or after a 502.
  try {
    const r = await fetch(POINTER_API, {
      headers: { Accept: "application/vnd.github+json", "User-Agent": "museclaw-door" },
    });
    if (r.ok) {
      const j = await r.json();
      const text = atob(j.content.replace(/\n/g, ""));
      const d = JSON.parse(text);
      if (d.url) return d.url.trim().replace(/\/$/, "");
    }
  } catch (e) {
    // fall through to the raw pointer
  }
  const r2 = await fetch(POINTER_RAW, { cf: { cacheTtl: 30 } });
  if (!r2.ok) throw new Error("pointer fetch failed: " + r2.status);
  const d2 = await r2.json();
  return d2.url.trim().replace(/\/$/, "");
}

async function resolveUrl(force) {
  const now = Date.now();
  if (!force && cached.url && now - cached.at < CACHE_TTL_MS) return cached.url;
  const url = await fetchPointer();
  cached = { url, at: now };
  return url;
}

function forwardHeaders(headers) {
  const h = new Headers(headers);
  h.delete("host");
  h.delete("cf-connecting-ip");
  h.delete("cf-ipcountry");
  h.delete("cf-ray");
  h.delete("cf-visitor");
  // serveo's browser-warning interstitial: never show it to the app.
  h.set("serveo-skip-browser-warning", "true");
  return h;
}

async function proxyOnce(request, base, bodyBuf) {
  const u = new URL(request.url);
  const target = base + u.pathname + u.search;
  const init = {
    method: request.method,
    headers: forwardHeaders(request.headers),
    redirect: "manual",
  };
  if (bodyBuf !== null) init.body = bodyBuf;
  return fetch(target, init);
}

async function serveoFetch(request, bodyBuf) {
  let base;
  try {
    base = await resolveUrl(false);
  } catch (e) {
    return new Response("door: cannot resolve tunnel URL", { status: 502 });
  }
  let res = await proxyOnce(request, base, bodyBuf);
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    // Tunnel rotated or edge dropped: re-resolve fresh and retry once.
    try {
      const fresh = await resolveUrl(true);
      res = await proxyOnce(request, fresh, bodyBuf);
    } catch (e) {
      // keep the first (502) response below
    }
  }
  return res;
}
// =============================================== END SERVEO FALLBACK =======

// ------------------------------------------------------- Durable Object ---
// One instance (idFromName("relay")) is the rendezvous point. It holds:
//  - the VM control socket (attachment {kind:"vm"}), replaced on new connect
//  - app WebSocket sessions (attachment {kind:"app", session})
//  - in-flight HTTP requests (id -> {resolve, reject, acked, timers})
// WebSocket hibernation: when idle the DO is evicted from memory; sockets
// stay connected and the constructor restores them from getWebSockets() +
// deserializeAttachment(). In-flight requests keep the DO awake, so the
// pending map never has to survive hibernation.
export class Relay extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.ctx = ctx;
    this.env = env;
    this.pending = new Map();
    this.sessions = new Map();
    this.nextId = 1;
    this.nextSession = 1;
    this.ctx.getWebSockets().forEach((ws) => {
      const att = ws.deserializeAttachment();
      if (att) this.sessions.set(ws, att);
    });
  }

  vmSocket() {
    for (const ws of this.ctx.getWebSockets()) {
      const att = this.sessions.get(ws) || ws.deserializeAttachment();
      if (att && att.kind === "vm") return ws;
    }
    return null;
  }

  appSocket(session) {
    for (const ws of this.ctx.getWebSockets()) {
      const att = this.sessions.get(ws) || ws.deserializeAttachment();
      if (att && att.kind === "app" && att.session === session) return ws;
    }
    return null;
  }

  sendVm(obj) {
    const vm = this.vmSocket();
    if (!vm) return false;
    try {
      vm.send(JSON.stringify(obj));
      return true;
    } catch (e) {
      return false;
    }
  }

  unavailable() {
    return new Response("relay unavailable", {
      status: 503,
      headers: { "X-Relay-Unavailable": "1" },
    });
  }

  async fetch(request) {
    const url = new URL(request.url);
    const upgrade = request.headers.get("Upgrade");
    const wsUpgrade =
      upgrade === "websocket" ||
      request.headers.get("X-Relay-Upgrade") === "websocket";

    // --- VM relay client connecting (Worker already checked the secret) ---
    if (url.pathname === "/__relay") {
      if (!wsUpgrade) return new Response("expected websocket", { status: 400 });
      const pair = new WebSocketPair();
      const client = pair[0];
      const server = pair[1];
      // Replace any stale VM socket.
      for (const ws of this.ctx.getWebSockets()) {
        const att = this.sessions.get(ws) || ws.deserializeAttachment();
        if (att && att.kind === "vm") {
          try {
            ws.close(1000, "replaced");
          } catch (e) {}
          this.sessions.delete(ws);
        }
      }
      this.ctx.acceptWebSocket(server);
      server.serializeAttachment({ kind: "vm" });
      this.sessions.set(server, { kind: "vm" });
      return new Response(null, { status: 101, webSocket: client });
    }

    // --- App WebSocket (desktop noVNC) through the relay ---
    if (wsUpgrade) {
      const vm = this.vmSocket();
      if (!vm) return this.unavailable();
      const session = this.nextSession++;
      const pair = new WebSocketPair();
      const client = pair[0];
      const server = pair[1];
      this.ctx.acceptWebSocket(server);
      server.serializeAttachment({ kind: "app", session });
      this.sessions.set(server, { kind: "app", session });
      if (!this.sendVm({ type: "ws-open", session, path: url.pathname + url.search })) {
        try {
          server.close(1011, "relay lost");
        } catch (e) {}
        this.sessions.delete(server);
        return this.unavailable();
      }
      // Echo the subprotocol the client asked for (noVNC asks "binary").
      // Without Sec-WebSocket-Protocol in the 101, strict WS clients reject
      // the handshake as invalid and the desktop never connects — the bridge
      // and websockify behind the relay are fine, the 101 was the defect.
      const headers = {};
      const offered = request.headers.get("Sec-WebSocket-Protocol") || "";
      const first = offered.split(",")[0].trim();
      if (first) headers["Sec-WebSocket-Protocol"] = first;
      return new Response(null, { status: 101, webSocket: client, headers });
    }

    // --- Plain HTTP through the relay ---
    const vm = this.vmSocket();
    if (!vm) return this.unavailable();
    const id = this.nextId++;
    let bodyB64 = "";
    if (request.method !== "GET" && request.method !== "HEAD") {
      bodyB64 = b64encode(await request.arrayBuffer());
    }
    const headers = {};
    request.headers.forEach((v, k) => {
      headers[k] = v;
    });
    const envelope = {
      type: "req",
      id,
      method: request.method,
      path: url.pathname + url.search,
      headers,
      body_b64: bodyB64,
    };
    const result = await new Promise((resolve) => {
      const p = { resolve, acked: false, ackTimer: 0, resTimer: 0 };
      p.ackTimer = setTimeout(() => {
        if (!p.acked) {
          this.pending.delete(id);
          resolve({ ok: false, reason: "unavailable" });
        }
      }, ACK_TIMEOUT_MS);
      p.resTimer = setTimeout(() => {
        this.pending.delete(id);
        resolve({ ok: false, reason: p.acked ? "acked" : "unavailable" });
      }, RESP_TIMEOUT_MS);
      this.pending.set(id, p);
      if (!this.sendVm(envelope)) {
        clearTimeout(p.ackTimer);
        clearTimeout(p.resTimer);
        this.pending.delete(id);
        resolve({ ok: false, reason: "unavailable" });
      }
    });
    if (!result.ok) {
      if (result.reason === "acked") {
        return new Response("relay timeout", {
          status: 502,
          headers: { "X-Relay-Acked": "1" },
        });
      }
      return this.unavailable();
    }
    const r = result.res;
    const outHeaders = {};
    for (const [k, v] of Object.entries(r.headers || {})) {
      const lk = k.toLowerCase();
      if (lk === "content-length" || lk === "transfer-encoding" || lk === "connection") continue;
      outHeaders[k] = v;
    }
    return new Response(b64decode(r.body_b64 || ""), {
      status: r.status,
      headers: outHeaders,
    });
  }

  async webSocketMessage(ws, message) {
    const att = this.sessions.get(ws) || ws.deserializeAttachment();
    if (!att) return;
    if (att.kind === "vm") {
      let obj;
      try {
        obj = JSON.parse(
          typeof message === "string" ? message : new TextDecoder().decode(message),
        );
      } catch (e) {
        return;
      }
      if (obj.type === "ping") {
        try {
          ws.send(JSON.stringify({ type: "pong" }));
        } catch (e) {}
      } else if (obj.type === "ack") {
        const p = this.pending.get(obj.id);
        if (p) {
          p.acked = true;
          clearTimeout(p.ackTimer);
        }
      } else if (obj.type === "res") {
        const p = this.pending.get(obj.id);
        if (p) {
          clearTimeout(p.ackTimer);
          clearTimeout(p.resTimer);
          this.pending.delete(obj.id);
          p.resolve({ ok: true, res: obj });
        }
      } else if (obj.type === "err") {
        const p = this.pending.get(obj.id);
        if (p) {
          clearTimeout(p.ackTimer);
          clearTimeout(p.resTimer);
          this.pending.delete(obj.id);
          p.resolve({ ok: false, reason: "acked" });
        }
      } else if (obj.type === "ws-frame") {
        const app = this.appSocket(obj.session);
        if (app) {
          try {
            app.send(b64decode(obj.data_b64 || ""));
          } catch (e) {}
        }
      } else if (obj.type === "ws-close") {
        const app = this.appSocket(obj.session);
        if (app) {
          try {
            app.close(1000, "closed");
          } catch (e) {}
          this.sessions.delete(app);
        }
      }
    } else if (att.kind === "app") {
      // Frame from the app's WebSocket: forward to the VM.
      let dataB64;
      if (typeof message === "string") {
        dataB64 = b64encode(new TextEncoder().encode(message));
      } else {
        dataB64 = b64encode(message);
      }
      this.sendVm({ type: "ws-frame", session: att.session, data_b64: dataB64 });
    }
  }

  async webSocketClose(ws, code, reason, wasClean) {
    const att = this.sessions.get(ws) || ws.deserializeAttachment();
    this.sessions.delete(ws);
    if (!att) return;
    if (att.kind === "vm") {
      // VM gone: fail everything pending (acked -> 502, else 503) and
      // drop the app sockets so the phone can reconnect (via serveo).
      for (const [id, p] of this.pending) {
        clearTimeout(p.ackTimer);
        clearTimeout(p.resTimer);
        this.pending.delete(id);
        p.resolve({ ok: false, reason: p.acked ? "acked" : "unavailable" });
      }
      for (const other of this.ctx.getWebSockets()) {
        const oatt = this.sessions.get(other) || other.deserializeAttachment();
        if (oatt && oatt.kind === "app") {
          try {
            other.close(1011, "relay lost");
          } catch (e) {}
          this.sessions.delete(other);
        }
      }
    } else if (att.kind === "app") {
      this.sendVm({ type: "ws-close", session: att.session });
    }
  }

  async webSocketError(ws, error) {
    await this.webSocketClose(ws, 1011, "error", false);
  }
}

// ------------------------------------------------------------- Worker -----
export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    // VM relay client connect (secret-gated; the DO trusts this Worker).
    if (url.pathname === "/__relay") {
      if (request.headers.get("Upgrade") !== "websocket") {
        return new Response("expected websocket", { status: 400 });
      }
      if (!env.RELAY_SECRET || request.headers.get("X-Relay-Secret") !== env.RELAY_SECRET) {
        return new Response("unauthorized", { status: 401 });
      }
      if (!env.RELAY_DO) return new Response("relay not configured", { status: 503 });
      const id = env.RELAY_DO.idFromName(RELAY_ID_NAME);
      return env.RELAY_DO.get(id).fetch(request);
    }

    // Read the body once, up front: the DO consumes the clone, and the
    // serveo fallback below needs the same bytes if the relay fails.
    let bodyBuf = null;
    if (request.method !== "GET" && request.method !== "HEAD") {
      bodyBuf = await request.arrayBuffer();
    }

    // Relay first for everything else (HTTP + app WebSockets).
    if (env.RELAY_DO) {
      try {
        // Clone with the buffered body.
        // X-Relay-Upgrade marks WS upgrades (the Request constructor may
        // strip the Upgrade header; the DO checks both).
        const headers = new Headers(request.headers);
        if (request.headers.get("Upgrade") === "websocket") {
          headers.set("X-Relay-Upgrade", "websocket");
        }
        const init = {
          method: request.method,
          headers,
          redirect: "manual",
        };
        if (bodyBuf !== null) init.body = bodyBuf;
        const relayReq = new Request(request.url, init);
        const id = env.RELAY_DO.idFromName(RELAY_ID_NAME);
        const res = await env.RELAY_DO.get(id).fetch(relayReq);
        if (res.status === 503 && res.headers.get("X-Relay-Unavailable")) {
          // No VM (or no ack): fall through to serveo.
        } else if (
          res.status === 502 &&
          res.headers.get("X-Relay-Acked") &&
          (request.method === "GET" || request.method === "HEAD")
        ) {
          // VM acked but the response was lost; idempotent reads may retry
          // via serveo. Writes return the 502 (never double-execute).
        } else {
          if (res.status === 101) return res;
          // Buffer the body here: the DO may hibernate as soon as its
          // fetch() returns, which cuts a body streamed straight from the
          // DO short (vnc.html truncated at ~10 KB of 15 KB). Reading the
          // body now keeps the DO alive for the transfer, and the Worker
          // owns the bytes from here, so the DO can sleep safely.
          const buf = await res.arrayBuffer();
          return new Response(buf, { status: res.status, headers: res.headers });
        }
      } catch (e) {
        // DO error: fall through to serveo.
      }
    }

    // SERVEO FALLBACK — delete at cutover (see block above).
    return serveoFetch(request, bodyBuf);
  },
};
