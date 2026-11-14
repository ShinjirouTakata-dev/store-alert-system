# 変更まとめ（2026-11-14）— Muse 側コード作業 7 件

対象システム: 店舗報知システム（中継 register_led_speaker_relay / アプリ store_alert_app）
本フォルダは「変更済みファイル一式」です。ユーザーの原典には触れていません。

## 成果物の構成

```
updates_20261114/
  CHANGES.md            ← 本ファイル
  relay/                ← C:\register_led_speaker_relay 直下へ同名で上書き配置
    dispatcher.py       （変更：項目1＋2の呼び出し側）
    axis_client.py      （変更：項目2）
    monitors.py         （変更：exclude_filename_patterns パッチ適用済み）
    main.py             （変更：項目1の設定配線）
    config.json         （変更：項目1の新キー＋除外パターンを反映）
    app_hub.py          （無変更・同梱：テスト実行用）
    tts_engine.py       （無変更・同梱：テスト実行用）
    tests/              （新規：項目3）
      conftest.py / test_drop_rules.py / test_app_hub_match.py
      test_sql_edge.py / test_dispatcher_parallel.py
  app/                  ← C:\work\store_alert_app の同相対パスへ上書き配置
    pubspec.yaml                          （変更：依存追加）
    lib/main.dart                         （変更：項目4の起動組み込み）
    lib/services/foreground_task_service.dart（新規：項目4）
    lib/services/ws_service.dart          （変更：項目6）
    lib/services/notification_service.dart（変更：項目7）
    lib/widgets/status_header.dart        （変更：互換修正・後述）
    android/app/src/main/AndroidManifest.xml（変更：項目4の権限）
    test/widget_test.dart                 （差し替え：項目5）
```

適用の基本手順（共通）:
1. 適用先で対象ファイルのバックアップを取る（例: `copy dispatcher.py dispatcher.py.bak`）
2. 本フォルダの同名ファイルを上書きコピーする
3. 中継は再起動、アプリは再ビルドして反映する

---

# 中継側（relay/）

## 項目1: ディスパッチャ並列化＋アプリ配信の分離

- 変更内容
  - スピーカーごとの通知処理を `ThreadPoolExecutor` で並列実行に変更。従来は直列で、1台10秒タイムアウト×3台全滅時に約60秒ブロックしていた。
  - 1台あたりの完了待ち上限 `speaker_timeout_sec`（既定15秒）を追加。超過したスピーカーはタイムアウトとしてログに残し、他の処理は継続する（実通信自体は従来どおり AxisClient の `timeout_sec` で打ち切り）。
  - アプリ配信（AppHub publish）をスピーカー処理の「前」に分離。スピーカーが詰まってもアプリ／バンド通知が遅延しない。
  - 優先度キューと3秒クールダウン（`_last_fire` 基準）の既存挙動は不変。
- 対象ファイル: `dispatcher.py`、`main.py`（新パラメータの配線）、`config.json`
  - config 追加キー（任意・未設定時は既定値）: `system.speaker_parallel_workers`（既定4）、`system.speaker_timeout_sec`（既定15）
- 検証結果
  - 単体テスト `test_dispatcher_parallel.py` で確認: 各0.4秒かかる3台の通知が並列に約0.4秒台で完了／アプリ配信がスピーカー完了より先に実行される／3秒かかるスピーカーがあっても timeout 0.5秒設定で全体が2秒未満に終了。
  - `python3 -m py_compile` 全ファイル通過。
- 残る実機確認事項
  - 実スピーカー3台構成での同時発光・発声のタイミング、タイムアウト時のログ出方。
  - タイムアウトしたスピーカー側のスレッドは裏で完了まで走るため、その台の clip_id は記録対象から漏れる（次項の clip 削除で消えない場合がある）。実害は小さいが実機で要観察。

## 項目2: ライト停止・消灯と MediaClip 削除

- 変更内容（`axis_client.py` にメソッド追加、既存の VAPIX 呼び出しと同じ流儀）
  - `stop_profile(profile_name=None)`: siren_and_light.cgi へ `method="stop"` を送信（start_profile の対）。
  - `stop_light_pattern(pattern=None)`: REST の `/config/rest/siren-and-light/v2/functions/light/patterns/{pattern}/stop` を送信。pattern 省略時は `stop_profile()` へフォールバック。
  - `stop_all()`: 音声停止＋ライト停止のまとめ呼び出し。
  - `delete_clip(clip_id)`: mediaclip.cgi `action=remove` でアップロード済みクリップを削除。
  - `list_clips()`: mediaclip.cgi `action=list` のベストエフォート取得。
  - dispatcher 側: アップロードした clip_id をスピーカーごとに記録。ルールの `action.cleanup_clips: true` を付けると、次回報知の前に前回分クリップを削除して機器側の蓄積を防ぐ（既定は false で従来動作）。また `AlertDispatcher.stop_all_speakers()`（全台並列停止）を公開 API として追加。
