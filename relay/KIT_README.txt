店舗報知中継サーバ キット
========================

含まれるもの
- 監視・報知本体（SQL / ログ / ドロップ → AXIS スピーカー）
- AppHub（WebSocket :8765）… Flutter アプリ向け個人フィルタ配信
- 設定 Web UI（:8080）
- サンプル config.json（app / app_hub 設定済み）
- test_app_client.py（WebSocket 動作確認）

起動（Windows 想定）
  python -m venv venv
  .\venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  python main.py -c config.json

確認
  設定コンソール: http://127.0.0.1:8080/
  AppHub:          ws://<サーバIP>:8765
  テストクライアント:
    python test_app_client.py --host 127.0.0.1 --port 8765 --demo

ポイント
- スピーカー未定義でも起動可能（アプリ通知のみ運用）
- ルールの action.app でアプリ配信の有無・色・フィルタを制御
- AXIS とアプリは同時発火可能

詳細は README.md を参照。
