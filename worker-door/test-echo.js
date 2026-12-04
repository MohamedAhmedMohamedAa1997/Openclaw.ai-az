// Minimal WebSocket echo endpoint — feasibility probe for the DO relay.
// GET returns JSON; any WebSocket upgrade is accepted and echoed verbatim
// (text and binary). No Durable Object, no secrets, no GitHub.
export default {
  async fetch(request) {
    const url = new URL(request.url);
    if (request.headers.get("Upgrade") === "websocket") {
      const pair = new WebSocketPair();
      const client = pair[0];
      const server = pair[1];
      server.accept();
      server.addEventListener("message", (ev) => {
        server.send(ev.data);
      });
      return new Response(null, { status: 101, webSocket: client });
    }
    return new Response(JSON.stringify({ ok: true, path: url.pathname }), {
      headers: { "Content-Type": "application/json" },
    });
  },
};
