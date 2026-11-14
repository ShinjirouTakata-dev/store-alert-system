# 店舗報知中継サーバ（汎用版）

店舗内の複数業務・複数 AXIS スピーカーに対応した汎用報知基盤です。
監視ソース（SQL Server / ログファイル / ドロップディレクトリ）と通知先スピーカーを、設定ファイル（JSON）だけで組み合わせられます。

レジ側・基幹側への改修は不要です（外部からの参照・監視のみ）。

## 主な機能

| 機能 | 内容 |
|------|------|
| 複数スピーカー | `speakers` に複数台定義。ルールごとに `targets` で通知先を指定（1対多可） |
| SQL 監視 | 接続定義を複数保持。件数ベース（生SQL）／カラム値ベース（閾値越え・変化瞬間） |
| ログ監視 | UNC/ローカルパス、ワイルドカード、正規表現マッチ、末尾追従 |
| ドロップ通知 | inbox 投入 → 報知 → success / error へ振分。専用ログは過去7日保持 |
| 優先度制御 | ルールの `priority` が大きいほど優先。同時発火時はキューで直列実行 |
| オフラインTTS | sherpa-onnx（日本語モデル想定） |
| 堅牢性 | DB切断・AXIS失敗でもプロセス継続、部分失敗許容 |

## 技術スタック

- OS: Windows 11
- Python 3.11+
- pyodbc / watchdog / requests / soundfile / sherpa-onnx

## ディレクトリ構成

```
register_led_speaker_relay/
├── main.py              # エントリポイント
├── axis_client.py       # AXIS VAPIX（複数スピーカー）
├── tts_engine.py        # sherpa-onnx TTS
├── monitors.py          # SQL / ログ / ドロップ監視
├── dispatcher.py        # 優先度キュー・報知実行
├── config.json          # 設定（サンプル付き）
├── requirements.txt
├── README.md
├── models/              # TTSモデル配置先
├── tmp_audio/           # 一時WAV
├── drop/
│   ├── inbox/           # 投入用
│   ├── success/         # 正常処理後
│   └── error/           # 失敗退避
└── logs/
    ├── relay.log
    └── drop/            # ドロップ専用ログ（7日）
```

## セットアップ

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
# ODBC Driver 18 for SQL Server をインストール
# TTSモデルを models/ に配置（任意。未配置時はダミーWAV）
python main.py -c config.json
```

## 設定の考え方

### 1. スピーカー (`speakers`)

```json
{
  "id": "cashier",
  "name": "レジ横",
  "host": "192.168.1.101",
  "port": 80,
  "username": "root",
  "password": "CHANGE_ME",
  "use_https": false,
  "digest_auth": true
}
```

### 2. DB接続 (`db_connections`)

```json
{
  "id": "register_db",
  "connection_string": "DRIVER={ODBC Driver 18 for SQL Server};SERVER=...;DATABASE=...;UID=...;PWD=...;TrustServerCertificate=yes;",
  "poll_interval_sec": 5,
  "retry_interval_sec": 30
}
```

**注意:** 生SQL実行が可能なため、設定編集は信頼できる管理者のみとしてください。

### 3. 報知ルール (`rules`) — キーID管理

共通項目:

- `id` / `name` / `priority` / `enabled`
- `targets`: 通知先スピーカーIDの配列
- `action`: LED / TTS / プロファイル
- `source.type`: `sql` | `logfile` | `drop_dir`

#### SQL — カラム値

```json
"source": {
  "type": "sql",
  "connection_id": "register_db",
  "mode": "column",
  "table": "CashDrawerStatus",
  "column": "CoinAmount",
  "operator": "<",
  "threshold": 50,
  "register_id_column": "RegisterId",
  "extra_where": "IsActive = 1",
  "detect_on_cross": true
}
```

演算子: `=`, `!=`, `<`, `<=`, `>`, `>=`
`detect_on_cross: true` のとき、条件を満たすようになった**瞬間**のみ発火します。

#### SQL — 件数（生SQL）

```json
"source": {
  "type": "sql",
  "connection_id": "register_db",
  "mode": "count",
  "sql": "SELECT COUNT(*) FROM Orders o JOIN ... WHERE ...",
  "operator": ">=",
  "threshold": 5,
  "detect_on_cross": true
}
```

TTSテンプレートでは `{count}` が使えます。

#### ログファイル

```json
"source": {
  "type": "logfile",
  "targets": [
    { "path": "C:/POS/Logs", "filename_pattern": "pos_*.log", "encoding": "cp932" },
    { "path": "\\\\fileserver\\pos\\logs", "filename_pattern": "pos_*.log", "encoding": "utf-8" }
  ],
  "regex": "(?i)(ERROR|FATAL).*(cash|payment)",
  "from_end": true
}
```

TTS変数: `{matched_line}`, `{filename}`, `{path}`, `{group1}` …

#### ドロップディレクトリ

```json
"source": {
  "type": "drop_dir",
  "filename_pattern": "EMERGENCY*"
}
```

`filename_pattern` 省略時は inbox の全ファイルが対象。
グローバル設定 `drop_dir` で inbox / success / error / ログ保持日数を指定。

TTS変数: `{filename}`, `{content}`, `{path}`

### 4. アクション例

- **LEDのみ**: `"play_audio": false` と `light` を設定
- **TTSのみ**: `light` を省略し `"play_audio": true`
- **両方**: 両方指定
- **デバイスプロファイル**: `"axis_profile": "Emergency"`（デバイス側で事前作成）



## Web設定コンソール（CE向け）

すべての設定をブラウザで確認・変更できます。知見の少ないCEでも、トップの「概要」から件数とルール一覧を把握し、各メニューでその場修正が可能です。

### 起動

```powershell
# 通常起動（監視 + Web UI）
python main.py -c config.json
# ブラウザで http://127.0.0.1:8080/ を開く

