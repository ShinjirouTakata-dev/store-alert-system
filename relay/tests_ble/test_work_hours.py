# -*- coding: utf-8 -*-
"""勤務時間ルール（プライバシー）のテスト。

ルール: 取得は担当者ごとの勤務時間内（holders.json の work_start /
work_end、JST）のみ。時間外の読取りは保存されずに破棄され、勤務終了
時点で開いている滞在は終了時刻ちょうどで閉じられる。初期値は全員
24時間（00:00-24:00）で、制限したい担当者だけ実時刻を設定する。
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ble_receiver import JST, BleBridge, WorkWindow  # noqa: E402

UUID = "11111111-2222-3333-4444-555555555555"


def jst(day, hh, mm=0, ss=0):
    return datetime(2026, 11, day, hh, mm, ss, tzinfo=JST).timestamp()


HOLDERS = {
    "1001": {"name": "従業員A", "role": "cashier",
             "work_start": "09:00", "work_end": "18:00"},
    "1002": {"name": "従業員B", "role": "floor"},  # 窓なし→取得対象外
    "1003": {"name": "従業員C", "role": "stock",
             "work_start": "22:00", "work_end": "06:00"},  # 夜勤（日跨ぎ）
}


def report(bridge, ts, minor=1001, rssi=-55):
    return bridge.ingest({
        "receiver_id": "rx-entrance-01", "zone_id": "entrance",
        "timestamp": ts,
        "readings": [{"uuid": UUID, "major": 1, "minor": minor,
                      "rssi": rssi, "emergency": False}],
    })


def test_window_contains_and_wraps():
    w = WorkWindow.from_holder(HOLDERS["1001"])
    assert w.contains(jst(16, 9, 0))
    assert w.contains(jst(16, 17, 59))
    assert not w.contains(jst(16, 8, 59))
    assert not w.contains(jst(16, 18, 0))  # 終了時刻ちょうどは時間外
    night = WorkWindow.from_holder(HOLDERS["1003"])
    assert night.contains(jst(16, 23, 30))
    assert night.contains(jst(17, 5, 59))
    assert not night.contains(jst(17, 6, 0))
    assert not night.contains(jst(16, 21, 59))
    assert WorkWindow.from_holder(HOLDERS["1002"]) is None
    assert WorkWindow.from_holder({"work_start": "9時", "work_end": "18:00"}) is None


def test_in_hours_readings_are_stored(tmp_path):
    bridge = BleBridge(tmp_path / "ble.db", holders=HOLDERS)
    result = report(bridge, jst(16, 10, 0))
    assert result["accepted"] == 1
    assert result["dropped_out_of_hours"] == 0
    assert bridge.store.count("raw_readings") == 1
    assert bridge.current(now=jst(16, 10, 0, 20))[0]["zone"] == "entrance"


def test_out_of_hours_readings_are_discarded_not_stored(tmp_path):
    bridge = BleBridge(tmp_path / "ble.db", holders=HOLDERS)
    result = report(bridge, jst(16, 19, 30))  # A は 18:00 終了
    assert result["accepted"] == 0
    assert result["dropped_out_of_hours"] == 1
    assert bridge.store.count("raw_readings") == 0
    assert bridge.store.count("zone_events") == 0
    assert bridge.current(now=jst(16, 19, 35)) == []


def test_holder_without_window_uses_24h_initial_value(tmp_path):
    # 初期値は24時間： 窓を設定していない担当者はいつでも取得される。
    # 制限したい担当者だけ holders.json に実時刻を書く。
    bridge = BleBridge(tmp_path / "ble.db", holders=HOLDERS)
    assert report(bridge, jst(16, 3, 0), minor=1002)["accepted"] == 1
    assert report(bridge, jst(16, 12, 0), minor=1002)["accepted"] == 1
    assert bridge.store.count("raw_readings") == 2


def test_unregistered_tag_uses_24h_initial_value(tmp_path):
    bridge = BleBridge(tmp_path / "ble.db", holders=HOLDERS)
    assert report(bridge, jst(16, 12, 0), minor=9999)["accepted"] == 1


def test_explicit_full_day_window(tmp_path):
    w = WorkWindow.from_holder({"work_start": "00:00",
                                "work_end": "24:00"})
    assert w is not None
    assert w.contains(jst(16, 0, 0))
    assert w.contains(jst(16, 23, 59))
    assert WorkWindow.full_day().contains(jst(16, 3, 33))


def test_stay_is_closed_exactly_at_window_end(tmp_path):
    bridge = BleBridge(tmp_path / "ble.db", holders=HOLDERS)
    report(bridge, jst(16, 17, 50))
    stays = bridge.stays(minor=1001, until=jst(17, 0, 0))
    assert len(stays) == 1 and stays[0]["exited_at"] is None
    # 終了後もタグは店内にあり受信され続けるが、破棄され滞在は
    # 18:00 ちょうどで閉じる。
    result = report(bridge, jst(16, 18, 20))
    assert result["accepted"] == 0
    exit_events = [e for e in result["events"] if e["type"] == "exit"]
    assert exit_events and exit_events[0]["timestamp"] == jst(16, 18, 0)
    stays = bridge.stays(minor=1001, until=jst(17, 0, 0))
    assert stays[0]["exited_at"] == jst(16, 18, 0)
    assert bridge.store.count("raw_readings") == 1  # 17:50 の分だけ


def test_night_shift_window(tmp_path):
    bridge = BleBridge(tmp_path / "ble.db", holders=HOLDERS)
    assert report(bridge, jst(16, 23, 0), minor=1003)["accepted"] == 1
    assert report(bridge, jst(17, 3, 0), minor=1003)["accepted"] == 1
    assert report(bridge, jst(17, 7, 0), minor=1003)["accepted"] == 0
    assert bridge.store.count("raw_readings") == 2


def test_enforcement_can_be_disabled_for_maintenance(tmp_path):
    bridge = BleBridge(tmp_path / "ble.db", holders=HOLDERS,
                       enforce_work_hours=False)
    # 制限あり担当者（09:00-18:00）の時間外でも、無効化時は取得する
    assert report(bridge, jst(16, 23, 0), minor=1001)["accepted"] == 1
