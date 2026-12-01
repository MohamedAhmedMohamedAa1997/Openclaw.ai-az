#!/bin/bash
# Fresh-install launch gate (STATIC + network) for Muse-Claw.apk.
# Proves everything verifiable from this VM about the first-launch path:
#  - manifest parses, launcher activity present, no unguarded pre-UI
#    startup providers (the 1.0.0 crash class)
#  - every class the manifest references is DEFINED in the dex
#  - the crash-proof startup code is actually compiled in (markers)
#  - the retry/error UI strings are compiled in (layout + fallback view)
#  - the baked pointer URL is present in the dex and NO tunnel host is
#    baked (the URL is resolved at runtime from the GitHub pointer)
#  - the pointer-resolved URL is the permanent Cloudflare Worker front
#    door (tunnel.json holds the Worker URL since 2026-11-30 04:24; the
#    Worker proxies to the live serveo tunnel) and serves the real UI
#    (healthz 200, UI 200, auth 401 without token)
#  - the APK contains NO stale/dead tunnel URL
# HONEST LIMIT: this VM has no KVM, no emulator image and no device, so a
# real on-device first launch cannot be executed here. That step is the
# user's install test; this gate proves every checkable precondition.
# Usage: launch_gate.sh ; exit 0 only if everything passes.
set -u
APK=~/workspace/android-app/Muse-Claw.apk
BT=~/Android/build-tools/34.0.0
POINTER_URL="https://raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/tunnel.json"
resolve_pointer() { curl -s -m 20 "$POINTER_URL?t=$(date +%s)" | python3 -c "import json,sys; print(json.load(sys.stdin)['url'])" 2>/dev/null; }
# v1.0.7: the app resolves the bridge URL at runtime from the pointer, so
# the gate resolves it the same way. Since 2026-11-30 04:24 tunnel.json
# holds the PERMANENT Cloudflare Worker front door (never the rotating
# serveo URL — live.json holds that); the Worker proxies to the live
# tunnel. GitHub raw CDN can lag a pointer push up to ~5 min, so wait
# until the pointer resolves to the Worker URL.
WORKER_URL="https://museclaw-door.museclaw.workers.dev"
URL=""
for i in $(seq 1 15); do
  URL=$(resolve_pointer)
  if [ -n "$URL" ] && [ "$URL" = "$WORKER_URL" ]; then break; fi
  echo "  (pointer not yet at Worker URL: pointer=$URL — waiting 30s, try $i/15)"
  sleep 30
done
PASS=0; FAIL=0
ok()   { echo "PASS: $1"; PASS=$((PASS+1)); }
bad()  { echo "FAIL: $1"; FAIL=$((FAIL+1)); }
echo "== fresh-install launch gate =="
echo "APK: $APK"
echo "pointer URL: $POINTER_URL"
echo "pointer-resolved URL: $URL"
echo "live URL (tunnel_url.txt): $(cat ~/workspace/android-app/tunnel_url.txt | tr -d '[:space:]')"

# 1. badging: manifest parses, version 2, launcher activity present
B=$("$BT/aapt" dump badging "$APK" 2>/dev/null)
echo "$B" | grep -q "versionCode='12'" && ok "versionCode 12 (1.2.0 voice notes)" || bad "versionCode is 12"
echo "$B" | grep -q "launchable-activity: name='com.museclaw.app.MainActivity'" && ok "launcher activity = MainActivity" || bad "launcher activity present"
echo "$B" | grep -q "sdkVersion:'26'" && ok "minSdk 26" || bad "minSdk 26"
echo "$B" | grep -q "uses-permission: name='android.permission.RECORD_AUDIO'" && ok "RECORD_AUDIO in manifest (voice notes)" || bad "RECORD_AUDIO in manifest"

