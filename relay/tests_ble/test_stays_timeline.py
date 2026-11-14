# -*- coding: utf-8 -*-
"""GET /stays と GET /timeline（ダッシュボード向け履歴API）のテスト。

ingest で enter → change → exit の流れを作り、滞在区間が
zone_events から正しく導出されることを確認する。
"""
import http.client
import json
import sys
import threading
import time as _time
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ble_receiver import BleBridge, build_stays, make_handler  # noqa: E402

TOKEN = "test-token"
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


def batch(zone, ts, rssi=-50):
    return {"receiver_id": f"rx-{zone}", "zone_id": zone, "timestamp": ts,
            "readings": [{"uuid": UUID, "major": 1, "minor": 1001,
                          "rssi": rssi, "emergency": False}]}


def drive_enter_change_exit(bridge):
    """entrance 入室 → register へ移動 → 退室、のイベント列を作る。

    change の確定には「別の評価ラウンドで confirm_count 回連続で勝つ」
    ことが必要（同一状態の再評価は冪等で、候補カウントを進めない）。
    register の初回バッチで候補が立ち、2回目のバッチで change する。
    """
    bridge.ingest(batch("entrance", NOW))            # enter entrance
    bridge.ingest(batch("register", NOW + 25))       # 候補 (count=1)
    bridge.ingest(batch("register", NOW + 26))       # change register
    bridge.current(now=NOW + 80)                     # 45秒途絶 → exit


def test_build_stays_pure():
    events = [
        {"type": "enter", "zone_id": "a", "ts": 0.0},
        {"type": "change", "zone_id": "b", "ts": 10.0},
        {"type": "exit", "zone_id": "b", "ts": 25.0},
        {"type": "enter", "zone_id": "a", "ts": 40.0},
    ]
    stays = build_stays(events)
    assert [(s["zone"], s["entered_at"], s["exited_at"]) for s in stays] == [
        ("a", 0.0, 10.0), ("b", 10.0, 25.0), ("a", 40.0, None),
    ]


def test_stays_endpoint(tmp_path):
    bridge, server, port = start_server(tmp_path)
    try:
        drive_enter_change_exit(bridge)
        status, res = request(
            port, "GET", f"/stays?minor=1001&to={NOW + 90}", token=TOKEN)
        assert status == 200
        stays = res["stays"]
        assert [s["zone"] for s in stays] == ["entrance", "register"]
        assert stays[0]["duration_sec"] == 26.0
        assert stays[1]["duration_sec"] == 54.0
        assert stays[0]["holder"] == "従業員A"
        assert stays[1]["exited_at"] is not None

        # 期間フィルタ: register の滞在だけが残る窓
        status, res = request(
            port, "GET",
            f"/stays?minor=1001&from={NOW + 30}&to={NOW + 90}", token=TOKEN)
        assert status == 200
        assert [s["zone"] for s in res["stays"]] == ["register"]

        # 未知の minor は空
        status, res = request(port, "GET", "/stays?minor=9999", token=TOKEN)
        assert status == 200 and res["stays"] == []
    finally:
        server.shutdown()


def test_timeline_endpoint(tmp_path):
    bridge, server, port = start_server(tmp_path)
    try:
        drive_enter_change_exit(bridge)
        status, res = request(
            port, "GET", f"/timeline?minor=1001&to={NOW + 90}", token=TOKEN)
        assert status == 200
        assert res["holder"] == "従業員A" and res["minor"] == 1001
        assert [s["zone"] for s in res["segments"]] == ["entrance", "register"]
        assert [e["type"] for e in res["events"]] == ["enter", "change", "exit"]

        status, _ = request(port, "GET", "/timeline?minor=9999", token=TOKEN)
        assert status == 404
    finally:
        server.shutdown()


def test_history_endpoints_require_token(tmp_path):
    _, server, port = start_server(tmp_path)
    try:
        assert request(port, "GET", "/stays")[0] == 403
        assert request(port, "GET", "/timeline?minor=1001")[0] == 403
    finally:
        server.shutdown()
