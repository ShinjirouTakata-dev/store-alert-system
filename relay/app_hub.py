# -*- coding: utf-8 -*-
"""
アプリ向け WebSocket 配信ハブ。

- 同一LAN内の Flutter アプリ（展示タブレット / 来場者スマホ）が接続
- クライアントは subscribe で個人フィルタ（roles / register_ids / min_priority / demo_mode）を登録
- 報知イベント発生時に、条件に合うクライアントへだけ JSON を push
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

log = logging.getLogger("relay.app_hub")

try:
    import websockets
    from websockets.server import WebSocketServerProtocol
except ImportError:  # pragma: no cover
    websockets = None  # type: ignore
    WebSocketServerProtocol = Any  # type: ignore


@dataclass
class ClientSubscription:
    """1接続分の購読情報。"""

    client_id: str
    name: str = ""
    demo_mode: bool = False
    roles: Set[str] = field(default_factory=set)
    register_ids: Set[str] = field(default_factory=set)
    min_priority: int = 0
    connected_at: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)


class AppHub:
    """
    WebSocket サーバ + フィルタ配信。

    使い方:
        hub = AppHub(host="0.0.0.0", port=8765)
        hub.start()
        ...
        hub.publish_alert(event_dict)
        ...
        hub.stop()
    """

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8765,
        path: str = "/ws",
        enabled: bool = True,
    ):
        self.host = host
        self.port = int(port)
        self.path = path if path.startswith("/") else f"/{path}"
        self.enabled = bool(enabled)

        self._clients: Dict[WebSocketServerProtocol, ClientSubscription] = {}
        self._lock = threading.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._server = None
        self._stop = threading.Event()

    # ------------------------------------------------------------------
    # 公開 API（他スレッドから呼ぶ）
    # ------------------------------------------------------------------
    def start(self) -> None:
        if not self.enabled:
            log.info("AppHub は disabled のため起動しません")
            return
        if websockets is None:
            log.error(
                "websockets パッケージがありません。pip install websockets を実行してください"
            )
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="AppHub", daemon=True
        )
        self._thread.start()
        log.info("AppHub 起動中 ws://%s:%s%s", self.host, self.port, self.path)

    def stop(self) -> None:
        self._stop.set()
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None
        log.info("AppHub 停止")

    def publish_alert(self, payload: Dict[str, Any]) -> int:
        """
        報知イベントをフィルタして配信する。
        返り値: 実際に送ったクライアント数。
        """
        if not self.enabled or not self._loop or not self._loop.is_running():
            return 0
        future = asyncio.run_coroutine_threadsafe(
            self._broadcast(payload), self._loop
        )
        try:
            return future.result(timeout=3.0)
        except Exception as e:
            log.warning("AppHub publish 失敗: %s", e)
            return 0

    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)

    def client_summaries(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                {
                    "client_id": s.client_id,
                    "name": s.name,
                    "demo_mode": s.demo_mode,
                    "roles": sorted(s.roles),
                    "register_ids": sorted(s.register_ids),
                    "min_priority": s.min_priority,
                    "connected_at": s.connected_at,
                    "last_seen": s.last_seen,
                }
                for s in self._clients.values()
            ]

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._serve())
        except Exception as e:
            if not self._stop.is_set():
                log.exception("AppHub ループ異常終了: %s", e)
        finally:
            try:
                self._loop.close()
            except Exception:
                pass
            self._loop = None

    async def _serve(self) -> None:
        async def handler(ws: WebSocketServerProtocol):
            await self._handle_client(ws)

        # websockets 12+ は path を process_request で見るが、
        # シンプルにルートで受け、path チェックは接続後に行う
        async with websockets.serve(
            handler,
            self.host,
            self.port,
            ping_interval=20,
            ping_timeout=20,
            max_size=2**16,
        ):
            log.info("AppHub リッスン開始 %s:%s", self.host, self.port)
            while not self._stop.is_set():
                await asyncio.sleep(0.5)

    async def _handle_client(self, ws: WebSocketServerProtocol) -> None:
        client_id = str(uuid.uuid4())[:8]
        sub = ClientSubscription(client_id=client_id)
        with self._lock:
            self._clients[ws] = sub

        remote = getattr(ws, "remote_address", None)
        log.info("AppHub 接続 client=%s from=%s", client_id, remote)

        try:
            await self._send(
                ws,
                {
                    "type": "welcome",
                    "client_id": client_id,
                    "server_time": time.time(),
                    "message": "subscribed メッセージを送ってフィルタを登録してください",
                },
            )
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except Exception:
                    await self._send(
                        ws, {"type": "error", "message": "invalid JSON"}
                    )
                    continue
                await self._on_message(ws, sub, msg)
        except websockets.exceptions.ConnectionClosed:
            pass
        except Exception as e:
            log.debug("AppHub クライアント例外 %s: %s", client_id, e)
        finally:
            with self._lock:
                self._clients.pop(ws, None)
            log.info("AppHub 切断 client=%s", client_id)

    async def _on_message(
        self, ws: WebSocketServerProtocol, sub: ClientSubscription, msg: Dict[str, Any]
    ) -> None:
        mtype = msg.get("type")
        sub.last_seen = time.time()

        if mtype == "ping":
            await self._send(ws, {"type": "pong", "server_time": time.time()})
            return

        if mtype == "subscribe":
            # 個人フィルタ登録
            if msg.get("client_id"):
                sub.client_id = str(msg["client_id"])[:64]
            sub.name = str(msg.get("name") or "")[:64]
            sub.demo_mode = bool(msg.get("demo_mode", False))
            roles = msg.get("roles") or []
            if isinstance(roles, list):
                sub.roles = {str(r).strip() for r in roles if str(r).strip()}
            regs = msg.get("register_ids") or []
            if isinstance(regs, list):
                sub.register_ids = {
                    str(r).strip() for r in regs if str(r).strip()
                }
            try:
                sub.min_priority = int(msg.get("min_priority", 0))
            except (TypeError, ValueError):
                sub.min_priority = 0

            log.info(
                "AppHub subscribe client=%s name=%s demo=%s roles=%s regs=%s min_pri=%s",
                sub.client_id,
                sub.name,
                sub.demo_mode,
                sorted(sub.roles),
                sorted(sub.register_ids),
                sub.min_priority,
            )
            await self._send(
                ws,
                {
                    "type": "subscribed",
                    "client_id": sub.client_id,
                    "demo_mode": sub.demo_mode,
                    "roles": sorted(sub.roles),
                    "register_ids": sorted(sub.register_ids),
                    "min_priority": sub.min_priority,
                },
            )
            return

        await self._send(
            ws, {"type": "error", "message": f"unknown type: {mtype}"}
        )

    async def _send(self, ws: WebSocketServerProtocol, data: Dict[str, Any]) -> None:
        try:
            await ws.send(json.dumps(data, ensure_ascii=False))
        except Exception as e:
            log.debug("AppHub send 失敗: %s", e)

    def _match(self, sub: ClientSubscription, payload: Dict[str, Any]) -> bool:
        """クライアントの購読条件とイベントが一致するか。"""
        if sub.demo_mode:
            return True

        priority = int(payload.get("priority") or 0)
        if priority < sub.min_priority:
            return False

        # ルール側で指定された app.filters（roles / register_ids）との積集合
        app_filters = payload.get("app_filters") or {}
        rule_roles = set(app_filters.get("roles") or [])
        rule_regs = set(app_filters.get("register_ids") or [])

        # クライアントが roles を指定している場合
        if sub.roles:
            if rule_roles:
                # ルールに roles 制限がある → 共通が必要
                if not (sub.roles & rule_roles):
                    return False
            # ルールに roles 制限が無い場合はクライアントの roles だけで通す（広め）

        # クライアントが register_ids を指定している場合
        if sub.register_ids:
            event_reg = str(payload.get("register_id") or "").strip()
            if event_reg:
                if event_reg not in sub.register_ids:
                    return False
            elif rule_regs:
                if not (sub.register_ids & rule_regs):
                    return False
            else:
                # イベントに register_id が無く、ルール制限も無い → 通す
                pass

        return True

    async def _broadcast(self, payload: Dict[str, Any]) -> int:
        # action.app が無い / enabled=false の場合は送らない
        if not payload.get("app_enabled", True):
            return 0

        msg = {
            "type": "alert",
            "event_id": payload.get("event_id") or str(uuid.uuid4())[:8],
            "rule_id": payload.get("rule_id"),
            "rule_name": payload.get("rule_name"),
            "priority": payload.get("priority", 0),
            "title": payload.get("title") or payload.get("rule_name") or "アラート",
            "message": payload.get("message") or "",
            "timestamp": payload.get("timestamp") or time.time(),
            "register_id": payload.get("register_id"),
            "color": payload.get("color") or "#FF3B30",
            "icon": payload.get("icon") or "alert",
            "context": payload.get("context") or {},
        }

        sent = 0
        with self._lock:
            items = list(self._clients.items())

        for ws, sub in items:
            if not self._match(sub, payload):
                continue
            try:
                await self._send(ws, msg)
                sent += 1
            except Exception:
                pass

        if sent:
            log.info(
                "AppHub 配信 rule=%s → %d client(s)",
                payload.get("rule_id"),
                sent,
            )
        return sent
