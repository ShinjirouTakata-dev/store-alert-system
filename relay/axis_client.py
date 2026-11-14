# -*- coding: utf-8 -*-
"""AXIS D4200-VE VAPIX クライアント（スピーカー1台分）。"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from requests.auth import HTTPDigestAuth

log = logging.getLogger("relay.axis")


class AxisClient:
    """1スピーカー分の VAPIX クライアント。"""

    def __init__(self, cfg: Dict[str, Any]):
        self.speaker_id = cfg.get("id", "unknown")
        self.name = cfg.get("name", self.speaker_id)
        self.host = cfg.get("host", "127.0.0.1")
        self.port = int(cfg.get("port", 80))
        self.username = cfg.get("username", "root")
        self.password = cfg.get("password", "")
        self.use_https = bool(cfg.get("use_https", False))
        self.timeout = float(cfg.get("timeout_sec", 10))
        self.digest = bool(cfg.get("digest_auth", True))
        scheme = "https" if self.use_https else "http"
        self.base = f"{scheme}://{self.host}:{self.port}"
        self.session = requests.Session()
        if self.digest:
            self.session.auth = HTTPDigestAuth(self.username, self.password)
        else:
            self.session.auth = (self.username, self.password)
        self.session.headers.update({"User-Agent": "StoreAlertRelay/2.0"})

    def _url(self, path: str) -> str:
        return f"{self.base}{path}"

    def _request(self, method: str, path: str, **kwargs) -> requests.Response:
        kwargs.setdefault("timeout", self.timeout)
        try:
            return self.session.request(method, self._url(path), **kwargs)
        except requests.RequestException as e:
            log.error("[%s] AXIS通信エラー %s %s: %s", self.speaker_id, method, path, e)
            raise

    def upload_audio(self, wav_path: Path, name: Optional[str] = None) -> Optional[int]:
        name = name or f"relay_{uuid.uuid4().hex[:8]}"
        try:
            with open(wav_path, "rb") as f:
                resp = self._request(
                    "POST",
                    "/axis-cgi/mediaclip.cgi?action=upload",
                    files={"file": (wav_path.name, f, "audio/wav")},
                    data={"media": "audio", "name": name},
                )
            if resp.status_code == 200 and "OK" in resp.text:
                for line in resp.text.splitlines():
                    if line.startswith("uploaded="):
                        clip_id = int(line.split("=")[1].strip())
                        log.info("[%s] MediaClip upload OK clip=%d", self.speaker_id, clip_id)
                        return clip_id
                log.info("[%s] MediaClip upload OK (clip id unknown)", self.speaker_id)
                return 0
            log.error("[%s] MediaClip upload failed: %s %s", self.speaker_id, resp.status_code, resp.text[:200])
            return None
        except Exception as e:
            log.exception("[%s] upload_audio failed: %s", self.speaker_id, e)
            return None

    def play_clip(self, clip: int = 0, volume: int = 100, repeat: int = 0) -> bool:
        try:
            resp = self._request(
                "GET",
                "/axis-cgi/mediaclip.cgi",
                params={"action": "play", "clip": clip, "volume": volume, "repeat": repeat},
            )
            ok = resp.status_code == 200 and "OK" in resp.text
            if ok:
                log.info("[%s] MediaClip play clip=%d", self.speaker_id, clip)
            else:
                log.error("[%s] MediaClip play failed: %s", self.speaker_id, resp.status_code)
            return ok
        except Exception as e:
            log.exception("[%s] play_clip failed: %s", self.speaker_id, e)
            return False

    def stop_clip(self) -> bool:
        try:
            resp = self._request("GET", "/axis-cgi/mediaclip.cgi", params={"action": "stop"})
            return resp.status_code == 200
        except Exception:
            return False

    def delete_clip(self, clip: int) -> bool:
        """アップロード済み MediaClip を機器から削除する。

        mediaclip.cgi の remove アクションを使う想定。
        ※実機未確認：ファームウェアによっては action 名や必須パラメータが
          異なる可能性があるため、実機で必ず確認すること。
        """
        try:
            resp = self._request(
                "GET",
                "/axis-cgi/mediaclip.cgi",
                params={"action": "remove", "clip": clip},
            )
            ok = resp.status_code == 200 and "OK" in resp.text
            if ok:
                log.info("[%s] MediaClip remove clip=%d", self.speaker_id, clip)
            else:
                log.warning(
                    "[%s] MediaClip remove failed clip=%d: %s %s",
                    self.speaker_id, clip, resp.status_code, resp.text[:200],
                )
            return ok
        except Exception as e:
            log.exception("[%s] delete_clip failed: %s", self.speaker_id, e)
            return False

    def list_clips(self) -> List[int]:
        """機器内の MediaClip ID 一覧を取得する（ベストエフォート）。

        mediaclip.cgi?action=list の応答形式はファームウェア依存のため、
        数値らしき clip ID を拾うだけに留める。※要実機確認。
        """
        try:
            resp = self._request(
                "GET", "/axis-cgi/mediaclip.cgi", params={"action": "list"}
            )
            if resp.status_code != 200:
                return []
            ids: List[int] = []
            for line in resp.text.splitlines():
                # 想定形式: "clip12=..." / "12 ..." など。先頭の数値を拾う
                head = line.strip().split("=")[0]
                digits = "".join(ch for ch in head if ch.isdigit())
                if digits:
                    ids.append(int(digits))
            return ids
        except Exception as e:
            log.exception("[%s] list_clips failed: %s", self.speaker_id, e)
            return []

    def start_profile(self, profile_name: str) -> bool:
        payload = {
            "apiVersion": "1.0",
            "context": "store-alert-relay",
            "method": "start",
            "params": {"profile": profile_name},
        }
        try:
            resp = self._request(
                "POST",
                "/axis-cgi/siren_and_light.cgi",
                json=payload,
                headers={"Content-Type": "application/json"},
            )
            if resp.status_code == 200:
                log.info("[%s] profile start: %s", self.speaker_id, profile_name)
                return True
            log.error("[%s] profile start failed: %s %s", self.speaker_id, resp.status_code, resp.text[:200])
            return False
        except Exception as e:
            log.exception("[%s] start_profile failed: %s", self.speaker_id, e)
            return False

    def stop_profile(self, profile_name: Optional[str] = None) -> bool:
        """siren_and_light のプロファイルを停止する。

        start_profile と対になる method="stop" を送る。
        profile_name 省略時は params なしで全体停止を試みる。
        ※要実機確認（省略時の受理可否はファームウェア依存）。
        """
        payload: Dict[str, Any] = {
            "apiVersion": "1.0",
            "context": "store-alert-relay",
            "method": "stop",
            "params": {},
        }
        if profile_name:
            payload["params"] = {"profile": profile_name}
        try:
            resp = self._request(
                "POST",
                "/axis-cgi/siren_and_light.cgi",
                json=payload,
                headers={"Content-Type": "application/json"},
            )
            if resp.status_code == 200:
                log.info("[%s] profile stop: %s", self.speaker_id, profile_name or "(all)")
                return True
            log.error("[%s] profile stop failed: %s %s", self.speaker_id, resp.status_code, resp.text[:200])
            return False
        except Exception as e:
            log.exception("[%s] stop_profile failed: %s", self.speaker_id, e)
            return False

    def start_light_pattern(
        self,
        pattern: str = "Blink",
        colors: Optional[List[str]] = None,
        intensity: int = 5,
        speed: int = 1,
        priority: int = 3,
        duration_repetitions: int = 10,
    ) -> bool:
        colors = colors or ["red"]
        path = f"/config/rest/siren-and-light/v2/functions/light/patterns/{pattern}/start"
        body = {
            "data": {
                "colors": colors,
                "duration": {"unit": "REPETITIONS", "value": duration_repetitions},
                "intensity": intensity,
                "priority": priority,
                "speed": speed,
            }
        }
        try:
            resp = self._request(
                "POST",
                path,
                json=body,
                headers={"Content-Type": "application/json"},
            )
            if resp.status_code == 200:
                log.info("[%s] light pattern %s colors=%s", self.speaker_id, pattern, colors)
                return True
            log.warning("[%s] REST light control failed (%s)", self.speaker_id, resp.status_code)
            return False
        except Exception as e:
            log.exception("[%s] start_light_pattern failed: %s", self.speaker_id, e)
            return False

    def stop_light_pattern(self, pattern: Optional[str] = None) -> bool:
        """REST ライトパターンを停止する。

        start 側が /patterns/{pattern}/start のため、対になる
        /patterns/{pattern}/stop を使う想定。pattern 省略時は
        siren_and_light.cgi の stop にフォールバックする。
        ※要実機確認（stop エンドポイントの有無・形式はファームウェア依存）。
        """
        if pattern:
            path = f"/config/rest/siren-and-light/v2/functions/light/patterns/{pattern}/stop"
            try:
                resp = self._request(
                    "POST",
                    path,
                    json={"data": {}},
                    headers={"Content-Type": "application/json"},
                )
                if resp.status_code == 200:
                    log.info("[%s] light pattern stop: %s", self.speaker_id, pattern)
                    return True
                log.warning("[%s] REST light stop failed (%s)", self.speaker_id, resp.status_code)
                return False
            except Exception as e:
                log.exception("[%s] stop_light_pattern failed: %s", self.speaker_id, e)
                return False
        # パターン不明時はプロファイル停止で全体を止める
        return self.stop_profile()

    def stop_all(self) -> bool:
        """音声再生・ライト・プロファイルをまとめて止める。"""
        ok = self.stop_clip()
        ok = self.stop_light_pattern() and ok
        return ok

    def health_check(self) -> bool:
        try:
            resp = self._request("GET", "/axis-cgi/basicdeviceinfo.cgi")
            return resp.status_code == 200
        except Exception:
            return False


class SpeakerPool:
    """スピーカー定義から AxisClient を生成・管理する。"""

    def __init__(self, speakers_cfg: List[Dict[str, Any]]):
        self.clients: Dict[str, AxisClient] = {}
        for sp in speakers_cfg:
            sid = sp.get("id")
            if not sid:
                log.warning("speaker without id skipped")
                continue
            self.clients[sid] = AxisClient(sp)
            log.info("speaker registered: %s (%s)", sid, sp.get("name", ""))

    def get(self, speaker_id: str) -> Optional[AxisClient]:
        return self.clients.get(speaker_id)

    def ids(self) -> List[str]:
        return list(self.clients.keys())
