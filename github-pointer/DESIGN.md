# Stable URL for the Muse-Claw app — GitHub pointer design

Status: **READY TO BUILD, BLOCKED on the GitHub account question** (see §5).
Written 2026-11-30 ~01:45 EET by the GitHub coordinator (subagent). The ngrok
brief at `~/workspace/android-app/v105_rebake_brief.md` is SUPERSEDED by this
document — ngrok is dead on this VM.

> **ACTUAL REPO (user-created 01:59 EET): `MohamedAhmedMohamedAa1997/Openclaw.ai-az`
> (public, main, empty). Wherever this doc says `museclaw-tunnel`, read the
> real repo name. Pointer URL:
> `https://raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/tunnel.json`**

## 0. The problem (verified, not assumed)

- The app is a WebView APK. Its backend is the Python bridge on this VM at
  `127.0.0.1:18791` (token-auth; every request must carry the bridge token,
  otherwise HTTP 401 — `bridge.py` `token_ok()`).
- Serveo (free tunnel) works and is live, but its public URL rotates every
  ~12 min. Current URL is always in `~/workspace/android-app/tunnel_url.txt`
  (live at writing: `https://f84587d5ae92c1df-87-81-243-26.serveousercontent.com`,
  healthz 200). App v1.0.4 is baked with a now-dead serveo URL.
- ngrok is PROVEN DEAD on this VM (2026-11-30 01:30–01:33): free forbids
  proxy use (`ERR_NGROK_9009` — the sandbox sets `http_proxy`/`https_proxy`
  in every shell) and direct outbound TCP 443 is intercepted/blocked
  (`openssl: wrong version number`; `curl --noproxy`: 000 instantly for ANY
  host). Cloudflare Worker path was STOPPED by the user at 01:35.

## 1. Decision: the app fetches a raw pointer file from a PUBLIC repo

**Shape:** a public repo `<owner>/Openclaw.ai-az` (branch `main`) holding
one file, `tunnel.json`:

```json
{"url": "https://<current-serveo-host>.serveousercontent.com", "updated_utc": "2026-11-30T01:40:00Z"}
```

On launch (and on every retry), the app fetches
`https://raw.githubusercontent.com/<owner>/Openclaw.ai-az/main/tunnel.json?t=<millis>`
with `HttpURLConnection` (10 s timeout, 3 tries), parses `url`, and loads
THAT in the WebView. The baked `BRIDGE_URL` becomes the raw pointer URL
(stable forever); the tunnel URL itself is never baked.

**Why this shape and not the GitHub Pages redirect** (the brief's
recommendation — investigated and rejected, with evidence):

1. **Pages redirect breaks the app's auth — verified in code.**
   `MainActivity.kt` `shouldInterceptRequest` (line ~406) only intercepts
   requests whose host equals `BuildConfig.BRIDGE_HOST`, and `fetchWithAuth`
   (line ~644) returns a 502 for any other host. If the baked URL were the
   Pages URL, `BRIDGE_HOST` would be `<owner>.github.io`: the Pages HTML
   would load, but its JS redirect to the serveo host would fall through to
   a NATIVE load — no `Authorization: Bearer` token (bridge answers 401),
   no `serveo-skip-browser-warning` header (the serveo interstitial
   appears), and `onReceivedHttpError` shows the error screen at once for
   the 4xx. Fixing that needs the same runtime-host change as the raw
   design, so Pages buys nothing and adds a failure mode.
2. **No Pages enablement exists.** The GitHub MCP tool list has no Pages
   tool; `gh` is installed but NOT logged in, and the connector doc
   forbids starting a separate auth flow (`gh auth login`, PATs, tokens in
   chat). Enabling Pages would need the user to toggle it in repo settings.
3. **Raw propagates in seconds; Pages needs a rebuild.** A push is visible
   on `raw.githubusercontent.com` within seconds (with a cache-busting
   query); a Pages deploy takes ~1 min plus CDN cache. Serveo rotates
   every ~12 min, so the faster path matters.
4. **Same updater either way.** Both shapes need the updater to push on
   rotation; the raw shape needs no other infrastructure.

**Why the token is safe in this shape:** the bridge token stays baked in
the APK only (as today). The pointer file is public but contains only the
tunnel URL (no token, no secret). The bridge still rejects every request
without the token (401), so a public pointer URL alone grants nothing.

