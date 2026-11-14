import http.client
import json
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ble_receiver import (BleBridge, make_handler, parse_gprp_body,  # noqa: E402
                          parse_gprp_line)

TOKEN = "test-token"
UUID_HEX = "7D7B51DD0C9344FF9EF21F6E130D4F44"
UUID = "7D7B51DD-0C93-44FF-9EF2-1F6E130D4F44"
GW_RAW = "112233445566"
GW_MAC = "11:22:33:44:55:66"
HOLDERS = {"1001": {"name": "従業員A", "role": "cashier"}}


def ibeacon_packet(uuid_hex=UUID_HEX, major=1, minor=1001):
    # flags AD (020106) + manufacturer AD: len 0x1A, type 0xFF,
    # Apple 4C000215, UUID, Major, Minor, TX power C5
    return ("020106" + "1AFF" + "4C000215" + uuid_hex
            + f"{major:04X}" + f"{minor:04X}" + "C5")


def gprp_line(ts, rssi=-58, packet=None, gateway=GW_RAW,
              tag="AABBCCDDEEFF"):
    return (f"$GPRP,{tag},{gateway},{rssi},"
            f"{packet if packet is not None else ibeacon_packet()},"
            f"{int(ts)}")


EDDYSTONE_PACKET = ("020106" + "0303AAFE" + "1116AAFE10EE01"
                    "6578616D706C65" + "00")


# ---------------------------------------------------------------- parse

def test_parse_gprp_line_ibeacon():
    ts = 1762900000
    r = parse_gprp_line(gprp_line(ts, rssi=-58))
    assert r is not None
    assert r["uuid"] == UUID
    assert r["major"] == 1
    assert r["minor"] == 1001
    assert r["rssi"] == -58
    assert r["timestamp"] == float(ts)
    # MACs are normalized to uppercase colon form
    assert r["tag_mac"] == "AA:BB:CC:DD:EE:FF"
    assert r["gateway_mac"] == GW_MAC


def test_parse_gprp_line_non_ibeacon_and_broken():
    ts = 1762900000
    assert parse_gprp_line(gprp_line(ts, packet=EDDYSTONE_PACKET)) is None
    assert parse_gprp_line("$GPRP,too,few,fields") is None
    assert parse_gprp_line(gprp_line(ts, packet="ZZZZ")) is None
    assert parse_gprp_line("not a gprp line") is None
    # iBeacon marker present but payload truncated
    assert parse_gprp_line(gprp_line(ts, packet="0201061AFF4C00021500")) \
        is None


def test_parse_gprp_body_groups_and_stats():
    ts = 1762900000
    body = "\n".join([
        gprp_line(ts),
        gprp_line(ts, gateway="AABBCCDDEEFF", tag="112233445566"),
        gprp_line(ts, packet=EDDYSTONE_PACKET),
        "$GPRP,broken",
        "",  # blank lines are ignored entirely
    ])
    by_gateway, stats = parse_gprp_body(body)
    assert stats == {"lines": 4, "parsed": 2,
                     "skipped_non_ibeacon": 1, "skipped_invalid": 1}
    assert sorted(by_gateway.keys()) == [GW_MAC, "AA:BB:CC:DD:EE:FF"]
    assert len(by_gateway[GW_MAC]) == 1


# ---------------------------------------------------------------- bridge

def test_gateway_assignment_defaults_and_mapping(tmp_path):
    bridge = BleBridge(tmp_path / "ble.db", gateways={
        GW_MAC: {"zone_id": "entrance", "receiver_id": "igs03-entrance"},
        "AA:BB:CC:DD:EE:FF": {"zone_id": "cashier"},
    }, enforce_work_hours=False)
    assert bridge.gateway_assignment(GW_MAC) == ("igs03-entrance",
                                                 "entrance")
    # receiver_id falls back to igs03-<MAC tail> when not mapped
    assert bridge.gateway_assignment("AA:BB:CC:DD:EE:FF") == \
        ("igs03-DDEEFF", "cashier")
    # completely unknown gateway: still ingestible for a smoke test
    assert bridge.gateway_assignment("00:00:00:00:00:99") == \
        ("igs03-000099", "unknown")


def test_gateway_ingest_respects_work_hours(tmp_path):
    # Reading at 12:00 JST; holder window is 03:00-04:00 -> dropped.
    ts = datetime(2026, 1, 5, 3, 0, tzinfo=timezone.utc).timestamp()
    holders = {"1001": {"name": "従業員A", "role": "cashier",
                        "work_start": "03:00", "work_end": "04:00"}}
    bridge = BleBridge(tmp_path / "ble.db", holders=holders)
    res = bridge.ingest_gateways(gprp_line(ts))
    assert res["accepted_lines"] == 1
    assert res["stored_readings"] == 0
    assert res["dropped_out_of_hours"] == 1
    assert bridge.store.count("raw_readings") == 0


# ---------------------------------------------------------------- HTTP

def start_server(tmp_path, gateways=None):
    bridge = BleBridge(tmp_path / "ble.db", holders=HOLDERS,
                       gateways=gateways, enforce_work_hours=False)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(bridge, TOKEN))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return bridge, server, server.server_address[1]


def post_text(port, path, text, token=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Content-Type": "text/plain"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    conn.request("POST", path, body=text.encode("utf-8"), headers=headers)
    resp = conn.getresponse()
    data = json.loads(resp.read() or b"{}")
    conn.close()
    return resp.status, data


def get_json(port, path, token=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    conn.request("GET", path, headers=headers)
    resp = conn.getresponse()
    data = json.loads(resp.read() or b"{}")
    conn.close()
    return resp.status, data


def test_igs03_post_requires_token(tmp_path):
    _, server, port = start_server(tmp_path)
    try:
        status, _ = post_text(port, "/igs03", gprp_line(time.time()))
        assert status == 403  # same policy as /ble-scan
    finally:
        server.shutdown()


def test_igs03_post_reflects_current_and_stays(tmp_path):
    bridge, server, port = start_server(
        tmp_path, gateways={GW_MAC: {"zone_id": "entrance",
                                     "receiver_id": "igs03-entrance"}})
    try:
        status, res = post_text(port, "/igs03", gprp_line(time.time()),
                                token=TOKEN)
        assert status == 200
        assert res["accepted_lines"] == 1
        assert res["stored_readings"] == 1
        assert res["skipped_non_ibeacon"] == 0
        assert res["skipped_invalid"] == 0
        assert bridge.store.count("raw_readings") == 1

        # Same ZoneTracker path as /ble-scan: mapped zone shows up.
        status, res = get_json(port, "/current", token=TOKEN)
        assert status == 200
        positions = res["positions"]
        assert len(positions) == 1
        assert positions[0]["zone"] == "entrance"
        assert positions[0]["minor"] == 1001
        assert positions[0]["holder"] == "従業員A"

        status, res = get_json(port, "/stays", token=TOKEN)
        assert status == 200
        assert any(s["zone"] == "entrance" for s in res["stays"])
    finally:
        server.shutdown()


def test_igs03_unknown_gateway_reports_unknown_zone(tmp_path):
    _, server, port = start_server(tmp_path)  # no gateways mapping
    try:
        status, res = post_text(port, "/igs03", gprp_line(time.time()),
                                token=TOKEN)
        assert status == 200 and res["stored_readings"] == 1
        status, res = get_json(port, "/current", token=TOKEN)
        assert status == 200
        assert res["positions"][0]["zone"] == "unknown"
    finally:
        server.shutdown()
