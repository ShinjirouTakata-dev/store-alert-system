# ③ビーコン受信セットアップ補足手順 — beacon_receiver_app と BLEブリッジ

対象: ブロック③（ビーコン受信）の POC 準備。タグは 2026-11-14 の構成決定でインタープロ HBS220BA（標準 iBeacon）に決定（当初候補 MM-BLEBC8N から切替）。受信アプリは iBeacon 汎用なのでタグに依らずそのまま使える。タグ設定は HibeaconSetup で行い、対象 UUID を本アプリの設定に合わせること。決定の詳細は docs/BEACON_DESIGN.md 冒頭の「構成決定」を参照。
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

- 期待値: `flutter analyze` は **エラー0**、`flutter test` は **15件合格**（集約ロジック5件、スキャン・ウォッチドッグ8件、設定の保存・復元2件）。
- 生成物: `build\app\outputs\flutter-apk\app-release.apk`
- 署名について: 本アプリの release は現状デバッグキー署名（Flutter テンプレート既定）。POC 用途ではこのままでよい。正式配布する段階になったら②と同じ key.properties 方式（`docs/KEYSTORE.md`）を別途適用すること。

## 2. 実機へのインストールと初回設定

1. 生成した `app-release.apk` を受信機用 Android にインストールする。
2. OS の権限ダイアログで次をすべて許可する（アプリの AndroidManifest が要求する権限）：
   - **Bluetooth**（Android 12以降は「付近のデバイス」許可。`BLUETOOTH_SCAN` / `BLUETOOTH_CONNECT`）
   - **位置情報**（`ACCESS_FINE_LOCATION`。iBeacon の ranging には Android の仕様上必須）
   - **通知**（フォアグラウンドサービスの常駐通知に使う）
3. アプリを起動し、「受信機設定」欄に次を入れて「設定を保存」を押す（項目名はアプリ画面の表示どおり）。
   **UUID等の長い文字列は手入力しないこと**：設定画面の「カメラで設定」から、設定シート（docs/BEACON_POC_SETTINGS.md）のQRコード読み取り、または1台目設定後にその台が表示する「設定QR」で他台へ転記する。紙のUUIDしかない場合は「UUIDを写真から読み取る（OCR）」も使える。手入力が必要なのは台ごとに異なるゾーンID・受信機IDだけに留めるのが基本：

   | 項目 | 入れる値 |
   |---|---|
   | ゾーンID（例: entrance） | この受信機が担当するゾーン名（例: `entrance` / `register` / `backyard`） |
   | 受信機ID | 受信機ごとの識別子（既定の雛形は `rx-entrance-01`。ゾーンごとに変える） |
   | ブリッジURL（http://…:8091/ble-scan） | `http://<中継PCのIP>:8091/ble-scan`（既定値の `192.168.1.10` は仮IPなので必ず実IPに変える） |
   | 認証トークン | ブリッジ起動時に設定したトークンと一致させる（§3） |
   | 対象 iBeacon UUID（店舗UUID） | HibeaconSetup でタグに設定した店舗UUID（値は docs/BEACON_POC_SETTINGS.md）。**空だとスキャンを開始できない**（アプリが「対象UUIDを設定してください」と表示する） |
   | 自分のタグ Minor（任意） | **従業員携帯を受信機にする場合のみ**設定する。その端末を持っている本人のタグの Minor。設定すると自分のタグは送信対象から外れる（自分のタグは常時最強で受信され、ゾーン判定を歪めるため）。固定受信機では空欄のまま |
   | 自分のタグを送信対象から除外する | 上記を設定した場合は ON（既定）。固定受信機ではどちらでも影響なし |

4. **電池最適化の除外**（画面消灯でもスキャンを継続するために必須級）：
   - アプリの「端末の省電力設定」欄で状態を確認し、未除外なら「電池最適化の除外をリクエスト」を押して OS のダイアログで許可する。
   - メーカー独自の省電力がある機種（Xiaomi 等）では、OS設定側で本アプリの**自動起動を許可**し、可能ならアプリをタスク一覧で固定（ロック）する。除外しないと、端末によってはスキャンが止まる・サービス復帰がブロックされることがある。
5. 「スキャン開始」を押すとフォアグラウンドサービスが常駐通知を出し、スキャンと送信（5秒間隔）が始まる。送信に失敗したバッチはアプリ内に保持され、次回送信時に先に再送される。スキャン中にアプリを閉じたり端末を再起動したりしても、サービスは自動復帰し、アプリを次に開いた時点でスキャンが自動再開する（詳細と限界は §5）。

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

