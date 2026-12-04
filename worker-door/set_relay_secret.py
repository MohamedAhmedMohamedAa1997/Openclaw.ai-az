#!/usr/bin/env python3
"""Set the RELAY_SECRET Worker secret (= the bridge token) via the Cloudflare API.

Reads the token from ~/workspace/android-app/bridge/token.txt (0600) in-process.
Never prints the token or the API response body — only the HTTP status and
the success flag (the API response for a secret holds id/name/type, no value).
"""
import json
import sys
import urllib.error
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request

ACCOUNT = "47bbd2313870ecc5859202f97684bc61"
TOKEN_FILE = "/home/hatch/workspace/android-app/bridge/token.txt"


def main():
    with open(TOKEN_FILE) as f:
        token = f.read().strip()
    if not token:
        print("FAIL: empty token file")
        return 1
    body = json.dumps(
        {"name": "RELAY_SECRET", "text": token, "type": "secret_text"}
    ).encode()
    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        + ACCOUNT + "/workers/scripts/museclaw-door/secrets"
    )
    req = urllib.request.Request(url, data=body, method="PUT")
    req.add_header("Content-Type", "application/json")
    add_surrogate_to_request(req, "custom.cloudflare", allowed_hosts=["api.cloudflare.com"])
    try:
        with urllib.request.build_opener().open(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
            print("HTTP", resp.status, "success:", data.get("success"))
            return 0 if data.get("success") else 1
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, "FAILED")
        return 1


if __name__ == "__main__":
    sys.exit(main())
