# ブロック③ MM-BLEBC8N 中継アプリ — 設計（POC最小実装）

作成：2026-11-14／対象：店舗報知システムの追加オプション（動線ダッシュボード）のPOC

## 役割分担（確定事項）

- **通知**はブロック①②が担う：AXIS D4200-VEスピーカー＋store_alert_app→Xiaomi Smart Band 11。
- **MM-BLEBC8N は位置情報の履歴とMAP描画専用**。カードは送信専用ビーコン（仕様上のハードはLEDのみ、スピーカー/ブザー/バイブ/画面なし）で、カード側へ通知を送って鳴らすことはできない。
- カードからシステムへの唯一の能動シグナルは、裏面コールボタンの緊急信号（長押しで約30秒発信）。これをSOSとして拾えるかがPOCの確認項目の1つ。

## 構成

```
[タグ: MM-BLEBC8N] 従業員が携帯。iBeaconを発信
      │ BLE advertisement (UUID/Major/Minor + RSSI)
      ▼
[③-a beacon_receiver_app] ゾーンごとに固定したAndroid
  BLEスキャン → タグごとに直近の最大RSSIを集約 → 5秒ごとにブリッジへPOST
      │ HTTP (トークン認証)
      ▼
[③-b ble_receiver.py] 中継PC上で常駐（既定ポート 8091）
  raw readings を SQLite (ble_history.db) に保存
  ゾーン判定（後述）→ zone_events / sos_events / 現在位置API
      │ GET /current
      ▼
[ダッシュボード] スペース側の動線タブ設計（MAP・時系列再生・ヒートマップ・AI提案）
```

タグ1個につきAndroidは不要。受信機は「ゾーンの数」だけ置き、1台が範囲内の全タグを同時に聞く。

## JSONスキーマ（③-a ⇔ ③-b）

送信（POST /ble-scan、ヘッダ `Authorization: Bearer <token>`）：

```json
{
  "receiver_id": "rx-entrance-01",
  "zone_id": "entrance",
  "timestamp": 1760000000.0,
  "readings": [
    {"uuid": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
     "major": 1, "minor": 1001, "rssi": -57, "emergency": false}
  ]
}
```

- `timestamp` は受信機側のUNIX秒（float）。
- `emergency` は任意。独自規格の緊急信号を③-aが判別できた場合のみ true（判別方法は実機課題、下記）。
- レスポンス：`{"accepted": <件数>, "events": [zone enter/change/exit ...]}`

現在位置（GET /current、同トークン）：

```json
{"positions": [
  {"tag": "<uuid>:1:1001", "minor": 1001, "holder": "従業員A",
   "role": "cashier", "zone": "register", "updated_at": 1760000000.0}
]}
```

## タグID設計

- **UUID**：店舗（または展示ブース）単位で1つを割り当てる。全タグ共通。
- **Major**：用途/フロア区分（POCでは 1 固定でよい）。
- **Minor**：タグ個体ID。従業員への貸出は中継側 `holders.json` で Minor→氏名/役割 を対応付ける（タグ自体に個人情報を持たせない）。
- 設定変更はメーカー付属アプリ SSS-825 で行う（運用アプリではない）。

## ゾーン判定（ble_receiver.py の ZoneTracker）

- スコア：タグ×ゾーンごとに、直近ウィンドウ（20秒）の RSSI **中央値**（外れ値に強い）。
- 現在ゾーンは最強スコアのゾーン。ただし切替には **ヒステリシス**：挑戦ゾーンが現ゾーンより **+5dB以上** 強く、かつ **2回連続** で勝った場合のみ移動（境界での暴れ防止）。
- **退室**：45秒間どの受信機からも聞こえなければ exit イベント。
- RSSI差が小さいケースは本質的に曖昧なので、ダッシュボード側では「推定」表示とする設計（スペースのPOC計画に明記済み）。

## POCでの使い方

