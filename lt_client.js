// Minimal localtunnel client (no dependencies).
// Why this exists: the stock `lt` CLI cannot run in this sandbox — its axios
// allocation request ignores/fails against the egress HTTP proxy (Node 24
// rejects axios's proxy Host header), so it retries forever with no socket.
// This client does the same protocol with plain Node APIs:
//   1. GET https://localtunnel.me/<subdomain> via global fetch, which honours
//      NODE_USE_ENV_PROXY=1 (the sandbox egress proxy) -> {id, port, url}.
//   2. Open max_conn_count plain-TCP connections to localtunnel.me:<port> and
//      pipe each one to the local bridge on 127.0.0.1:18791 (exactly what the
//      stock client's TunnelCluster does — no handshake bytes from the client).
//   3. Re-open a connection whenever the server closes one; re-allocate if the
//      allocation fails. Writes the public URL to tunnel_url.txt on allocation.
const net = require('net');
const fs = require('fs');
const path = require('path');

const SUBDOMAIN = process.env.LT_SUBDOMAIN || 'museclaw';
const LOCAL_HOST = '127.0.0.1';
const LOCAL_PORT = parseInt(process.env.LT_LOCAL_PORT || '18791', 10);
const ALLOC_HOST = process.env.LT_HOST || 'https://localtunnel.me';
const URL_FILE = process.env.TUNNEL_URL_FILE ||
  path.join(__dirname, 'tunnel_url.txt');
const EXPECTED_URL = `https://${SUBDOMAIN}.loca.lt`;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (...a) => console.log(new Date().toISOString(), ...a);

async function allocate() {
  for (;;) {
    try {
      const res = await fetch(`${ALLOC_HOST}/${SUBDOMAIN}`, {
        headers: { 'User-Agent': 'museclaw-tunnel/1.0' },
        signal: AbortSignal.timeout(20000),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const body = await res.json();
      if (body.id !== SUBDOMAIN) {
        throw new Error(`subdomain not granted: ${JSON.stringify(body)}`);
      }
      if (!body.port) throw new Error(`no port in: ${JSON.stringify(body)}`);
      const url = body.url || EXPECTED_URL;
      if (url !== EXPECTED_URL) {
        throw new Error(`unexpected url ${url}, expected ${EXPECTED_URL}`);
      }
      fs.writeFileSync(URL_FILE, url + '\n');
      log(`allocated ${url} remote_port=${body.port} max_conn=${body.max_conn_count || 1}`);
      return body;
    } catch (e) {
      log(`allocate failed: ${e.message} — retry in 5s`);
      await sleep(5000);
    }
  }
}

function openTunnel(info, remoteHost) {
  const remote = net.connect({ host: remoteHost, port: info.port });
  remote.setKeepAlive(true);
  let local = null;
  let dead = false;

  const reopen = () => {
    if (dead) return;
    dead = true;
    try { remote.destroy(); } catch (_) {}
    try { if (local) local.destroy(); } catch (_) {}
    log('tunnel connection closed — reopening in 2s');
    setTimeout(() => openTunnel(info, remoteHost), 2000);
  };

  const connLocal = () => {
    if (remote.destroyed || dead) return;
    remote.pause();
    local = net.connect({ host: LOCAL_HOST, port: LOCAL_PORT });
    local.once('error', (err) => {
      log(`local connect error: ${err.message}`);
      try { local.destroy(); } catch (_) {}
      if (err.code === 'ECONNREFUSED' && !remote.destroyed && !dead) {
        setTimeout(connLocal, 1000);
      } else if (!dead) {
        remote.end();
      }
    });
    local.once('connect', () => {
      remote.resume();
      // Pure pipe (stock client only rewrites Host when a local_host is set;
      // the bridge does not vhost, so no rewrite is needed).
      remote.pipe(local).pipe(remote);
    });
    local.once('close', () => {
      // Server normally closes the remote side after each request; nothing to do.
    });
  };

  remote.once('connect', () => {
    log(`tunnel TCP connected ${remoteHost}:${info.port} -> ${LOCAL_HOST}:${LOCAL_PORT}`);
    connLocal();
  });
  remote.once('error', (err) => {
    log(`remote error: ${err.message}`);
    if (err.code === 'ECONNREFUSED') reopen();
    else remote.end();
  });
  remote.once('close', reopen);
  remote.on('data', (data) => {
    const m = data.toString().match(/^(\w+) (\S+)/);
    if (m) log(`request ${m[1]} ${m[2]}`);
  });
}

(async () => {
  log(`starting: subdomain=${SUBDOMAIN} local=${LOCAL_HOST}:${LOCAL_PORT}`);
  for (;;) {
    const info = await allocate();
    const remoteHost = new URL(ALLOC_HOST).hostname;
    const maxConn = info.max_conn_count || 1;
    for (let i = 0; i < maxConn; i++) openTunnel(info, remoteHost);
    // Stay alive while the tunnels run; if allocation is lost the process is
    // restarted by the supervisor, which re-allocates. Keep-alive watchdog:
    // if the bridge dies, local connects fail and retry; nothing else to do.
    // Sleep forever (supervisor restarts us on exit).
    await new Promise(() => {});
  }
})().catch((e) => {
  console.error('fatal:', e);
  process.exit(1);
});