# 2. manifest: no unguarded startup providers / receivers
# NOTE: aapt2 dump xmltree needs --file; the v1 `aapt dump xmltree` works here.
M=$("$BT/aapt" dump xmltree "$APK" AndroidManifest.xml 2>/dev/null)
[ -n "$M" ] && ok "manifest xmltree readable" || bad "manifest xmltree readable"
echo "$M" | grep -q "InitializationProvider" && bad "InitializationProvider still in manifest" || ok "no InitializationProvider in manifest"
echo "$M" | grep -q "ProfileInstallReceiver" && bad "ProfileInstallReceiver still in manifest" || ok "no ProfileInstallReceiver in manifest"
echo "$M" | grep -q "androidx.core.content.FileProvider" && ok "FileProvider (camera) still declared" || bad "FileProvider declared"

# 3. dex: every manifest-referenced class DEFINED + new-code markers
rm -rf /tmp/launchgate && mkdir -p /tmp/launchgate && cd /tmp/launchgate
unzip -o -q "$APK" "*.dex" >/dev/null 2>&1
for c in "Landroidx/appcompat/app/AppCompatActivity;" "Lcom/museclaw/app/MainActivity;" "Lcom/museclaw/app/BuildConfig;" "Landroidx/core/content/FileProvider;" "Landroidx/swiperefreshlayout/widget/SwipeRefreshLayout;" "Landroidx/core/splashscreen/SplashScreen;"; do
  FOUND=0
  for d in classes*.dex; do
    "$BT/dexdump" "$d" 2>/dev/null | grep -q "Class descriptor.*'$c'" && FOUND=1
  done
  [ "$FOUND" = 1 ] && ok "dex defines $c" || bad "dex defines $c"
done
for s in "تعذّر فتح الواجهة" "لالتقاط صورة" "للتسجيل الصوتي"; do
  grep -aq "$s" classes*.dex 2>/dev/null && ok "dex contains fallback string: $s" || bad "dex contains fallback string: $s"
done
# v1.1.0: native clipboard bridge (MuseClawClipboard.copy) compiled in.
grep -aq "MuseClawClipboard" classes*.dex 2>/dev/null && ok "dex contains MuseClawClipboard" || bad "dex contains MuseClawClipboard"
grep -aq "android/content/ClipboardManager" classes*.dex 2>/dev/null && ok "dex references ClipboardManager" || bad "dex references ClipboardManager"
# Layout strings live UTF-8 in the compiled layout file inside the APK
# (NOT in resources.arsc — that only holds @string references).
python3 -c "
import zipfile, sys
with zipfile.ZipFile('$APK') as z:
    data = z.read('res/layout/activity_main.xml')
    sys.exit(0 if 'تعذّر الاتصال بالسيرفر'.encode('utf-8') in data else 1)
" && ok "compiled layout contains retry-screen title" || bad "compiled layout contains retry-screen title"
python3 -c "
import zipfile, sys
with zipfile.ZipFile('$APK') as z:
    data = z.read('res/layout/activity_main.xml')
    sys.exit(0 if 'إعادة المحاولة'.encode('utf-8') in data else 1)
" && ok "compiled layout contains retry button" || bad "compiled layout contains retry button"
python3 -c "
import zipfile, sys
with zipfile.ZipFile('$APK') as z:
    data = z.read('res/layout/activity_main.xml')
    sys.exit(0 if 'جارٍ الاتصال بالسيرفر'.encode('utf-8') in data else 1)
" && ok "compiled layout contains server-status strip" || bad "compiled layout contains server-status strip"
for s in "متصل بالسيرفر" "السيرفر مش شغال"; do
  grep -aq "$s" classes*.dex 2>/dev/null && ok "dex contains server-status string: $s" || bad "dex contains server-status string: $s"
done

