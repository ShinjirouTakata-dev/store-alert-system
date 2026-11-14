# -*- coding: utf-8 -*-
"""DropDirMonitor のルールマッチ（exclude_filename_patterns）のテスト。

回帰対象: EMERGENCY ファイルが generic + emergency の両方にマッチする
二重発火（同梱ログ drop_20261106.log で実証された不具合）。
"""
from monitors import DropDirMonitor


def _rules(with_exclude=True):
    generic_src = {"type": "drop_dir"}
    if with_exclude:
        generic_src["exclude_filename_patterns"] = ["EMERGENCY*", "CAMERA_*"]
    return [
        {"id": "generic_drop_notify", "enabled": True, "source": generic_src,
         "targets": ["office"], "action": {}},
        {"id": "emergency_drop", "enabled": True,
         "source": {"type": "drop_dir", "filename_pattern": "EMERGENCY*"},
         "targets": ["office"], "action": {}},
        {"id": "camera_motion", "enabled": True,
         "source": {"type": "drop_dir", "filename_pattern": "CAMERA_*"},
         "targets": ["office"], "action": {}},
    ]


def _monitor(tmp_path, rules, callback):
    cfg = {
        "inbox": str(tmp_path / "inbox"),
        "success": str(tmp_path / "success"),
        "error": str(tmp_path / "error"),
        "log_dir": str(tmp_path / "logs"),
        "encoding": "utf-8",
    }
    return DropDirMonitor(cfg, rules, callback)


def _ids(matched):
    return [r["id"] for r in matched]


def test_emergency_matches_only_emergency_rule(tmp_path):
    mon = _monitor(tmp_path, _rules(), lambda ctx: None)
    assert _ids(mon._match_rules("EMERGENCY_fire.txt")) == ["emergency_drop"]


def test_camera_matches_only_camera_rule(tmp_path):
    mon = _monitor(tmp_path, _rules(), lambda ctx: None)
    assert _ids(mon._match_rules("CAMERA_entrance_001.txt")) == ["camera_motion"]


def test_plain_file_matches_only_generic(tmp_path):
    mon = _monitor(tmp_path, _rules(), lambda ctx: None)
    assert _ids(mon._match_rules("notice.txt")) == ["generic_drop_notify"]


def test_without_exclude_double_fire_regression(tmp_path):
    """exclude が無い旧設定では二重発火していたことの固定（仕様の記録）。"""
    mon = _monitor(tmp_path, _rules(with_exclude=False), lambda ctx: None)
    assert _ids(mon._match_rules("EMERGENCY_fire.txt")) == [
        "generic_drop_notify",
        "emergency_drop",
    ]


def test_process_file_fires_once_and_moves_to_success(tmp_path):
    fired = []
    mon = _monitor(tmp_path, _rules(), lambda ctx: fired.append(ctx["rule"]["id"]))
    f = mon.inbox / "EMERGENCY_test.txt"
    f.write_text("緊急事態", encoding="utf-8")
    mon.process_file(f)
    assert fired == ["emergency_drop"]
    assert not f.exists()
    assert list(mon.success.glob("*EMERGENCY_test.txt"))
