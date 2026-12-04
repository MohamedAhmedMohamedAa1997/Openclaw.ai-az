# Updater — draft cron jobs (create AFTER the repo exists)

Owner/repo placeholders: replace `<owner>` with the resolved GitHub
account (DESIGN.md §5) and keep repo `museclaw-tunnel`, branch `main`.

## Job 1 — pointer updater (agent cron, every 2 min)

- id: `museclaw-github-pointer-updater`
- owner: `goal:continuous-short-video-production`
- schedule: interval, every `2m`
- body:

```text
Muse-Claw GitHub pointer updater. Silent unless a push fails twice in a row.

1. Read ~/workspace/android-app/tunnel_url.txt (current serveo URL, trim whitespace).
2. Run `/opt/hatch/bin/github call-read-tool --name get_file_contents --arguments-json '{"owner":"<owner>","repo":"museclaw-tunnel","path":"tunnel.json","ref":"main"}'` and parse the `url` field and the file SHA from the result.
3. If the URLs match, do nothing (append one line to ~/workspace/goals/continuous-short-video-production/hidden_files/pointer-updater.log and stop).
4. If they differ, push the new pointer with `/opt/hatch/bin/github call-tool --name create_or_update_file --arguments-json '{"owner":"<owner>","repo":"museclaw-tunnel","path":"tunnel.json","message":"pointer: <new host>","content":"<base64 or raw content — see the tool schema>","branch":"main","sha":"<sha from step 2>"}'` with content exactly:
   {"url": "<new serveo URL>", "updated_utc": "<UTC ISO time>"}
   (JSON on one logical object; pretty-printed like the initial file.)
   Verify with a fresh get_file_contents that the pushed `url` equals the new serveo URL. Log the outcome to pointer-updater.log.
5. Never print or log any token. Never create another repo, never touch any other file in the repo, never pay for anything.
```

Notes for the creator: `create_or_update_file` takes the file content
per its live MCP schema — check `/opt/hatch/bin/github list-tools`
output for the exact parameter names (some versions take `content` as
plain text, some as base64) before the first push. The first push is
also the live proof that `call-tool` writes auto-approve under the
user's standing AUTO-PERMISSIONS grant; if a run stalls on approval,
report it — do not work around it with another auth flow (PATs and
`gh auth login` are forbidden by the connector doc).

## Job 2 — pointer watchdog (agent cron, every 5 min)

- id: `museclaw-github-pointer-watchdog`
- owner: `goal:continuous-short-video-production`
- schedule: interval, every `5m`
- body:

```text
Muse-Claw GitHub pointer watchdog. Silent on healthy runs.

1. Fetch the pointer: curl -s "https://raw.githubusercontent.com/<owner>/museclaw-tunnel/main/tunnel.json?t=$(date +%s)" and parse `url`.
2. curl -s -o /dev/null -w "%{http_code}" --max-time 10 "<url>/healthz" — expect 200.
3. If the pointer's `url` differs from ~/workspace/android-app/tunnel_url.txt for more than 10 minutes (compare the file's updated_utc / the log), report to the main agent: the updater is behind; include the last lines of pointer-updater.log. Never print any token.
```

## Local supervision note

The serveo tunnel supervisor (`tunnel_supervisor.sh` + its existing
5-min watchdog cron) is unchanged — it still publishes the current URL to
`tunnel_url.txt` on every rotation, which is what the updater watches.
No new shell supervisor is needed: the updater IS the cron agent above.