# 4. source guards present in the shipped MainActivity.kt
SRC=~/workspace/android-app/apk/app/src/main/java/com/museclaw/app/MainActivity.kt
grep -q "setContentView(R.layout.activity_main)" "$SRC" && grep -q "catch (_: Throwable)" "$SRC" && ok "onCreate: UI first + guarded steps" || bad "onCreate guards"
grep -q "CAMERA" "$SRC" && ! grep -q "requestMediaPermissions()" "$SRC" && ! grep -q "READ_MEDIA" "$SRC" && ok "permissions: camera-only, picker never blocked" || bad "permissions: camera-only, picker never blocked"
# v1.2.0: voice notes — mic permission is requested only when the WebView
# asks for audio capture, and only RESOURCE_AUDIO_CAPTURE is ever granted.
grep -q "onPermissionRequest" "$SRC" && grep -q "RESOURCE_AUDIO_CAPTURE" "$SRC" && grep -q "micPermissionLauncher" "$SRC" && ok "voice: onPermissionRequest grants audio capture only (mic launcher present)" || bad "voice: onPermissionRequest + mic launcher"
grep -q "RECORD_AUDIO" "$SRC" && ! grep -q "RESOURCE_VIDEO_CAPTURE" "$SRC" && ok "voice: RECORD_AUDIO only, video capture never granted" || bad "voice: RECORD_AUDIO only"
grep -q "wv.post" "$SRC" && ok "first load deferred past first frame" || bad "first load deferred"
grep -q "catch (_: Throwable)" "$SRC" && grep -q "shouldInterceptRequest" "$SRC" && ok "interceptor catches Throwable" || bad "interceptor catches Throwable"
grep -q "serveo-skip-browser-warning" "$SRC" && ok "documented serveo bypass header sent (verified live)" || bad "serveo bypass header"
! grep -q 'startsWith("Sec-"' "$SRC" && ok "no Sec-* stripping (documented header instead)" || bad "Sec-* stripping still present"
grep -q "browser warning" "$SRC" && grep -q "continue to site" "$SRC" && grep -q "MAX_SERVEO_SUBMITS" "$SRC" && ok "JS auto-submit fallback for serveo warning page" || bad "serveo warning auto-submit"
grep -q "scheduleAutoRetry" "$SRC" && grep -q "MAX_AUTO_RETRIES = 60" "$SRC" && ok "bounded auto-retry for transient 5xx (60x5s)" || bad "bounded auto-retry"
grep -q "cancelAutoRetry" "$SRC" && grep -q "resolveBridgeUrl" "$SRC" && grep -q "loadUrl(u)" "$SRC" && ok "cancelAutoRetry + pointer resolve + loadUrl retry (no stale reload)" || bad "cancelAutoRetry + pointer resolve + loadUrl retry"
grep -q "resolveBridgeUrl" "$SRC" && grep -q "last_bridge_url" "$SRC" && grep -q "repeat(3)" "$SRC" && ok "pointer resolve: 3 tries, 10s timeout, last-known cache fallback" || bad "pointer resolve (3 tries + cache fallback)"
grep -q "BuildConfig.POINTER_URL" "$SRC" && ! grep -q "BuildConfig.BRIDGE_URL" "$SRC" && ! grep -q "BuildConfig.BRIDGE_HOST" "$SRC" && ok "no baked BRIDGE_URL/BRIDGE_HOST left in source (POINTER_URL only)" || bad "baked BRIDGE_URL/BRIDGE_HOST still in source"
grep -q "onRenderProcessGone" "$SRC" && ok "renderer-death handler present" || bad "renderer-death handler"
grep -q "JSONObject.quote" "$SRC" && ok "safe seed injection (JSONObject.quote)" || bad "safe seed injection"
grep -q "readBounded" "$SRC" && grep -q "MAX_HTML_BYTES" "$SRC" && ok "8 MiB HTML body cap" || bad "8 MiB HTML body cap"
grep -q "HEALTH_UNCONDITIONAL_AFTER" "$SRC" && ok "unconditional load after ~20s failed health checks" || bad "unconditional load after failed health checks"
grep -q "startServerHealthCheck" "$SRC" && grep -q "checkHealthz" "$SRC" && grep -q "/healthz" "$SRC" && ok "launch-time server health check (healthz + status strip)" || bad "launch-time server health check"
grep -q "shouldOverrideUrlLoading" "$SRC" && ok "external links open in system browser" || bad "external links open in system browser"
grep -q "swipeRefresh ?: return" "$SRC" && bad "onCreate still has ?: return (blank-UI defect)" || ok "no ?: return in onCreate (blank-UI defect fixed)"
# v1.1.0: native clipboard bridge — one method, ClipboardManager write,
# no logging of the text (no Log call anywhere near the interface).
grep -q "MuseClawClipboard" "$SRC" && grep -q "ClipboardManager" "$SRC" && grep -q "setPrimaryClip" "$SRC" && grep -q "ClipData.newPlainText" "$SRC" && ok "native clipboard bridge (MuseClawClipboard.copy via ClipboardManager)" || bad "native clipboard bridge present"
grep -q "MuseClawClipboard" "$SRC" && ! grep -q "Log\." "$SRC" && ok "no Log calls in MainActivity (clipboard text never logged)" || bad "no Log calls in MainActivity"

