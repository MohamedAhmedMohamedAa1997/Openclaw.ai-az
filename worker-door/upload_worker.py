#!/usr/bin/env python3
"""Upload the museclaw-door Worker script to Cloudflare (multipart upload).

Usage: python3 upload_worker.py [worker.js path]
Reuses the custom.cloudflare surrogate pattern; the token never appears here.
Prints the HTTP status and the API response body (truncated).
"""
import json
import sys
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request

ACCOUNT = "47bbd2313870ecc5859202f97684bc61"
SCRIPT_NAME = "museclaw-door"


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "worker.js"
    with open(path, "rb") as f:
        script = f.read()
    boundary = uuid.uuid4().hex
    metadata = json.dumps(
        {"main_module": "worker.js", "compatibility_date": "2026-11-30"}
    ).encode()
    parts = []
    parts.append(
        b"--" + boundary.encode() + b"\r\n"
        b'Content-Disposition: form-data; name="metadata"\r\n'
        b"Content-Type: application/json\r\n\r\n" + metadata + b"\r\n"
    )
    parts.append(
        b"--" + boundary.encode() + b"\r\n"
        b'Content-Disposition: form-data; name="worker.js"; filename="worker.js"\r\n'
        b"Content-Type: application/javascript+module\r\n\r\n" + script + b"\r\n"
    )
    parts.append(b"--" + boundary.encode() + b"--\r\n")
    body = b"".join(parts)
    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        + ACCOUNT + "/workers/scripts/" + SCRIPT_NAME
    )
    req = urllib.request.Request(url, data=body, method="PUT")
    req.add_header("Content-Type", "multipart/form-data; boundary=" + boundary)
    add_surrogate_to_request(req, "custom.cloudflare", allowed_hosts=["api.cloudflare.com"])
    try:
        with urllib.request.build_opener().open(req, timeout=60) as resp:
            print("HTTP", resp.status)
            print(resp.read().decode()[:1500])
    except urllib.error.HTTPError as e:
        print("HTTP", e.code)
        print(e.read().decode()[:1500])


if __name__ == "__main__":
    main()
