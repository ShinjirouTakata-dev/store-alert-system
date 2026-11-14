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
    INGICS iGS03E gateways (production) can post their scan reports to
        -> POST http://<relay-PC>:8091/igs03     (token required)
           text/plain body of $GPRP lines (CSV); the iBeacon payload is
           decoded from the raw packet and merged into the same ingest
           path. Gateway MAC -> zone mapping: --gateways gateways.json
        -> this bridge (SQLite: ble_history.db)
        -> GET  /current   -> [{tag, minor, holder, role, zone, updated_at}]
        -> GET  /stays     -> zone stay history (derived from zone_events)
        -> GET  /timeline  -> one tag's route: stay segments + zone events
           (dashboard APIs; same token auth; see docs/BEACON_DESIGN.md)

Usage (on the relay PC):
    set BLE_BRIDGE_TOKEN=<a long random token>
    python ble_receiver.py --port 8091 --db ./ble_history.db --holders ./holders.json

Security note: the token is mandatory (same policy as camera_receiver.py).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import statistics
import threading
import time
from datetime import datetime, timedelta, timezone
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
        # (tag -> (evaluated_at, sample_count)) for evaluate() idempotency.
        self._last_eval: dict[str, tuple[float, int]] = {}

    # -- data in ------------------------------------------------------
    def add_sample(self, tag: str, zone: str, rssi: float, ts: float) -> None:
        samples = self._samples.setdefault(tag, [])
        entry = (ts, zone, float(rssi))
        # Exact duplicate (a re-sent batch carries identical samples):
        # storing it again would bias the median toward the duplicated
        # receiver and serves no purpose.
        if entry not in samples:
            samples.append(entry)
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
        """Return zone events (enter / change / exit) for this tag.

        Idempotent for an unchanged state: calling evaluate() again at
        the same timestamp with no new samples returns no events and
        does not advance the hysteresis candidate counter. ingest()
        evaluates each reported tag and then ticks all tags at the same
        timestamp; without this guard a challenger zone would be counted
        twice for a single moment, and duplicate zone events could be
        emitted when several receivers report the same tag at once.
        """
        state_key = (now, len(self._samples.get(tag, [])))
        if self._last_eval.get(tag) == state_key:
            return []
        self._last_eval[tag] = state_key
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

    def force_exit(self, tag: str, at_ts: float,
                   reason: str = "") -> list[dict]:
        """Close the tag's current stay at an exact timestamp and reset
        its state (used when acquisition must stop at a fixed boundary,
        e.g. the end of the holder's work hours). Samples are cleared so
        a later evaluate() cannot resurrect the stay from stale data."""
        events: list[dict] = []
        current = self._current.get(tag)
        if current is not None:
            events.append({"type": "exit", "tag": tag, "zone": current,
                           "timestamp": at_ts, "reason": reason})
        self._current[tag] = None
        self._candidate[tag] = None
        self._candidate_count[tag] = 0
        self._samples.pop(tag, None)
        self._last_seen.pop(tag, None)
        self._last_eval.pop(tag, None)
        return events


# --------------------------------------------------------------------------
# Work-hours gate (privacy rule: acquire only during working hours)
# --------------------------------------------------------------------------

#: Acquisition windows are defined in store local time. The stores are
#: in Japan, which has no DST, so a fixed +09:00 offset is exact and
#: avoids depending on tzdata being present on the relay PC.
JST = timezone(timedelta(hours=9), "JST")


def _parse_hhmm(value, *, allow_24: bool = False) -> int | None:
    """'HH:MM' -> minutes of day, or None when malformed.

    With allow_24, '24:00' is accepted as 1440 (end of day) so a full
    24-hour window can be written as 00:00-24:00."""
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) != 2:
        return None
    try:
        h, m = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if allow_24 and h == 24 and m == 0:
        return 1440
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return h * 60 + m