- 対象ファイル: `axis_client.py`、`dispatcher.py`
- 検証結果: py_compile 通過。dispatcher の clip 記録は単体テストで確認（`_last_clips` に各台の clip_id が残ること）。
- 残る実機確認事項（重要）
  - **停止系・削除系の正確なエンドポイントは実機なしでは確定できない。** 上記は既存コードのパターンからの最善実装であり、以下は D4200-VE 実機で必ず確認すること:
    - siren_and_light.cgi の `stop` メソッドの受理可否（特に profile 名省略時）
    - REST ライトパターンの `/stop` エンドポイントの有無と形式
    - mediaclip.cgi の `remove` アクション名と必須パラメータ、`list` の応答形式
  - 効かない場合は実機の応答（HTTP ステータスと本文）をログで確認し、メソッド内のパス／パラメータを実機仕様に合わせて差し替える。

## 項目3: 単体テスト追加

- 変更内容: `relay/tests/` に pytest スイートを新設。
  - `test_drop_rules.py`: ドロップのルールマッチ。exclude 適用時に EMERGENCY→emergency のみ／CAMERA→camera のみ／通常ファイル→generic のみになること、`process_file` の実発火が1回で成功フォルダへ移動すること。exclude 無し（旧設定）では二重発火していたことも回帰記録として固定。
  - `test_app_hub_match.py`: AppHub フィルタ判定（demo_mode、min_priority、roles 積集合、register_ids のイベント側／ルール側双方）。
  - `test_sql_edge.py`: SQL の detect_on_cross（count／column 両モードで「跨いだ瞬間」だけ発火すること）。DB は使わず `_query` を差し替えて検証。
  - `test_dispatcher_parallel.py`: 項目1の並列化・分離・タイムアウト。
  - `conftest.py`: pyodbc／watchdog／requests／soundfile が無い環境では最小スタブに差し替え、Windows 用 venv に依存せず動く構成。
  - あわせて `monitors.py` には別途パッチ（apply_exclude_patch.py）の内容を適用済み。`config.json` の generic_drop_notify にも `"exclude_filename_patterns": ["EMERGENCY*", "CAMERA_*"]` を反映済み。
- 対象ファイル: `tests/*`（新規）、`monitors.py`、`config.json`
- 検証結果（実測）
  - コマンド: `python3 -m pytest tests -q`（検証環境: Python 3.12 の venv に pytest 9.2.0 を入れて実行。テスト自体は pytest 以外の追加依存なし）
  - 結果: **15 passed**
  - 実行時は relay/ フォルダで `python3 -m pytest tests` とする（conftest が本体モジュールへのパスを通す）。ユーザーの PC では事前に `pip install pytest` が必要。
- 残る実機確認事項: なし（実 DB・実機を使う統合テストは対象外）。

---

# アプリ側（app/）

## 項目4: フォアグラウンドサービス実装

- 変更内容
  - `flutter_foreground_task`（解決バージョン 8.17.0）を pubspec へ追加。
  - 新規 `lib/services/foreground_task_service.dart`:
    - 常駐通知（チャンネル「店舗報知（常駐）」、重要度 LOW）でプロセスを維持し、WakeLock／WifiLock を有効化。
    - サービス側アイソレートは生存確認のみとし、WebSocket は従来どおりメイン側 `WsService` が担当（購読・再接続・ping の既存フローを二重化しない設計）。
    - `WsService` の状態変化を常駐通知の文面へ反映（接続中／再接続中／最新アラート名）。
  - `lib/main.dart`: 起動時にサービス初期化→開始→WsService 接続、の順に組み込み。サービスが起動できない環境でもアプリは従来動作で継続する。
  - `AndroidManifest.xml`: `FOREGROUND_SERVICE`、`FOREGROUND_SERVICE_DATA_SYNC`、`WAKE_LOCK` 権限を追加（サービス宣言自体はプラグイン側マニフェストがマージする）。
- 対象ファイル: `pubspec.yaml`、`lib/main.dart`、`lib/services/foreground_task_service.dart`、`android/app/src/main/AndroidManifest.xml`
- 検証結果: `flutter pub get` 成功／`flutter analyze` エラー0件／`flutter test` 合格（項目5参照）。当環境では APK ビルドは行っていない（対象外）。
- 残る実機確認事項
  - 画面オフ・バックグラウンドでの接続維持時間（端末の電池最適化除外が必要な場合あり）。
  - Android 14 以降のフォアグラウンドサービス種別（dataSync）まわりの挙動と、常駐通知の表示。
  - サービス起動中にアプリを終了操作した際の追従（想定どおり止まるか）。

