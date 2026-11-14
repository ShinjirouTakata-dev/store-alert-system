# -*- coding: utf-8 -*-
"""監視モジュール: SQL / ログファイル / ドロップディレクトリ。"""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import time
from datetime import datetime, timedelta
from fnmatch import fnmatch
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import pyodbc
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

log = logging.getLogger("relay.monitor")

EventCallback = Callable[[Dict[str, Any]], None]


# ---------------------------------------------------------------------------
# 比較ヘルパ
# ---------------------------------------------------------------------------
OPS = {
    "=": lambda a, b: a == b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


def compare(op: str, left: Any, right: Any) -> bool:
    fn = OPS.get(op)
    if not fn:
        log.warning("未知の演算子: %s", op)
        return False
    try:
        return fn(left, right)
    except TypeError:
        try:
            return fn(float(left), float(right))
        except Exception:
            return False


# ---------------------------------------------------------------------------
# SQL 監視
# ---------------------------------------------------------------------------
class SQLMonitor(threading.Thread):
    """
    接続定義 + ルール単位の SQL ポーリング。
    mode=count: 生SQLの件数比較
    mode=column: テーブル/カラムの閾値越え（変化瞬間）
    """

    def __init__(
        self,
        connection: Dict[str, Any],
        rules: List[Dict[str, Any]],
        callback: EventCallback,
    ):
        super().__init__(daemon=True, name=f"SQLMon-{connection.get('id', 'db')}")
        self.conn_cfg = connection
        self.conn_id = connection.get("id", "db")
        self.rules = [r for r in rules if r.get("source", {}).get("type") == "sql"
                      and r.get("source", {}).get("connection_id") == self.conn_id
                      and r.get("enabled", True)]
        self.callback = callback
        self._stop = threading.Event()
        self._conn: Optional[pyodbc.Connection] = None
        # rule_id -> { key -> last_value }
        self._last: Dict[str, Dict[Any, Any]] = {}
        self._count_last: Dict[str, Any] = {}  # rule_id -> last count (for edge detect optional)

    def stop(self) -> None:
        self._stop.set()

    def _connect(self) -> bool:
        try:
            if self._conn:
                try:
                    self._conn.close()
                except Exception:
                    pass
            cs = self.conn_cfg.get("connection_string")
            if not cs:
                log.error("[%s] connection_string が未設定", self.conn_id)
                return False
            self._conn = pyodbc.connect(cs, timeout=10)
            self._conn.autocommit = True
            log.info("[%s] SQL Server 接続成功", self.conn_id)
            return True
        except Exception as e:
            log.error("[%s] SQL接続失敗: %s", self.conn_id, e)
            self._conn = None
            return False

    def _query(self, sql: str) -> List[Tuple]:
        if not self._conn and not self._connect():
            return []
        try:
            cur = self._conn.cursor()
            cur.execute(sql)
            rows = cur.fetchall()
            return [tuple(r) for r in rows]
        except pyodbc.Error as e:
            log.error("[%s] クエリ失敗: %s | SQL=%s", self.conn_id, e, sql[:120])
            self._conn = None
            return []

    def _check_count_rule(self, rule: Dict[str, Any]) -> None:
        src = rule["source"]
        sql = src.get("sql")
        if not sql:
            log.warning("rule %s: count mode だが sql 未設定", rule.get("id"))
            return
        rows = self._query(sql)
        if not rows:
            count = 0
        else:
            # 1列目を件数とみなす
            try:
                count = int(rows[0][0])
            except Exception:
                count = len(rows)
        op = src.get("operator", ">=")
        thr = src.get("threshold", 0)
        rid = rule["id"]
        prev = self._count_last.get(rid)
        self._count_last[rid] = count

        # detect_on_cross=true なら「条件を満たすようになった瞬間」のみ
        detect_cross = src.get("detect_on_cross", True)
        now_ok = compare(op, count, thr)
        if detect_cross:
            prev_ok = compare(op, prev, thr) if prev is not None else False
            if not (now_ok and not prev_ok):
                return
        else:
            if not now_ok:
                return
            if prev is not None and prev == count:
                return  # 同じ件数の連続発火を抑制

        ctx = {
            "rule": rule,
            "count": count,
            "threshold": thr,
            "operator": op,
            "source_type": "sql",
        }
        log.info("[%s] COUNT発火 rule=%s count=%s %s %s", self.conn_id, rid, count, op, thr)
        self.callback(ctx)

    def _check_column_rule(self, rule: Dict[str, Any]) -> None:
        src = rule["source"]
        table = src.get("table")
        column = src.get("column")
        if not table or not column:
            log.warning("rule %s: column mode だが table/column 未設定", rule.get("id"))
            return
        op = src.get("operator", "<")
        thr = src.get("threshold")
        reg_col = src.get("register_id_column", "RegisterId")
        extra = src.get("extra_where", "1=1")
        detect_cross = src.get("detect_on_cross", True)

        sql = f"SELECT [{reg_col}], [{column}] FROM [{table}] WHERE {extra}"
        rows = self._query(sql)
        rid = rule["id"]
        if rid not in self._last:
            self._last[rid] = {}

        for key, value in rows:
            prev = self._last[rid].get(key)
            self._last[rid][key] = value
            if prev is None:
                continue  # 初回は発火しない
            now_ok = compare(op, value, thr)
            if detect_cross:
                prev_ok = compare(op, prev, thr)
                if not (now_ok and not prev_ok):
                    continue
            else:
                if not now_ok or value == prev:
                    continue
            ctx = {
                "rule": rule,
                "register_id": key,
                "value": value,
                "threshold": thr,
                "operator": op,
                "source_type": "sql",
            }
            log.info("[%s] COLUMN発火 rule=%s key=%s value=%s", self.conn_id, rid, key, value)
            self.callback(ctx)

    def run(self) -> None:
        if not self.rules:
            log.info("[%s] 担当ルールなし。スレッド終了", self.conn_id)
            return
        default_interval = float(self.conn_cfg.get("poll_interval_sec", 5))
        retry = float(self.conn_cfg.get("retry_interval_sec", 30))
        log.info("[%s] SQLMonitor開始 rules=%d interval=%.1f", self.conn_id, len(self.rules), default_interval)
        while not self._stop.is_set():
            try:
                if not self._conn and not self._connect():
                    self._stop.wait(retry)
                    continue
                min_wait = default_interval
                for rule in self.rules:
                    src = rule.get("source", {})
                    mode = src.get("mode", "column")
                    try:
                        if mode == "count":
                            self._check_count_rule(rule)
                        else:
                            self._check_column_rule(rule)
                    except Exception as e:
                        log.exception("[%s] rule %s チェック失敗: %s", self.conn_id, rule.get("id"), e)
                    iv = float(src.get("poll_interval_sec", default_interval))
                    min_wait = min(min_wait, iv)
                self._stop.wait(max(1.0, min_wait))
            except Exception as e:
                log.exception("[%s] ループエラー: %s", self.conn_id, e)
                self._stop.wait(retry)
        if self._conn:
            try:
                self._conn.close()
            except Exception:
                pass
        log.info("[%s] SQLMonitor終了", self.conn_id)


# ---------------------------------------------------------------------------
# ログファイル末尾追従
# ---------------------------------------------------------------------------
class LogTailer(threading.Thread):
    """1ファイルを末尾から追従し、正規表現マッチで発火。"""

    def __init__(
        self,
        path: Path,
        regex: re.Pattern,
        encoding: str,
        rule: Dict[str, Any],
        callback: EventCallback,
        from_end: bool = True,
    ):
        super().__init__(daemon=True, name=f"LogTail-{path.name[:20]}")
        self.path = path
        self.regex = regex
        self.encoding = encoding
        self.rule = rule
        self.callback = callback
        self.from_end = from_end
        self._stop = threading.Event()
        self._pos = 0
        self._inode = None

    def stop(self) -> None:
        self._stop.set()

    def _open_at_end(self) -> None:
        try:
            st = self.path.stat()
            self._inode = (st.st_dev, st.st_ino)
            self._pos = st.st_size if self.from_end else 0
        except FileNotFoundError:
            self._pos = 0
            self._inode = None

    def _rotated(self) -> bool:
        try:
            st = self.path.stat()
            inode = (st.st_dev, st.st_ino)
            if self._inode and inode != self._inode:
                return True
            if st.st_size < self._pos:
                return True
            return False
        except FileNotFoundError:
            return True

    def run(self) -> None:
        self._open_at_end()
        log.info("LogTail開始: %s rule=%s", self.path, self.rule.get("id"))
        while not self._stop.is_set():
            try:
                if not self.path.exists():
                    self._stop.wait(1.0)
                    continue
                if self._rotated():
                    log.info("ログローテーション検知: %s", self.path)
                    self._open_at_end()
                with open(self.path, "r", encoding=self.encoding, errors="replace") as f:
                    f.seek(self._pos)
                    while not self._stop.is_set():
                        line = f.readline()
                        if not line:
                            self._pos = f.tell()
                            break
                        self._pos = f.tell()
                        m = self.regex.search(line)
                        if m:
                            groups = {f"group{i}": g for i, g in enumerate(m.groups(), start=1)}
                            ctx = {
                                "rule": self.rule,
                                "matched_line": line.strip()[:500],
                                "path": str(self.path),
                                "filename": self.path.name,
                                "source_type": "logfile",
                                **groups,
                            }
                            log.info("ログマッチ rule=%s file=%s", self.rule.get("id"), self.path.name)
                            self.callback(ctx)
                self._stop.wait(0.5)
            except Exception as e:
                log.exception("LogTailエラー %s: %s", self.path, e)
                self._stop.wait(2.0)
        log.info("LogTail終了: %s", self.path)


class LogFileMonitor:
    """
    ルールの logfile ソースを解釈し、対象パス×ファイルに Tailer を立てる。
    ディレクトリを監視して新規ファイルにも追随する。
    """

    def __init__(self, rules: List[Dict[str, Any]], callback: EventCallback):
        self.rules = [r for r in rules if r.get("source", {}).get("type") == "logfile" and r.get("enabled", True)]
        self.callback = callback
        self._tailers: Dict[str, LogTailer] = {}
        self._lock = threading.Lock()
        self._observers: List[Observer] = []
        self._stop = False

    def _start_tailer(self, path: Path, rule: Dict[str, Any], encoding: str, regex: re.Pattern, from_end: bool) -> None:
        key = f"{rule['id']}:{path}"
        with self._lock:
            if key in self._tailers:
                return
            t = LogTailer(path, regex, encoding, rule, self.callback, from_end=from_end)
            self._tailers[key] = t
            t.start()

    def _scan_dir(self, directory: Path, pattern: str, rule: Dict[str, Any], encoding: str, regex: re.Pattern, from_end: bool) -> None:
        if not directory.exists():
            log.warning("ログ監視ディレクトリが存在しません: %s", directory)
            return
        for p in directory.iterdir():
            if p.is_file() and fnmatch(p.name, pattern):
                self._start_tailer(p, rule, encoding, regex, from_end)

    def start(self) -> None:
        for rule in self.rules:
            src = rule["source"]
            try:
                regex = re.compile(src.get("regex", ".*"))
            except re.error as e:
                log.error("rule %s 正規表現エラー: %s", rule.get("id"), e)
                continue
            from_end = bool(src.get("from_end", True))
            for tgt in src.get("targets", []):
                directory = Path(tgt.get("path", "."))
                pattern = tgt.get("filename_pattern", "*.log")
                encoding = tgt.get("encoding", "utf-8")
                self._scan_dir(directory, pattern, rule, encoding, regex, from_end)

                # 新規ファイル検知用
                class _Handler(FileSystemEventHandler):
                    def __init__(self, outer, d, pat, rl, enc, rx, fe):
                        self.outer = outer
                        self.d = d
                        self.pat = pat
                        self.rl = rl
                        self.enc = enc
                        self.rx = rx
                        self.fe = fe

                    def on_created(self, event):
                        if event.is_directory:
                            return
                        p = Path(event.src_path)
                        if fnmatch(p.name, self.pat):
                            # 作成直後は from_end=False で先頭から読んでもよいが、追記前提なら True
                            self.outer._start_tailer(p, self.rl, self.enc, self.rx, from_end=False)

                if directory.exists() or True:
                    try:
                        directory.mkdir(parents=True, exist_ok=True)
                    except Exception:
                        pass
                    obs = Observer()
                    handler = _Handler(self, directory, pattern, rule, encoding, regex, from_end)
                    try:
                        obs.schedule(handler, str(directory), recursive=False)
                        obs.start()
                        self._observers.append(obs)
                        log.info("ログディレクトリ監視: %s pattern=%s rule=%s", directory, pattern, rule.get("id"))
                    except Exception as e:
                        log.error("ログディレクトリ監視開始失敗 %s: %s", directory, e)

    def stop(self) -> None:
        self._stop = True
        with self._lock:
            for t in self._tailers.values():
                t.stop()
            for t in self._tailers.values():
                t.join(timeout=3)
            self._tailers.clear()
        for obs in self._observers:
            obs.stop()
        for obs in self._observers:
            obs.join(timeout=3)
        self._observers.clear()


# ---------------------------------------------------------------------------
# ドロップディレクトリ
# ---------------------------------------------------------------------------
class DropDirHandler(FileSystemEventHandler):
    def __init__(self, monitor: "DropDirMonitor"):
        super().__init__()
        self.monitor = monitor

    def on_created(self, event):
        if not event.is_directory:
            # 書き込み完了待ち
            time.sleep(0.3)
            self.monitor.process_file(Path(event.src_path))


class DropDirMonitor:
    """
    inbox に投入されたファイルをルールにマッチさせて報知し、
    成功/失敗ディレクトリへ振り分ける。専用ログは retention_days 日保持。
    """

    def __init__(
        self,
        drop_cfg: Dict[str, Any],
        rules: List[Dict[str, Any]],
        callback: EventCallback,
    ):
        self.cfg = drop_cfg
        self.inbox = Path(drop_cfg.get("inbox", "./drop/inbox"))
        self.success = Path(drop_cfg.get("success", "./drop/success"))
        self.error = Path(drop_cfg.get("error", "./drop/error"))
        self.log_dir = Path(drop_cfg.get("log_dir", "./logs/drop"))
        self.retention = int(drop_cfg.get("log_retention_days", 7))
        self.encoding = drop_cfg.get("encoding", "utf-8")
        self.use_content = bool(drop_cfg.get("use_file_content_as_tts", True))
        self.rules = [r for r in rules if r.get("source", {}).get("type") == "drop_dir" and r.get("enabled", True)]
        self.callback = callback
        self.observer = Observer()
        self._started = False
        for d in (self.inbox, self.success, self.error, self.log_dir):
            d.mkdir(parents=True, exist_ok=True)

    def _drop_log(self, msg: str) -> None:
        day = datetime.now().strftime("%Y%m%d")
        path = self.log_dir / f"drop_{day}.log"
        line = f"{datetime.now().isoformat(timespec='seconds')} {msg}\n"
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
        except Exception as e:
            log.error("dropログ書き込み失敗: %s", e)

    def _purge_old_logs(self) -> None:
        cutoff = datetime.now() - timedelta(days=self.retention)
        for p in self.log_dir.glob("drop_*.log"):
            try:
                # ファイル名 drop_YYYYMMDD.log
                date_str = p.stem.replace("drop_", "")
                dt = datetime.strptime(date_str, "%Y%m%d")
                if dt < cutoff:
                    p.unlink(missing_ok=True)
                    log.info("古いdropログ削除: %s", p.name)
            except Exception:
                pass

    def _match_rules(self, filename: str) -> List[Dict[str, Any]]:
        matched = []
        for rule in self.rules:
            src = rule.get("source", {})
            pat = src.get("filename_pattern")
            if pat and not fnmatch(filename, pat):
                continue
            excluded = any(
                fnmatch(filename, xpat)
                for xpat in (src.get("exclude_filename_patterns") or [])
            )
            if excluded:
                continue
            matched.append(rule)
        return matched

    def process_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            return
        # 一時ファイル等を除外
        if path.name.startswith(".") or path.name.endswith(".tmp"):
            return
        filename = path.name
        content = ""
        if self.use_content:
            try:
                content = path.read_text(encoding=self.encoding, errors="replace")[:1000]
            except Exception:
                content = ""
        rules = self._match_rules(filename)
        if not rules:
            self._drop_log(f"NO_RULE file={filename}")
            # ルールなしはエラー退避
            dest = self.error / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{filename}"
            try:
                shutil.move(str(path), str(dest))
            except Exception as e:
                log.error("ファイル移動失敗: %s", e)
            return

        ok_all = True
        for rule in rules:
            ctx = {
                "rule": rule,
                "filename": filename,
                "path": str(path),
                "content": content.strip()[:300],
                "source_type": "drop_dir",
            }
            try:
                self.callback(ctx)
                self._drop_log(f"OK rule={rule.get('id')} file={filename}")
            except Exception as e:
                ok_all = False
                self._drop_log(f"ERROR rule={rule.get('id')} file={filename} err={e}")
                log.exception("drop報知失敗: %s", e)

        dest_dir = self.success if ok_all else self.error
        dest = dest_dir / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{filename}"
        try:
            if path.exists():
                shutil.move(str(path), str(dest))
        except Exception as e:
            log.error("処理後ファイル移動失敗: %s", e)

    def start(self) -> None:
        self._purge_old_logs()
        # 起動時に inbox 残件を処理
        for p in sorted(self.inbox.iterdir()):
            if p.is_file():
                self.process_file(p)
        handler = DropDirHandler(self)
        self.observer.schedule(handler, str(self.inbox), recursive=False)
        self.observer.start()
        self._started = True
        log.info("DropDirMonitor開始 inbox=%s rules=%d", self.inbox, len(self.rules))

    def stop(self) -> None:
        if self._started:
            self.observer.stop()
            self.observer.join(timeout=5)
            log.info("DropDirMonitor終了")
