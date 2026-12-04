#!/usr/bin/env python3
"""Generic Worker deployer (multipart script upload, Cloudflare API).

Usage: python3 deploy_worker.py <script-name> <js-path> [metadata-json]
- metadata-json (optional): extra metadata merged over the default
  {"main_module": <basename>, "compatibility_date": "2026-11-30"}
  (use it for bindings/migrations, e.g. Durable Objects).
- After upload, enables the workers.dev route for the script.
The API token never appears here (dynamic_credentials surrogate).
Prints HTTP status + API response (truncated, no secrets).
"""
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request

ACCOUNT = "47bbd2313870ecc5859202f97684bc61"


def cf_put(path, body, ctype="multipart/form-data; boundary="):
    url = "https://api.cloudflare.com" + path
    req = urllib.request.Request(url, data=body, method="PUT")
    if ctype:
        req.add_header("Content-Type", ctype)
    add_surrogate_to_request(req, "custom.cloudflare", allowed_hosts=["api.cloudflare.com"])
    try:
        with urllib.request.build_opener().open(req, timeout=60) as resp:
            return resp.status, resp.read().decode()[:2000]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:2000]


def main():
    if len(sys.argv) < 3:
        print("usage: deploy_worker.py <script-name> <js-path> [metadata-json]", file=sys.stderr)
        return 2
    name, js_path = sys.argv[1], sys.argv[2]
    with open(js_path, "rb") as f:
        script = f.read()
    metadata = {"main_module": os.path.basename(js_path), "compatibility_date": "2026-11-30"}
    if len(sys.argv) > 3:
        with open(sys.argv[3]) as f:
            metadata.update(json.load(f))
    boundary = uuid.uuid4().hex
    meta = json.dumps(metadata).encode()
    parts = []
    parts.append(
        b"--" + boundary.encode() + b"\r\n"
        b'Content-Disposition: form-data; name="metadata"\r\n'
        b"Content-Type: application/json\r\n\r\n" + meta + b"\r\n"
    )
    parts.append(
        b"--" + boundary.encode() + b"\r\n"
        b'Content-Disposition: form-data; name="' + os.path.basename(js_path).encode() + b'"; filename="' + os.path.basename(js_path).encode() + b'"\r\n'
        b"Content-Type: application/javascript+module\r\n\r\n" + script + b"\r\n"
    )
    parts.append(b"--" + boundary.encode() + b"--\r\n")
    body = b"".join(parts)
    status, text = cf_put(
        f"/client/v4/accounts/{ACCOUNT}/workers/scripts/{name}",
        body,
        "multipart/form-data; boundary=" + boundary,
    )
    print("UPLOAD HTTP", status)
    print(text)
    if status != 200:
        return 1
    # Enable the workers.dev route (new scripts have it disabled by default).
    url = f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/workers/scripts/{name}/subdomain"
    req = urllib.request.Request(url, data=json.dumps({"enabled": True}).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    add_surrogate_to_request(req, "custom.cloudflare", allowed_hosts=["api.cloudflare.com"])
    try:
        with urllib.request.build_opener().open(req, timeout=30) as resp:
            print("SUBDOMAIN HTTP", resp.status)
            print(resp.read().decode()[:500])
    except urllib.error.HTTPError as e:
        print("SUBDOMAIN HTTP", e.code)
        print(e.read().decode()[:500])
    return 0


if __name__ == "__main__":
    sys.exit(main())
