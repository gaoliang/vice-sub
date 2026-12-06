"""Serve the pairing link, read-only snapshot, and local microphone controls."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
import json
from pathlib import Path
import secrets
import sys
from threading import BoundedSemaphore, Lock, Thread
from time import monotonic
from urllib.parse import urlsplit


ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
BUSY = {"permission", "loading", "listening"}
PAGE_POLICY = "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"


class Rejected(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


class Companion:
    def __init__(self, emit):
        self.emit = emit
        self.token = secrets.token_urlsafe(24)
        self.lock = Lock()
        self.state = {"phase": "idle", "source": "none", "canListen": False}
        self.pending = None

    def snapshot(self):
        with self.lock:
            return {**self.state, "pending": self.pending is not None}

    def control(self, action):
        with self.lock:
            if self.pending:
                raise Rejected(409, "busy")
            is_busy = self.state["phase"] in BUSY
            if action == "start":
                if is_busy:
                    raise Rejected(409, "busy")
                if not self.state.get("canListen"):
                    raise Rejected(409, "resources")
            elif not is_busy or self.state["source"] not in ("mac", "windows"):
                raise Rejected(409, "notListening")
            request = secrets.token_urlsafe(12)
            self.pending = (request, monotonic() + 8)
            self.emit(type="control", request=request, action=action)

    def tick(self):
        with self.lock:
            if self.pending and monotonic() > self.pending[1]:
                self.pending = None

    def read_host(self, message):
        with self.lock:
            if message.get("type") == "state":
                incoming = message.get("state")
                if isinstance(incoming, dict) and "phase" in incoming and "source" in incoming:
                    self.state = incoming
            elif message.get("type") == "ack" and self.pending and message.get("request") == self.pending[0]:
                self.pending = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send_payload(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("Content-Security-Policy", PAGE_POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "microphone=(), camera=()")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def json(self, status, payload):
        self.send_payload(status, json.dumps(payload, ensure_ascii=False, allow_nan=False).encode(),
                          "application/json; charset=utf-8")

    @property
    def companion(self):
        return self.server.companion

    def check_token(self):
        expected = f"Bearer {self.companion.token}".encode()
        supplied = self.headers.get("Authorization", "").encode()
        if not secrets.compare_digest(expected, supplied):
            raise Rejected(401, "unauthorized")

    def do_GET(self):
        try:
            path = urlsplit(self.path).path
            if path == "/api/state":
                self.check_token()
                self.json(200, self.companion.snapshot())
            elif path in self.server.assets:
                mime, body = self.server.assets[path]
                self.send_payload(200, body, mime)
            else:
                raise Rejected(404, "notFound")
        except Rejected as error:
            self.json(error.status, {"error": error.code})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass

    def do_POST(self):
        try:
            self.check_token()
            action = {"/api/listen": "start", "/api/stop": "stop"}.get(urlsplit(self.path).path)
            if action is None:
                raise Rejected(404, "notFound")
            if self.headers.get("Content-Length", "0") != "0" or self.headers.get("Transfer-Encoding"):
                raise Rejected(400, "invalidBody")
            self.companion.control(action)
            self.send_payload(202, b"", "text/plain")
        except Rejected as error:
            self.json(error.status, {"error": error.code})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, companion, assets):
        self.companion = companion
        self.assets = assets
        self.capacity = BoundedSemaphore(16)
        super().__init__(address, Handler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address

    def process_request(self, request, address):
        if not self.capacity.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.capacity.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.capacity.release()

    def service_actions(self):
        self.companion.tick()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--web-root", type=Path, required=True)
    parser.add_argument("--bind", type=IPv4Address, default=IPv4Address("127.0.0.1"))
    parser.add_argument("--port", type=int, default=8732)
    args = parser.parse_args()
    if args.bind.is_unspecified:
        parser.error("--bind must be a specific IPv4 address for the pairing link")
    output_lock = Lock()

    def emit(**message):
        with output_lock:
            print(json.dumps(message, ensure_ascii=False), flush=True)

    assets = {path: (mime, (args.web_root / file).read_bytes()) for path, (file, mime) in ASSETS.items()}
    companion = Companion(emit)
    with Server((str(args.bind), args.port), companion, assets) as server:
        def read_host():
            for line in sys.stdin:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict):
                    companion.read_host(message)
            server.shutdown()

        emit(type="ready", url=f"http://{args.bind}:{server.server_port}/#key={companion.token}")
        Thread(target=read_host, daemon=True).start()
        server.serve_forever(poll_interval=0.25)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print(json.dumps({"type": "error", "detail": str(error)}), flush=True)
        sys.exit(1)
