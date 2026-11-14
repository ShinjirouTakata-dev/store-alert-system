# ③ビーコン受信セットアップ補足手順 — beacon_receiver_app と BLEブリッジ

対象: ブロック③（MM-BLEBC8N ビーコン受信）の POC 準備。
構成は次の2つで、両方が揃って初めて疎通確認ができる。

- **③-a 受信アプリ** `beacon_receiver/`（Flutter、`beacon_receiver_app`）：ゾーンごとに置いた Android が iBeacon を受信し、中継PCへ5秒ごとにバッチ送信する。
- **③-b ブリッジ** `relay/ble_receiver.py`（Python）：中継PC上で常駐し、受信データを SQLite（`ble_history.db`）に蓄積して、タグごとの現在ゾーンを判定する。

設計の全体像は `docs/BEACON_DESIGN.md` を参照。本書は「ビルド・配置・疎通確認」の実務手順だけを扱う。

---

## 1. 受信アプリのビルド（通常PC、月曜作業）

前提は②の手順書（`docs/store_alert_app_build_guide_normal_pc.pdf`）と同じ通常PC（Flutter SDK・Android SDK 導入済み）。リポジトリを取得し、`beacon_receiver/` フォルダで作業する。

```bat
cd beacon_receiver
flutter pub get
flutter analyze
flutter test
flutter build apk --release
```

- 期待値: `flutter analyze` は **エラー0**、`flutter test` は **2件合格**（`test/aggregator_test.dart`：タグごとの最大RSSI集約、保持期間を過ぎた受信の破棄）。
- 生成物: `build\app\outputs\flutter-apk\app-release.apk`
- 署名について: 本アプリの release は現状デバッグキー署名（Flutter テンプレート既定）。POC 用途ではこのままでよい。正式配布する段階になったら②と同じ key.properties 方式（`docs/KEYSTORE.md`）を別途適用すること。

## 2. 実機へのインストールと初回設定

1. 生成した `app-release.apk` を受信機用 Android にインストールする。
2. OS の権限ダイアログで次をすべて許可する（アプリの AndroidManifest が要求する権限）：
   - **Bluetooth**（Android 12以降は「付近のデバイス」許可。`BLUETOOTH_SCAN` / `BLUETOOTH_CONNECT`）
   - **位置情報**（`ACCESS_FINE_LOCATION`。iBeacon の ranging には Android の仕様上必須）
   - **通知**（フォアグラウンドサービスの常駐通知に使う）
3. アプリを起動し、「受信機設定」欄に次を入れて「設定を保存」を押す（項目名はアプリ画面の表示どおり）：

   | 項目 | 入れる値 |
   |---|---|
   | ゾーンID（例: entrance） | この受信機が担当するゾーン名（例: `entrance` / `register` / `backyard`） |
   | 受信機ID | 受信機ごとの識別子（既定の雛形は `rx-entrance-01`。ゾーンごとに変える） |
   | ブリッジURL（http://…:8091/ble-scan） | `http://<中継PCのIP>:8091/ble-scan`（既定値の `192.168.1.10` は仮IPなので必ず実IPに変える） |
   | 認証トークン | ブリッジ起動時に設定したトークンと一致させる（§3） |
   | 対象 iBeacon UUID（店舗UUID） | SSS-825 でタグに設定した店舗UUID。**空だとスキャンを開始できない**（アプリが「対象UUIDを設定してください」と表示する） |

4. 「スキャン開始」を押すとフォアグラウンドサービスが常駐通知を出し、スキャンと送信（5秒間隔）が始まる。送信に失敗したバッチはアプリ内に保持され、次回送信時に先に再送される。

## 3. ブリッジ（ble_receiver.py）の起動（中継PC）

中継PCの `C:\register_led_speaker_relay`（GitHub の `relay/` を反映したフォルダ）で実行する。Python の標準ライブラリのみで動作し、追加インストールは不要。

### 3.1 holders.json の用意（保持者マッピング）

ブリッジはタグの Minor 番号から「誰が持っているか」を引く。雛形をコピーして実値に書き換える。

```bat
copy holders.example.json holders.json
```

