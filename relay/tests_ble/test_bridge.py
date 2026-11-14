import http.client
import json
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ble_receiver import BleBridge, make_handler  # noqa: E402

TOKEN = "test-token"
import time as _time
NOW = _time.time()
UUID = "11111111-2222-3333-4444-555555555555"


def start_server(tmp_path):
    bridge = BleBridge(tmp_path / "ble.db",
                       holders={"1001": {"name": "従業員A", "role": "cashier"}},
                     enforce_work_hours=False)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(bridge, TOKEN))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return bridge, server, server.server_address[1]


def request(port, method, path, body=None, token=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    conn.request(method, path,
                 body=json.dumps(body) if body is not None else None,
                 headers=headers)
    resp = conn.getresponse()
    data = json.loads(resp.read() or b"{}")
    conn.close()
    return resp.status, data


def batch(ts, rssi=-55, emergency=False):
    return {"receiver_id": "rx-entrance", "zone_id": "entrance",
            "timestamp": ts,
            "readings": [{"uuid": UUID, "major": 1, "minor": 1001,
                          "rssi": rssi, "emergency": emergency}]}


def test_post_requires_token(tmp_path):
    _, server, port = start_server(tmp_path)
    try:
        status, _ = request(port, "POST", "/ble-scan", batch(NOW))
        assert status == 403
    finally:
        server.shutdown()


def test_ingest_saves_and_current_position(tmp_path):
    bridge, server, port = start_server(tmp_path)
    try:
        status, res = request(port, "POST", "/ble-scan", batch(NOW),
                              token=TOKEN)
        assert status == 200 and res["accepted"] == 1
        assert bridge.store.count("raw_readings") == 1

        status, res = request(port, "GET", "/current", token=TOKEN)
        assert status == 200
        positions = res["positions"]
        assert len(positions) == 1
        pos = positions[0]
        assert pos["zone"] == "entrance"
        assert pos["holder"] == "従業員A"
        assert pos["minor"] == 1001
    finally:
        server.shutdown()


def test_emergency_recorded_as_sos(tmp_path):
    bridge, server, port = start_server(tmp_path)
    try:
        status, _ = request(port, "POST", "/ble-scan",
                            batch(NOW, emergency=True), token=TOKEN)
        assert status == 200
        assert bridge.store.count("sos_events") == 1
    finally:
        server.shutdown()
