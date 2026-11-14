# -*- coding: utf-8 -*-
"""TTS合成失敗の扱いのテスト（#21: 無音ダミーを異常扱い）。

- VOICEVOX エンジン未応答 → synthesize は None を返し、ダミーWAVを作らない
- VOICEVOX 正常時は固定プレフィックス「VOICEVOX Nemoです。」が付く（二重付与なし）
- Kokoro モデル未初期化 → None を返す
- dispatcher は合成失敗をスピーカー宛ての失敗として記録し、
  アプリ配信（先行）とライト報知は継続する
"""
import json
import logging
import time
import urllib.error
import urllib.parse

import pytest

import tts_engine
from dispatcher import AlertDispatcher, AlertEvent
from tts_engine import TTSEngine


def _voicevox_engine(tmp_path):
    return TTSEngine({
        "model_type": "voicevox",
        "voicevox_url": "http://127.0.0.1:50021",
        "voicevox_speaker": 10000,
        "temp_dir": str(tmp_path),
    })


def test_voicevox_unreachable_returns_none_and_no_dummy(tmp_path, monkeypatch):
    def _raise(req, timeout=None):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(tts_engine.urllib.request, "urlopen", _raise)
    eng = _voicevox_engine(tmp_path)
    assert eng.synthesize("テスト報知です") is None
    # ダミーWAVが成功の顔をして残っていないこと
    assert list(tmp_path.glob("tts_*.wav")) == []


class _FakeResp:
    def __init__(self, data: bytes):
        self._data = data

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_voicevox_prefix_rule_and_no_double_prefix(tmp_path, monkeypatch):
    seen_texts = []

    def _ok(req, timeout=None):
        url = req.full_url
        if "/audio_query" in url:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            seen_texts.append(qs["text"][0])
            return _FakeResp(json.dumps({"kana": "テスト"}).encode("utf-8"))
        return _FakeResp(b"RIFF....WAVE")

    monkeypatch.setattr(tts_engine.urllib.request, "urlopen", _ok)
    eng = _voicevox_engine(tmp_path)

    out = eng.synthesize("レジに来てください")
    assert out is not None and out.exists()
    assert seen_texts[-1] == "VOICEVOX Nemoです。レジに来てください"

    out2 = eng.synthesize("VOICEVOX Nemoです。既に付いている文")
    assert out2 is not None
    assert seen_texts[-1] == "VOICEVOX Nemoです。既に付いている文"


def test_kokoro_without_model_returns_none(tmp_path):
    # テスト環境には sherpa-onnx / モデルが無い = 未初期化状態を再現
    eng = TTSEngine({"model_type": "kokoro", "temp_dir": str(tmp_path)})
    if eng.tts is not None:
        pytest.skip("実モデルが初期化できる環境では対象外")
    assert eng.synthesize("テスト") is None
    assert list(tmp_path.glob("tts_*.wav")) == []


# ------------------------------------------------------------------
# dispatcher への伝播
# ------------------------------------------------------------------

class _FailTTS:
    def synthesize(self, message):
        return None  # 合成失敗

    def cleanup(self, path, delay_sec=0):
        pass


class _Client:
    def __init__(self):
        self.light_started = False
        self.uploaded = False

    def start_profile(self, name):
        return True

    def start_light_pattern(self, **kw):
        self.light_started = True
        return True

    def upload_audio(self, wav):
        self.uploaded = True
        return 1

    def play_clip(self, clip_id, volume=100):
        return True


class _Pool:
    def __init__(self, clients):
        self._clients = clients

    def get(self, sid):
        return self._clients.get(sid)

    def ids(self):
        return list(self._clients.keys())


class _Hub:
    def __init__(self):
        self.published = 0

    def publish_alert(self, payload):
        self.published += 1
        return 1


def _event():
    rule = {
        "id": "r-tts", "name": "TTS失敗テスト", "priority": 90,
        "targets": ["sp1"],
        "action": {"play_audio": True, "light": {"color": "red"}},
    }
    return AlertEvent(
        priority=-90, timestamp=time.time(), rule_id="r-tts",
        message="緊急報知です", context={"rule": rule},
    )


def test_dispatcher_records_tts_failure_per_speaker(caplog):
    client = _Client()
    hub = _Hub()
    disp = AlertDispatcher(
        _Pool({"sp1": client}), _FailTTS(), cooldown_sec=0,
        app_hub=hub, parallel_workers=2, speaker_timeout_sec=5,
    )
    try:
        with caplog.at_level(logging.DEBUG, logger="relay.dispatcher"):
            disp._execute(_event())
    finally:
        disp.stop()

    # アプリ配信は先行して行われている（バンド通知は止めない）
    assert hub.published == 1
    # ライト報知は継続し、音声アップロードは行われない
    assert client.light_started is True
    assert client.uploaded is False
    # 失敗が ERROR として記録され、スピーカー結果も失敗扱い
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert any("TTS合成失敗" in r.getMessage() for r in errors)
    assert any(
        "スピーカー通知に一部失敗" in r.getMessage() and "sp1" in r.getMessage()
        for r in caplog.records
    )


def test_notify_one_speaker_audio_failed_flag():
    disp = AlertDispatcher(
        _Pool({}), _FailTTS(), cooldown_sec=0, parallel_workers=1,
    )
    try:
        client = _Client()
        action = {"play_audio": True, "light": {"color": "red"}}
        ok, clip_id = disp._notify_one_speaker(
            client, action, "msg", None, audio_failed=True)
        assert ok is False and clip_id is None
        assert client.uploaded is False
    finally:
        disp.stop()
