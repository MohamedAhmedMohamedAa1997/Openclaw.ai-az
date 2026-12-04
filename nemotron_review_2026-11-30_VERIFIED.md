# Nemotron second-opinion review — MainActivity.kt v1.0.5 (pointer-based)
- Ran 2026-11-30 ~03:2x EET via OpenRouter helper, model nvidia/nemotron-3-ultra-550b-a55b:free, HTTP 200, $0, 19,311 tokens total. No 429 (quota reset worked).
- Raw model output: nemotron_review_2026-11-30_raw.txt
- Cross-checked by hand against the actual file (980 lines). WARNING: the model's line numbers drifted badly (e.g. seed cited 587-602, actual 777-800; shouldInterceptRequest cited 430-445, actual 465-480; DownloadListener cited 720-755, actual 633-660). Two findings were flat misreads of the code (#17, #20).

## VERIFIED — P1 (fix in v1.0.6)
- V1 (model P0 #1, downgraded): token seed injected into EVERY 2xx HTML response from the bridge host (fetchWithAuth, seed built line 782, injected lines 777-800) — includes serveo's warning interstitial when it slips through (200/text/html) and any HTML error page rendered with 200. Blast radius is the bridge origin only (single-purpose, trusted); exploitation needs XSS inside the dashboard. DO NOT apply the model's proposed fix (move seeding to onPageFinished) — it introduces an auth race (dashboard JS can fire API calls before onPageFinished seeds) and its snippet has no dashboard verification. Correct fix: gate the existing fetchWithAuth seed on a known dashboard marker (or a bridge response header).

## VERIFIED — P2 (hardening, cheap, take in v1.0.6)
- V2 (model P0 #2, downgraded): bridgeUrl/bridgeHost non-atomic pair (lines 113-114; resolveBridgeUrl 263-298). Real race in theory; in practice the two writers almost never overlap, both write the same URL, mismatch self-heals via 502->retry. Fix: single @Volatile BridgeInfo data class + write SharedPreferences BEFORE the volatile write.
- V3 (model P0 #4, downgraded): pointer fetch follows redirects blindly (line 271). Realistic threat nil — app already fully trusts the repo file contents (malicious tunnel.json needs no redirect to hijack); attack needs GitHub infra or CA compromise. Defense-in-depth: pin redirects to raw.githubusercontent.com / githubusercontent hosts.
- V4 (model P0 #5, downgraded): DownloadListener attaches token to ANY path on bridge host (lines 633-660). Harmless today — bridge host IS the token's intended recipient. Hardening: restrict header to the bridge's known download paths.
- V5 (model P0 #6, downgraded): restoreState host check relies on wv.url (lines 375-404). Imperfect but failure self-heals (stale tunnel -> 502 -> auto-retry -> fresh load). Do NOT apply "always load fresh" — it discards WebView back-history for no benefit.
- V6 (model P0 #8, downgraded): manual Set-Cookie round-trip bypasses setAcceptThirdPartyCookies(false). Speculative — bridge sends no cookies; serveo bypass cookie is host-scoped. Hardening: only store cookies whose Domain is absent or matches bridgeHost.
- V7 (model P1 #10, downgraded): serveoAutoSubmits not reset on rotation (lines 99, 512-524). Narrow window; documented header prevents the warning anyway. Fix: reset in onPageStarted on main-frame navigation.
- V8 (model P2 #19 + #25): checkHealthz follows redirects by default (line 300) — set instanceFollowRedirects=false, treat 3xx as unhealthy; add Cache-Control: no-cache to the pointer fetch.

## DISCARDED (model wrong / not applicable)
- #3 shouldInterceptRequest null-on-failure: dead code — fetchWithAuth catches Throwable and returns plainResponse(502); nothing escapes.
- #7 wrong Content-Type -> unseeded: bridge serves text/html correctly; field-proven (app works on real phone).
- #9 concurrent resolveBridgeUrl: folds into V2; idempotent, last-write-wins on same URL.
- #11 autoRetryCount before postDelayed: postDelayed false only when WebView detached/destroyed (activity finishing) — budget moot.
- #12 8 MiB cap retry loop: dashboard HTML ~55 KB verified live (v1.0.2) — 145x headroom; data comes via API.
- #13 super.onPageFinished in try/catch: super is a no-op; harmless.
- #14 hardcoded build paths: by design, documented in script header (build runs only on this VM).
- #15 pointerUrl getter: model itself says "Not a bug."
- #16 activity leak if destroy() throws: theoretical; destroy() already guarded; activity being destroyed anyway.
- #17 fileChooserCallback nulling order: model MISREAD — `fileChooserCallback = null` is OUTSIDE the try/catch (verified) and always executes.
- #20 serveoAutoSubmits increment-before-JS: DELIBERATE, documented in code comment (prevents concurrent callbacks overspending the budget).
- #21 build prints token-presence boolean: boolean only, never the value; baked-token-in-dex is the known accepted BuildConfig tradeoff (APK only to user via expiring link).
- #22 setSupportZoom deprecated / #23 redundant try{finish()} / #24 createImageFile: trivia / no issue.

## VERDICT
No blocker for v1.0.5 — nothing found crashes the app or leaks the token to a third party on any realistic path. v1.0.6 should take V1 + V2 + V3 + V7 + V8; V4/V5/V6 optional hardening.
