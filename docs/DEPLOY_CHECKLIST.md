# 中継PC 反映チェックリスト — C:\register_led_speaker_relay へ最新版を適用する

対象: Shinjiro の中継PC（`C:\register_led_speaker_relay`）に、GitHub リポジトリ（`ShinjirouTakata-dev/store-alert-system`）の最新版を反映する作業。
進め方: 上から順に実施し、各項目の「期待結果」が得られたらチェックを入れる。1項目でも期待結果と違う場合は先に進まず、症状をメモして切り分けること。

---

## 1. 最新版の取得と relay/ の反映

- [ ] GitHub から最新を取得する（`git pull`、または ZIP を展開）
  - 期待結果: `relay/`・`app/`・`beacon_receiver/`・`docs/` が最新コミットと一致する
- [ ] 反映前に、現在の `C:\register_led_speaker_relay` をフォルダごとバックアップする
  - 期待結果: 問題があっても元の状態に戻せる
- [ ] GitHub の `relay/` の中身を `C:\register_led_speaker_relay` へ上書き反映する。**ただし実 `config.json` は上書きしない**（リポジトリ側に実 config は含まれていない。雛形は `config.example.json`）
  - 期待結果: `tts_engine.py`、`dispatcher.py`、`webapp.py`、`ble_receiver.py`、`camera_receiver.py` 等が最新版になる。既存の実 `config.json` はそのまま残る
- [ ] 実 `config.json` に不足している設定を、`config.example.json` との差分を見て手で追記する：
  - `webui` セクション全体（`username` / `password` / `secret_key`）— §2 で実値を入れる
  - `tts` セクションの `voicevox_url` / `voicevox_speaker` / `voicevox_prefix` — §3 で使う
  - 期待結果: 実 config に `webui` セクションと VOICEVOX 用キーが存在する

## 2. config の実値化

- [ ] `speakers`: 展示会で使う実台数・実IPに合わせる（雛形は `192.168.1.101` 等の仮IPと仮パスワード `CHANGE_ME`）
  - 期待結果: 実在する D4200-VE の IP・認証情報だけが残る
- [ ] `db_connections`: 接続先サーバ・DB名・`UID` / `PWD` を実値にする（雛形は `CHANGE_ME`）
  - 期待結果: 中継起動時に DB 接続エラーが出ない
- [ ] 管理Web UI（:8080）のパスワードを設定する。方法はどちらか：
  - config の `webui.password` に実パスワードを入れる
  - 環境変数 `RELAY_WEBUI_PASSWORD` を設定する（こちらが優先される）
  - 期待結果: ブラウザで `http://127.0.0.1:8080` を開くと認証ダイアログが出て、設定したパスワードで入れる。未認証では 401 になる
  - 注意: パスワード未設定（空または `CHANGE_ME`）でも起動はするが、起動ログに強い警告が出る状態＝無防備なので、そのまま運用しない
- [ ] バインド先の確認：`system.web_host` の既定は **`127.0.0.1`** に変わった（旧版は 0.0.0.0）
  - 期待結果: 既定のままで管理UIは中継PC上からだけ開ける。LAN内の他PCから管理したい場合のみ `web_host` を変更し、その場合は必ず上のパスワード設定とセットで行う

## 3. VOICEVOX エンジン

- [ ] `C:\register_led_speaker_relay\models\voicevox_engine-windows-directml-0.26.0\run.exe` を起動する
  - 期待結果: エンジンが起動しっぱなしになる（中継とは別プロセス。PC再起動後は再び手動起動が必要）
- [ ] ブラウザまたは curl で `http://127.0.0.1:50021/speakers` を開く
  - 期待結果: 話者一覧の JSON が返り、VOICEVOX Nemo（話者ID 10000）が含まれる
- [ ] 実 config の `tts.model_type` が **`voicevox`** になっていることを確認する（`voicevox_url` は `http://127.0.0.1:50021`、`voicevox_speaker` は `10000`）
  - 期待結果: 中継の TTS が VOICEVOX 経路で初期化される。GitHub 版 `relay/tts_engine.py` は VOICEVOX 対応版が正本として取り込み済みなので、ファイル差し替え作業は §1 の反映で完了している

## 4. カメラ受信（camera_receiver.py）

詳細手順は `docs/CAMERA_SETUP.md` を参照。ここでは実施したことの確認だけを行う。

