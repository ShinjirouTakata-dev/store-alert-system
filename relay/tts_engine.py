# -*- coding: utf-8 -*-
"""オフライン TTS (sherpa-onnx)。"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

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
        self._init_model()

    def _init_model(self) -> None:
        if not HAS_SHERPA:
            log.warning("sherpa-onnx 未インストール。ダミーWAVで動作します。")
            return
        model_dir = Path(self.cfg.get("model_dir", "./models"))
        model_type = self.cfg.get("model_type", "kokoro").lower()
        try:
            if model_type != "kokoro":
                log.warning("未対応 model_type=%s。ダミー動作します。", model_type)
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

    def synthesize(self, text: str) -> Optional[Path]:
        if not text or not str(text).strip():
            return None
        out_path = self.temp_dir / f"tts_{uuid.uuid4().hex[:12]}.wav"
        try:
            if self.tts is None:
                import numpy as np

                samples = np.zeros(self.sample_rate, dtype=np.float32)
                sf.write(str(out_path), samples, self.sample_rate)
                log.debug("ダミーWAV生成: %s", out_path)
                return out_path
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
