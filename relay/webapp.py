# -*- coding: utf-8 -*-
"""設定管理 Web UI（CE向け）。Flask。"""

from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from flask import (
    Flask,
    Response,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from werkzeug.utils import secure_filename

from config_store import ConfigStore, summary_stats, validate_config_dict

log = logging.getLogger("relay.web")

_store: Optional[ConfigStore] = None
_app: Optional[Flask] = None

# config.example.json のプレースホルダは「未設定」として扱う
_PASSWORD_PLACEHOLDERS = {"", "CHANGE_ME"}


def _webui_settings(raw: Dict[str, Any]) -> Tuple[str, Optional[str], str]:
    """管理 Web UI の (ユーザー名, パスワード or None, secret_key) を決める。

    優先順位: 環境変数 > config の webui セクション。
    パスワード未設定（空 / CHANGE_ME プレースホルダ含む）の場合は None を
    返し、呼び出し側で強い警告を出す（認証なしで起動してしまうため）。
    secret_key 未設定時は起動ごとにランダム生成する（固定文字列は使わない）。
    """
    webui = raw.get("webui") or {}
    username = str(webui.get("username") or "admin")
    password = os.environ.get("RELAY_WEBUI_PASSWORD") or str(
        webui.get("password") or ""
    )
    if password in _PASSWORD_PLACEHOLDERS:
        password = None
    secret = os.environ.get("RELAY_WEBUI_SECRET_KEY") or str(
        webui.get("secret_key") or ""
    )
    if not secret:
        secret = secrets.token_hex(32)
        log.warning(
            "Web UI の secret_key が未設定のため起動ごとにランダム生成します"
            "（セッションは再起動で無効化されます）。"
            "固定する場合は config の webui.secret_key か環境変数 "
            "RELAY_WEBUI_SECRET_KEY を設定してください。"
        )
    return username, password, secret


def create_app(config_path: str | Path) -> Flask:
    global _store, _app
    base = Path(__file__).resolve().parent
    app = Flask(
        __name__,
        template_folder=str(base / "templates"),
        static_folder=str(base / "static"),
    )
    _store = ConfigStore(config_path)
    _app = app

    username, password, secret = _webui_settings(_store.raw())
    app.secret_key = secret

    if password is not None:

        @app.before_request
        def _require_basic_auth():
            auth = request.authorization
            if (
                auth is None
                or not hmac.compare_digest(auth.username or "", username)
                or not hmac.compare_digest(auth.password or "", password)
            ):
                return Response(
                    "管理 Web UI には認証が必要です",
                    status=401,
                    headers={"WWW-Authenticate": 'Basic realm="Store Alert Relay"'},
                )
            return None

        log.info("管理 Web UI: パスワード認証を有効化しました (user=%s)", username)
    else:
        log.warning(
            "【警告】管理 Web UI のパスワードが未設定のため、認証なしで起動します。"
            "config の webui.password（プレースホルダ CHANGE_ME 以外）か "
            "環境変数 RELAY_WEBUI_PASSWORD を必ず設定してください。"
            "この状態で 127.0.0.1 以外へバインドすると LAN 内の誰でも"
            "設定（認証情報含む）を編集できます。"
        )

    @app.context_processor
    def inject_now():
        return {"now": datetime.now}

    # ---- Dashboard ----
    @app.route("/")
    def dashboard():
        data = _store.raw()
        return render_template(
            "dashboard.html",
            stats=summary_stats(data),
            rules=sorted(data.get("rules") or [], key=lambda r: -int(r.get("priority") or 0)),
            speakers=data.get("speakers") or [],
        )

    # ---- Speakers ----
    @app.route("/speakers")
    def speakers():
        return render_template("speakers.html", speakers=_store.list_speakers())

    @app.route("/speakers/new", methods=["GET", "POST"])
    def speaker_new():
        if request.method == "POST":
            sp = _parse_speaker(request.form)
            if not sp.get("id"):
                flash("IDは必須です", "err")
                return render_template("speaker_form.html", speaker=None)
            existing = {s["id"] for s in _store.list_speakers()}
            if sp["id"] in existing:
                flash(f"ID「{sp['id']}」は既に存在します", "err")
                return render_template("speaker_form.html", speaker=sp)
            _store.upsert_speaker(sp)
            flash(f"スピーカー「{sp['id']}」を追加しました", "ok")
            return redirect(url_for("speakers"))
        return render_template("speaker_form.html", speaker=None)

    @app.route("/speakers/<speaker_id>/edit", methods=["GET", "POST"])
    def speaker_edit(speaker_id: str):
        cur = next((s for s in _store.list_speakers() if s.get("id") == speaker_id), None)
        if not cur:
            flash("スピーカーが見つかりません", "err")
            return redirect(url_for("speakers"))
        if request.method == "POST":
            sp = _parse_speaker(request.form)
            sp["id"] = speaker_id
            _store.upsert_speaker(sp)
            flash(f"スピーカー「{speaker_id}」を更新しました", "ok")
            return redirect(url_for("speakers"))
        return render_template("speaker_form.html", speaker=cur)

    @app.route("/speakers/<speaker_id>/delete", methods=["POST"])
    def speaker_delete(speaker_id: str):
        if _store.delete_speaker(speaker_id):
            flash(f"スピーカー「{speaker_id}」を削除しました", "ok")
        else:
            flash("削除できませんでした", "err")
        return redirect(url_for("speakers"))

    # ---- DB ----
    @app.route("/db")
    def db_list():
        return render_template("db_list.html", connections=_store.list_db_connections())

    @app.route("/db/new", methods=["GET", "POST"])
    def db_new():
        if request.method == "POST":
            conn = _parse_db(request.form)
            if not conn.get("id"):
                flash("IDは必須です", "err")
                return render_template("db_form.html", conn=None)
            _store.upsert_db(conn)
            flash(f"DB接続「{conn['id']}」を追加しました", "ok")
            return redirect(url_for("db_list"))
        return render_template("db_form.html", conn=None)

    @app.route("/db/<conn_id>/edit", methods=["GET", "POST"])
    def db_edit(conn_id: str):
        cur = next((c for c in _store.list_db_connections() if c.get("id") == conn_id), None)
        if not cur:
            flash("接続が見つかりません", "err")
            return redirect(url_for("db_list"))
        if request.method == "POST":
            conn = _parse_db(request.form)
            conn["id"] = conn_id
            _store.upsert_db(conn)
            flash(f"DB接続「{conn_id}」を更新しました", "ok")
            return redirect(url_for("db_list"))
        return render_template("db_form.html", conn=cur)

    @app.route("/db/<conn_id>/delete", methods=["POST"])
    def db_delete(conn_id: str):
        if _store.delete_db(conn_id):
            flash(f"DB接続「{conn_id}」を削除しました", "ok")
        else:
            flash("削除できませんでした", "err")
        return redirect(url_for("db_list"))

    # ---- Rules ----
    @app.route("/rules")
    def rules():
        items = sorted(_store.list_rules(), key=lambda r: -int(r.get("priority") or 0))
        return render_template("rules.html", rules=items)

    @app.route("/rules/new", methods=["GET", "POST"])
    def rule_new():
        if request.method == "POST":
            rule = _parse_rule(request.form)
            if not rule.get("id"):
                flash("ルールIDは必須です", "err")
                return _rule_form(None)
            if _store.get_rule(rule["id"]):
                flash("同じIDのルールが既にあります", "err")
                return _rule_form(rule)
            _store.upsert_rule(rule)
            flash(f"ルール「{rule['id']}」を追加しました", "ok")
            return redirect(url_for("rules"))
        return _rule_form(None)

    @app.route("/rules/<rule_id>/edit", methods=["GET", "POST"])
    def rule_edit(rule_id: str):
        cur = _store.get_rule(rule_id)
        if not cur:
            flash("ルールが見つかりません", "err")
            return redirect(url_for("rules"))
        if request.method == "POST":
            rule = _parse_rule(request.form)
            rule["id"] = rule_id
            _store.upsert_rule(rule)
            flash(f"ルール「{rule_id}」を更新しました", "ok")
            return redirect(url_for("rules"))
        return _rule_form(cur)

    @app.route("/rules/<rule_id>/toggle", methods=["POST"])
    def rule_toggle(rule_id: str):
        cur = _store.get_rule(rule_id)
        if not cur:
            flash("ルールが見つかりません", "err")
        else:
            new_val = not cur.get("enabled", True)
            _store.set_rule_enabled(rule_id, new_val)
            flash(f"ルール「{rule_id}」を{'有効' if new_val else '無効'}にしました", "ok")
        return redirect(url_for("rules"))

    @app.route("/rules/<rule_id>/delete", methods=["POST"])
    def rule_delete(rule_id: str):
        if _store.delete_rule(rule_id):
            flash(f"ルール「{rule_id}」を削除しました", "ok")
        else:
            flash("削除できませんでした", "err")
        return redirect(url_for("rules"))

    def _rule_form(rule):
        return render_template(
            "rule_form.html",
            rule=rule,
            speakers=_store.list_speakers(),
            connections=_store.list_db_connections(),
        )

    # ---- Drop / System ----
    @app.route("/drop", methods=["GET", "POST"])
    def drop_settings():
        if request.method == "POST":
            drop = {
                "inbox": request.form.get("inbox", "").strip(),
                "success": request.form.get("success", "").strip(),
                "error": request.form.get("error", "").strip(),
                "log_dir": request.form.get("log_dir", "").strip(),
                "log_retention_days": int(request.form.get("log_retention_days") or 7),
                "encoding": request.form.get("encoding") or "utf-8",
                "use_file_content_as_tts": "use_file_content_as_tts" in request.form,
            }
            _store.set_section("drop_dir", drop)
            flash("ドロップ設定を保存しました", "ok")
            return redirect(url_for("drop_settings"))
        drop = _store.get_section("drop_dir") or {}
        drop.setdefault("inbox", "./drop/inbox")
        drop.setdefault("success", "./drop/success")
        drop.setdefault("error", "./drop/error")
        drop.setdefault("log_dir", "./logs/drop")
        drop.setdefault("log_retention_days", 7)
        drop.setdefault("encoding", "utf-8")
        drop.setdefault("use_file_content_as_tts", True)
        return render_template("drop.html", drop=drop)

    @app.route("/system", methods=["GET", "POST"])
    def system_settings():
        if request.method == "POST":
            system = {
                "log_level": request.form.get("log_level") or "INFO",
                "log_file": request.form.get("log_file") or "./logs/relay.log",
                "max_queue_size": int(request.form.get("max_queue_size") or 50),
                "cooldown_sec": float(request.form.get("cooldown_sec") or 3),
                "web_port": int(request.form.get("web_port") or 8080),
                "web_host": request.form.get("web_host") or "127.0.0.1",
                "config_reload_on_sighup": True,
            }
            tts = _store.get_section("tts") or {}
            tts.update(
                {
                    "model_type": request.form.get("tts_model_type") or tts.get("model_type", "kokoro"),
                    "model_dir": request.form.get("tts_model_dir") or tts.get("model_dir", ""),
                    "speaker_id": int(request.form.get("tts_speaker_id") or 0),
                    "speed": float(request.form.get("tts_speed") or 1.0),
                    "temp_dir": request.form.get("tts_temp_dir") or "./tmp_audio",
                    "num_threads": int(request.form.get("tts_num_threads") or 2),
                }
            )
            data = _store.raw()
            data["system"] = system
            data["tts"] = tts
            _store.save(data)
            flash("システム設定を保存しました（Webポート変更は再起動後に有効）", "ok")
            return redirect(url_for("system_settings"))
        system = _store.get_section("system") or {}
        system.setdefault("log_level", "INFO")
        system.setdefault("log_file", "./logs/relay.log")
        system.setdefault("cooldown_sec", 3)
        system.setdefault("max_queue_size", 50)
        system.setdefault("web_port", 8080)
        system.setdefault("web_host", "127.0.0.1")
        tts = _store.get_section("tts") or {}
        tts.setdefault("model_type", "kokoro")
        tts.setdefault("model_dir", "./models/kokoro-multi-lang-v1_0")
        tts.setdefault("speaker_id", 37)
        tts.setdefault("speed", 1.0)
        tts.setdefault("temp_dir", "./tmp_audio")
        tts.setdefault("num_threads", 2)
        return render_template("system.html", system=system, tts=tts)

    # ---- Import / Export ----
    @app.route("/io")
    def import_export():
        return render_template(
            "import_export.html",
            stats=summary_stats(_store.raw()),
        )

    @app.route("/export")
    def export_config():
        path = _store.path
        if not path.exists():
            flash("設定ファイルがありません", "err")
            return redirect(url_for("import_export"))
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return send_file(
            path,
            as_attachment=True,
            download_name=f"store_alert_config_{stamp}.json",
            mimetype="application/json",
        )

    @app.route("/import", methods=["POST"])
    def import_config():
        f = request.files.get("file")
        if not f or not f.filename:
            flash("ファイルを選択してください", "err")
            return redirect(url_for("import_export"))
        try:
            raw = f.read().decode("utf-8")
            data = json.loads(raw)
        except Exception as e:
            flash(f"JSONの読み込みに失敗しました: {e}", "err")
            return redirect(url_for("import_export"))
        errs = _store.replace_from_dict(data, backup=True)
        fatal = [e for e in errs if e.startswith("[FATAL]")]
        if fatal:
            flash("インポート拒否: " + " / ".join(fatal), "err")
            return redirect(url_for("import_export"))
        if errs:
            flash("インポート完了（警告あり）: " + " / ".join(errs[:5]), "warn")
        else:
            flash("インポートが完了しました。報知サービスを再起動すると反映されます。", "ok")
        return redirect(url_for("import_export"))

    return app


def _parse_speaker(form) -> Dict[str, Any]:
    return {
        "id": (form.get("id") or "").strip(),
        "name": (form.get("name") or "").strip(),
        "host": (form.get("host") or "").strip(),
        "port": int(form.get("port") or 80),
        "username": (form.get("username") or "").strip(),
        "password": form.get("password") or "",
        "use_https": "use_https" in form,
        "digest_auth": "digest_auth" in form,
        "timeout_sec": int(form.get("timeout_sec") or 10),
    }


def _parse_db(form) -> Dict[str, Any]:
    return {
        "id": (form.get("id") or "").strip(),
        "name": (form.get("name") or "").strip(),
        "connection_string": (form.get("connection_string") or "").strip(),
        "poll_interval_sec": int(form.get("poll_interval_sec") or 5),
        "retry_interval_sec": int(form.get("retry_interval_sec") or 30),
    }


def _parse_rule(form) -> Dict[str, Any]:
    targets = form.getlist("targets")
    source_type = form.get("source_type") or "sql"
    source: Dict[str, Any] = {"type": source_type}

    if source_type == "sql":
        mode = form.get("sql_mode") or "column"
        source["connection_id"] = form.get("connection_id") or ""
        source["mode"] = mode
        source["operator"] = form.get("operator") or "<"
        try:
            source["threshold"] = float(form.get("threshold") or 0)
        except ValueError:
            source["threshold"] = 0
        source["detect_on_cross"] = "detect_on_cross" in form
        if mode == "count":
            source["sql"] = form.get("sql") or ""
        else:
            source["table"] = form.get("table") or ""
            source["column"] = form.get("column") or ""
            source["register_id_column"] = form.get("register_id_column") or "RegisterId"
            source["extra_where"] = form.get("extra_where") or "1=1"
    elif source_type == "logfile":
        source["regex"] = form.get("regex") or ""
        source["from_end"] = True
        targets_log = []
        for i in (1, 2):
            path = (form.get(f"log_path_{i}") or "").strip()
            if path:
                targets_log.append(
                    {
                        "path": path,
                        "filename_pattern": form.get(f"log_pattern_{i}") or "*.log",
                        "encoding": form.get(f"log_enc_{i}") or "utf-8",
                    }
                )
        source["targets"] = targets_log
    else:  # drop_dir
        pat = (form.get("drop_filename_pattern") or "").strip()
        if pat:
            source["filename_pattern"] = pat

    profile = (form.get("axis_profile") or "").strip()
    action = {
        "play_audio": "play_audio" in form,
        "tts_template": form.get("tts_template") or "",
        "axis_profile": profile if profile else None,
        "light": {
            "color": form.get("light_color") or "red",
            "pattern": form.get("light_pattern") or "Blink",
            "intensity": int(form.get("light_intensity") or 5),
            "speed": int(form.get("light_speed") or 2),
            "duration_repetitions": int(form.get("light_reps") or 8),
        },
    }

    return {
        "id": (form.get("id") or "").strip(),
        "name": (form.get("name") or "").strip(),
        "priority": int(form.get("priority") or 0),
        "enabled": "enabled" in form,
        "source": source,
        "targets": targets,
        "action": action,
    }


def run_web_server(config_path: str | Path, host: str = "127.0.0.1", port: int = 8080) -> None:
    app = create_app(config_path)
    log.info("設定Web UI 起動: http://%s:%s/", host if host != "0.0.0.0" else "本機", port)
    app.run(host=host, port=port, threaded=True, use_reloader=False)


def start_web_in_thread(config_path: str | Path, host: str = "127.0.0.1", port: int = 8080) -> threading.Thread:
    t = threading.Thread(
        target=run_web_server,
        args=(config_path, host, port),
        name="WebUI",
        daemon=True,
    )
    t.start()
    return t