形式（キーは Minor 番号の文字列）：

```json
{"1001": {"name": "従業員A", "role": "cashier"},
 "1002": {"name": "従業員B", "role": "backyard"},
 "1003": {"name": "従業員C", "role": "manager"}}
```

POC では SSS-825 で各タグに割り当てた Minor と、実際に持たせる人を対応させる。`holders.json` が無い場合はマッピングなし（保持者名は空）で動作する。

### 3.2 起動

トークンは必須（未設定だと起動しない）。長いランダム文字列を使うこと。

```bat
set BLE_BRIDGE_TOKEN=<長いランダムなトークン>
python ble_receiver.py --port 8091 --db ./ble_history.db --holders ./holders.json
```

- 既定値: `--port 8091`、`--db ./ble_history.db`、`--holders ./holders.json`、`--host 0.0.0.0`。トークンは `--token` 引数でも渡せる。
- 起動できると `ble_receiver listening on 0.0.0.0:8091 (db=./ble_history.db)` と表示される。
- **ファイアウォール**: 中継PCの Windows ファイアウォールで **TCP 8091 の受信**を受信機 Android のあるネットワークから許可する。これを忘れるとアプリ側が「送信失敗（次回再送します）」のままになる。

## 4. 疎通確認（2点）

タグの電源を入れ（または SSS-825 で設定済みの実タグを使い）、受信機 Android に近づけて確認する。

### 確認1：アプリ側の一覧にタグが出る

- [ ] アプリの「受信中タグ」に `Minor <番号>（Major <番号>）` と UUID が表示され、右端に **RSSI（dBm）** と最終受信時刻が出る
- [ ] 画面上部の送信状態が「送信OK（時刻）」になっている（「送信失敗」の場合はブリッジ未起動・ファイアウォール・トークン不一致を疑う）

### 確認2：ブリッジの /current にゾーンが出る

中継PC（または同一LANのPC）から実行する。`/health` はトークン不要、`/current` はトークン必須。

```bat
curl "http://127.0.0.1:8091/health"
curl "http://127.0.0.1:8091/current" -H "Authorization: <REDACTED_SECRET> <トークン>"
```

- [ ] `/health` が `{"ok": true}` を返す
- [ ] `/current` の `positions` に、タグの `minor`・`holder`（holders.json の氏名）・`zone`（受信機に設定したゾーンID）・`updated_at` が出る

判定の仕様（期待動作として知っておくこと）：

- ゾーンは「最も強い RSSI を受信している受信機のゾーン」で決まる。RSSI の中央値で平滑化し、別ゾーンへの切替には +5dB 以上の優位が2回連続することが必要（境界でのフラつき防止）。
- タグから45秒間サンプルが途絶えると「退室」扱いになり、`/current` から消える。タグの電源を切って確認する場合は45秒以上待つこと。

履歴の確認には `GET /stays`（滞在履歴）と `GET /timeline`（1タグ分の時系列経路）もある（引数と応答形式は `docs/BEACON_DESIGN.md` のAPI定義を参照）。

## 5. 要実機確認（現時点で未確定の前提）

以下はコードだけでは決着しておらず、POC の実機で初めて分かる事項。手順書の他の部分とは区別して扱うこと。

- **緊急信号フォーマット未判明**：MM-BLEBC8N のコールボタン（3秒以上長押し→約30秒間緊急信号を発信）が iBeacon の advertisement をどう変えるか未判明のため、受信アプリは現状 `emergency: false` を固定で送っている（＝SOS の判別は未実装）。POC で実タグのボタン押下時の advertisement 変化を観測してから判別を実装する。
- **バックグラウンドスキャンの実挙動**：フォアグラウンドサービスで常駐スキャンする構成だが、Android の電池最適化やメーカー独自の省電力（受信機に使う実機種）でスキャンが止まらないかは実機でしか確認できない。POC では画面消灯状態で30分以上置き、送信が継続するかを見る。
- **RSSI の減衰特性**：人体・什器による減衰と、タグの送信出力（8段階）の最適値は現地測定で決める（POC 計画側の判定項目に従う）。
