# 店舗報知システム（store-alert-system）

Axisカメラ（M-3085v）・AXIS D4200-VE Network Strobe Speaker・Xiaomi Smart Band 11 を使う店舗報知システムと、その追加オプション（BLEビーコンによる動線ダッシュボード）のモノレポ。

## 3ブロック構成

| # | ブロック | フォルダ | 役割 |
|---|---|---|---|
| ① | 判定・中継 `register_led_speaker_relay`（Python） | `relay/` | SQL/ログ/ドロップ/カメラ/BLEのイベントを判定し、スピーカー報知とアプリ配信を行う |
| ② | スマホ中継 `store_alert_app`（Flutter） | `app/` | 中継のAppHub（WebSocket :8765）に接続し、スマホ通知→Band 11へミラーする |
| ③-a | BLE受信アプリ `beacon_receiver_app`（Flutter） | `beacon_receiver/` | ゾーンごとに固定し、MM-BLEBC8NのiBeaconをスキャンして③-bへ送る |
| ③-b | BLEブリッジ `ble_receiver.py`（Python） | `relay/ble_receiver.py` | 受信バッチをSQLiteに保存し、ゾーン判定と現在位置APIを提供する |

通知の役割は①②（スピーカー＋Band）が担い、③は位置情報の履歴とMAP描画専用（カード側へ通知は送れない）。

## セットアップ概要

- ①: `relay/` で `config.example.json` を `config.json` にコピーして実値を設定し、`python main.py`。カメラ受信は `camera_receiver.py`（別途、docs/CAMERA_SETUP.md）、BLE受信は `ble_receiver.py`（要 `BLE_BRIDGE_TOKEN`、既定 :8091）。
- ②: `app/` で `flutter pub get` → `flutter build apk --release`（手順は docs/BUILD_APK.md）。
- ③-a: `beacon_receiver/` で `flutter pub get`。設定画面でゾーンID・ブリッジURL・トークン・対象UUIDを設定する。
- TTSは VOICEVOX エンジン（ローカルHTTP :50021）＋ VOICEVOX Nemo を使用し、冒頭に必ず「VOICEVOX Nemoです。」と読み上げる固定ルール（`relay/tts_engine.py`）。

## 版管理ルール

- このリポジトリは **Private** 前提。実値の `config.json`・パスワード・トークンは絶対にコミットしない（`.gitignore` 済み。設定は `config.example.json` のプレースホルダを使う）。
- モデルファイル・VOICEVOXエンジン・APK等のバイナリは含めない。
- 展示会などの節目ではタグで版を切る（例: `v0.1-exhibition-rehearsal`）。
- ①②間の通知JSONスキーマは共通資産。変更時は両側と docs を同じコミットで揃える。

## 想定リモートと push 手順（未実施）

- 想定リモート：`https://github.com/ShinjirouTakata-dev/store-alert-system`（**Private** リポジトリとして作成すること）
- 現在の状態：このフォルダはローカルで `git init`＋初回コミットまで。**リモートは未設定・未push**。
- リモート作成と push は、GitHub 認証ができる環境で以下の手順で行う：

```bash
# 1) GitHub 上で Private リポジトリ store-alert-system を空で作成
#    （README/.gitignore は追加しない。ローカル側と衝突するため）
# 2) ローカルでリモートを登録して push
git remote add origin https://github.com/ShinjirouTakata-dev/store-alert-system.git
git branch -M main
git push -u origin main
```

- push 前チェック：`git ls-files | grep -E "config\.json$|venv|models/"` が空であること、`relay/config.example.json` のプレースホルダ（CHANGE_ME）が実値に化けていないことを確認する。

## ドキュメント

- `docs/BUILD_APK.md` — APKビルド手順（通常PC向け手順書の原稿）
- `docs/CHANGES.md` — 2026-11-14 の改修7件（並列化・停止系・単体テスト・フォアグラウンドサービス・テスト修正・再接続バックオフ・通知出し分け）
- `docs/HANDOVER_1116.md` — 月曜ビルドへの引き継ぎ（適用順の注意）
- `docs/CAMERA_SETUP.md` — カメラ検知の取り込み手順
- `docs/BEACON_DESIGN.md` — ブロック③の設計（スキーマ、ゾーン判定、POC運用、実機課題）