## 項目5: widget_test.dart の差し替え

- 変更内容: 旧デフォルトのカウンタテスト（存在しない `MyApp` を参照しコンパイルエラー）を廃止し、実アプリ向けに差し替え。
  - スモークテスト: `StoreAlertApp` を本番と同じ Provider 構成で起動し、3タブ（ライブ／履歴／設定）のシェルが表示されること。
  - 純粋ロジックの単体テスト: 項目6のバックオフ計算（1,2,4,8,16秒→上限30秒、ジッター加算）と、項目7の帯境界・ラベル。
- 対象ファイル: `test/widget_test.dart`
- 検証結果（実測）: `flutter test` → **5件すべて合格（All tests passed）**。
  - 補足: 検証用コピーでは google_fonts を 6.3.0 → 6.3.3 に上げて実行した（`^6.2.1` 制約の範囲内。6.3.0 は当環境の Dart SDK と組み合わせるとテストコンパイル時に const 評価エラーになるためで、pubspec.yaml の制約自体は変更していない）。通常の Flutter 環境では従来ロックのままでも問題ない想定だが、ユーザーの PC で `flutter test` が同エラーになる場合は `flutter pub upgrade google_fonts` で解消できる。
- 残る実機確認事項: なし。

## 項目6: WebSocket 再接続の指数バックオフ＋ジッター

- 変更内容（`lib/services/ws_service.dart`）
  - 固定3秒を廃止。初回1秒→2,4,8,16秒→最大30秒の指数バックオフ＋0〜500ms のジッター。接続成功で試行回数をリセット。
  - サーバ再起動時に約50台が一斉再接続する集中（サンダリングハード）を緩和する狙い。
  - 計算は純粋関数 `WsService.reconnectDelayForAttempt(attempt, {jitterMs})` に切り出し、テスト可能にした。
- 対象ファイル: `lib/services/ws_service.dart`
- 検証結果: 単体テストで境界（5回目以降は30秒に張り付くこと、ジッター加算）を確認。analyze エラー0件。
- 残る実機確認事項: 中継を再起動した際の複数台の再接続分散と、復帰までの体感時間。

## 項目7: 通知の出し分け（優先度別の音・バイブ・表示）

- 前提（重要）
  - **Xiaomi Smart Band 11 にはスピーカーが無いため、「音」の出し分けはスマホ側チャンネルの役割**である。バンド側で変えられるのは、表示テキスト（帯ラベル付きタイトル）と再通知による再ミラー回数だけ。
  - **バンド側の振動パターンをアプリから帯別に制御することは、Mi Fitness ミラーの仕様上できない見込み**（バンドの振動は本体／Mi Fitness 側の一律設定）。アプリ側チャンネルのバイブレーションパターンはスマホ本体の振動にのみ効く想定。→ 要実機確認。
- 変更内容（`lib/services/notification_service.dart` を全面改修）
  - 帯の定義を定数化: 緊急 `priority >= 80`／注意 `40〜79`／通常 `< 40`（`AlertBands.emergencyThreshold` / `warningThreshold`、判定は `AlertBands.of()`）。
  - 帯ごとに Android 通知チャンネルを分離し、init 時に明示作成:
    - 緊急 `store_alert_emergency_v1`: Importance.max、アラーム音（端末標準 `content://settings/system/alarm_alert`）、バイブ [0,500,200,500,200,1000]、カテゴリ alarm
    - 注意 `store_alert_warning_v1`: Importance.high、着信音（端末標準 `content://settings/system/ringtone`）、バイブ [0,300,150,300]
    - 通常 `store_alert_normal_v1`: Importance.high、標準の通知音、バイブ [0,200]
  - 音源は端末標準のシステム URI のみを使用。res/raw のカスタム音は「ファイルが無いと無音化する」恐れがあるため参照していない。カスタム音を入れたい場合は、音源を `android/app/src/main/res/raw/` に配置したうえで `RawResourceAndroidNotificationSound` へ差し替える（その際はチャンネル ID の _v2 化が必要。チャンネルの音は作成後に変更できないため）。
  - 旧チャンネル `store_alert_channel` は端末に残るが未使用になる（新チャンネルを _v1 で分離済み）。
  - タイトル整形: 緊急は「【緊急】」、注意は「【注意】」を先頭に付与（通常は付けない）。本文は従来どおり BigText で `event.message` のまま（冒頭に要点が来る既存テンプレートを変更しない）。
  - 緊急帯の再通知: 同一通知 ID で30秒間隔・最大3回まで再投稿し、見逃しと再ミラーを狙う（`emergencyRepeatInterval` / `emergencyRepeatMax` で調整可）。将来「確認済み」導線ができたら `cancelRepeat(eventId)` で止められる。
