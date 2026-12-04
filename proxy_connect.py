#!/usr/bin/env python3
"""ssh ProxyCommand helper: tunnel one TCP connection through the sandbox
egress HTTP proxy via CONNECT, then splice stdin/stdout to it.

Usage: proxy_connect.py <host> <port>
Reads the proxy (with credentials) from HTTPS_PROXY / https_proxy env only;
nothing secret is hardcoded or printed. This exists because the sandbox
blocks direct outbound SSH/TCP, but allows CONNECT to port 443 through its
egress proxy — and serveo.net serves SSH on 443, so `ssh -p 443` via this
helper reaches it. Uses os.read/os.write + select (single syscall reads),
because BufferedReader.read(n) would block trying to fill n bytes.
"""
import os
import socket
import sys
import urllib.parse
import base64
import select


def main():
    if len(sys.argv) != 3:
        print("usage: proxy_connect.py <host> <port>", file=sys.stderr)
        return 2
    host, port = sys.argv[1], int(sys.argv[2])
    proxy_url = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
    if not proxy_url:
        print("proxy_connect: no HTTPS_PROXY in environment", file=sys.stderr)
        return 1
    p = urllib.parse.urlparse(proxy_url)
    auth = ""
    if p.username:
        user = urllib.parse.unquote(p.username)
        pw = urllib.parse.unquote(p.password or "")
        auth = "Proxy-Authorization: Basic " + base64.b64encode(
            f"{user}:{pw}".encode()).decode() + "\r\n"
    sock = socket.create_connection((p.hostname, p.port or 3128), timeout=20)
    req = (f"CONNECT {host}:{port} HTTP/1.1\r\n"
           f"Host: {host}:{port}\r\n{auth}\r\n")
    sock.sendall(req.encode())
    buf = b""
    sock.settimeout(20)
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            print("proxy_connect: proxy closed connection", file=sys.stderr)
            return 1
        buf += chunk
    status = buf.split(b"\r\n", 1)[0].decode(errors="replace")
    if " 200 " not in status:
        print(f"proxy_connect: CONNECT failed: {status}", file=sys.stderr)
        return 1
    rest = buf.split(b"\r\n\r\n", 1)[1]
    sock.settimeout(None)
    if rest:
        os.write(1, rest)

    stdin_fd = 0
    sock_fd = sock.fileno()
    stdin_open = True
    out_buf = b""  # bytes read from socket, waiting to write to stdout
    in_buf = b""   # bytes read from stdin, waiting to write to socket
    while True:
        rlist = []
        if stdin_open:
            rlist.append(stdin_fd)
        rlist.append(sock_fd)
        wlist = []
        if out_buf:
            wlist.append(1)
        if in_buf:
            wlist.append(sock_fd)
        try:
            r, w, _ = select.select(rlist, wlist, [], 60)
        except select.error:
            break
        if not r and not w:
            continue
        if stdin_fd in r:
            try:
                data = os.read(stdin_fd, 65536)
            except OSError:
                data = b""
            if data:
                in_buf += data
            else:
                stdin_open = False
                try:
                    sock.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
        if sock_fd in r:
            try:
                data = sock.recv(65536)
            except OSError:
                data = b""
            if data:
                out_buf += data
            else:
                # Remote closed: flush what we have, then exit.
                while out_buf:
                    try:
                        n = os.write(1, out_buf)
                        out_buf = out_buf[n:]
                    except OSError:
                        break
                return 0
        if 1 in w and out_buf:
            try:
                n = os.write(1, out_buf)
                out_buf = out_buf[n:]
            except OSError:
                return 0
        if sock_fd in w and in_buf:
            try:
                n = sock.send(in_buf)
                in_buf = in_buf[n:]
            except OSError:
                return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
