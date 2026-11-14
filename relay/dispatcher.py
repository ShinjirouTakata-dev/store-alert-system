# -*- coding: utf-8 -*-
"""優先度付き報知ディスパッチャ。複数スピーカーへ配信。"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, PriorityQueue
from typing import Any, Dict, List, Optional, Tuple

from axis_client import SpeakerPool
from tts_engine import TTSEngine

log = logging.getLogger("relay.dispatcher")

# 循環 import を避けるため TYPE_CHECKING 相当の遅延参照
AppHub = Any  # runtime では main から注入


@dataclass(order=True)
class AlertEvent:
    priority: int  # 小さいほど先（呼び出し側で -priority を入れる）
    timestamp: float = field(compare=False)
    rule_id: str = field(compare=False)
    message: str = field(compare=False)
    context: Dict[str, Any] = field(compare=False, default_factory=dict)
    event_id: str = field(compare=False, default_factory=lambda: str(uuid.uuid4())[:8])


class AlertDispatcher(threading.Thread):
    def __init__(
        self,
        speakers: SpeakerPool,
        tts: TTSEngine,
        cooldown_sec: float = 3.0,
        max_queue: int = 50,
        app_hub: Optional[Any] = None,
        parallel_workers: int = 4,
        speaker_timeout_sec: float = 15.0,
    ):
        super().__init__(daemon=True, name="AlertDispatcher")
        self.speakers = speakers
        self.tts = tts
        self.cooldown = cooldown_sec
        self.queue: PriorityQueue = PriorityQueue(maxsize=max_queue)
        self.app_hub = app_hub
        # スピーカー通知の並列実行用プール。1台が応答しなくても
        # 他のスピーカーや後続イベントをブロックしない。
        self.parallel_workers = max(1, int(parallel_workers))
        # 1台あたりの通知完了待ち上限（秒）。超過した台はタイムアウトとして
        # 記録し、残りの処理は継続する（実通信自体は AxisClient 側の
        # timeout_sec で打ち切られる）。
        self.speaker_timeout = float(speaker_timeout_sec)
        self._executor = ThreadPoolExecutor(
            max_workers=self.parallel_workers,
            thread_name_prefix="SpeakerNotify",
        )
        # 直近にアップロードした MediaClip ID（スピーカーごとの蓄積防止用）
        self._last_clips: Dict[str, List[int]] = {}
        self._clips_lock = threading.Lock()
        self._stop = threading.Event()
        self._last_fire = 0.0

    def stop(self) -> None:
        self._stop.set()
        try:
            self.queue.put_nowait(
                AlertEvent(priority=99999, timestamp=0, rule_id="_stop", message="")
            )
        except Exception:
            pass
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass

    def enqueue_from_context(self, ctx: Dict[str, Any]) -> None:
        """監視モジュールからのコールバック用。"""
        rule = ctx.get("rule") or {}
        if not rule.get("enabled", True):
            return
        action = rule.get("action") or {}
        tpl = action.get("tts_template") or action.get("tts_text") or ""
        try:
            message = tpl.format(**{k: v for k, v in ctx.items() if k != "rule"})
        except Exception:
            message = tpl
            for k, v in ctx.items():
                if k == "rule":
                    continue
                message = message.replace("{" + str(k) + "}", str(v))

        priority = int(rule.get("priority", 0))
        evt = AlertEvent(
            priority=-priority,
            timestamp=time.time(),
            rule_id=rule.get("id", "unknown"),
            message=message,
            context=ctx,
        )
        try:
            self.queue.put_nowait(evt)
            log.debug("キュー投入 rule=%s priority=%s", evt.rule_id, priority)
        except Exception:
            log.warning("キュー満杯のため破棄: %s", evt.rule_id)

    def _notify_one_speaker(self, client, action: Dict[str, Any], message: str, wav: Optional[Path], audio_failed: bool = False) -> Tuple[bool, Optional[int]]:
        """1台分の通知。戻り値は (成功可否, アップロードした clip_id)。

        audio_failed=True（TTS合成失敗）の場合、音声報知は行わず
        そのスピーカー宛ての結果を失敗として返す。
        """
        ok = True
        uploaded_clip: Optional[int] = None
        profile = action.get("axis_profile")
        if profile:
            if not client.start_profile(profile):
                ok = False
        else:
            light = action.get("light")
            if light:
                colors = [light.get("color", "red")]
                if not client.start_light_pattern(
                    pattern=light.get("pattern", "Blink"),
                    colors=colors,
                    intensity=int(light.get("intensity", 5)),
                    speed=int(light.get("speed", 1)),
                    priority=3,
                    duration_repetitions=int(light.get("duration_repetitions", 10)),
                ):
                    ok = False

        if action.get("play_audio", True) and message and audio_failed:
            # 合成失敗を「音声なしの成功」で済ませない。失敗として記録する。
            log.error("音声合成失敗のため、このスピーカーへの音声報知は失敗扱い")
            ok = False
        elif action.get("play_audio", True) and message and wav is not None:
            clip_id = client.upload_audio(wav)
            if clip_id is not None:
                uploaded_clip = clip_id
                if not client.play_clip(clip_id, volume=100):
                    ok = False
            else:
                ok = False
        return ok, uploaded_clip

    # ------------------------------------------------------------------
    # クリップ蓄積防止 / 全停止（Web UI などから呼べる公開 API）
    # ------------------------------------------------------------------
    def cleanup_speaker_clips(self, speaker_id: str) -> int:
        """そのスピーカーに前回までアップロードした MediaClip を削除する。"""
        client = self.speakers.get(speaker_id)
        if not client:
            return 0
        with self._clips_lock:
            old = self._last_clips.pop(speaker_id, [])
        deleted = 0
        for cid in old:
            try:
                if client.delete_clip(cid):
                    deleted += 1
            except Exception as e:
                log.warning("MediaClip削除例外 %s clip=%s: %s", speaker_id, cid, e)
        if deleted:
            log.info("MediaClip削除 %s: %d件", speaker_id, deleted)
        return deleted

    def stop_all_speakers(self) -> None:
        """全スピーカーの再生・ライト・プロファイルを並列に停止する。"""
        futures = []
        for sid in self.speakers.ids():
            client = self.speakers.get(sid)
            if not client:
                continue

            def _stop_one(c=client, s=sid) -> None:
                try:
                    c.stop_clip()
                except Exception:
                    pass
                try:
                    c.stop_light_pattern()
                except Exception:
                    pass
                log.info("スピーカー停止要求: %s", s)

            futures.append(self._executor.submit(_stop_one))
        for f in futures:
            try:
                f.result(timeout=self.speaker_timeout)
            except Exception:
                pass

    def _execute(self, event: AlertEvent) -> None:
        if event.rule_id == "_stop":
            return
        rule = event.context.get("rule") or {}
        action = rule.get("action") or {}
        targets: List[str] = rule.get("targets") or []
        if not targets:
            log.warning("rule %s: targets 未設定", event.rule_id)
            # スピーカーが無くてもアプリ配信は続ける

        log.info(
            "報知実行 rule=%s targets=%s msg=%s",
            event.rule_id,
            targets,
            event.message[:80],
        )

        # --- アプリ向け配信（個人フィルタ付き） ---
        # スピーカー応答を待たずに先に配信する。1台のスピーカーが
        # タイムアウトしてもアプリ（バンド）通知は遅延しない。
        self._publish_to_apps(event, rule, action)

        wav: Optional[Path] = None
        tts_failed = False
        if action.get("play_audio", True) and event.message and targets:
            wav = self.tts.synthesize(event.message)
            if wav is None:
                # 合成失敗（エンジン未応答・モデル未配置・ダミー行き）は
                # 失敗として扱う。ライト報知とアプリ配信は継続し、
                # スピーカー宛ての結果だけを失敗として記録する。
                tts_failed = True
                log.error(
                    "TTS合成失敗 rule=%s: 音声なしで報知を継続し、"
                    "スピーカー結果は失敗として記録します",
                    event.rule_id,
                )

        # --- スピーカー通知（並列） ---
        # action.cleanup_clips=true の場合、前回分の MediaClip を先に消して
        # 機器側への蓄積を防ぐ。
        cleanup = bool(action.get("cleanup_clips", False))
        futures = {}
        for sid in targets:
            client = self.speakers.get(sid)
            if not client:
                log.error("未知のスピーカーID: %s", sid)
                continue
            if cleanup:
                try:
                    self.cleanup_speaker_clips(sid)
                except Exception as e:
                    log.warning("MediaClip事前削除失敗 %s: %s", sid, e)
            futures[sid] = self._executor.submit(
                self._notify_one_speaker, client, action, event.message, wav,
                tts_failed,
            )

        for sid, fut in futures.items():
            try:
                ok, clip_id = fut.result(timeout=self.speaker_timeout)
                if clip_id is not None:
                    with self._clips_lock:
                        self._last_clips.setdefault(sid, []).append(clip_id)
                if ok:
                    log.info("スピーカー通知成功: %s", sid)
                else:
                    log.warning("スピーカー通知に一部失敗: %s", sid)
            except FutureTimeoutError:
                log.error(
                    "スピーカー通知タイムアウト（%.0f秒）: %s — 他の処理は継続",
                    self.speaker_timeout,
                    sid,
                )
            except Exception as e:
                log.exception("スピーカー通知例外 %s: %s", sid, e)

        if wav is not None:
            self.tts.cleanup(wav, delay_sec=90)

        self._last_fire = time.time()
        log.info("報知完了 rule=%s", event.rule_id)

    def _publish_to_apps(
        self, event: AlertEvent, rule: Dict[str, Any], action: Dict[str, Any]
    ) -> None:
        if self.app_hub is None:
            return
        app_cfg = action.get("app") or {}
        # app セクションが無い、または明示的に disabled なら送らない
        if not app_cfg and "app" not in action:
            # 後方互換: app キーが無いルールはデフォルトでアプリにも送る
            app_enabled = True
            app_cfg = {}
        else:
            app_enabled = bool(app_cfg.get("enabled", True))

        if not app_enabled:
            return

        ctx = {k: v for k, v in event.context.items() if k != "rule"}
        register_id = (
            ctx.get("register_id")
            or ctx.get("RegisterId")
            or ctx.get("register")
            or None
        )
        if register_id is not None:
            register_id = str(register_id)

        filters = app_cfg.get("filters") or {}
        color = app_cfg.get("color") or self._default_color(int(rule.get("priority", 0)))
        icon = app_cfg.get("icon") or "alert"
        title = app_cfg.get("title") or rule.get("name") or event.rule_id

        payload = {
            "event_id": event.event_id,
            "rule_id": event.rule_id,
            "rule_name": rule.get("name") or event.rule_id,
            "priority": int(rule.get("priority", 0)),
            "title": title,
            "message": event.message,
            "timestamp": event.timestamp,
            "register_id": register_id,
            "color": color,
            "icon": icon,
            "context": ctx,
            "app_enabled": True,
            "app_filters": {
                "roles": filters.get("roles") or [],
                "register_ids": filters.get("register_ids") or [],
            },
        }
        try:
            n = self.app_hub.publish_alert(payload)
            if n:
                log.info("アプリ配信成功 rule=%s clients=%d", event.rule_id, n)
        except Exception as e:
            log.exception("アプリ配信例外: %s", e)

    @staticmethod
    def _default_color(priority: int) -> str:
        if priority >= 70:
            return "#FF3B30"  # red
        if priority >= 40:
            return "#FF9500"  # orange
        if priority >= 20:
            return "#FFCC00"  # amber
        return "#0A84FF"  # blue

    def run(self) -> None:
        log.info("AlertDispatcher 開始")
        while not self._stop.is_set():
            try:
                event = self.queue.get(timeout=1.0)
            except Empty:
                continue
            if self._stop.is_set():
                break
            elapsed = time.time() - self._last_fire
            if elapsed < self.cooldown:
                time.sleep(self.cooldown - elapsed)
            try:
                self._execute(event)
            except Exception as e:
                log.exception("報知実行エラー: %s", e)
        log.info("AlertDispatcher 終了")
