# カメラ人物検知をつなぐ手順 — AXIS Object Analytics → 中継 → スピーカー＋Band 11

対象: AXIS M-3085v / register_led_speaker_relay / store_alert_app
前提: M3085-V は機種として AXIS Object Analytics 標準搭載。
残る確認は実機個体での有効化と AXIS OS 10.3 以上であること。

## 0. 2分チェック (カメラのWeb画面)

1. カメラのIPにブラウザでログイン (管理者)
2. 「アプリ / Analytics」一覧に AXIS Object Analytics があるか、開けるか
3. 設定 > システム > ファームウェアで AXIS OS のバージョン確認 (DLPU機は 10.3以降が必要)
   - 10.3未満なら先にOSを上げる。アプリが無ければここで止めて連絡を。

## 1. シナリオ作成 (Object Analytics)

1. Apps > AXIS Object Analytics でアプリを Start し、Open
2. Scenarios > + Create > **Object in area** を選ぶ
3. Triggering object: **Humans** を選択
4. 入口を含むエリアを画面上で描く (人の検知点は足元。2秒以上動いた人が対象)
5. Create and open。シナリオ名は `entrance` にしておく (後の通知と対応)
6. 動作確認: シナリオ画面の **Test alarm** でテスト発報できる

## 2. カメラ側: 宛先とイベントルール

1. System > Events > Recipients > Add、Type: HTTP
   URL: `http://<中継PCのIP>:8090/camera-event?token=<トークン>`
2. System > Events > Rules > Add
   - Condition: Application > AXIS Object Analytics > シナリオ `entrance`
   - Action: Notifications > Send notification through HTTP、Recipient は上のもの、Method: POST
   - Body: `{"scenario": "entrance", "message": "入口で人を検知しました"}`
3. 中継PCの Windows ファイアウォールで TCP 8090 をカメラのIPから許可する

## 3. 中継PC側: 受信プログラムとルール

`camera_receiver.py` (このフォルダ) を `C:\register_led_speaker_relay` に置く。
トークンは長いランダム文字列にすること。

```bat
set CAMERA_RECEIVER_TOKEN=<トークンと同じ値>
python camera_receiver.py --inbox ./drop/inbox --port 8090
```

カメラ無しでの疎通テスト:

```bat
curl -X POST "http://127.0.0.1:8090/camera-event?token=<トークン>" -H "Content-Type: application/json" -d "{\"scenario\": \"entrance\", \"message\": \"入口で人を検知しました\"}"
```

`config.json` の `rules` に追加する (優先度60、アンバーBlink、アプリ通知「カメラ人物検知」):

```json
{
  "id": "camera_motion",
  "name": "カメラ人物検知",
  "priority": 60,
  "enabled": true,
  "source": { "type": "drop_dir", "filename_pattern": "CAMERA_*" },
  "targets": ["cashier", "backyard", "office"],
  "action": {
    "play_audio": true,
    "tts_template": "入口で人を検知しました。",
    "axis_profile": null,
    "light": { "color": "amber", "pattern": "Blink", "intensity": 5, "speed": 2, "duration_repetitions": 8 },
    "app": { "enabled": true, "title": "カメラ人物検知", "color": "#FF9500", "icon": "alert", "filters": {} }
  }
}
```

`targets` は未確定: カメラ検知を鳴らすスピーカーを全台にするか、入口・レジ周辺だけにするか。
全台でよければこのまま。絞る場合は `targets` の配列だけ変える。

## 4. 重要: 二重発火を先に直す (このままではカメラ通知が2回鳴る)

`monitors.py` の `DropDirMonitor._match_rules()` はマッチしたルールを
**すべて**発火させる。`filename_pattern` を持たない `generic_drop_notify`
は全ファイルにマッチするため、対策なしでは:

- `CAMERA_*.txt` → camera_motion + generic_drop_notify の二重発火
- `EMERGENCY_*.txt` → emergency_drop + generic_drop_notify の二重発火 (同梱ログで実証済み)

`monitors.py` に除外機能は無いので、同梱の `apply_exclude_patch.py` で追加する。
検証済み: パッチ適用後の実コードで CAMERA_*/EMERGENCY*/通常ファイルの
4ケースが各1ルールだけにマッチすることを確認した。

```bat
copy monitors.py monitors.py.bak
python apply_exclude_patch.py
```

次に `config.json` の `generic_drop_notify` の `source` に1行追加する:

```json
"source": { "type": "drop_dir", "exclude_filename_patterns": ["EMERGENCY*", "CAMERA_*"] }
```

## 5. 再起動と最終確認

1. relay を再起動する (config.json と monitors.py の変更を反映)
2. カメラのシナリオ画面で Test alarm、または実際に人の出入りで確認
3. `logs/drop/drop_YYYYMMDD.log` に `OK rule=camera_motion file=CAMERA_entrance_...txt`
   が1件だけ出ること。`generic_drop_notify` の行が出たらパッチ適用漏れ。
4. スピーカーがアンバーで点滅し、アプリ/Band 11 に「カメラ人物検知」が1件だけ届くこと
