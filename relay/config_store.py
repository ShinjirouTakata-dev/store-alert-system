# -*- coding: utf-8 -*-
"""設定ファイルの読み書き・検証・バックアップ。"""

from __future__ import annotations

import json
import logging
import shutil
import threading
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger("relay.config")

_lock = threading.RLock()


class ConfigStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._data: Dict[str, Any] = {}
        self.load()

    def load(self) -> Dict[str, Any]:
        with _lock:
            with open(self.path, "r", encoding="utf-8") as f:
                self._data = json.load(f)
            return self._data

    def raw(self) -> Dict[str, Any]:
        with _lock:
            return deepcopy(self._data)

    def save(self, data: Optional[Dict[str, Any]] = None, backup: bool = True) -> None:
        with _lock:
            if data is not None:
                self._data = data
            if backup and self.path.exists():
                bak_dir = self.path.parent / "config_backups"
                bak_dir.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                shutil.copy2(self.path, bak_dir / f"config_{stamp}.json")
                # 古いバックアップを10件に制限
                baks = sorted(bak_dir.glob("config_*.json"), reverse=True)
                for old in baks[10:]:
                    try:
                        old.unlink()
                    except Exception:
                        pass
            tmp = self.path.with_suffix(".json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
                f.write("\n")
            tmp.replace(self.path)
            log.info("設定を保存しました: %s", self.path)

    def replace_from_dict(self, data: Dict[str, Any], backup: bool = True) -> List[str]:
        """インポート用。検証後に保存。エラーリストを返す（空なら成功）。"""
        errs = validate_config_dict(data)
        fatal = [e for e in errs if e.startswith("[FATAL]")]
        if fatal:
            return fatal
        self.save(data, backup=backup)
        return errs  # 警告のみの場合もある

    # ---- section helpers ----
    def get_section(self, key: str, default=None):
        with _lock:
            return deepcopy(self._data.get(key, default if default is not None else {}))

    def set_section(self, key: str, value: Any) -> None:
        with _lock:
            self._data[key] = value
            self.save()

    def list_speakers(self) -> List[Dict[str, Any]]:
        return self.get_section("speakers", [])

    def list_db_connections(self) -> List[Dict[str, Any]]:
        return self.get_section("db_connections", [])

    def list_rules(self) -> List[Dict[str, Any]]:
        return self.get_section("rules", [])

    def get_rule(self, rule_id: str) -> Optional[Dict[str, Any]]:
        for r in self.list_rules():
            if r.get("id") == rule_id:
                return r
        return None

    def upsert_speaker(self, speaker: Dict[str, Any]) -> None:
        with _lock:
            items = self._data.setdefault("speakers", [])
            sid = speaker.get("id")
            for i, s in enumerate(items):
                if s.get("id") == sid:
                    items[i] = speaker
                    break
            else:
                items.append(speaker)
            self.save()

    def delete_speaker(self, speaker_id: str) -> bool:
        with _lock:
            items = self._data.get("speakers") or []
            new = [s for s in items if s.get("id") != speaker_id]
            if len(new) == len(items):
                return False
            self._data["speakers"] = new
            self.save()
            return True

    def upsert_db(self, conn: Dict[str, Any]) -> None:
        with _lock:
            items = self._data.setdefault("db_connections", [])
            cid = conn.get("id")
            for i, c in enumerate(items):
                if c.get("id") == cid:
                    items[i] = conn
                    break
            else:
                items.append(conn)
            self.save()

    def delete_db(self, conn_id: str) -> bool:
        with _lock:
            items = self._data.get("db_connections") or []
            new = [c for c in items if c.get("id") != conn_id]
            if len(new) == len(items):
                return False
            self._data["db_connections"] = new
            self.save()
            return True

    def upsert_rule(self, rule: Dict[str, Any]) -> None:
        with _lock:
            items = self._data.setdefault("rules", [])
            rid = rule.get("id")
            for i, r in enumerate(items):
                if r.get("id") == rid:
                    items[i] = rule
                    break
            else:
                items.append(rule)
            self.save()

    def delete_rule(self, rule_id: str) -> bool:
        with _lock:
            items = self._data.get("rules") or []
            new = [r for r in items if r.get("id") != rule_id]
            if len(new) == len(items):
                return False
            self._data["rules"] = new
            self.save()
            return True

    def set_rule_enabled(self, rule_id: str, enabled: bool) -> bool:
        with _lock:
            for r in self._data.get("rules") or []:
                if r.get("id") == rule_id:
                    r["enabled"] = enabled
                    self.save()
                    return True
            return False


def validate_config_dict(data: Dict[str, Any]) -> List[str]:
    """検証。FATAL はインポート拒否、それ以外は警告。"""
    errors: List[str] = []
    if not isinstance(data, dict):
        return ["[FATAL] JSONのルートはオブジェクトである必要があります"]

    speakers = data.get("speakers") or []
    if not isinstance(speakers, list):
        errors.append("[FATAL] speakers は配列である必要があります")
        speakers = []
    speaker_ids = set()
    for s in speakers:
        if not s.get("id"):
            errors.append("[FATAL] id のないスピーカーがあります")
        elif s["id"] in speaker_ids:
            errors.append(f"[FATAL] スピーカーIDが重複: {s['id']}")
        else:
            speaker_ids.add(s["id"])
        if not s.get("host"):
            errors.append(f"スピーカー '{s.get('id')}' に host がありません")

    if not speaker_ids:
        errors.append("speakers が1件もありません（警告）")

    conns = data.get("db_connections") or []
    conn_ids = set()
    for c in conns:
        if not c.get("id"):
            errors.append("[FATAL] id のない DB接続があります")
        elif c["id"] in conn_ids:
            errors.append(f"[FATAL] DB接続IDが重複: {c['id']}")
        else:
            conn_ids.add(c["id"])

    rules = data.get("rules") or []
    rule_ids = set()
    for r in rules:
        rid = r.get("id")
        if not rid:
            errors.append("[FATAL] id のないルールがあります")
            continue
        if rid in rule_ids:
            errors.append(f"[FATAL] ルールIDが重複: {rid}")
        rule_ids.add(rid)
        for t in r.get("targets") or []:
            if t not in speaker_ids:
                errors.append(f"ルール '{rid}': 未知のスピーカー '{t}'")
        src = r.get("source") or {}
        st = src.get("type")
        if st not in ("sql", "logfile", "drop_dir"):
            errors.append(f"ルール '{rid}': source.type が不正 ({st})")
        if st == "sql":
            cid = src.get("connection_id")
            if cid and cid not in conn_ids:
                errors.append(f"ルール '{rid}': 未知の connection_id '{cid}'")
    return errors


def summary_stats(data: Dict[str, Any]) -> Dict[str, Any]:
    rules = data.get("rules") or []
    enabled = [r for r in rules if r.get("enabled", True)]
    by_type: Dict[str, int] = {"sql": 0, "logfile": 0, "drop_dir": 0, "other": 0}
    for r in enabled:
        t = (r.get("source") or {}).get("type", "other")
        by_type[t] = by_type.get(t, 0) + 1
    return {
        "speakers": len(data.get("speakers") or []),
        "db_connections": len(data.get("db_connections") or []),
        "rules_total": len(rules),
        "rules_enabled": len(enabled),
        "rules_by_type": by_type,
    }