## 2. App change (patch spec — see APP_PATCH_SPEC.md for exact code)

One contained change in `MainActivity.kt` (+ one new `BuildConfig` field in
`build_manual.py`):

- Bake `POINTER_URL` = the raw pointer URL (replaces `BRIDGE_URL` as the
  baked address; keep `BRIDGE_TOKEN` exactly as today).
- At startup (and on each retry), resolve the pointer → `bridgeUrl` /
  `bridgeHost` runtime vars (fallback: last-known URL in
  `SharedPreferences`; if the pointer fetch fails and nothing is cached,
  show the existing retry screen). Replace the 9 `BuildConfig.BRIDGE_URL` /
  `BuildConfig.BRIDGE_HOST` references (lines 251, 330, 335, 371, 406, 572,
  644, 685, 817) with the runtime vars. No change to the token flow:
  `fetchWithAuth` still sends `serveo-skip-browser-warning: true` +
  `Authorization: Bearer`, still seeds `localStorage`, still follows
  same-host redirects (now same-runtime-host).
- Gates must be updated to the new shape: the launch gate checks the dex
  contains `POINTER_URL` (not a tunnel URL); the e2e gate resolves the
  pointer first (curl + cache-buster), then runs its checks against the
  resolved URL (it already re-targets on rotation — keep that logic).

## 3. Updater (no PAT, no gh — connector only)

The connector doc forbids separate auth flows, so the updater is a **cron
AGENT job** (2-min interval) using the MCP tools via
`/opt/hatch/bin/github`:

1. Read `~/workspace/android-app/tunnel_url.txt` (current serveo URL).
2. `call-read-tool get_file_contents` on `<owner>/museclaw-tunnel`
   `tunnel.json` @ `main` (also yields the file's current SHA).
3. If the URL differs, `call-tool create_or_update_file` with the new
   `tunnel.json` (message `pointer: <new host>`, include the SHA for the
   update). Log every run to the goal `hidden_files/`; silent unless a
   push fails twice in a row.
4. Supervision: a 5-min watchdog cron verifies the pointer's `url` answers
   `/healthz` 200 (curl, cache-buster); if the pointer is stale >10 min
   while `tunnel_url.txt` changed, it reports (it cannot push itself —
   pushing needs the MCP write path).

Expected staleness per rotation: updater poll ≤2 min + push ~30 s + raw
visibility seconds → worst case ~3 min. The app's auto-retry (60×5 s)
covers it; the kill-test must measure the real recovery time honestly.

Write approval: each `call-tool` write asks for fresh approval; the user's
standing AUTO-PERMISSIONS grant (everything except payment/money/
plan-cancellation, permanent) should auto-approve. The FIRST write in this
work (repo creation) is the live proof — if it stalls on approval, that is
reported, not worked around.

## 4. Verification plan (for the build coordinator, after the repo exists)

1. Pointer: `curl -s "https://raw.githubusercontent.com/<owner>/museclaw-tunnel/main/tunnel.json?t=$(date +%s)"`
   → `url` equals `tunnel_url.txt`.
2. Resolved URL: `/healthz` 200, UI 200, no-token 401, no interstitial
   (browser-like headers), chat/control through it.
3. KILL-TEST: kill the serveo tunnel (supervisor restarts it, new URL),
   watch the updater push, confirm the SAME raw pointer URL resolves to the
   new tunnel and `/healthz` answers — record the recovery time.
4. Re-bake APK v1.0.5 with `POINTER_URL` baked; gates launch 47/47,
   e2e 22/22, server control 9/9 (gates updated per §2); parent verifies
   SHA + dex contains the pointer URL + no stale tunnel URL in the dex.

## 5. BLOCKER — GitHub account question (RESOLVED 01:49–01:50, then NEW blocker below)

Verified live 2026-11-30 ~01:40 (`/opt/hatch/bin/github status` +
`call-read-tool get_me`):

- **Connected GitHub identity (the only one the connector can write as):
  `mohamedahmedmohameda98-sys`** (id 361902472, created 2026-11-27,
  0 public repos). This login derives from the Gmail handle
  `mohamedahmedmohameda98` — the identity under the standing Google ban
  ("never use his Gmail/Google accounts for ANYTHING").
- **The account the parent brief names: `mohamedahmedmohamedaz1997`**
  (id 362417937) — it EXISTS (confirmed via `search_users`) but is NOT
  linked to the connector; `accounts` lists only the `-sys` account.

RESOLVED: user linked a NEW account himself during the link flow —
`MohamedAhmedMohamedAa1997` (account_id
`c50c1fc964604a87b3d4075beaa6d8e4`, GitHub id 362857628, created
2026-11-29T23:48:26Z = 2026-11-30 01:48:26 EET). NOTE: this is the "Aa"
login, distinct from the "az" account found by search earlier. The user
first asked for a PRIVATE repo (01:50) then reversed himself (01:51:
"كمل زي ما كنت هتكمل") — repo is PUBLIC as designed. The App
installation step was presented to the user (install-url) and he
confirmed "تم" (01:50).

### NEW BLOCKER — repo creation is impossible via the MCP connector (proven 01:53)

`create_repository` under the linked Aa account fails:
`POST https://api.github.com/user/repos: 403 Resource not accessible by
integration`. Verified by web search (GitHub docs + community): this is a
ROUTING fact, not a permission — `POST /user/repos` ("for the
authenticated user") never accepts GitHub App installation tokens, no
matter which permissions the App holds. GitHub Apps can create repos
only for ORGANIZATIONS. No MCP tool, permission change, or install
choice fixes it. PATs / `gh auth login` are forbidden by the connector
doc, so the repo MUST be created out-of-band:

**User step (or a device-browser task signed in as
MohamedAhmedMohamedAa1997):** on github.com → New repository → name
`museclaw-tunnel` → **Public** → do NOT tick "Add a README" → Create.
Then the MCP write path (`push_files` / `create_or_update_file` on the
existing repo) works — those endpoints DO accept installation tokens.

Once the repo exists, the continuation is: push `tunnel.json` (fresh) +
`README.md` → create the updater + watchdog crons (see
`updater-cron-ready.md`, owner already filled in) → verify E2E +
kill-test → re-bake v1.0.5 per `APP_PATCH_SPEC.md` → gates.

### NEW BLOCKER #2 — push fails 403: the App installation does not cover the repo (proven 2026-11-30 ~02:02)

Repo `MohamedAhmedMohamedAa1997/Openclaw.ai-az` EXISTS (user-created
01:59, public, main, empty — verified via api.github.com HTTP 200 and
MCP `list_commits` 409 "Git Repository is empty"). BUT the initial
`push_files` (tunnel.json + README.md, branch main, message
"pointer: initial", --account c50c...) failed:
`failed to initialize repository: failed to create initial file: PUT
https://api.github.com/repos/MohamedAhmedMohamedAa1997/Openclaw.ai-az/contents/README.md:
403 Resource not accessible by integration`.
MCP `search_repositories` DOES find the repo — but that is public search,
not proof of App access. The 403 is at the API level: the GitHub App
installation token has no write access to this repo. The earlier
assumption ("the MCP write path works on an existing repo") was WRONG —
it only works if the App installation COVERS the repo. Likely cause: the
user picked "Only select repositories" at install time (the repo did not
exist then, so it was not selected), or the App was installed on a
different account. `create_or_update_file` would hit the identical PUT
endpoint with the same token — same 403 expected, not retried.

**Fix (user step on github.com):** open
https://github.com/apps/meta-muse-ai/installations/new — for an existing
installation GitHub opens its settings. Confirm the installation is on
the `MohamedAhmedMohamedAa1997` account, set Repository access to **All
repositories** (or add `Openclaw.ai-az` explicitly), save, then say "تم".
Then the continuation coordinator retries the push (files are ready:
fresh `tunnel.json` + adapted `README.md` in this folder) and proceeds
with crons → E2E → kill-test → v1.0.5 re-bake.

## 6. Notes for the parent

- The Cloudflare Worker coordinator (f460e411, spawned 01:33) is STOPPED
  by the user's 01:35 order — the parent should close it; this
  coordinator did NOT build any Worker.
- `~/workspace/custom-connectors/custom.ngrok/CONNECTOR.md` was updated
  with the ngrok death verdict (part 5 of the brief — done).
- `v105_rebake_brief.md` is marked SUPERSEDED at its top; the re-bake
  must follow this document, not that brief.
