#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AppHub 動作確認用の簡易クライアント。

使い方:
  pip install websockets
  python test_app_client.py --host 127.0.0.1 --port 8765
  python test_app_client.py --demo          # 全アラート受信
  python test_app_client.py --roles cashier manager --min-priority 20
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

try:
    import websockets
except ImportError:
    print("websockets が必要です: pip install websockets", file=sys.stderr)
    sys.exit(1)


async def run(host: str, port: int, demo: bool, roles: list, regs: list, min_pri: int, name: str):
    uri = f"ws://{host}:{port}"
    print(f"Connecting to {uri} ...")
    async with websockets.connect(uri) as ws:
        # welcome
        raw = await ws.recv()
        print("<<", raw)

        sub = {
            "type": "subscribe",
            "client_id": f"test-{name or 'cli'}",
            "name": name or "test-client",
            "demo_mode": demo,
            "roles": roles,
            "register_ids": regs,
            "min_priority": min_pri,
        }
        await ws.send(json.dumps(sub, ensure_ascii=False))
        print(">>", json.dumps(sub, ensure_ascii=False))

        raw = await ws.recv()
        print("<<", raw)

        print("Listening for alerts (Ctrl+C to quit)...")
        while True:
            raw = await ws.recv()
            data = json.loads(raw)
            if data.get("type") == "alert":
                print(
                    f"\n*** ALERT *** [{data.get('priority')}] "
                    f"{data.get('title')} / {data.get('message')}"
                )
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                print("<<", raw)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--demo", action="store_true", help="demo_mode=true (全受信)")
    p.add_argument("--roles", nargs="*", default=[])
    p.add_argument("--register-ids", nargs="*", default=[])
    p.add_argument("--min-priority", type=int, default=0)
    p.add_argument("--name", default="test-client")
    args = p.parse_args()
    try:
        asyncio.run(
            run(
                args.host,
                args.port,
                args.demo,
                args.roles,
                args.register_ids,
                args.min_priority,
                args.name,
            )
        )
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