- 対象ファイル: `lib/services/notification_service.dart`
- 検証結果: 帯境界とラベルの単体テスト合格。analyze エラー0件。
- 残る実機確認事項
  - Band 11 へのミラー時に帯ラベル付きタイトルがどう表示されるか（表示桁数・折り返し）。
  - 緊急の再通知が Mi Fitness 経由でバンドへ再ミラーされるか（再振動するか）。
  - 端末標準のアラーム音／着信音が実機（展示用スマホ）で想定どおり鳴るか。メーカー独自 ROM では URI の解決が異なる場合がある。
  - バンド側の振動がチャンネル別パターンに追従しないことの最終確認（前提どおりなら、バンド側の判別は表示テキストと再通知回数が担う）。

## 付随する互換修正（アプリ）

- `lib/widgets/status_header.dart`: `import 'package:flutter/material.dart' hide ConnectionState;` に変更。
  - 理由: 現行 Flutter では material 側にも `ConnectionState` があり、自前 enum（ws_service.dart）と曖昧になってコンパイルエラーになる。当環境で `flutter test` を通すために必要な最小修正で、表示動作は変わらない。

---

# 検証サマリー（実測値）

| 検証 | コマンド | 結果 |
|---|---|---|
| 中継 Python 構文 | `python3 -m py_compile`（relay 配下全 .py） | 通過 |
| 中継 単体テスト | `python3 -m pytest tests -q`（pytest 9.2.0） | **15 passed** |
| アプリ依存解決 | `flutter pub get`（flutter_foreground_task 8.17.0 を解決） | 成功 |
| アプリ静的解析 | `flutter analyze` | **エラー 0 件**（残る warning/info は既存コード由来のものと SDK の非推奨通知のみ） |
| アプリテスト | `flutter test` | **5 passed（All tests passed）** |

- 通知 JSON スキーマ（relay↔app）と config.json の形式互換は維持している（config は任意キーの追加のみ）。
- APK ビルド自体は本作業の対象外（環境要因で当環境では未実施）。

---

# 追補（2026-11-14）— GitHub リポジトリ上で直接実施した 2 件

対象: `app/`（store_alert_app）。本追補は上記「上書き配置」方式ではなく、GitHub リポジトリ（store-alert-system）の正本へ直接コミットした変更。

## 項目8: event_id 重複排除

- 背景: 再接続時に中継が同じイベントを再送すると、通知と履歴が二重になる問題があった（レビュー時の既知の不足点）。
- 変更内容
  - 新規 `lib/services/seen_event_cache.dart`: 処理済み event_id を保持する純粋ロジック `SeenEventCache`。
    - `checkAndMark(eventId)`: 未処理なら記録して true、処理済みなら false。
    - 上限は直近 **500件**（FIFO で古いものから捨てる。捨てられた ID は再送されれば新規として通る）。
    - event_id が空（中継が ID を付けていないアラート）は常に通し、記録もしない（正規の報知を落とさないため）。
  - `lib/services/ws_service.dart`: `_pushAlert()` の先頭で判定し、重複なら通知（パルス発火）も履歴追加もせずに打ち切る。
  - 項目9の履歴復元と連動: 起動時に復元した履歴の event_id は処理済みとして記録するため、再起動後の中継再送でも二重処理しない。
- 対象ファイル: `lib/services/seen_event_cache.dart`（新規）、`lib/services/ws_service.dart`
- 検証結果: 単体テスト（初回通過／2回目を弾く／IDなしは常に通る／上限超過で古い ID が再び通る）＋ WsService 統合テスト（同一 event_id 再送で履歴1件・パルス1回）合格。
- 残る実機確認事項: 中継の再起動・再接続を挟んだ実運用で、再送シナリオが想定どおり抑止されるか。

## 項目9: 履歴の永続化

