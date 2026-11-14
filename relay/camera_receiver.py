# -*- coding: utf-8 -*-
"""Camera HTTP receiver for register_led_speaker_relay.

Purpose
-------
AXIS M-3085v has no way to talk to the relay directly: the relay only
watches SQL Server, log files and a drop directory (see monitors.py:
SQLMonitor / LogFileMonitor / DropDirMonitor). There is no HTTP ingest
endpoint and no MQTT client in the relay.

This tiny stdlib-only receiver closes that gap with zero changes to
monitors.py / dispatcher.py:

    Camera (event rule, HTTP notification)
        -> POST http://<relay-PC>:8090/camera-event?token=<TOKEN>
        -> this script writes CAMERA_<scenario>_<timestamp>.txt
           into the relay's drop/inbox (atomic .tmp + rename)
        -> existing DropDirMonitor + `camera_motion` rule fire the
           AXIS D4200-VE speakers and the AppHub WebSocket (:8765)
           to store_alert_app / Xiaomi Smart Band 11.

Usage (on the relay PC, inside C:\\register_led_speaker_relay)
----------------------------------------------------------------
    set CAMERA_RECEIVER_TOKEN=<a long random token>
    python camera_receiver.py --inbox ./drop/inbox --port 8090

    Test without the camera:
    curl -X POST "http://127.0.0.1:8090/camera-event?token=<TOKEN>" ^
      -H "Content-Type: application/json" ^
      -d "{\"scenario\": \"entrance\", \"message\": \"入口で人を検知しました\"}"

    Then check logs/drop/drop_YYYYMMDD.log for
    "OK rule=camera_motion file=CAMERA_entrance_...txt".

Camera side (AXIS M-3085v web UI)
----------------------------------
1. Recipient: System > Events > Recipients > Add
   Type: HTTP
   URL:  http://<relay-PC-IP>:8090/camera-event?token=<TOKEN>
2. Rule: System > Events > Rules > Add
   Condition: Application > AXIS Video Motion Detection
              (or an AXIS Object Analytics scenario, if installed)
   Action:    Notifications > Send notification through HTTP
   Recipient: the one above, Method: POST
   Body:      {"scenario": "entrance", "message": "入口で人を検知しました"}
   (one rule per scenario; change `scenario` / `message` per rule)
3. Windows Firewall on the relay PC must allow inbound TCP 8090
   from the camera's IP.

Security note: the token is mandatory. The relay's admin UI (:8080)
is currently unauthenticated, so do not add another unauthenticated
ingest endpoint to the same LAN. Rotate the token if it leaks.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SAFE = re.compile(r"[^A-Za-z0-9_-]+")


def safe_name(value: str, default: str = "motion") -> str:
    cleaned = SAFE.sub("_", (value or "").strip()).strip("_")[:40]
    return cleaned or default


class Receiver:
    def __init__(self, inbox: Path, token: str):
        self.inbox = inbox
        self.token = token
        self.inbox.mkdir(parents=True, exist_ok=True)

    def store(self, scenario: str, message: str) -> Path:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        rand = secrets.token_hex(2)
        name = f"CAMERA_{safe_name(scenario)}_{stamp}_{rand}.txt"
        tmp = self.inbox / f".{name}.tmp"
        final = self.inbox / name
        tmp.write_text(message.strip() or "カメラで動きを検知しました",
                       encoding="utf-8")
        os.replace(tmp, final)  # atomic: DropDirMonitor ignores *.tmp
        return final


def make_handler(receiver: Receiver):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep stdout readable
            sys.stdout.write("[camera-receiver] %s\n" % (args[0] % args[1:]))
            sys.stdout.flush()

        def _send(self, code: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self, query: dict) -> bool:
            token = (query.get("token") or [None])[0]
            header = self.headers.get("X-Camera-Token")
            return token == receiver.token or header == receiver.token

        def _read_message(self, query: dict) -> tuple[str, str]:
            scenario = (query.get("scenario") or ["motion"])[0]
            message = (query.get("message") or [""])[0]
            length = int(self.headers.get("Content-Length") or 0)
            if length > 0:
                raw = self.rfile.read(length).decode("utf-8", "replace")
                ctype = self.headers.get("Content-Type") or ""
                if "application/json" in ctype:
                    try:
                        data = json.loads(raw)
                        scenario = str(data.get("scenario") or scenario)
                        message = str(data.get("message") or message)
                    except json.JSONDecodeError:
                        message = message or raw
                elif raw.strip():
                    message = message or raw
            return scenario, message

        def _drain(self) -> None:
            # Discard any request body so HTTP/1.1 keep-alive stays in sync
            # when we reject before reading it (e.g. 403).
            length = int(self.headers.get("Content-Length") or 0)
            if length > 0:
                self.rfile.read(length)

        def _handle_event(self) -> None:
            query = parse_qs(urlparse(self.path).query)
            if not self._authorized(query):
                self._drain()
                self._send(403, {"ok": False, "error": "bad token"})
                return
            scenario, message = self._read_message(query)
            try:
                path = receiver.store(scenario, message)
            except Exception as exc:  # noqa: BLE001 - report, don't crash
                self._send(500, {"ok": False, "error": str(exc)})
                return
            self._send(200, {"ok": True, "file": path.name})

        def do_POST(self):
            if urlparse(self.path).path == "/camera-event":
                self._handle_event()
            else:
                self._send(404, {"ok": False, "error": "not found"})

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                self._send(200, {"ok": True})
            elif parsed.path == "/camera-event":
                self._handle_event()  # Axis GET notifications: ?message=...&scenario=...
            else:
                self._send(404, {"ok": False, "error": "not found"})

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--inbox", default="./drop/inbox")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--token", default=os.environ.get("CAMERA_RECEIVER_TOKEN", ""))
    args = ap.parse_args()
    if not args.token:
        print("ERROR: set CAMERA_RECEIVER_TOKEN env var or pass --token "
              "(a long random token). Refusing to start unauthenticated.",
              file=sys.stderr)
        return 2
    receiver = Receiver(Path(args.inbox), args.token)
    server = ThreadingHTTPServer((args.host, args.port),
                                 make_handler(receiver))
    print(f"[camera-receiver] listening on {args.host}:{args.port} "
          f"-> inbox {receiver.inbox.resolve()}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