1. タグ3個に SSS-825 で UUID/Major/Minor を設定（初期値：間隔1000ms、出力は弱めから段階調整）。
2. ゾーンごとにAndroidを固定し、③-aで「ゾーンID・ブリッジURL・トークン・対象UUID」を設定してスキャン開始。
3. 中継PCで `set BLE_BRIDGE_TOKEN=...` のうえ `python ble_receiver.py` を起動（:8091）。
4. 歩行テスト：MAP上の実ゾーンと `/current` の表示を見比べ、スペースのPOC判定項目（正解率、検知遅延、隣ゾーン誤検知、RSSI揺れ、電池、必要台数）を記録する。

## 実機でしか確認できない事項

- **独自規格の緊急信号フォーマット**：コールボタン押下時の advertisement 変化（iBeaconの値が変わるのか、独自フォーマット側に出るのか）。③-aの emergency 判定はこれが判明してから実装する。判明まではSOSは「未対応」とし、ダッシュボード表示は判定項目として残す。
- AndroidのバックグラウンドBLEスキャンの実挙動（OSのスキャンスロットリング、画面オフ時、メーカー独自の電池最適化）。③-aはフォアグラウンドサービスで常駐させるが、実機での継続受信率はPOCで測る。
- 人体・什器・金属棚によるRSSI減衰の実量と、ゾーン境界の最適な出力設定。
- Windows中継PCのファイアウォール（8091番の受信許可）と、受信機Androidの台数に対するブリッジ負荷（POC規模では問題にならない見込み）。

---

# MAP以降の定義（2026-11-14 具体化）

## 動線データモデル

保存先はブリッジの SQLite（`ble_history.db`）。実装（`relay/ble_receiver.py`）と一致させる。

### raw_readings（受信の生データ）

| 項目 | 型 | 内容 |
|---|---|---|
| id | INTEGER | 連番 |
| ts | REAL | 受信バッチの UNIX 秒（受信機側タイムスタンプ） |
| receiver_id | TEXT | 受信機ID（例 `rx-entrance-01`） |
| zone_id | TEXT | 受信機のゾーンID |
| tag_key | TEXT | `<uuid>:<major>:<minor>`（小文字化したUUID） |
| uuid / major / minor | TEXT / INTEGER | iBeacon の識別子 |
| rssi | INTEGER | 受信強度（dBm、負値） |
| emergency | INTEGER | 緊急信号フラグ（0/1）。判別実装は実機課題 |

### zone_events（ゾーン入退室イベント）

| 項目 | 型 | 内容 |
|---|---|---|
| id | INTEGER | 連番 |
| ts | REAL | イベント発生の UNIX 秒 |
| tag_key | TEXT | 対象タグ |
| type | TEXT | `enter`（入室）/ `change`（ゾーン移動）/ `exit`（退室） |
| zone_id | TEXT | 移動先ゾーン（exit 時は退室したゾーン） |
| prev_zone | TEXT | change の場合の移動元ゾーン、それ以外は NULL |

### zone_stays（滞在）— テーブルではなく導出値

- 1滞在 = enter または change で始まり、次の change / exit で閉じる区間。
- `zone_events` から都度導出する（`build_stays()`）。元データが1系統で済み、判定ロジックを直しても過去分を再計算できるため、当面はテーブル化しない。
- 項目：`zone` / `entered_at` / `exited_at`（滞在中は null）/ `duration_sec`。

### sos_events（SOS記録）

| 項目 | 型 | 内容 |
|---|---|---|
| id | INTEGER | 連番 |
| ts | REAL | 受信の UNIX 秒 |
| receiver_id / zone_id | TEXT | 受信した受信機とそのゾーン |
| tag_key | TEXT | 発信したタグ |

## ダッシュボード向けAPI（ブリッジ :8091、認証は既存方針と同一のトークン）

### GET /current（実装済み）

現在位置の一覧。応答形式は前掲のとおり。