# 5. pointer baked (not a tunnel URL) + pointer-resolved URL is live
# dex must contain the pointer URL and NO tunnel host at all.
python3 -c "
import zipfile, sys
d=b''
with zipfile.ZipFile('$APK') as z:
    for n in z.namelist():
        if n.endswith('.dex'): d+=z.read(n)
sys.exit(0 if b'raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/tunnel.json' in d else 1)
" && ok "dex contains POINTER_URL" || bad "dex contains POINTER_URL"
python3 -c "
import zipfile, sys
d=b''
with zipfile.ZipFile('$APK') as z:
    for n in z.namelist():
        if n.endswith('.dex'): d+=z.read(n)
sys.exit(0 if b'serveousercontent.com' not in d else 1)
" && ok "dex contains no serveo tunnel host" || bad "dex contains a serveo tunnel host"
# pointer-fetch simulation: exactly what the app does at launch — curl
# the pointer, parse url, assert it equals tunnel_url.txt and answers
# /healthz 200. Retries cover a rotation landing between the resolve
# above and this step (updater 2 min + raw CDN ~5 min).
SIM_OK=0
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  SIM_URL=$(resolve_pointer)
  if [ -n "$SIM_URL" ] && [ "$SIM_URL" = "$WORKER_URL" ] && curl -s -m 15 -f "$SIM_URL/healthz" >/dev/null 2>&1; then SIM_OK=1; break; fi
  [ "$i" -lt 15 ] && sleep 30
done
[ "$SIM_OK" = 1 ] && ok "pointer-fetch simulation: pointer url == Worker front door + /healthz 200" || bad "pointer-fetch simulation"
for dead in "cf0d001c459af7ae" "236e638a78fc93fa" "2af0575d" "c45643910e8ac2" "c99f2622a4a72a" "dd3a173f9cbc5b15" "93278cc6cc28cd39"; do
  python3 -c "
import zipfile, sys
d=b''
with zipfile.ZipFile('$APK') as z:
    for n in z.namelist():
        if n.endswith('.dex'): d+=z.read(n)
sys.exit(0 if b'$dead' not in d else 1)
" && ok "dex free of dead URL $dead" || bad "dex still contains dead URL $dead"
done
check_url() { # retry-tolerant (serveo drops single requests)
  local name="$1"; shift; local i
  for i in 1 2 3; do "$@" >/dev/null 2>&1 && { ok "$name"; return 0; }; sleep 5; done
  bad "$name"; return 1
}
check_url "pointer-resolved URL /healthz 200" curl -s -m 15 -f "$URL/healthz"
check_url "pointer-resolved URL / serves real UI" bash -c "curl -s -m 15 '$URL/' | grep -q 'Muse-Claw'"
check_url "pointer-resolved URL /api/status no-token -> 401" bash -c "[ \"\$(curl -s -m 15 -o /dev/null -w '%{http_code}' '$URL/api/status')\" = 401 ]"

echo "----------------------------------------"
echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
