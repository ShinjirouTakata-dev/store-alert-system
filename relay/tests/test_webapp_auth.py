# -*- coding: utf-8 -*-
"""管理 Web UI（:8080）の保護のテスト（#22 ソース側）。

- パスワード未設定（プレースホルダ含む）→ 認証なしで開けるが強い警告ログ
- パスワード設定時 → 未認証 401 / 誤パスワード 401 / 正認証 200
- 環境変数 RELAY_WEBUI_PASSWORD が config より優先される
- secret_key は固定文字列ではなく、未設定時は起動ごとにランダム
"""
import json
import logging
from pathlib import Path

import webapp

RELAY_DIR = Path(__file__).resolve().parent.parent
EXAMPLE = RELAY_DIR / "config.example.json"


def _make_config(tmp_path, webui=None, drop_webui=False):
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    if drop_webui:
        data.pop("webui", None)
    elif webui is not None:
        data["webui"] = webui
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_no_password_allows_access_but_warns(tmp_path, caplog, monkeypatch):
    monkeypatch.delenv("RELAY_WEBUI_PASSWORD", raising=False)
    # config.example.json の webui.password は CHANGE_ME = 未設定扱い
    path = _make_config(tmp_path)
    with caplog.at_level(logging.WARNING, logger="relay.web"):
        app = webapp.create_app(path)
    client = app.test_client()
    assert client.get("/").status_code == 200
    assert any(
        "パスワードが未設定" in r.getMessage() for r in caplog.records
    )


def test_password_required_and_accepted(tmp_path, monkeypatch):
    monkeypatch.delenv("RELAY_WEBUI_PASSWORD", raising=False)
    path = _make_config(
        tmp_path,
        webui={"username": "admin", "password": "test-pass-123",
               "secret_key": "unit-test-secret"},
    )
    app = webapp.create_app(path)
    assert app.secret_key == "unit-test-secret"
    client = app.test_client()

    resp = client.get("/")
    assert resp.status_code == 401
    assert "Basic" in (resp.headers.get("WWW-Authenticate") or "")

    assert client.get("/", auth=("admin", "wrong")).status_code == 401
    assert client.get("/", auth=("admin", "test-pass-123")).status_code == 200


def test_env_password_takes_precedence(tmp_path, monkeypatch):
    monkeypatch.setenv("RELAY_WEBUI_PASSWORD", "env-pass-456")
    path = _make_config(tmp_path, drop_webui=True)
    app = webapp.create_app(path)
    client = app.test_client()
    assert client.get("/").status_code == 401
    assert client.get("/", auth=("admin", "env-pass-456")).status_code == 200


def test_secret_key_random_when_unset(tmp_path, monkeypatch):
    monkeypatch.delenv("RELAY_WEBUI_SECRET_KEY", raising=False)
    monkeypatch.delenv("RELAY_WEBUI_PASSWORD", raising=False)
    path = _make_config(tmp_path, drop_webui=True)
    app1 = webapp.create_app(path)
    app2 = webapp.create_app(path)
    assert app1.secret_key != "store-alert-relay-ce-ui-change-me-in-production"
    assert app1.secret_key and app2.secret_key
    assert app1.secret_key != app2.secret_key


def test_default_bind_is_localhost():
    import inspect

    sig = inspect.signature(webapp.run_web_server)
    assert sig.parameters["host"].default == "127.0.0.1"
    sig2 = inspect.signature(webapp.start_web_in_thread)
    assert sig2.parameters["host"].default == "127.0.0.1"
