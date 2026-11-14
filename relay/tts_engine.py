# -*- coding: utf-8 -*-
"""オフライン TTS。model_type で切替: kokoro (sherpa-onnx) / voicevox (ローカルHTTP API)。

合成失敗の扱い（2026-11-14 変更）:
    エンジン未応答・HTTPエラー・モデル未配置などで実音声が作れない場合は
    「失敗」として None を返す。以前は無音ダミーWAVを返して成功扱いに
    していたが、無音のまま「報知できた」ことになるのは危険なため廃止した。
    呼び出し側（dispatcher）は None を受けたらスピーカー宛ての結果を
    失敗として記録する（ライト報知とアプリ配信は継続する）。
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

import json
import urllib.parse
import urllib.request

import soundfile as sf

log = logging.getLogger("relay.tts")

try:
    import sherpa_onnx

    HAS_SHERPA = True
except ImportError:
    HAS_SHERPA = False
    sherpa_onnx = None  # type: ignore


class TTSEngine:
    def __init__(self, cfg: Dict[str, Any]):
        self.cfg = cfg
        self.temp_dir = Path(cfg.get("temp_dir", "./tmp_audio"))
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.tts = None
        self.sample_rate = int(cfg.get("sample_rate", 24000))
        self.engine_mode = "kokoro"
        if str(cfg.get("model_type", "kokoro")).lower() == "voicevox":
            self.engine_mode = "voicevox"
            self.vv_url = str(cfg.get("voicevox_url", "http://127.0.0.1:50021")).rstrip("/")
            self.vv_speaker = int(cfg.get("voicevox_speaker", 10000))
            log.info("TTS: VOICEVOX モード (url=%s, speaker=%d)", self.vv_url, self.vv_speaker)
            return
        self._init_model()

    def _init_model(self) -> None:
        if not HAS_SHERPA:
            log.warning("sherpa-onnx 未インストール。TTS合成は失敗扱いになります。")
            return
        model_dir = Path(self.cfg.get("model_dir", "./models"))
        model_type = self.cfg.get("model_type", "kokoro").lower()
        try:
            if model_type != "kokoro":
                log.warning("未対応 model_type=%s。TTS合成は失敗扱いになります。", model_type)
                return
            model = str(model_dir / self.cfg.get("model", "model.onnx"))
            voices = str(model_dir / self.cfg.get("voices", "voices.bin"))
            tokens = str(model_dir / self.cfg.get("tokens", "tokens.txt"))
            data_dir = str(model_dir / self.cfg.get("data_dir", "espeak-ng-data"))
            lexicon = self.cfg.get("lexicon", "")
            if lexicon:
                lexicon = ",".join(str(model_dir / p.strip()) for p in lexicon.split(","))
            for p in (model, voices, tokens):
                if not Path(p).exists():
                    log.warning("TTSモデルファイルなし: %s", p)
                    return
            tts_config = sherpa_onnx.OfflineTtsConfig(
                model=sherpa_onnx.OfflineTtsModelConfig(
                    kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                        model=model,
                        voices=voices,
                        tokens=tokens,
                        data_dir=data_dir,
                        lexicon=lexicon or "",
                    ),
                    num_threads=int(self.cfg.get("num_threads", 2)),
                    debug=False,
                ),
            )
            if not tts_config.validate():
                log.error("TTS config validation failed")
                return
            self.tts = sherpa_onnx.OfflineTts(tts_config)
            self.sample_rate = self.tts.sample_rate
            log.info("TTS初期化完了 (sr=%d)", self.sample_rate)
        except Exception as e:
            log.exception("TTS初期化失敗: %s", e)

    def _synthesize_voicevox(self, text: str, out_path: Path) -> Optional[Path]:
        """VOICEVOX エンジン (ローカルHTTP) で合成して WAV を保存する。"""
        # 固定ルール: VOICEVOX Nemo のクレジットを必ず冒頭で読み上げる。
        # config の tts.voicevox_prefix で変更可 (空文字で無効化)。
        prefix = str(self.cfg.get("voicevox_prefix", "VOICEVOX Nemoです。"))
        if prefix and not text.startswith(prefix):
            text = prefix + text
        try:
            q = urllib.parse.urlencode({"text": text, "speaker": self.vv_speaker})
            req = urllib.request.Request(f"{self.vv_url}/audio_query?{q}", method="POST")
            with urllib.request.urlopen(req, timeout=30) as r:
                query = json.loads(r.read().decode("utf-8"))
            speed = float(self.cfg.get("speed", 1.0))
            if speed != 1.0:
                query["speedScale"] = speed
            body = json.dumps(query).encode("utf-8")
            q2 = urllib.parse.urlencode({"speaker": self.vv_speaker})
            req2 = urllib.request.Request(
                f"{self.vv_url}/synthesis?{q2}", data=body,
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req2, timeout=60) as r:
                wav_bytes = r.read()
            if not wav_bytes:
                log.error("VOICEVOX合成結果が空です")
                return None
            out_path.write_bytes(wav_bytes)
            log.info("TTS生成(VOICEVOX): %s (%d bytes)", out_path.name, len(wav_bytes))
            return out_path
        except Exception as e:
            log.exception("VOICEVOX合成失敗: %s", e)
            return None

    def synthesize(self, text: str) -> Optional[Path]:
        """合成して WAV パスを返す。失敗時は None（ダミーでは成功を装わない）。"""
        if not text or not str(text).strip():
            return None
        out_path = self.temp_dir / f"tts_{uuid.uuid4().hex[:12]}.wav"
        if getattr(self, "engine_mode", "kokoro") == "voicevox":
            result = self._synthesize_voicevox(text, out_path)
            if result is None:
                log.error(
                    "TTS合成失敗 (VOICEVOX未応答): 音声なしとして呼び出し側に失敗を返します"
                )
            return result
        try:
            if self.tts is None:
                log.error(
                    "TTS合成失敗 (Kokoroモデル未初期化): 音声なしとして呼び出し側に失敗を返します"
                )
                return None
            sid = int(self.cfg.get("speaker_id", 0))
            speed = float(self.cfg.get("speed", 1.0))
            audio = self.tts.generate(text, sid=sid, speed=speed)
            if audio.samples is None or len(audio.samples) == 0:
                log.error("TTS生成結果が空")
                return None
            sf.write(str(out_path), audio.samples, audio.sample_rate)
            log.info("TTS生成: %s (%d samples)", out_path.name, len(audio.samples))
            return out_path
        except Exception as e:
            log.exception("TTS合成失敗: %s", e)
            return None

    def cleanup(self, path: Optional[Path], delay_sec: float = 90.0) -> None:
        if path is None:
            return

        def _del():
            time.sleep(delay_sec)
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass

        threading.Thread(target=_del, daemon=True, name="tts-cleanup").start()