- 背景: 履歴はメモリ上の100件のみで、アプリ再起動で消えていた（レビュー時の既知の不足点）。
- 変更内容
  - 新規 `lib/services/history_store.dart`: `AlertHistoryStore`。履歴（最大100件）を JSON 化して **SharedPreferences**（キー `alert_history_v1`、既存依存を流用）へ保存。
    - encode / decode は純粋関数に分離しテスト可能にした。保存データが破損・想定外の場合は空の履歴で開始し、起動を妨げない（個別レコードの破損はそのレコードだけスキップ）。
  - `lib/models/alert_event.dart`: 保存用に `toJson()` を追加（`fromJson` と対の形式。timestamp は秒単位、色は `#RRGGBB`）。
  - `lib/services/ws_service.dart`: `loadHistory()`（復元）を追加し、アラート受信のたびに履歴を保存（ベストエフォート、失敗しても受信処理は継続）。履歴画面のクリアは `clearHistory()` 経由にし、保存データも消すよう統一。
  - `lib/main.dart`: 起動時に接続に先立って `loadHistory()` を呼ぶ。
  - `lib/screens/history_screen.dart`: クリア操作を `ws.clearHistory()` に変更（付随して `notifyListeners` の直接呼び出しに関する警告2件も解消）。
- 対象ファイル: `lib/services/history_store.dart`（新規）、`lib/models/alert_event.dart`、`lib/services/ws_service.dart`、`lib/main.dart`、`lib/screens/history_screen.dart`、`test/alert_history_test.dart`（新規）
- 検証結果: 保存→復元ラウンドトリップ、破損データ時の空開始、上限100件での切り詰め、WsService 経由の「受信→保存→再起動相当の復元」を単体・統合テストで確認。`flutter analyze` エラー0件、`flutter test` **17件すべて合格**（従来5件＋新規12件）。
- 残る実機確認事項: 実機での再起動後に履歴が残ること、長期運用で SharedPreferences の肥大化がないこと（上限100件のため想定小）。

## 付随修正: .gitignore の `models/` が app のソースを巻き込んでいた問題

- 発見: リポジトリ直下 `.gitignore` の無限定パターン `models/` が `app/lib/models/` にも一致し、`app/lib/models/alert_event.dart` が **Git 管理から漏れていた**（GitHub 上の app/ は単体ではコンパイルできない状態だった）。
- 修正: パターンを `relay/models/`（relay の TTS モデル置き場）に限定し、`alert_event.dart` を追跡対象へ追加した。他に同パターンで巻き込まれたソースファイルが無いことは確認済み。

---

# 追加変更（2026-11-14 第2弾）— 優先課題のソース対応

## 項目10: TTS合成失敗を「失敗」として扱う（#21 無音ダミーの異常扱い）

- 背景: VOICEVOXエンジン未応答時などに無音ダミーWAVを返し、dispatcher上は成功扱いになっていた。無音のまま「報知できた」ことになるのは危険。
- あわせて是正: リポジトリの `relay/tts_engine.py` は Kokoro専用の旧版のままで、納品済みの VOICEVOX 対応版が取り込まれていなかった。本項目で VOICEVOX 対応版（固定プレフィックス『VOICEVOX Nemoです。』ルール含む）を正本として取り込んだ。
- 変更内容
  - `relay/tts_engine.py`: 合成失敗（VOICEVOX未応答・HTTPエラー・空応答／Kokoroモデル未初期化・生成空）は ERROR ログのうえ None を返す。ダミーWAVでのフォールバックを廃止。VOICEVOX のプレフィックス固定ルールと Kokoro 経路は従来どおり維持。
  - `relay/dispatcher.py`: synthesize が None の場合は TTS合成失敗として ERROR ログを出し、各スピーカー宛ての結果を失敗として記録する（`_notify_one_speaker` に `audio_failed` を伝播）。ライト報知は継続し、アプリ配信は従来どおりスピーカー処理より先に行うためバンド通知は止めない。
  - `relay/config.example.json`: tts セクションに `voicevox_url` / `voicevox_speaker` / `voicevox_prefix` を追加。
  - `relay/tests/test_tts_failure.py`（新規）: VOICEVOX未応答で None・ダミーを作らないこと、プレフィックス付与と二重付与防止、Kokoro未初期化で None、dispatcher への失敗伝播（アプリ配信継続・ライト継続・音声失敗記録）を検証。
- 検証結果: relay テスト 22件→**27件全合格**（従来22＋新規5）。
- 残る作業: Shinjiro のPCへの適用と、実音声での確認（エンジン停止状態でテスト報知し、失敗ログが出ること）。

## 項目11: 管理Web UI（:8080）の保護・ソース側（#22）

