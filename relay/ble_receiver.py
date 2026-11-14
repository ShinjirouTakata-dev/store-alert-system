# -*- coding: utf-8 -*-
"""BLE beacon bridge for register_led_speaker_relay (block 3-b).

Receives scan batches from beacon_receiver_app (block 3-a), stores raw
readings in SQLite, decides each tag's current zone from the strongest
receiver RSSI (with median smoothing + hysteresis so zones do not flap),
and exposes the current positions as JSON.

    beacon_receiver_app (per zone, Android)
        -> POST http://<relay-PC>:8091/ble-scan   (token required)
           {receiver_id, zone_id, timestamp,
            readings: [{uuid, major, minor, rssi, emergency?}]}
        -> this bridge (SQLite: ble_history.db)
        -> GET  /current  -> [{tag, minor, holder, role, zone, updated_at}]

Usage (on the relay PC):
    set BLE_BRIDGE_TOKEN=<a long random token>
    python ble_receiver.py --port 8091 --db ./ble_history.db --holders ./holders.json

Security note: the token is mandatory (same policy as camera_receiver.py).
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import statistics
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

DEFAULT_PORT = 8091


# --------------------------------------------------------------------------
# Zone decision (pure logic, unit-tested)
# --------------------------------------------------------------------------

def median_or_none(values):
    return statistics.median(values) if values else None


class ZoneTracker:
    """Decide a tag's current zone from per-zone RSSI samples.

    - Score per zone = median RSSI over the recent window (smoothing).
    - A different zone must beat the current zone's score by
      `hysteresis_db` and win `confirm_count` evaluations in a row
      before the zone actually changes (anti-flapping).
    - If no sample arrives for `exit_sec`, the tag is treated as exited.
    """

    def __init__(self, window_sec: float = 20.0, exit_sec: float = 45.0,
                 hysteresis_db: float = 5.0, confirm_count: int = 2):
        self.window_sec = window_sec
        self.exit_sec = exit_sec
        self.hysteresis_db = hysteresis_db
        self.confirm_count = confirm_count
        self._samples: dict[str, list[tuple[float, str, float]]] = {}
        self._current: dict[str, str | None] = {}
        self._candidate: dict[str, str | None] = {}
        self._candidate_count: dict[str, int] = {}
        self._last_seen: dict[str, float] = {}

    # -- data in ------------------------------------------------------
    def add_sample(self, tag: str, zone: str, rssi: float, ts: float) -> None:
        samples = self._samples.setdefault(tag, [])
        samples.append((ts, zone, float(rssi)))
        cutoff = ts - self.window_sec
        self._samples[tag] = [s for s in samples if s[0] >= cutoff]
        self._last_seen[tag] = max(self._last_seen.get(tag, ts), ts)

    # -- scoring ------------------------------------------------------
    def zone_scores(self, tag: str, now: float) -> dict[str, float]:
        cutoff = now - self.window_sec
        by_zone: dict[str, list[float]] = {}
        for ts, zone, rssi in self._samples.get(tag, []):
            if ts >= cutoff:
                by_zone.setdefault(zone, []).append(rssi)
        return {z: median_or_none(v) for z, v in by_zone.items()
                if median_or_none(v) is not None}

    def strongest_zone(self, tag: str, now: float) -> str | None:
        scores = self.zone_scores(tag, now)
        if not scores:
            return None
        return max(scores.items(), key=lambda kv: kv[1])[0]

    # -- state machine ------------------------------------------------
    def current_zone(self, tag: str) -> str | None:
        return self._current.get(tag)

    def evaluate(self, tag: str, now: float) -> list[dict]:
        """Return zone events (enter / change / exit) for this tag."""
        events: list[dict] = []
        last_seen = self._last_seen.get(tag)
        current = self._current.get(tag)

        if last_seen is not None and now - last_seen > self.exit_sec:
            if current is not None:
                events.append({"type": "exit", "tag": tag, "zone": current,
                               "timestamp": now})
            self._current[tag] = None
            self._candidate[tag] = None
            self._candidate_count[tag] = 0
            return events

        scores = self.zone_scores(tag, now)
        if not scores:
            return events
        strongest = max(scores.items(), key=lambda kv: kv[1])[0]

        if current is None:
            self._current[tag] = strongest
            events.append({"type": "enter", "tag": tag, "zone": strongest,
                           "timestamp": now})
            return events

        if strongest == current:
            self._candidate[tag] = None
            self._candidate_count[tag] = 0
            return events

        # Challenger zone: must clear the hysteresis margin (when the
        # current zone still has a score) and win repeatedly.
        current_score = scores.get(current)
        if current_score is not None and \
                scores[strongest] < current_score + self.hysteresis_db:
            self._candidate[tag] = None
            self._candidate_count[tag] = 0
            return events

        if self._candidate.get(tag) == strongest:
            self._candidate_count[tag] = self._candidate_count.get(tag, 0) + 1
        else:
            self._candidate[tag] = strongest
            self._candidate_count[tag] = 1

        if self._candidate_count[tag] >= self.confirm_count:
            events.append({"type": "change", "tag": tag, "zone": strongest,
                           "prev_zone": current, "timestamp": now})
            self._current[tag] = strongest
            self._candidate[tag] = None
            self._candidate_count[tag] = 0
        return events

    def tick(self, now: float) -> list[dict]:
        events: list[dict] = []
        for tag in list(self._last_seen.keys()):
            events.extend(self.evaluate(tag, now))
        return events

    def snapshot(self) -> dict[str, str]:
        return {t: z for t, z in self._current.items() if z is not None}


# --------------------------------------------------------------------------
# Storage
# --------------------------------------------------------------------------

class BleStore:
    def __init__(self, db_path: str | Path):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS raw_readings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL, receiver_id TEXT, zone_id TEXT,
                    tag_key TEXT NOT NULL, uuid TEXT, major INTEGER,
                    minor INTEGER, rssi INTEGER, emergency INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS zone_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL, tag_key TEXT NOT NULL, type TEXT NOT NULL,
                    zone_id TEXT, prev_zone TEXT
                );
                CREATE TABLE IF NOT EXISTS sos_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL, receiver_id TEXT, zone_id TEXT,
                    tag_key TEXT NOT NULL
                );
                """)

    def save_batch(self, receiver_id: str, zone_id: str, ts: float,
                   readings: list[dict]) -> list[str]:
        tags: list[str] = []
        with self._lock, self._conn:
            for r in readings:
                tag = tag_key(r.get("uuid"), r.get("major"), r.get("minor"))
                tags.append(tag)
                self._conn.execute(
                    "INSERT INTO raw_readings"
                    " (ts, receiver_id, zone_id, tag_key, uuid, major, minor,"
                    "  rssi, emergency) VALUES (?,?,?,?,?,?,?,?,?)",
                    (ts, receiver_id, zone_id, tag,
                     str(r.get("uuid", "")), _to_int(r.get("major")),
                     _to_int(r.get("minor")), _to_int(r.get("rssi")),
                     1 if r.get("emergency") else 0))
                if r.get("emergency"):
                    self._conn.execute(
                        "INSERT INTO sos_events (ts, receiver_id, zone_id,"
                        " tag_key) VALUES (?,?,?,?)",
                        (ts, receiver_id, zone_id, tag))
        return tags

    def save_events(self, events: list[dict]) -> None:
        if not events:
            return
        with self._lock, self._conn:
            for e in events:
                self._conn.execute(
                    "INSERT INTO zone_events (ts, tag_key, type, zone_id,"
                    " prev_zone) VALUES (?,?,?,?,?)",
                    (e["timestamp"], e["tag"], e["type"], e.get("zone"),
                     e.get("prev_zone")))

    def count(self, table: str) -> int:
        with self._lock:
            row = self._conn.execute(
                f"SELECT COUNT(*) AS c FROM {table}").fetchone()
        return int(row["c"])


