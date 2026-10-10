#!/usr/bin/env python3
"""Loopback peer recorder for check-mate Gate B harnesses.

Plays the *other side* of a vulnerable interaction and records what the Origin
actually sent, so a sink hit can be proven without any non-Origin host.

Two modes:

  --mode http   Minimal HTTP/1.1 server. Logs one line per request:
                [ISO8601] METHOD URI HTTP/1.1 | Host: <host header> | len=<n>
                Optionally replies with a configurable status/body, and can
                serve a large body in chunks with an optional per-chunk delay
                (useful to drive streaming/size/race sinks).

  --mode tcp    Raw TCP server. Logs the first N bytes of hex+ascii per
                connection. Optionally writes a configured payload to the peer.

Origin-local only: the listener always binds 127.0.0.1 unless --host is given,
and P6 must never point a harness at a non-Origin address.

Examples
--------
Record requests a client library sends, then answer 200:
    python3 peer_recorder.py --mode http --port 8273 --log hits.log

Act as a slow, large upstream (streaming/size sink):
    python3 peer_recorder.py --mode http --port 8090 --log up.log \
        --body-size 16777216 --chunk-size 4096 --chunk-delay 0.005

Record raw bytes on a non-HTTP protocol:
    python3 peer_recorder.py --mode tcp --port 9000 --log tcp.log --send-hex '00ff'
"""

from __future__ import annotations

import argparse
import datetime
import os
import signal
import socket
import sys
import threading
import time

_RUNNING = True


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


def _log(path: str, line: str) -> None:
    line = f"[{_now()}] {line}"
    print(line, flush=True)
    if not path:
        return
    with open(path, "a", encoding="utf-8", errors="replace") as fh:
        fh.write(line + "\n")


def _stop(_signum, _frame):  # pragma: no cover - signal path
    global _RUNNING
    _RUNNING = False


def _read_headers(conn: socket.socket, limit: int = 65536) -> bytes:
    data = b""
    conn.settimeout(10.0)
    while b"\r\n\r\n" not in data and len(data) < limit:
        try:
            chunk = conn.recv(4096)
        except (TimeoutError, socket.timeout):
            break
        if not chunk:
            break
        data += chunk
    return data


def _serve_http(conn: socket.socket, args: argparse.Namespace) -> None:
    try:
        head = _read_headers(conn)
        if not head:
            return
        lines = head.split(b"\r\n")
        request_line = lines[0].decode("latin-1", "replace") if lines else ""
        headers = {}
        for raw in lines[1:]:
            if b":" in raw:
                key, _, value = raw.partition(b":")
                headers[key.decode("latin-1", "replace").strip().lower()] = \
                    value.decode("latin-1", "replace").strip()

        # Drain any declared body so the client is not blocked on write.
        try:
            length = int(headers.get("content-length", "0") or 0)
        except ValueError:
            length = 0
        while length > 0:
            chunk = conn.recv(min(65536, length))
            if not chunk:
                break
            length -= len(chunk)

        _log(
            args.log,
            f"HTTP {request_line} | Host={headers.get('host', '-')} | "
            f"len={len(head)} | hdrs={sorted(headers)}",
        )

        body = args.body.encode("utf-8", "replace")
        if args.body_size > 0:
            conn.sendall(
                f"HTTP/1.1 {args.status} OK\r\n"
                f"Content-Type: application/octet-stream\r\n"
                f"Content-Length: {args.body_size}\r\n"
                "Connection: close\r\n\r\n".encode("latin-1")
            )
            sent = 0
            unit = args.chunk_size if args.chunk_size > 0 else 65536
            filler = b"A" * unit
            while sent < args.body_size and _RUNNING:
                piece = filler[: min(unit, args.body_size - sent)]
                conn.sendall(piece)
                sent += len(piece)
                if args.chunk_delay > 0:
                    time.sleep(args.chunk_delay)
            _log(args.log, f"SENT body_size={sent} chunks~{unit}")
            return

        payload = body or b"recorded\n"
        conn.sendall(
            f"HTTP/1.1 {args.status} OK\r\n"
            f"Content-Type: text/plain\r\n"
            f"Content-Length: {len(payload)}\r\n"
            "Connection: close\r\n\r\n".encode("latin-1") + payload
        )
    except (BrokenPipeError, ConnectionResetError, OSError) as exc:
        _log(args.log, f"HTTP peer error: {exc.__class__.__name__}: {exc}")
    finally:
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        conn.close()


def _serve_tcp(conn: socket.socket, args: argparse.Namespace) -> None:
    try:
        conn.settimeout(10.0)
        buf = b""
        while len(buf) < args.capture:
            try:
                chunk = conn.recv(min(65536, args.capture - len(buf)))
            except (TimeoutError, socket.timeout):
                break
            if not chunk:
                break
            buf += chunk
        ascii_repr = "".join(chr(b) if 32 <= b < 127 else "." for b in buf[: args.capture])
        _log(args.log, f"TCP recv={len(buf)} hex={buf[: args.capture].hex()} ascii={ascii_repr}")
        if args.send_hex:
            conn.sendall(bytes.fromhex(args.send_hex))
            _log(args.log, f"TCP sent {len(args.send_hex) // 2} bytes")
    except OSError as exc:
        _log(args.log, f"TCP peer error: {exc.__class__.__name__}: {exc}")
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Loopback peer recorder for Gate B harnesses")
    parser.add_argument("--mode", choices=("http", "tcp"), default="http")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--host", default="127.0.0.1",
                        help="bind address; keep 127.0.0.1 for Origin-local harnesses")
    parser.add_argument("--log", default="/tmp/peer_hits.log", help="hit log path ('' to disable)")
    parser.add_argument("--status", default="200 OK")
    parser.add_argument("--body", default="", help="fixed response body (http mode)")
    parser.add_argument("--body-size", type=int, default=0,
                        help="stream N bytes instead of a fixed body (http mode)")
    parser.add_argument("--chunk-size", type=int, default=65536)
    parser.add_argument("--chunk-delay", type=float, default=0.0,
                        help="seconds between chunks (drives streaming/race sinks)")
    parser.add_argument("--capture", type=int, default=512, help="tcp mode: bytes to record")
    parser.add_argument("--send-hex", default="", help="tcp mode: hex payload to send back")
    parser.add_argument("--pidfile", default="")
    args = parser.parse_args(argv)

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    if args.log:
        os.makedirs(os.path.dirname(os.path.abspath(args.log)) or ".", exist_ok=True)

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.host, args.port))
    srv.listen(64)
    srv.settimeout(0.5)

    if args.pidfile:
        with open(args.pidfile, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))

    _log(args.log, f"peer_recorder mode={args.mode} listening on {args.host}:{args.port} pid={os.getpid()}")

    handler = _serve_http if args.mode == "http" else _serve_tcp
    while _RUNNING:
        try:
            conn, _addr = srv.accept()
        except (TimeoutError, socket.timeout):
            continue
        except OSError:
            break
        threading.Thread(target=handler, args=(conn, args), daemon=True).start()

    srv.close()
    _log(args.log, "peer_recorder stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())