- 背景: Flask管理UIが 0.0.0.0:8080 で認証なし、secret_key固定文字列だった。config の実値化は Shinjiro 側作業のため、ここではソース側の仕組みのみ実装。
- 変更内容
  - `relay/webapp.py`:
    - バインド既定を 127.0.0.1 に変更（`run_web_server` / `start_web_in_thread` のデフォルト、システム設定フォームのデフォルト）。あわせて `relay/main.py` の `system.web_host` デフォルトも 127.0.0.1 に変更。
    - パスワード認証（HTTP Basic）を追加。設定は config の `webui` セクション（`username` 既定 admin、`password`）、環境変数 `RELAY_WEBUI_PASSWORD` が優先。パスワード未設定（空・プレースホルダ `CHANGE_ME`）の場合は認証なしで起動するが、起動時に強い警告ログを出す。
    - `secret_key` の固定文字列を廃止。環境変数 `RELAY_WEBUI_SECRET_KEY` > config `webui.secret_key` > 起動ごとのランダム生成（＋警告ログ）の順で決める。
  - `relay/config.example.json`: `system.web_host` を 127.0.0.1 に変更し、`webui` セクション（password は `CHANGE_ME` プレースホルダ、secret_key は空）を追加。
  - `relay/tests/test_webapp_auth.py`（新規）: 未設定時は 200＋警告、設定時は未認証 401・誤パスワード 401・正認証 200、環境変数の優先、secret_key のランダム性を検証。
- 検証結果: relay テスト 27件→**32件全合格**（従来27＋新規5）。
- 残る作業（Shinjiro 側）: 本番 config.json の実値化（webui.password の設定、スピーカー／DB等の実値）。LAN内から管理したい場合のみ web_host を変更し、その場合は必ずパスワード設定とセットで行う。

## 項目12: リリース署名の仕組み（key.properties 方式）（#31 ソース側）

- 背景: リリース署名がデバッグキーのままだった。実際のキーストア生成はパスワード管理のため Shinjiro 側作業とし、ここではソース側の仕組みのみ実装。
- 変更内容
  - `app/android/app/build.gradle`: `android/key.properties`（Git管理外）があれば本番署名（signingConfigs.release）、無ければデバッグ署名にフォールバックし、ビルド出力に警告を表示する key.properties 方式に変更。
  - `app/android/key.properties.example`（新規）: 設定雛形（パスワードはプレースホルダ）。
  - `docs/KEYSTORE.md`（新規）: keytool によるキーストア生成コマンド例、配置、ビルド確認、紛失時の注意をまとめた手順書。
  - ルート `.gitignore`: `**/key.properties` / `*.jks` / `*.keystore` を追加（app/android/.gitignore 側でも同等に無視されることを確認済み。key.properties.example は追跡対象のまま）。
- 検証結果: `flutter analyze` エラー0件（info 29件は従前どおり）、`flutter test` **17件全合格**。Gradle の評価自体は APK ビルド禁止の制約のため未実施（文法は Flutter 公式の key.properties パターンに準拠）。初回確認は月曜の通常PCビルド時。
- 残る作業（Shinjiro 側）: キーストア生成と key.properties の配置のみ。

## 項目13: ③ビーコン MAP以降の定義前進と履歴API実装

- `relay/ble_receiver.py`: ダッシュボード向けに `GET /stays`（タグ・期間で滞在履歴）と `GET /timeline`（個人の時系列経路＝滞在区間＋ゾーンイベント）を実装。認証は既存方針と同一のトークン。滞在は zone_events から導出（`build_stays()`）し、テーブルは増やしていない。
- `docs/BEACON_DESIGN.md`: 動線データモデル（raw_readings / zone_events / zone_stays（導出）/ sos_events の項目定義）、上記APIの引数と応答JSON、AI提案パターンの初期しきい値（往復・担当外滞在・混雑指数など。全て初期値でPOC実測により調整、断定表現はしない方針を維持）、保持期間・集計単位の運用定義初期案を追記。
- `relay/tests_ble/test_stays_timeline.py`（新規）: enter→change→exit の流れから滞在が正しく導出されること、期間フィルタ、timelineの構成、認証必須を検証。
- 検証結果: BLEテスト 7件→**11件**、relay＋ble 合計 **36件全合格**。
- スペース（店舗報知システム構築）の動線（設計案）タブの定義も同内容に合わせて更新。

---

# 追加ドキュメント（2026-11-14 第3弾）— 残ドキュメント2件

## 項目14: ③ビーコン受信セットアップ補足手順（docs/BEACON_RECEIVER_SETUP.md、新規）