def _to_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def tag_key(uuid, major, minor) -> str:
    return f"{str(uuid or '').lower()}:{major}:{minor}"


def minor_of(tag: str):
    try:
        return int(tag.rsplit(":", 1)[1])
    except (ValueError, IndexError):
        return None


# --------------------------------------------------------------------------
# Bridge (transport-independent core)
# --------------------------------------------------------------------------

class BleBridge:
    def __init__(self, db_path, holders: dict | None = None,
                 tracker: ZoneTracker | None = None):
        self.store = BleStore(db_path)
        self.tracker = tracker or ZoneTracker()
        self.holders = holders or {}
        self._updated_at: dict[str, float] = {}

    def holder_for(self, tag: str) -> dict:
        minor = minor_of(tag)
        h = self.holders.get(str(minor)) or self.holders.get(tag) or {}
        return {"name": h.get("name"), "role": h.get("role")}

    def ingest(self, payload: dict) -> dict:
        receiver_id = str(payload.get("receiver_id", ""))
        zone_id = str(payload.get("zone_id", ""))
        ts = float(payload.get("timestamp") or time.time())
        readings = payload.get("readings") or []
        if not isinstance(readings, list):
            raise ValueError("readings must be a list")

        tags = self.store.save_batch(receiver_id, zone_id, ts, readings)
        events: list[dict] = []
        seen_tags: set[str] = set()
        for r, tag in zip(readings, tags):
            rssi = _to_int(r.get("rssi"))
            if rssi is not None:
                self.tracker.add_sample(tag, zone_id, rssi, ts)
            self._updated_at[tag] = ts
            if tag not in seen_tags:
                seen_tags.add(tag)
                events.extend(self.tracker.evaluate(tag, ts))
        events.extend(self.tracker.tick(ts))
        self.store.save_events(events)
        return {"accepted": len(readings), "events": events}

    def current(self, now: float | None = None) -> list[dict]:
        now = now or time.time()
        self.store.save_events(self.tracker.tick(now))
        out = []
        for tag, zone in sorted(self.tracker.snapshot().items()):
            holder = self.holder_for(tag)
            out.append({
                "tag": tag, "minor": minor_of(tag),
                "holder": holder["name"], "role": holder["role"],
                "zone": zone,
                "updated_at": self._updated_at.get(tag),
            })
        return out


