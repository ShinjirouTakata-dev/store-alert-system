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
