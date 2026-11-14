#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
店舗報知中継サーバ（汎用版）

複数AXISスピーカー・複数監視ソース（SQL / ログファイル / ドロップディレクトリ）に対応。
設定は config.json および Web 管理画面で管理する。
"""

from __future__ import annotations

import json
import logging
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from app_hub import AppHub
from axis_client import SpeakerPool
from dispatcher import AlertDispatcher
from monitors import DropDirMonitor, LogFileMonitor, SQLMonitor
from tts_engine import TTSEngine

log = logging.getLogger("relay")


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
class Config:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.data: Dict[str, Any] = {}
        self.reload()

    def reload(self) -> None:
        with open(self.path, "r", encoding="utf-8") as f:
            self.data = json.load(f)

    def get(self, *keys, default=None):
        cur: Any = self.data
        for k in keys:
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur

    @property
    def speakers(self) -> List[Dict[str, Any]]:
        return self.data.get("speakers") or []

    @property
    def db_connections(self) -> List[Dict[str, Any]]:
        return self.data.get("db_connections") or []

    @property
    def rules(self) -> List[Dict[str, Any]]:
        return [r for r in (self.data.get("rules") or []) if r.get("enabled", True)]

    @property
    def all_rules(self) -> List[Dict[str, Any]]:
        return self.data.get("rules") or []


def setup_logging(log_level: str = "INFO", log_file: Optional[str] = None) -> None:
    root = logging.getLogger("relay")
    root.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    root.handlers.clear()
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(threadName)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    root.addHandler(ch)
    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)


def validate_config(cfg: Config) -> List[str]:
    """起動時の簡易バリデーション。致命的でなければ警告のみ。

    スピーカーのみ / アプリのみ / 両方のいずれでも運用可能。
    スピーカー未定義は警告にとどめ、起動は継続する。
    """
    errors: List[str] = []
    speaker_ids = {s.get("id") for s in cfg.speakers if s.get("id")}
    if not speaker_ids:
        errors.append(
            "speakers が1件も定義されていません（アプリ通知のみで運用する場合は問題ありません）"
        )

    hub_cfg = cfg.get("app_hub") or {}
    app_hub_enabled = bool(hub_cfg.get("enabled", True))
    if not speaker_ids and not app_hub_enabled:
        errors.append(
            "[FATAL] スピーカーも AppHub も無効です。少なくとも一方を有効にしてください"
        )

    conn_ids = {c.get("id") for c in cfg.db_connections if c.get("id")}

    for rule in cfg.all_rules:
        rid = rule.get("id", "?")
        if not rule.get("id"):
            errors.append("id のない rule があります")
        targets = rule.get("targets") or []
        for t in targets:
            if t not in speaker_ids:
                errors.append(f"rule '{rid}': 未知の targets スピーカー '{t}'")
        action = rule.get("action") or {}
        app_cfg = action.get("app") or {}
        app_enabled = bool(app_cfg.get("enabled", True)) if "app" in action else True
        if not targets and not app_enabled:
            errors.append(
                f"rule '{rid}': targets が空かつ app.enabled=false のため報知先がありません"
            )
        src = rule.get("source") or {}
        stype = src.get("type")
        if stype not in ("sql", "logfile", "drop_dir"):
            errors.append(f"rule '{rid}': source.type が不正: {stype}")
        if stype == "sql":
            cid = src.get("connection_id")
            if cid not in conn_ids:
                errors.append(f"rule '{rid}': 未知の connection_id '{cid}'")
            mode = src.get("mode", "column")
            if mode == "count" and not src.get("sql"):
                errors.append(f"rule '{rid}': count mode なのに sql がありません")
            if mode == "column" and (not src.get("table") or not src.get("column")):
                errors.append(f"rule '{rid}': column mode なのに table/column がありません")
        if stype == "logfile":
            if not src.get("regex"):
                errors.append(f"rule '{rid}': logfile なのに regex がありません")
            if not src.get("targets"):
                errors.append(f"rule '{rid}': logfile なのに targets(パス) がありません")
    return errors


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------
class RelayServer:
    def __init__(self, config_path: str):
        self.config_path = config_path
        self.config = Config(config_path)
        self.speakers = SpeakerPool(self.config.speakers)
        self.tts = TTSEngine(self.config.get("tts") or {})

        hub_cfg = self.config.get("app_hub") or {}
        self.app_hub = AppHub(
            host=str(hub_cfg.get("host", "0.0.0.0")),
            port=int(hub_cfg.get("port", 8765)),
            path=str(hub_cfg.get("path", "/ws")),
            enabled=bool(hub_cfg.get("enabled", True)),
        )

        self.dispatcher = AlertDispatcher(
            speakers=self.speakers,
            tts=self.tts,
            cooldown_sec=float(self.config.get("system", "cooldown_sec", default=3)),
            max_queue=int(self.config.get("system", "max_queue_size", default=50)),
            app_hub=self.app_hub,
            # スピーカー通知の並列度と1台あたりの完了待ち上限（任意設定）
            parallel_workers=int(
                self.config.get("system", "speaker_parallel_workers", default=4)
            ),
            speaker_timeout_sec=float(
                self.config.get("system", "speaker_timeout_sec", default=15)
            ),
        )
        self.sql_monitors: List[SQLMonitor] = []
        self.log_monitor: Optional[LogFileMonitor] = None
        self.drop_monitor: Optional[DropDirMonitor] = None
        self._stop = threading.Event()

    def _on_event(self, ctx: Dict[str, Any]) -> None:
        self.dispatcher.enqueue_from_context(ctx)

    def start(self) -> None:
        log.info("=== 店舗報知中継サーバ（汎用版）起動 ===")
        errs = validate_config(self.config)
        fatal = False
        for e in errs:
            if e.startswith("[FATAL]"):
                log.error("設定チェック: %s", e)
                fatal = True
            else:
                log.warning("設定チェック: %s", e)
        if fatal:
            log.error("致命的な設定エラーのため起動を中止します")
            raise SystemExit(1)

        if not self.speakers.clients:
            log.info("スピーカー未定義 — アプリ通知のみで運用します")
        for sid, client in self.speakers.clients.items():
            if client.health_check():
                log.info("AXIS疎通OK: %s (%s)", sid, client.host)
            else:
                log.warning("AXIS疎通NG: %s (%s) — 起動は継続します", sid, client.host)

        self.app_hub.start()
        self.dispatcher.start()

        # SQL: 接続定義ごとにモニタ
        for conn in self.config.db_connections:
            mon = SQLMonitor(conn, self.config.rules, self._on_event)
            if mon.rules:
                mon.start()
                self.sql_monitors.append(mon)
            else:
                log.info("接続 %s に紐づく有効ルールなし", conn.get("id"))

        # ログファイル
        self.log_monitor = LogFileMonitor(self.config.rules, self._on_event)
        self.log_monitor.start()

        # ドロップディレクトリ
        drop_cfg = self.config.get("drop_dir") or {}
        if any(r.get("source", {}).get("type") == "drop_dir" for r in self.config.rules):
            self.drop_monitor = DropDirMonitor(drop_cfg, self.config.rules, self._on_event)
            self.drop_monitor.start()
        else:
            log.info("drop_dir ルールなし。DropDirMonitor は起動しません")

        log.info("監視開始。Ctrl+C で終了。")

    def stop(self) -> None:
        log.info("シャットダウン中...")
        self._stop.set()
        for mon in self.sql_monitors:
            mon.stop()
        for mon in self.sql_monitors:
            mon.join(timeout=5)
        if self.log_monitor:
            self.log_monitor.stop()
        if self.drop_monitor:
            self.drop_monitor.stop()
        self.dispatcher.stop()
        self.dispatcher.join(timeout=5)
        self.app_hub.stop()
        log.info("=== 終了 ===")

    def run_forever(self) -> None:
        self.start()
        try:
            while not self._stop.is_set():
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="店舗報知中継サーバ（汎用版）")
    parser.add_argument("-c", "--config", default="config.json", help="設定ファイルパス")
    parser.add_argument("--web-only", action="store_true", help="設定Web UIのみ起動（監視しない）")
    parser.add_argument("--no-web", action="store_true", help="Web UIを起動しない")
    parser.add_argument("--web-port", type=int, default=None, help="Web UIポート（設定より優先）")
    args = parser.parse_args()

    cfg = Config(args.config)
    setup_logging(
        log_level=cfg.get("system", "log_level", default="INFO"),
        log_file=cfg.get("system", "log_file"),
    )

    web_enabled = bool(cfg.get("system", "web_enabled", default=True)) and not args.no_web
    web_host = str(cfg.get("system", "web_host", default="127.0.0.1"))
    web_port = int(args.web_port or cfg.get("system", "web_port", default=8080) or 8080)

    if web_enabled:
        try:
            from webapp import start_web_in_thread

            start_web_in_thread(args.config, host=web_host, port=web_port)
            log.info(
                "設定コンソール: http://127.0.0.1:%s/ （バインド %s）",
                web_port,
                web_host,
            )
        except Exception as e:
            log.exception("Web UI 起動失敗: %s", e)
            if args.web_only:
                raise SystemExit(1)

    if args.web_only:
        log.info("Web UI のみモード。Ctrl+C で終了。")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        return

    server = RelayServer(args.config)

    def _handle_signal(signum, frame):
        log.info("シグナル受信: %s", signum)
        server._stop.set()

    try:
        signal.signal(signal.SIGINT, _handle_signal)
        signal.signal(signal.SIGTERM, _handle_signal)
    except Exception:
        pass

    server.run_forever()


if __name__ == "__main__":
    main()