- **SOS は対象外（2026-11-14 決定）**：採用タグ HBS220BA にはコールボタンが無いため、受信アプリは `emergency: false` 固定のままでよい（判別実装は不要）。当初候補 MM-BLEBC8N のコールボタン判別課題は、この決定により消滅した。
- **バックグラウンド動作の仕組みと限界**（2026-11-14 実装済みの範囲）：
  - 実装済み：フォアグラウンドサービス常駐（Android 14 のタイプ要件 `location` で宣言）、WakeLock、ranging の無音停止・エラー終了を検出して自動で張り直すウォッチドッグ（ブリッジへの送信も同じプロセスで継続）、サービス想定外終了時の自動再起動（プラグインの RestartReceiver）、端末再起動後のサービス自動復帰（autoRunOnBoot）と、アプリを開いた時点でのスキャン自動再開、電池最適化の除外導線（§2-4）。
  - このため、フォアグラウンドサービスが動いている間は Doze（アプリスタンバイ／ディープスリープ）の影響をほぼ受けない。ただし次は実機でしか確定しない：
    - **メーカー独自のタスクキラー**（Xiaomi 等の「アプリを完全に終了」する省電力）でプロセスごと強制終了された場合、サービスは復帰してもスキャン本体（アプリ側プロセス）の再開は「次にアプリを開いた時点」になる。対策は §2-4 の自動起動許可・アプリ固定であり、POC では受信機にする実機種で、画面消灯＋タスク一覧から消した状態で30分以上置き、送信が継続するかを見る（判定項目に従う）。
    - 端末再起動直後、アプリを一度も開いていない状態ではスキャンは再開していない（サービスと常駐通知のみ復帰）。常時無人運用する固定受信機では、再起動後に一度アプリを開く運用を前提とする。
  - **端末の電源が切られたら受信できない**（当然ながら対象外。この縛りは合意済み）。
- **RSSI の減衰特性**：人体・什器による減衰と、タグの送信出力（8段階）の最適値は現地測定で決める（POC 計画側の判定項目に従う）。

## 6. iGS03E ゲートウェイ取込（本番用、実装済み）

本番受信機 INGICS iGS03E は、スキャン結果を `$GPRP,<タグMAC>,<ゲートウェイMAC>,<RSSI>,<生パケットhex>,<epoch秒>` の CSV テキスト行で送信できる。ブリッジにはこの形式の受け口 `POST /igs03` が実装済みで、生パケット中の iBeacon（`4C000215`〜）から UUID/Major/Minor を復号し、Android 受信機の `/ble-scan` と同じ ingest 経路（勤務時間ゲート・SQLite 保存・ZoneTracker）に合流する。POC の Android 受信機と併用できる。

### 6.1 ゲートウェイ側の設定

- 送信方式：**HTTP POST**、送信先 URL：`http://<中継PCのIP>:8091/igs03`
- ボディは JSON ではなく **text/plain の $GPRP 行**（1リクエストに複数行可）。iBeacon 以外のパケット（Eddystone 等）はブリッジ側で自動的に読み飛ばされる。
- **トークンについて**：ブリッジは `/ble-scan` と同じくトークン認証が必須（無しでは 403）。ゲートウェイ側で `Authorization: <REDACTED_SECRET> ヘッダーを付けられるかは、iGS03 の設定・ファーム仕様に依存する。URL を自由に設定できる構成では、クエリ形式 `http://<中継PC>:8091/igs03?token=<トークン>` でも認証できる（ブリッジは Authorization / X-Auth-Token / token クエリのいずれかを受ける）。
- トークンは平文 HTTP で LAN 内を流れる前提になるため、**ブリッジ（TCP 8091）は店舗 LAN 内に限定し、インターネットへ公開しない**こと。トークンをどうしても送れない構成では、その前提を守ったうえでブリッジ側で受け付ける運用とする。

### 6.2 ゲートウェイ→ゾーン対応表（gateways.json）

ゲートウェイの MAC アドレスとゾーンの対応を JSON で用意し、起動時に `--gateways` で渡す（既定 `./gateways.json`、ファイルが無ければ対応表なしで起動する）。書式は `relay/gateways.example.json` が実例。

```json
{
  "00:11:22:33:44:01": {"zone_id": "entrance", "receiver_id": "igs03-entrance"},
  "00:11:22:33:44:02": {"zone_id": "cashier"}
}
```

- キーはゲートウェイ MAC（コロン区切り・ハイフン区切り・区切りなしのいずれでも可、大文字小文字は不問）。
- `receiver_id` を省略すると `igs03-<MAC末尾6桁>` になる。`zone_id` を省略したゲートウェイと、対応表に無いゲートウェイは **zone_id `unknown`** として取り込まれる（対応表を作る前でも疎通確認だけはできる）。

```bat
set BLE_BRIDGE_TOKEN=<redacted>
python ble_receiver.py --port 8091 --db ./ble_history.db --holders ./holders.json --gateways ./gateways.json
```

### 6.3 疎通確認

ゲートウェイ実機が無くても、中継PCから $GPRP 行を直接投げて確認できる。

```bat
curl -X POST "http://127.0.0.1:8091/igs03" -H "Authorization: <REDACTED_SECRET> <トークン>" -H "Content-Type: text/plain" --data "$GPRP,AABBCCDDEEFF,001122334401,-58,0201061AFF4C0002157D7B51DD0C9344FF9EF21F6E130D4F44000103E9C5,1762900000"
curl "http://127.0.0.1:8091/current" -H "Authorization: <REDACTED_SECRET> <トークン>"
```

- サンプル行末尾の epoch（`1762900000`）は実行時点の現在時刻に読み替えること。古い時刻のまま投げると、取り込まれても即「退室」扱いになり `/current` に出ない。
- [ ] 応答 JSON の `accepted_lines` と `stored_readings` が投げた iBeacon 行の件数と一致する（`skipped_non_ibeacon` は iBeacon 以外の行、`skipped_invalid` は壊れた行の件数、`dropped_out_of_hours` は勤務時間ゲートで破棄された件数）
- [ ] `/current` に対応表どおりの `zone` でタグ（Minor 1001）が出る。対応表が無いゲートウェイでは `zone` が `unknown` になるのが正しい動作
