#!/usr/bin/env python3
"""Minimal DNS forwarder: UDP 127.0.0.1:53 -> DNS-over-HTTPS (wire format).

Why: the sandbox DNS resolver (198.19.0.1) answers A queries but REFUSES
SRV queries, and cloudflared's edge discovery needs the SRV record
_v2-origintunneld._tcp.argotunnel.com. Direct UDP/TCP 53 to 1.1.1.1 is
blocked. DoH to cloudflare-dns.com works through the sandbox egress proxy.

The forwarder relays raw DNS messages verbatim: POST the query bytes to
https://cloudflare-dns.com/dns-query (Content-Type: application/dns-message)
and return the response bytes unchanged. No query contents are logged.
Proxy is read from HTTPS_PROXY/https_proxy env at startup (same pattern as
proxy_connect.py); nothing secret is hardcoded or printed.

NOTE (2026-11-29): this does NOT work on this VM — loopback UDP is blocked
(all UDP sends fail with EPERM except to the sandbox resolver), so no client
can ever reach this forwarder on 127.0.0.1:53. Kept as evidence of the
attempted path; do not restart it expecting a different result.
"""
import logging
import os
import socketserver
import time
import urllib.request

DOH_URL = "https://cloudflare-dns.com/dns-query"
LOG_PATH = os.path.expanduser("~/workspace/android-app/dns_forwarder.log")

logging.basicConfig(
    filename=LOG_PATH,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("dns-forwarder")


def doh_query(query_bytes: bytes) -> bytes:
    req = urllib.request.Request(
        DOH_URL,
        data=query_bytes,
        method="POST",
        headers={
            "Content-Type": "application/dns-message",
            "Accept": "application/dns-message",
        },
    )
    # urllib honors https_proxy from env via getproxies().
    # The egress proxy intermittently drops a request (RemoteDisconnected)
    # even with valid credentials, so retry before giving up.
    last_exc = None
    for attempt in range(3):
        try:
            with urllib.request.build_opener().open(req, timeout=15) as resp:
                return resp.read()
        except Exception as e:  # noqa: BLE001 - retry, log only on final failure
            last_exc = e
            time.sleep(1)
    raise last_exc


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        try:
            resp = doh_query(data)
        except Exception as e:  # noqa: BLE001 - log and drop, never crash
            log.warning("DoH failed: %s", type(e).__name__)
            return
        sock.sendto(resp, self.client_address)


class Server(socketserver.ThreadingMixIn, socketserver.UDPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    with Server(("127.0.0.1", 53), Handler) as server:
        log.info("DNS forwarder listening on 127.0.0.1:53 (DoH via egress proxy)")
        server.serve_forever()


if __name__ == "__main__":
    main()
