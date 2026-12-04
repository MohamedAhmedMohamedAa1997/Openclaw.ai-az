// museclaw-door: Cloudflare Worker front door for the Muse-Claw bridge.
//
// Stable public URL for the Android app (the app reads it from the GitHub
// pointer, so it never changes and never needs a re-bake). The live tunnel
// URL is resolved fresh from a SEPARATE file, live.json — NOT from
// tunnel.json, because tunnel.json now holds this Worker's own URL and
// resolving from it would make the Worker proxy to itself (error 1042).
//   https://raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/live.json
// The pointer is fetched via the GitHub Contents API (fresh, not CDN-cached)
// and cached in memory for 60 s; on a 502/503/504 the pointer is re-fetched
// immediately and the request is retried once against the fresh URL.
//
// All bridge traffic (any path/method/body, including the auth header the app
// sends) is proxied verbatim. No secrets live in this script.
const POINTER_API =
  "https://api.github.com/repos/MohamedAhmedMohamedAa1997/Openclaw.ai-az/contents/live.json";
const POINTER_RAW =
  "https://raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/live.json";
const CACHE_TTL_MS = 60_000;

let cached = { url: null, at: 0 };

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

export default {
  async fetch(request) {
    let bodyBuf = null;
    if (request.method !== "GET" && request.method !== "HEAD") {
      bodyBuf = await request.arrayBuffer();
    }
    let base;
    try {
      base = await resolveUrl(false);
    } catch (e) {
      return new Response("door: cannot resolve tunnel URL", { status: 502 });
    }
    let res = await proxyOnce(request, base, bodyBuf);
    if ((res.status === 502 || res.status === 503 || res.status === 504)) {
      // Tunnel rotated or edge dropped: re-resolve fresh and retry once.
      try {
        const fresh = await resolveUrl(true);
        res = await proxyOnce(request, fresh, bodyBuf);
      } catch (e) {
        // keep the first (502) response below
      }
    }
    return res;
  },
};
