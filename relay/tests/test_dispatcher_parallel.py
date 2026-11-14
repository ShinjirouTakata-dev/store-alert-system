# -*- coding: utf-8 -*-
"""AlertDispatcher の並列化とアプリ配信の分離のテスト。

- 3台のスピーカー通知（各 0.4 秒）が直列ではなく並列に終わること
- アプリ配信がスピーカー完了を待たず先に行われること
- 1台が応答しなくても speaker_timeout で全体が止まらないこと
"""
import time
from pathlib import Path

from dispatcher import AlertDispatcher, AlertEvent


class FakeTTS:
    def synthesize(self, message):
        p = Path("/tmp/_fake_tts.wav")
        p.write_bytes(b"RIFF")
        return p

    def cleanup(self, path, delay_sec=0):
        pass


class FakeClient:
    def __init__(self, delay=0.4):
        self.delay = delay
        self.finished_at = None

    def start_light_pattern(self, **kw):
        return True

    def start_profile(self, name):
        return True

    def upload_audio(self, wav):
        time.sleep(self.delay)
        self.finished_at = time.time()
        return 123

    def play_clip(self, clip, volume=100):
        return True

    def delete_clip(self, clip):
        return True

    def stop_clip(self):
        return True

    def stop_light_pattern(self, pattern=None):
        return True


class FakePool:
    def __init__(self, clients):
        self._clients = clients

    def get(self, sid):
        return self._clients.get(sid)

    def ids(self):
        return list(self._clients.keys())


class FakeHub:
    def __init__(self):
        self.published_at = None

    def publish_alert(self, payload):
        self.published_at = time.time()
        return 1


def _event(targets):
    rule = {
        "id": "r1", "name": "テストルール", "priority": 50,
        "targets": targets,
        "action": {"play_audio": True, "light": {"color": "red"}},
    }
    return AlertEvent(
        priority=-50, timestamp=time.time(), rule_id="r1",
        message="テスト報知", context={"rule": rule},
    )


def test_speakers_run_in_parallel_and_app_first():
    clients = {sid: FakeClient(0.4) for sid in ("a", "b", "c")}
    hub = FakeHub()
    disp = AlertDispatcher(
        FakePool(clients), FakeTTS(), cooldown_sec=0, app_hub=hub,
        parallel_workers=4, speaker_timeout_sec=10,
    )
    try:
        t0 = time.time()
        disp._execute(_event(["a", "b", "c"]))
        elapsed = time.time() - t0
    finally:
        disp.stop()
    # 直列なら 1.2 秒以上。並列なら 0.4 秒台で終わる
    assert elapsed < 1.0, f"並列化されていない可能性: {elapsed:.2f}s"
    # アプリ配信はスピーカー完了より先
    assert hub.published_at is not None
    assert hub.published_at < min(c.finished_at for c in clients.values())
    # clip_id が記録されている（蓄積防止の前提）
    assert disp._last_clips == {"a": [123], "b": [123], "c": [123]}


def test_one_slow_speaker_does_not_block_others():
    clients = {"slow": FakeClient(3.0), "fast": FakeClient(0.1)}
    disp = AlertDispatcher(
        FakePool(clients), FakeTTS(), cooldown_sec=0, app_hub=FakeHub(),
        parallel_workers=4, speaker_timeout_sec=0.5,
    )
    try:
        t0 = time.time()
        disp._execute(_event(["slow", "fast"]))
        elapsed = time.time() - t0
    finally:
        disp.stop()
    # slow はタイムアウト扱いで切り離され、全体は速く終わる
    assert elapsed < 2.0, f"遅いスピーカーに引きずられた: {elapsed:.2f}s"
    assert clients["fast"].finished_at is not None