class WorkWindow:
    """One holder's daily acquisition window in JST.

    start/end are minutes of day. When start > end the window wraps
    past midnight (night shift, e.g. 22:00-06:00).
    """

    def __init__(self, start_min: int, end_min: int):
        self.start_min = start_min
        self.end_min = end_min

    @classmethod
    def from_holder(cls, holder: dict | None) -> "WorkWindow | None":
        """The holder's explicitly configured window, or None when the
        holder does not restrict acquisition (the initial value is a
        full 24 hours — see full_day())."""
        if not holder:
            return None
        start = _parse_hhmm(holder.get("work_start"))
        end = _parse_hhmm(holder.get("work_end"), allow_24=True)
        if start is None or end is None or start == end:
            return None
        return cls(start, end)

    @classmethod
    def full_day(cls) -> "WorkWindow":
        """00:00-24:00 — the initial value for every holder. Leaving
        the store takes the tag out of radio range anyway, so in
        practice stays also end naturally by silence."""
        return cls(0, 1440)

    @property
    def wraps(self) -> bool:
        return self.start_min > self.end_min

    def _interval(self, day) -> tuple[float, float]:
        """(start_epoch, end_epoch) of the window starting on local date
        `day` (a datetime.date in JST)."""
        base = datetime(day.year, day.month, day.day, tzinfo=JST)
        start = base + timedelta(minutes=self.start_min)
        end = base + timedelta(minutes=self.end_min)
        if self.wraps:
            end += timedelta(days=1)
        return start.timestamp(), end.timestamp()

    def contains(self, ts: float) -> bool:
        day = datetime.fromtimestamp(ts, JST).date()
        for offset in (-1, 0):
            start, end = self._interval(day + timedelta(days=offset))
            if start <= ts < end:
                return True
        return False

    def last_end_before(self, ts: float) -> float | None:
        """The most recent window-end epoch at or before `ts` (the exact
        moment an open stay should be closed when a reading arrives
        outside the window)."""
        day = datetime.fromtimestamp(ts, JST).date()
        ends = []
        for offset in (-1, 0, 1):
            _, end = self._interval(day + timedelta(days=offset))
            if end <= ts:
                ends.append(end)
        return max(ends) if ends else None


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

    def _exists(self, sql: str, params: tuple) -> bool:
        return self._conn.execute(sql, params).fetchone() is not None

    def save_batch(self, receiver_id: str, zone_id: str, ts: float,
                   readings: list[dict]) -> list[str]:
        tags: list[str] = []
        with self._lock, self._conn:
            for r in readings:
                tag = tag_key(r.get("uuid"), r.get("major"), r.get("minor"))
                tags.append(tag)
                rssi = _to_int(r.get("rssi"))
                # Ingest-side dedup: an exact re-send of the same batch
                # (receiver retry after a timeout, where the first POST
                # actually succeeded) must not duplicate raw rows or SOS
                # records. Identity = (ts, receiver_id, zone_id, tag,
                # rssi). The tag is still returned so the tracker path
                # runs; ZoneTracker dedups identical samples itself.
                if self._exists(
                        "SELECT 1 FROM raw_readings WHERE ts=? "
                        "AND receiver_id IS ? AND zone_id IS ? "
                        "AND tag_key=? AND rssi IS ? LIMIT 1",
                        (ts, receiver_id, zone_id, tag, rssi)):
                    continue
                self._conn.execute(
                    "INSERT INTO raw_readings"
                    " (ts, receiver_id, zone_id, tag_key, uuid, major, minor,"
                    "  rssi, emergency) VALUES (?,?,?,?,?,?,?,?,?)",
                    (ts, receiver_id, zone_id, tag,
                     str(r.get("uuid", "")), _to_int(r.get("major")),
                     _to_int(r.get("minor")), rssi,
                     1 if r.get("emergency") else 0))
                if r.get("emergency") and not self._exists(
                        "SELECT 1 FROM sos_events WHERE ts=? "
                        "AND receiver_id IS ? AND zone_id IS ? "
                        "AND tag_key=? LIMIT 1",
                        (ts, receiver_id, zone_id, tag)):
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

    def zone_events(self, tag: str | None = None,
                    until: float | None = None) -> list[dict]:
        """zone_events を時刻順に返す（滞在導出の元データ）。"""
        sql = "SELECT ts, tag_key, type, zone_id, prev_zone FROM zone_events"
        conds, params = [], []
        if tag:
            conds.append("tag_key = ?")
            params.append(tag)
        if until is not None:
            conds.append("ts <= ?")
            params.append(until)
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        sql += " ORDER BY ts, id"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def known_tags(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT tag_key FROM zone_events").fetchall()
        return [r["tag_key"] for r in rows]


def build_stays(events: list[dict]) -> list[dict]:
    """enter/change/exit のイベント列から滞在（stay）区間を導出する。

    1滞在 = enter または change で始まり、次の change / exit で閉じる区間。
    まだ閉じていない滞在は exited_at=None（滞在中）。
    """
    stays: list[dict] = []
    open_stay: dict | None = None
    for e in events:
        etype = e["type"]
        if etype == "enter":
            open_stay = {"zone": e["zone_id"], "entered_at": e["ts"]}
        elif etype == "change":
            if open_stay is not None:
                open_stay["exited_at"] = e["ts"]
                stays.append(open_stay)
            open_stay = {"zone": e["zone_id"], "entered_at": e["ts"]}
        elif etype == "exit":
            if open_stay is not None:
                open_stay["exited_at"] = e["ts"]
                stays.append(open_stay)
                open_stay = None
    if open_stay is not None:
        open_stay["exited_at"] = None
        stays.append(open_stay)
    return stays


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
# INGICS iGS03 gateway payloads (pure parsing, unit-tested)
# --------------------------------------------------------------------------
#
# The iGS03E reports scans as CSV text lines (verified against the
# N-style manual):
#     $GPRP,<tag MAC>,<gateway MAC>,<RSSI>,<raw packet hex>,<epoch sec>
# The raw packet carries the BLE advertisement; an iBeacon shows up as
# the Apple company id + type marker "4C000215" followed by
# UUID(32 hex) / Major(4 hex) / Minor(4 hex) / TX power(2 hex).

_IBEACON_MARKER = "4c000215"
_IBEACON_DATA_HEX = 32 + 4 + 4 + 2  # uuid + major + minor + tx power


def _normalize_mac(value) -> str | None:
    """'aabbccddeeff' / 'aa:bb:cc:dd:ee:ff' -> 'AA:BB:CC:DD:EE:FF'."""
    if not isinstance(value, str):
        return None
    digits = re.sub(r"[^0-9A-Fa-f]", "", value.strip()).upper()
    if len(digits) != 12:
        return None
    return ":".join(digits[i:i + 2] for i in range(0, 12, 2))


def _format_uuid(hex32: str) -> str:
    h = hex32.upper()
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _parse_gprp_line(line: str):
    """One $GPRP line -> (reading | None, reason).

    reason is 'ok', 'non_ibeacon' (well-formed report whose packet is
    not an iBeacon, e.g. Eddystone) or 'invalid' (malformed line,
    including a truncated iBeacon payload).
    """
    parts = [p.strip() for p in line.strip().split(",")]
    if len(parts) < 6 or parts[0] != "$GPRP":
        return None, "invalid"
    tag_mac = _normalize_mac(parts[1])
    gateway_mac = _normalize_mac(parts[2])
    if tag_mac is None or gateway_mac is None:
        return None, "invalid"
    try:
        rssi = int(parts[3])
        ts = float(parts[5])
    except ValueError:
        return None, "invalid"
    packet = re.sub(r"\s+", "", parts[4]).lower()
    try:
        bytes.fromhex(packet)
    except ValueError:
        return None, "invalid"
    idx = packet.find(_IBEACON_MARKER)
    if idx < 0:
        return None, "non_ibeacon"
    beacon = packet[idx + len(_IBEACON_MARKER):]
    if len(beacon) < _IBEACON_DATA_HEX:
        return None, "invalid"
    return {
        "tag_mac": tag_mac,
        "gateway_mac": gateway_mac,
        "rssi": rssi,
        "uuid": _format_uuid(beacon[0:32]),
        "major": int(beacon[32:36], 16),
        "minor": int(beacon[36:40], 16),
        "timestamp": ts,
    }, "ok"


def parse_gprp_line(line: str) -> dict | None:
    """Parse one $GPRP line into a reading dict, or None when the line
    is not a usable iBeacon report."""
    reading, _ = _parse_gprp_line(line)
    return reading


def parse_gprp_body(text: str):
    """Parse a (possibly multi-line) $GPRP body.

    Returns (readings_by_gateway, stats): readings grouped by the
    normalized gateway MAC, and line counts {lines, parsed,
    skipped_non_ibeacon, skipped_invalid}. Blank lines are ignored.
    """
    by_gateway: dict[str, list[dict]] = {}
    stats = {"lines": 0, "parsed": 0,
             "skipped_non_ibeacon": 0, "skipped_invalid": 0}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        stats["lines"] += 1
        reading, reason = _parse_gprp_line(line)
        if reading is None:
            key = "skipped_non_ibeacon" if reason == "non_ibeacon" \
                else "skipped_invalid"
            stats[key] += 1
            continue
        stats["parsed"] += 1
        by_gateway.setdefault(reading["gateway_mac"], []).append(reading)
    return by_gateway, stats


# --------------------------------------------------------------------------
# Bridge (transport-independent core)
# --------------------------------------------------------------------------

class BleBridge:
    def __init__(self, db_path, holders: dict | None = None,
                 tracker: ZoneTracker | None = None,
                 enforce_work_hours: bool = True,
                 gateways: dict | None = None):
        self.store = BleStore(db_path)
        self.tracker = tracker or ZoneTracker()
        self.holders = holders or {}
        # gateway MAC (normalized) -> {"zone_id":..., "receiver_id":...}
        self.gateways: dict[str, dict] = {}
        for mac, info in (gateways or {}).items():
            normalized = _normalize_mac(str(mac))
            if normalized is not None and isinstance(info, dict):
                self.gateways[normalized] = info
        self._updated_at: dict[str, float] = {}
        # Privacy rule (decided 2026-11-14): acquisition happens only
        # inside each holder's work window (holders.json work_start /
        # work_end, JST). Readings outside the window are discarded —
        # never stored. The initial value for every holder is a full
        # 24 hours (00:00-24:00); restrict a holder by giving them a
        # real window in holders.json. Disable only for maintenance
        # via --disable-work-hours.
        self.enforce_work_hours = enforce_work_hours
        self._windows: dict[str, WorkWindow] = {}
        for key, h in self.holders.items():
            window = WorkWindow.from_holder(h if isinstance(h, dict)
                                            else None)
            if window is not None:
                self._windows[str(key)] = window

    def holder_for(self, tag: str) -> dict:
        minor = minor_of(tag)
        h = self.holders.get(str(minor)) or self.holders.get(tag) or {}
        return {"name": h.get("name"), "role": h.get("role")}

    def window_for(self, tag: str) -> WorkWindow:
        """The holder's configured window, or the 24-hour initial
        value when the holder (or the tag) has no restriction."""
        minor = minor_of(tag)
        return self._windows.get(str(minor)) or self._windows.get(tag) \
            or WorkWindow.full_day()

    def ingest(self, payload: dict) -> dict:
        receiver_id = str(payload.get("receiver_id", ""))
        zone_id = str(payload.get("zone_id", ""))
        ts = float(payload.get("timestamp") or time.time())
        readings = payload.get("readings") or []
        if not isinstance(readings, list):
            raise ValueError("readings must be a list")

        events: list[dict] = []
        dropped = 0
        if self.enforce_work_hours:
            accepted: list[dict] = []
            closed: set[str] = set()
            for r in readings:
                tag = tag_key(r.get("uuid"), r.get("major"),
                              r.get("minor"))
                window = self.window_for(tag)
                if window is not None and window.contains(ts):
                    accepted.append(r)
                    continue
                dropped += 1
                # Outside the window: discard the reading. If the tag
                # still has an open stay, close it exactly at the
                # window end rather than letting it linger.
                if window is not None and tag not in closed \
                        and self.tracker.current_zone(tag) is not None:
                    end = window.last_end_before(ts)
                    if end is not None:
                        events.extend(self.tracker.force_exit(
                            tag, end, reason="work_hours_end"))
                        closed.add(tag)
            readings = accepted

        tags = self.store.save_batch(receiver_id, zone_id, ts, readings)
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
        return {"accepted": len(readings),
                "dropped_out_of_hours": dropped, "events": events}

    # -- iGS03 gateway ingestion ---------------------------------------
    def gateway_assignment(self, gateway_mac: str) -> tuple[str, str]:
        """(receiver_id, zone_id) for a normalized gateway MAC.

        Defaults keep an unmapped gateway usable for a connectivity
        check: receiver_id 'igs03-<last 6 hex digits of the MAC>' and
        zone_id 'unknown'.
        """
        info = self.gateways.get(gateway_mac) or {}
        receiver_id = info.get("receiver_id") or \
            "igs03-" + gateway_mac.replace(":", "")[-6:]
        zone_id = info.get("zone_id") or "unknown"
        return str(receiver_id), str(zone_id)

    def ingest_gateways(self, text: str) -> dict:
        """Take a $GPRP body from iGS03 gateways and feed every parsed
        iBeacon reading through the normal ingest() path (so the
        work-hours gate, storage and ZoneTracker all apply unchanged).
        One ingest() call per gateway, timestamped at that gateway's
        newest line epoch (ingest() has a single payload timestamp)."""
        by_gateway, stats = parse_gprp_body(text)
        stored = 0
        dropped = 0
        events: list[dict] = []
        for gateway_mac, gw_readings in by_gateway.items():
            receiver_id, zone_id = self.gateway_assignment(gateway_mac)
            result = self.ingest({
                "receiver_id": receiver_id,
                "zone_id": zone_id,
                "timestamp": max(r["timestamp"] for r in gw_readings),
                "readings": [
                    {"uuid": r["uuid"], "major": r["major"],
                     "minor": r["minor"], "rssi": r["rssi"]}
                    for r in gw_readings
                ],
            })
            stored += result["accepted"]
            dropped += result["dropped_out_of_hours"]
            events.extend(result["events"])
        return {
            "accepted_lines": stats["parsed"],
            "stored_readings": stored,
            "skipped_non_ibeacon": stats["skipped_non_ibeacon"],
            "skipped_invalid": stats["skipped_invalid"],
            "dropped_out_of_hours": dropped,
            "events": events,
        }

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

    # -- dashboard history APIs ----------------------------------------
    def _resolve_tags(self, tag: str | None,
                      minor: int | None) -> list[str]:
        if tag:
            return [tag]
        tags = self.store.known_tags()
        if minor is not None:
            tags = [t for t in tags if minor_of(t) == minor]
        return sorted(tags)

    def stays(self, tag: str | None = None, minor: int | None = None,
              since: float | None = None,
              until: float | None = None) -> list[dict]:
        """ゾーン滞在履歴。zone_events から滞在区間を導出して返す。

        since/until は UNIX 秒。区間が窓と少しでも重なる滞在を含み、
        duration_sec は窓に合わせて切り取った秒数。
        """
        end_bound = until if until is not None else time.time()
        out: list[dict] = []
        for t in self._resolve_tags(tag, minor):
            events = self.store.zone_events(tag=t, until=end_bound)
            holder = self.holder_for(t)
            for s in build_stays(events):
                entered = s["entered_at"]
                exited = s["exited_at"]
                eff_exit = exited if exited is not None else end_bound
                if since is not None and eff_exit < since:
                    continue
                if until is not None and entered > until:
                    continue
                start = max(entered, since) if since is not None else entered
                duration = max(0.0, eff_exit - start)
                out.append({
                    "tag": t, "minor": minor_of(t),
                    "holder": holder["name"], "role": holder["role"],
                    "zone": s["zone"],
                    "entered_at": entered,
                    "exited_at": exited,
                    "duration_sec": round(duration, 1),
                })
        out.sort(key=lambda s: s["entered_at"])
        return out

    def timeline(self, tag: str | None = None, minor: int | None = None,
                 since: float | None = None,
                 until: float | None = None) -> dict | None:
        """1タグ分の時系列経路（滞在区間＋ゾーンイベント）。"""
        tags = self._resolve_tags(tag, minor)
        if not tags:
            return None
        t = tags[0]
        holder = self.holder_for(t)
        end_bound = until if until is not None else time.time()
        events = self.store.zone_events(tag=t, until=end_bound)
        if since is not None:
            events = [e for e in events if e["ts"] >= since]
        return {
            "tag": t, "minor": minor_of(t),
            "holder": holder["name"], "role": holder["role"],
            "segments": self.stays(tag=t, since=since, until=until),
            "events": [
                {"timestamp": e["ts"], "type": e["type"],
                 "zone": e["zone_id"], "prev_zone": e["prev_zone"]}
                for e in events
            ],
        }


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

        def _history_params(self):
            qs = parse_qs(urlparse(self.path).query)

            def _f(*names):
                for n in names:
                    v = qs.get(n, [None])[0]
                    if v is not None:
                        try:
                            return float(v)
                        except ValueError:
                            return None
                return None

            def _i(name):
                v = qs.get(name, [None])[0]
                try:
                    return int(v) if v is not None else None
                except ValueError:
                    return None

            return {
                "tag": qs.get("tag", [None])[0],
                "minor": _i("minor"),
                "since": _f("from", "since"),
                "until": _f("to", "until"),
            }

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/health":
                self._send_json(200, {"ok": True})
                return
            if path in ("/current", "/stays", "/timeline"):
                if not self._authorized():
                    self._send_json(403, {"error": "forbidden"})
                    return
                if path == "/current":
                    self._send_json(200, {"positions": bridge.current()})
                elif path == "/stays":
                    self._send_json(
                        200, {"stays": bridge.stays(**self._history_params())})
                else:
                    result = bridge.timeline(**self._history_params())
                    if result is None:
                        self._send_json(404, {"error": "tag not found"})
                    else:
                        self._send_json(200, result)
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self):
            path = urlparse(self.path).path
            if path not in ("/ble-scan", "/igs03"):
                self._send_json(404, {"error": "not found"})
                return
            if not self._authorized():
                self._send_json(403, {"error": "forbidden"})
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length) if length > 0 else b""
                if path == "/igs03":
                    # Gateway reports are CSV text, not JSON.
                    result = bridge.ingest_gateways(
                        raw.decode("utf-8", errors="replace"))
                else:
                    payload = json.loads(raw or b"{}")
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


def load_gateways(path: str | None) -> dict:
    """gateway MAC -> {"zone_id":..., "receiver_id":...} mapping for
    iGS03 gateways (see gateways.example.json). Missing file = no
    mapping; gateways then report as zone 'unknown'."""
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
    ap.add_argument("--gateways", default="./gateways.json",
                    help="iGS03 gateway MAC -> zone mapping JSON "
                         "(missing file = all gateways 'unknown')")
    ap.add_argument("--token", default=os.environ.get("BLE_BRIDGE_TOKEN", ""))
    ap.add_argument("--disable-work-hours", action="store_true",
                    help="maintenance only: accept readings outside the "
                         "holders' work windows (privacy rule is ON by "
                         "default; do not use in normal operation)")
    args = ap.parse_args()

    if not args.token:
        raise SystemExit(
            "token is required: set BLE_BRIDGE_TOKEN or pass --token")

    bridge = BleBridge(args.db, holders=load_holders(args.holders),
                       gateways=load_gateways(args.gateways),
                       enforce_work_hours=not args.disable_work_hours)
    server = ThreadingHTTPServer((args.host, args.port),
                                 make_handler(bridge, args.token))
    print(f"ble_receiver listening on {args.host}:{args.port} "
          f"(db={args.db})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
