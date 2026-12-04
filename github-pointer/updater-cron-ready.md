# Updater crons — READY to create once the repo exists

Owner resolved: `MohamedAhmedMohamedAa1997`. Repo: `Openclaw.ai-az`
(public), branch `main`. Pointer URL afterwards:
`https://raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/tunnel.json`

(NOTE: the user named the repo `Openclaw.ai-az`, not `museclaw-tunnel`.
Every name/URL in this file already uses the real repo name.)

`create_or_update_file` takes `content` as PLAIN TEXT (per the live MCP
schema: "Do not base64-encode it"). The `push_files` tool takes
`files: [{path, content}]` as plain text.

## Job 1 — pointer updater (agent cron, every 2 min)

- id: `museclaw-github-pointer-updater`
- owner: `goal:continuous-short-video-production`
- schedule: interval, every `2m`
- body:

```text
Muse-Claw GitHub pointer updater. Silent unless a push fails twice in a row.

1. Read ~/workspace/android-app/tunnel_url.txt (current serveo URL, trim whitespace).
2. Run `/opt/hatch/bin/github call-read-tool --name get_file_contents --arguments-json '{"owner":"MohamedAhmedMohamedAa1997","repo":"Openclaw.ai-az","path":"tunnel.json","ref":"main"}' --account c50c1fc964604a87b3d4075beaa6d8e4` and parse the `url` field and the file SHA from the result.
3. If the URLs match, do nothing (append one line to ~/workspace/goals/continuous-short-video-production/hidden_files/pointer-updater.log and stop).
4. If they differ, push the new pointer with `/opt/hatch/bin/github call-tool --name create_or_update_file --arguments-json '{"owner":"MohamedAhmedMohamedAa1997","repo":"Openclaw.ai-az","path":"tunnel.json","message":"pointer: <new host>","content":"<new tunnel.json content, plain text>","branch":"main","sha":"<sha from step 2>"}' --account c50c1fc964604a87b3d4075beaa6d8e4` with content exactly:
   {"url": "<new serveo URL>", "updated_utc": "<UTC ISO time>"}
   (JSON on one logical object; pretty-printed like the initial file.)
   Verify with a fresh get_file_contents that the pushed `url` equals the new serveo URL. Log the outcome to pointer-updater.log.
5. Never print or log any token. Never create another repo, never touch any other file in the repo, never pay for anything.
```

## Job 2 — pointer watchdog (agent cron, every 5 min)

- id: `museclaw-github-pointer-watchdog`
- owner: `goal:continuous-short-video-production`
- schedule: interval, every `5m`
- body:

```text
Muse-Claw GitHub pointer watchdog. Silent on healthy runs.

1. Fetch the pointer: curl -s "https://raw.githubusercontent.com/MohamedAhmedMohamedAa1997/Openclaw.ai-az/main/tunnel.json?t=$(date +%s)" and parse `url`.
2. curl -s -o /dev/null -w "%{http_code}" --max-time 10 "<url>/healthz" — expect 200.
3. If the pointer's `url` differs from ~/workspace/android-app/tunnel_url.txt for more than 10 minutes (compare the file's updated_utc / the log), report to the main agent: the updater is behind; include the last lines of pointer-updater.log. Never print any token.
```

## Initial push (once the repo exists, before creating the crons)

Push both files in ONE commit with `push_files` (branch `main`):
- `tunnel.json` — fresh content from ~/workspace/android-app/github-pointer/tunnel.json (regenerated from live tunnel_url.txt; verify the URL inside still equals tunnel_url.txt at push time, regenerate if serveo rotated meanwhile)
- `README.md` — from ~/workspace/android-app/github-pointer/README.md
- message: `pointer: initial`

Then verify with `get_file_contents` that both files read back, and curl the raw pointer URL (cache-buster) — `url` must equal tunnel_url.txt and answer /healthz 200.
