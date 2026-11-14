# -*- coding: utf-8 -*-
"""テスト共通基盤。

- 中継本体（relay/ 直下のモジュール）を import できるよう sys.path を通す
- Windows 用 venv や実 DB / 実機に依存しないよう、未導入モジュール
  （pyodbc / watchdog / requests / soundfile）は最小スタブで差し替える
"""
import sys
import types
from pathlib import Path

RELAY_DIR = Path(__file__).resolve().parent.parent
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


def _ensure(name, builder):
    try:
        __import__(name)
        return
    except ImportError:
        pass
    mod = builder()
    sys.modules[name] = mod


def _pyodbc_stub():
    m = types.ModuleType("pyodbc")

    class Error(Exception):
        pass

    m.Error = Error
    m.Connection = object
    m.Cursor = object

    def _connect(*a, **k):
        raise RuntimeError("pyodbc stub: 実 DB には接続しません")

    m.connect = _connect
    return m


def _watchdog_stub():
    pkg = types.ModuleType("watchdog")
    events = types.ModuleType("watchdog.events")
    observers = types.ModuleType("watchdog.observers")

    class FileSystemEventHandler:
        pass

    class _Event:
        is_directory = False
        src_path = ""

    class Observer:
        def schedule(self, *a, **k):
            pass

        def start(self):
            pass

        def stop(self):
            pass

        def join(self, timeout=None):
            pass

    events.FileSystemEventHandler = FileSystemEventHandler
    events.FileSystemEvent = _Event
    observers.Observer = Observer
    pkg.events = events
    pkg.observers = observers
    sys.modules["watchdog.events"] = events
    sys.modules["watchdog.observers"] = observers
    return pkg


def _requests_stub():
    m = types.ModuleType("requests")
    auth = types.ModuleType("requests.auth")

    class RequestException(Exception):
        pass

    class HTTPDigestAuth:
        def __init__(self, *a, **k):
            pass

    class _Resp:
        status_code = 200
        text = "OK"

    class Session:
        def __init__(self):
            self.auth = None
            self.headers = {}

        def request(self, method, url, **kwargs):
            return _Resp()

    m.RequestException = RequestException
    m.Session = Session
    auth.HTTPDigestAuth = HTTPDigestAuth
    m.auth = auth
    sys.modules["requests.auth"] = auth
    return m


def _soundfile_stub():
    m = types.ModuleType("soundfile")
    m.write = lambda *a, **k: None
    m.read = lambda *a, **k: ([], 24000)
    return m


_ensure("pyodbc", _pyodbc_stub)
_ensure("watchdog", _watchdog_stub)
_ensure("requests", _requests_stub)
_ensure("soundfile", _soundfile_stub)