### GET /stays（実装済み）

ゾーン滞在履歴。パラメータ（すべて任意）:

| パラメータ | 内容 |
|---|---|
| `tag` | tag_key を直接指定 |
| `minor` | Minor で指定（tag と併用時は tag 優先） |
| `from` / `since` | 期間開始（UNIX秒） |
| `to` / `until` | 期間終了（UNIX秒）。省略時は現在時刻 |

応答:

```json
{"stays": [
  {"tag": "<uuid>:1:1001", "minor": 1001, "holder": "従業員A",
   "role": "cashier", "zone": "register",
   "entered_at": 1760000000.0, "exited_at": 1760003600.0,
   "duration_sec": 3600.0}
]}
```

- 期間と少しでも重なる滞在を含み、`duration_sec` は期間に合わせて切り取った秒数。
- `exited_at` が null の滞在は「現在も滞在中」。

### GET /timeline（実装済み）

1タグ分の時系列経路（個人の動線再生用）。パラメータは /stays と同じ（`tag` か `minor` の指定を想定）。対象が見つからない場合は 404。

```json
{"tag": "<uuid>:1:1001", "minor": 1001, "holder": "従業員A", "role": "cashier",
 "segments": [ ... /stays と同じ滞在オブジェクトの配列 ... ],
 "events": [
   {"timestamp": 1760000000.0, "type": "enter", "zone": "entrance", "prev_zone": null},
   {"timestamp": 1760000900.0, "type": "change", "zone": "register", "prev_zone": "entrance"},
   {"timestamp": 1760007200.0, "type": "exit", "zone": "register", "prev_zone": null}
 ]}
```

## AI提案パターンの初期しきい値

いずれも**初期値であり、POC実測で調整する前提**。ダッシュボードでは「改善候補」として根拠データとセットで提示し、断定や個人のランキング付けはしない（従来方針を維持）。

| パターン | 検出条件（初期値） | 提示する根拠 |
|---|---|---|
| 頻繁な往復 | 同一2ゾーン間の往復が **1時間あたり4回以上** | 往復回数と時刻帯、対象ゾーン組 |
| 担当外ゾーンの長時間滞在 | 割当外ゾーンの滞在が **1回30分以上**、または **1日累計60分以上** | 滞在区間と本人の割当ゾーン |
| 滞在の偏り | 特定ゾーン滞在が本人の総滞在の **50%以上** | ゾーン別滞在比率 |
| 混雑と手薄の同居 | **15分枠**で、あるゾーンの滞在人数が配置人数の **1.5倍以上**、同時刻に別ゾーンが **0〜1名** | 15分枠のゾーン別滞在人数 vs 配置人数 |
| 補充動線の長さ | バックヤード⇔売場ゾーンの往復が **1日10回以上** | 往復回数と滞在時間の内訳 |
| 時間帯の人員ミスマッチ | 15分枠のカメラ人物検知数（報知イベント数）のピーク時間帯と、配置人数の多い時間帯が **2枠（30分）以上** ずれている | 時間帯別の検知数と配置 |

## 運用定義（初期案）

- **集計単位**：15分枠を基本単位とし、日次で集計する。リアルタイム表示は /current、履歴分析は /stays・/timeline を使う。
- **保持期間（初期値）**：raw_readings は **90日**、zone_events と sos_events は **1年**。削除は当面手動運用とし、自動削除ジョブは実データ量を見てから実装する。
- **保持者マスタ**：`holders.json`（Minor→氏名/役割）。貸出・返却の記録は運用側で行い、紐付けを外せば履歴は匿名のタグ単位に戻る。
- **「推定」表示**：ゾーン判定の根拠RSSI差が小さい滞在（判定境界付近）は、ダッシュボード側で「推定」と明示する。ブリッジ側の判定パラメータ（ウィンドウ20秒／ヒステリシス+5dB／確定2回／退室45秒）は POC 実測で見直す。