# --------------------------------------------------------------------------
# HTTP transport
# --------------------------------------------------------------------------

def make_handler(bridge: BleBridge, token: str):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # keep stdout clean
            pass

        def _authorized(self) -> bool:
            auth = self.headers.get("Authorization", "")
            if auth == f"Bearer {token}":
                return True
            if self.headers.get("X-Auth-Token") == token:
                return True
            qs = parse_qs(urlparse(self.path).query)
            return qs.get("token", [None])[0] == token

        def _send_json(self, code: int, obj) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/health":
                self._send_json(200, {"ok": True})
                return
            if path == "/current":
                if not self._authorized():
                    self._send_json(403, {"error": "forbidden"})
                    return
                self._send_json(200, {"positions": bridge.current()})
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self):
            path = urlparse(self.path).path
            if path != "/ble-scan":
                self._send_json(404, {"error": "not found"})
                return
            if not self._authorized():
                self._send_json(403, {"error": "forbidden"})
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                result = bridge.ingest(payload)
            except (ValueError, json.JSONDecodeError) as e:
                self._send_json(400, {"error": str(e)})
                return
            self._send_json(200, result)

    return Handler


def load_holders(path: str | None) -> dict:
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser(description="BLE beacon bridge (block 3-b)")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--db", default="./ble_history.db")
    ap.add_argument("--holders", default="./holders.json")
    ap.add_argument("--token", default=os.environ.get("BLE_BRIDGE_TOKEN", ""))
    args = ap.parse_args()

    if not args.token:
        raise SystemExit(
            "token is required: set BLE_BRIDGE_TOKEN or pass --token")

    bridge = BleBridge(args.db, holders=load_holders(args.holders))
    server = ThreadingHTTPServer((args.host, args.port),
                                 make_handler(bridge, args.token))
    print(f"ble_receiver listening on {args.host}:{args.port} "
          f"(db={args.db})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