- `beacon_receiver/` アプリのビルド手順（通常PC前提。analyze エラー0、`flutter test` 2件が期待値）、実機インストールと初回設定（権限3種と、アプリ設定画面の5項目：ゾーンID／受信機ID／ブリッジURL／認証トークン／対象 iBeacon UUID。項目名・既定値は `beacon_receiver/lib/settings.dart` と画面実装に一致させた）。
- ブリッジ `relay/ble_receiver.py` の起動手順（ポート8091、トークンは環境変数 `BLE_BRIDGE_TOKEN` 必須、`holders.example.json` → `holders.json` の用意、ファイアウォール8091）。
- 疎通確認2点（アプリの一覧に Minor と RSSI、`GET /current` にゾーン。curl 例つき）と、ゾーン判定の仕様（中央値平滑化、+5dB・2回連続の切替、45秒途絶で退室）。
- 要実機確認として、緊急信号フォーマット未判明（アプリは `emergency: false` 固定送信）とバックグラウンドスキャンの実挙動を明記。

## 項目15: 中継PC反映チェックリスト（docs/DEPLOY_CHECKLIST.md、新規）

- Shinjiro の中継PC（`C:\register_led_speaker_relay`）へ GitHub 最新版を反映する統合チェックリスト（チェックボックス形式、各項目に期待結果つき）。
- 流れ：最新取得と relay/ 反映（実 config.json は上書きせず、`webui` セクションと tts の voicevox キーを差分追記）→ config 実値化（スピーカー／DB／管理UIパスワード。既定バインドが 127.0.0.1 になった注意）→ VOICEVOX 起動と `/speakers` 確認 → カメラ受信（8090、Object Analytics と AXIS OS 10.3以上、詳細は CAMERA_SETUP.md へ誘導）→ 再起動後の確認（ドロップ3種が各1回だけ発火、音声が『VOICEVOX Nemoです。』で始まる、VOICEVOX停止時に失敗としてログに残る）→ スマホ実機 → BLEブリッジ（8091）→ キーストア（任意のタイミング）。

---

# 追加対応（2026-11-14 第4弾）— ③ビーコン受信の堅牢化・二重防止・従業員携帯対応

## 項目16: 複数受信機の二重防止（relay/ble_receiver.py）

- 背景：同じビーコンIDを複数のAndroidが同時に拾うと、MAP上の現在位置や滞在が二重になる懸念があった。
- 変更内容
  - `ZoneTracker.evaluate` を同一状態に対して冪等化（同一時刻・新規サンプルなしの再評価は候補カウントを進めずイベントも出さない）。従来は ingest 内の「評価＋tick」で同一瞬間の挑戦ゾーンが2回数えられ、confirm_count=2 が実質1バッチで満たされていた（滞在導出テストの想定もこの挙動に依存していたため、あわせて修正）。
  - `ZoneTracker.add_sample` で同一サンプル（ts・ゾーン・RSSI）を重複保存しない（再送によるゾーン別中央値の偏り防止）。
  - `BleStore.save_batch` で同一レコード（ts・受信機・ゾーン・タグ・RSSI）を raw_readings／sos_events に重複保存しない。アプリ側リトライ（タイムスタンプ振り直し）でも判定が冪等で滞在が増えないことはテストで担保。
  - ダッシュボード描画のキー（タグ＝Minor単位で1マーカー、現在ゾーンはタグごとに1つ、滞在はタグ単位で1系列）を `docs/BEACON_DESIGN.md` に明記。
  - `relay/tests_ble/test_multi_receiver.py`（新規6件）：受信機3台同時受信で位置1件・enter 1件・滞在1件、同一バッチ再送、振り直し再送、受信機2台でのゾーン移動が change 1回だけ、等。
- 検証結果：relay＋ble テスト **42件全合格**（従来36＋新規6）。

## 項目17: バックグラウンド／サスペンド耐性（beacon_receiver/）

- 背景：受信アプリは画面消灯・バックグラウンドでも受信と送信を継続する必要がある（端末の電源OFFは対象外で合意済み）。また AndroidManifest に FG サービスの `<service>` 宣言自体が無く、Android 14 以降ではサービスが起動できない状態だった。
- 変更内容
  - `lib/scan_watchdog.dart`（新規・純粋ロジック）：ranging 結果をハートビートとし、無音12秒超またはエラー終了で ranging の張り直しを促す。単体テスト8件。
  - `lib/receiver_runtime.dart`（新規）：FGサービス＋ranging＋集約＋送信のライフサイクルを集約。ウォッチドッグ発動で ranging を張り直し、FGサービスが落ちていたら起動し直す。
  - `ForegroundTaskOptions`：autoRunOnBoot／autoRunOnMyPackageReplaced を有効化。スキャン中だったことを設定に保持し、再起動・プロセス再生成後にアプリを開いた時点でスキャンを自動再開。
  - AndroidManifest：ForegroundService を `foregroundServiceType="location"`・`stopWithTask="false"` で宣言（プラグインの RestartReceiver による自動再起動が効く）。権限に FOREGROUND_SERVICE_LOCATION と REQUEST_IGNORE_BATTERY_OPTIMIZATIONS を追加。BLUETOOTH_SCAN の neverForLocation は除去（受信結果をゾーン推定に使うため）。
  - 設定画面に「端末の省電力設定」欄：電池最適化の状態表示と除外リクエスト導線、メーカー独自省電力（Xiaomi等）への注意書き。
  - `docs/BEACON_RECEIVER_SETUP.md`：電池最適化の除外と自動起動許可を手順に追加し、バックグラウンド動作の仕組みと限界（メーカー独自タスクキラーでプロセスごと終了した場合は次にアプリを開くまでスキャン再開しない、電源OFFは対象外）を明記。