# 設定画面のみ（監視しない）
python main.py -c config.json --web-only

# Webなしで監視のみ
python main.py -c config.json --no-web
```

ポート・バインドは `config.json` の `system.web_port` / `system.web_host`、または画面の「システム」から変更できます（反映は再起動後）。

### 画面構成

| メニュー | 内容 |
|----------|------|
| 概要 | スピーカー台数・ルール件数・有効ルール一覧・処理の流れ |
| スピーカー | AXIS接続の追加・編集・削除 |
| DB接続 | SQL Server接続文字列の管理 |
| 報知ルール | 監視条件・通知先・TTS/LED の編集、有効/無効切替 |
| ドロップ | 受信/成功/エラーフォルダとログ保持日数 |
| システム | ログレベル、クールダウン、TTS、Webポート |
| 入出力 | **設定のエクスポート（ダウンロード）／インポート（他店引き継ぎ）** |

### 店舗間引き継ぎ

1. 元店舗の「入出力」→「設定ファイルをダウンロード」
2. 先店舗で同じ画面から JSON をアップロード（インポート）
3. インポート時は既存 `config.json` を `config_backups/` に自動バックアップ
4. 報知プロセスを再起動して反映

パスワードが平文で含まれるため、USB等の取り扱いに注意してください。


## 既存版からの主な変更点

1. 単一 `axis` 設定 → **`speakers` 配列**（複数台・ルール単位の targets）
2. 単一 DB → **`db_connections` + ルールの connection_id**
3. 監視を **sql / logfile / drop_dir** に整理・拡張
4. SQL に **生SQL件数監視** と汎用演算子を追加
5. ログは **正規表現・末尾追従・複数パス** に対応
6. ドロップディレクトリの **成功/失敗振分と7日ログ** を追加
7. ソースを `main.py` / `axis_client.py` / `tts_engine.py` / `monitors.py` / `dispatcher.py` に分割

## 運用メモ

- 設定変更は `config.json` 編集後、プロセス再起動で反映（推奨）
- ドロップ用ログは `logs/drop/drop_YYYYMMDD.log`。起動時に保持日数超を削除
- AXIS は MediaClip（音声）と Siren and Light（ライト/プロファイル）を使用
- NWパス（UNC）は Windows 上でアクセス可能なこと（必要なら事前にドライブ割り当て）

## トラブルシュート

| 症状 | 確認 |
|------|------|
| SQL接続失敗 | ODBCドライバ、接続文字列、FW、TrustServerCertificate |
| スピーカー無反応 | host/認証、Digest、プロファイル名、ネットワーク |
| ログが検知されない | パス権限、encoding（cp932/utf-8）、正規表現、ファイル名パターン |
| ドロップが動かない | inbox パス、ルールの filename_pattern、書き込み完了タイミング |

## ライセンス・注意

サンプル実装です。本番前に実機検証を行ってください。
AXIS VAPIX は製品・OSバージョンにより差異があります。最新の Axis Developer Documentation を参照してください。

## アプリ向け WebSocket 配信（AppHub）

Flutter アプリ（展示タブレット / 来場者スマホ）へリアルタイム報知を配信します。
同一LAN内の WebSocket で接続し、**個人フィルタ**（役割・担当レジ・優先度）で受け取る通知を絞れます。

### 設定 (`config.json`)

```json
"app_hub": {
  "enabled": true,
  "host": "0.0.0.0",
  "port": 8765,
  "path": "/ws"
}
```

ルールの `action.app` 例:

```json
"app": {
  "enabled": true,
  "title": "硬貨不足",
  "color": "#FF9500",
  "icon": "cash",
  "filters": {
    "roles": ["cashier", "manager"],
    "register_ids": []
  }
}
```

### プロトコル（JSON）

**クライアント → サーバ（接続後すぐ）**

```json
{
  "type": "subscribe",
  "client_id": "tablet-01",
  "name": "展示タブレット",
  "demo_mode": true,
  "roles": ["cashier"],
  "register_ids": ["R01"],
  "min_priority": 20
}
```

- `demo_mode: true` … フィルタを無視して全アラート受信（展示向け）
- `roles` / `register_ids` … 空なら制限なし。指定時は一致するものだけ届く
- `min_priority` … これ未満の priority は受信しない

**サーバ → クライアント（アラート）**

```json
{
  "type": "alert",
  "event_id": "a1b2c3d4",
  "rule_id": "coin_shortage",
  "rule_name": "硬貨不足",
  "priority": 20,
  "title": "硬貨不足",
  "message": "R01番レジ、硬貨が不足しています。補充してください。",
  "timestamp": 1730000000.0,
  "register_id": "R01",
  "color": "#FF9500",
  "icon": "cash",
  "context": { ... }
}
```

### 動作確認クライアント

```powershell
pip install websockets
python test_app_client.py --host 127.0.0.1 --port 8765 --demo
python test_app_client.py --roles cashier manager --min-priority 20
```

報知が発火すると、条件に合うクライアントにだけ push されます。