- [ ] `camera_receiver.py` が `C:\register_led_speaker_relay` に配置されている（§1 の反映で入る）
- [ ] トークンを決め、環境変数 `CAMERA_RECEIVER_TOKEN` に設定して受信プログラムを起動する
  - 起動コマンド: `python camera_receiver.py --inbox ./drop/inbox --port 8090`
  - 期待結果: 受信プログラムが 8090 で待ち受け、中継本体とは別プロセスで常駐する
- [ ] Windows ファイアウォールで **TCP 8090** をカメラのIPから許可する
  - 期待結果: カメラからの HTTP 通知が届く（`docs/CAMERA_SETUP.md` の curl テストでドロップファイルが生成される）
- [ ] 実機 M3085-V 側を確認する：AXIS Object Analytics が使えること、AXIS OS が **10.3 以上**であること
  - 期待結果: カメラの Web UI で Object Analytics のシナリオが作れる（未対応/旧OSなら先にファーム更新を検討）
- [ ] カメラ側に Recipient（宛先URL＋トークン）とイベントルールを登録する
  - 期待結果: 人物検知で `CAMERA_*.txt` がドロップフォルダに生成され、中継が `camera_motion` ルールで発火する

## 5. 中継再起動後の確認

中継本体の起動: `python main.py -c config.json`

- [ ] ドロップテスト（`drop/inbox` にファイルを1つずつ置く）を3種行う：
  - 通常ファイル（例: 任意名の .txt）
  - `EMERGENCY` で始まるファイル
  - `CAMERA_` で始まるファイル
  - 期待結果: **各ファイルとも対応するルールで1回だけ発火**する（特に EMERGENCY と CAMERA_ が汎用ルールと二重発火しないこと）。ドロップログ（`logs/drop/drop_YYYYMMDD.log`）で処理が各1件であることを確認する
- [ ] テスト報知の音声確認
  - 期待結果: 読み上げが必ず **『VOICEVOX Nemoです。』** で始まってから本文に入る（VOICEVOX Nemo の商用クレジットとして固定ルール）
- [ ] VOICEVOX を止めた状態（run.exe を終了）でテスト報知を1回行う（#21 の変更点の確認）
  - 期待結果: **無音のまま成功扱いにならない**。中継ログに TTS 合成失敗の ERROR が出て、そのスピーカー宛ての結果が失敗として記録される。ライト報知とアプリ配信は継続する（バンド通知は止まらない）。確認後は run.exe を起動し直す

## 6. スマホ実機（② store_alert_app）

詳細は `docs/store_alert_app_build_guide_normal_pc.pdf` に従う。

- [ ] 月曜ビルドした APK を実機にインストールし、初回設定（通知許可・電池最適化の除外など手順書の項目）を済ませる
  - 期待結果: アプリが起動し、設定画面で中継の接続先が実環境になっている
- [ ] 中継へ接続する
  - 期待結果: AppHub（ws:// :8765）に接続でき、ステータスが接続中になる
- [ ] フォアグラウンドサービスの常駐通知が出ていることを確認する
  - 期待結果: 通知領域に常駐通知が表示され、画面を消しても接続が維持される

## 7. BLEブリッジ（③）

詳細は `docs/BEACON_RECEIVER_SETUP.md` に従う。

- [ ] `holders.json` を用意し（雛形 `holders.example.json` をコピーして実値化）、トークンを決めてブリッジを起動する
  - 起動コマンド: `set BLE_BRIDGE_TOKEN=<トークン>` のうえ `python ble_receiver.py --port 8091 --db ./ble_history.db --holders ./holders.json`
  - 期待結果: `ble_receiver listening on 0.0.0.0:8091` と表示される
- [ ] Windows ファイアウォールで **TCP 8091** の受信を許可する
  - 期待結果: 受信機 Android からの送信が「送信OK」になり、`GET /current` にタグのゾーンが出る

## 8. キーストア（正式配布前・任意のタイミングで可）

- [ ] `docs/KEYSTORE.md` の手順でキーストアを生成し、`app/android/app/` へ配置、`app/android/key.properties` を作成する
  - 期待結果: `key.properties` がある状態でビルドすると本番署名になる（無い間はデバッグ署名にフォールバックし、ビルド出力に警告が出る）
  - 注意: 展示デモ用のビルドには必須ではない。正式配布の前に実施すればよい