- 検証結果：`flutter analyze` エラー0、`flutter test` 実施時点 10件合格（項目18のテスト追加後は15件）。Android の実挙動は実機確認が必要（POC判定項目で測定）。

## 項目18: 従業員携帯を受信機にする場合の考慮（beacon_receiver/ ＋設計）

- 背景：受信端末が従業員の携帯だと、その端末は自分のタグを常時最強で受信し続け、自タグのゾーン判定を歪める。
- 変更内容
  - 設定に「自分のタグ Minor（任意）」と「自分のタグを送信対象から除外する」（既定ON）を追加。`ScanAggregator` は設定時、自分のタグを送信バッチから外す（表示には「自分のタグ」として残す）。
  - テスト：集約の自タグ除外3件、設定の保存・復元2件を追加（flutter test 計15件全合格）。
  - `docs/BEACON_DESIGN.md` とスペースの動線タブに構成の位置づけを追記：携帯の受信データは固定ゾーンの絶対位置ではなく「誰が誰の近くにいるか」の近接情報になること。店舗MAP上のゾーン判定には固定受信機（または固定＋携帯の併用）が前提。受信機は固定端末（中古 Android の流用を含む）が基本で、携帯は補助。近接の活用は仮説として POC で見極める。

## 項目19: 時計画面シーンの大増量（app/ ＋ scripts/）

- 背景：従来の「100パターン」は16シーン×キャプション違いで、別シーンは16種しかなかった。採用の決め手として、別シーンそのものを100種以上に増やす。
- 変更内容
  - 新規シーンGIF 136種を追加し、別シーン総数は **152種**（既存16＋新規136）。内訳：フラッグシップ6（fireworks/joya/beach/hanami/sunrise/bonodori）、その日だけ・行事24、季節プール47（春9・夏16・秋10・冬12）、店舗プール32（うち店舗オペレーション18）、お客様Muse 10、日常17。
  - 今回はベースラインとして静止画生成＋シーン固有エフェクトでGIF化（動画生成は行わない。フラッグシップ6も同方式で、後日動画版に差し替える前提でファイル名は最終形）。エフェクトは全体の位置ずらしではなく、桜びら・雪・雨・落葉・湯気・波のワープ・提灯/鯉のぼり/洗濯物の横揺れワープ・光の明滅・蛍・紙吹雪・きらめき・呼吸モーションなどシーン内容に結びつけたもの。
  - 生成パイプラインを `scripts/make_scene_gifs.py` として保存（原画 docs/scene_src/*.webp → 240x240・16フレーム・10fps GIF。符号化は ffmpeg palettegen/paletteuse 128色＋差分矩形で、PIL直保存比で約1/3の 37MB 総量に抑制）。
  - `app/lib/services/scene_scheduler.dart` を改修：SceneDef 単位の定義に再構成し、SpecialRule（fixed / range / nthWeekday / lunar）を新設。その日は special プールを最優先でローテーション（元日=おせち/鏡餅/初日の出、節分=豆まき/恵方巻、大晦日夜=除夜の鐘、盆踊り=8/13-16、成人の日=1月第2月曜、母の日=5月第2日曜、父の日=6月第3日曜、敬老の日=9月第3月曜、お月見=旧暦8/15 を japanese_calendar の旧暦変換で判定）。季節プール（春夏秋冬）と従来の時間帯バンド・レア4%（star/music）は維持。キャプションは各シーン2〜3個（既存16シーンは従来分を保持）。
  - テスト：`app/test/scene_scheduler_test.dart` を刷新（シーン総数100以上・special の日付検証・季節プール検証など）し、`app/test/scene_assets_test.dart` を新設（全 SceneDef に対応する GIF の実在と寸法/GIF89a を検証）。お月見の検証日はアプリの旧暦変換で確認した実日付（2026年は9/25、2025年は10/6）を使用。
- 検証結果：`flutter test` **52件全合格**、`flutter analyze` エラー0（warning 2件は live_screen の既存分、info は SDK 由来の非推奨通知等）。
