# App patch spec — pointer fetch (for the v1.0.5 re-bake coordinator)

Apply to `~/workspace/android-app/apk/app/src/main/java/com/museclaw/app/MainActivity.kt`
and `~/workspace/android-app/apk/build_manual.py`. Verified against the
v1.0.4 source (line numbers below are v1.0.4; re-check with grep before
editing). Goal: the app resolves the bridge address at RUNTIME from the
public GitHub pointer instead of baking a tunnel URL that rots in ~12 min.

## 1. `build_manual.py`

- Bake ONE new constant: `POINTER_URL` = the raw pointer URL, e.g.
  `https://raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/tunnel.json`
  (owner/repo = the resolved GitHub account and the repo the user created
  — `MohamedAhmedMohamedAa1997/Openclaw.ai-az`; do NOT guess).
- STOP baking `BRIDGE_URL` / `BRIDGE_HOST` (they are runtime-resolved now).
  Keep baking `BRIDGE_TOKEN` exactly as today (from `bridge/token.txt`,
  never printed).
- Emit `BuildConfig.POINTER_URL` in the generated `BuildConfig.java`
  (same `java_str()` helper as the existing fields).

## 2. `MainActivity.kt` — new code

Add fields (near the other `private var` state):

```kotlin
private var bridgeUrl: String? = null   // resolved tunnel URL, no trailing slash
private var bridgeHost: String? = null  // its host (runtime BRIDGE_HOST)
private val pointerUrl: String get() = BuildConfig.POINTER_URL
```

Add (near `checkHealthz()`):

```kotlin
/**
 * Resolve the bridge address from the public GitHub pointer.
 * NEVER sends the bridge token (the pointer host is public GitHub).
 * Returns the resolved URL, or the last-known cached URL, or null.
 */
private fun resolveBridgeUrl(): String? {
    val prefs = getSharedPreferences("museclaw", MODE_PRIVATE)
    val cached = prefs.getString("last_bridge_url", null)
    repeat(3) { attempt ->
        try {
            val u = java.net.URL(pointerUrl + "?t=" + System.currentTimeMillis())
            val conn = u.openConnection() as java.net.HttpURLConnection
            conn.requestMethod = "GET"
            conn.instanceFollowRedirects = true   // raw.githubusercontent.com redirects to the CDN; no token is sent, so this is safe
            conn.connectTimeout = 10_000
            conn.readTimeout = 10_000
            conn.connect()
            if (conn.responseCode == 200) {
                val body = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                val url = org.json.JSONObject(body).optString("url", "").trim().trimEnd('/')
                if (url.startsWith("https://") && url.length > 10) {
                    bridgeUrl = url
                    bridgeHost = try { java.net.URL(url).host } catch (_: Throwable) { null }
                    if (bridgeHost != null) {
                        prefs.edit().putString("last_bridge_url", url).apply()
                        return url
                    }
                }
            }
        } catch (_: Throwable) { /* fall through to retry / cache */ }
        if (attempt < 2) { try { Thread.sleep(1000) } catch (_: Throwable) { } }
    }
    // Pointer unreachable: fall back to the last-known URL.
    if (!cached.isNullOrBlank()) {
        bridgeUrl = cached.trim().trimEnd('/')
        bridgeHost = try { java.net.URL(bridgeUrl!!).host } catch (_: Throwable) { null }
        if (bridgeHost != null) return bridgeUrl
    }
    bridgeUrl = null; bridgeHost = null
    return null
}
```

Call it at the top of the background thread in `startServerHealthCheck`
(before the first `checkHealthz()`), and again inside the retry path
(`scheduleAutoRetry` → before re-checking) so a rotation mid-retry is
picked up. It runs on background threads only — never on the UI thread.

## 3. `MainActivity.kt` — replace the 9 baked references

| v1.0.4 line | current | replacement |
|---|---|---|
| 251 `checkHealthz()` | `java.net.URL(BuildConfig.BRIDGE_URL + "/healthz")` | `val u = bridgeUrl ?: return false` then `java.net.URL("$u/healthz")` |
| 330, 335, 817 `loadUrl` | `wv.loadUrl(BuildConfig.BRIDGE_URL)` | `val u = bridgeUrl ?: run { showError(); return }` then `wv.loadUrl(u)` (at 335, only when `restored == null` OR the restored URL's host != `bridgeHost`) |
| 371, 406, 572, 644, 685 host checks | `BuildConfig.BRIDGE_HOST.equals(...)` | `bridgeHost?.equals(...) == true` (null host ⇒ deny exactly as today: return null / 502) |

`BuildConfig.BRIDGE_TOKEN` references (lines ~580, ~662, ~713) are
UNCHANGED. No other file changes.

## 4. Gates (update in the same re-bake)

- `launch_gate.sh`: check the dex contains `POINTER_URL` (the raw pointer
  URL) and contains NO `serveousercontent.com` host (no baked tunnel URL).
  The "baked URL is the CURRENT live tunnel URL" check becomes: resolve
  the pointer (curl + cache-buster) and check THAT URL serves healthz 200
  + UI 200 + no-token 401.
- `e2e_gate.sh`: resolve the pointer first, then run the existing checks
  against the resolved URL; keep the mid-gate rotation re-targeting logic
  (re-read the pointer, not `tunnel_url.txt`, on rotation).
- Add one new gate step (either gate): pointer fetch simulation — `curl`
  the pointer with a cache-buster, parse `url` with python3 json, assert
  it equals `tunnel_url.txt` and answers `/healthz` 200. This is the
  closest VM-side analogue of the app's launch fetch.
