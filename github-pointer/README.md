# Openclaw.ai-az

Public pointer for the Muse-Claw Android app. The app fetches
`tunnel.json` on launch and connects to the `url` inside it.

- `url` — the current public address of the Muse-Claw bridge (a serveo
  tunnel URL; it rotates every few minutes, so this file is re-pushed by
  an automated updater whenever it changes).
- `updated_utc` — when this file was last written.

This file contains no secret: the bridge itself rejects every request
without its token (HTTP 401). The URL alone grants nothing.
