# APK ビルド手順

## 現状

- Flutter ソース（案A UI・WebSocket・個人フィルタ）は完成
- `android/` プロジェクト生成済み
- 権限: INTERNET / VIBRATE / POST_NOTIFICATIONS
- cleartext（同一LAN ws://）許可済み
- アプリ名: 店舗報知
- applicationId: `com.store.alert.store_alert_app`

このクラウド環境はメモリ約 1.2GB のため、Gradle が OOM で APK 生成まで到達できません。
**手元の PC（メモリ 8GB 以上推奨）でビルドしてください。**

## 必要環境

- Flutter 3.22+（stable）
- Android SDK（API 34）
- メモリ 8GB 以上推奨

## ビルド

```bash
cd store_alert_app
flutter pub get
flutter build apk --release
```

成果物:

```
build/app/outputs/flutter-apk/app-release.apk
```

分割 APK が必要な場合:

```bash
flutter build apk --split-per-abi --release
# app-armeabi-v7a-release.apk / app-arm64-v8a-release.apk / app-x86_64-release.apk
```

## インストール（展示・社内配布）

```bash
adb install -r build/app/outputs/flutter-apk/app-release.apk
```

または APK を QR / USB で配布し、Android の「提供元不明アプリ」を許可してインストール。

## 初回設定

1. アプリ起動 → 設定
2. サーバ IP（例: 192.168.1.10）ポート 8765
3. 展示用はデモモード ON
4. スタッフ用は役割・担当レジを設定
5. 「保存して再接続」
6. 同じ端末で Mi Fitness に Band 11 をペアリングし、アプリ通知を許可

## トラブルシュート

- `ws://` が繋がらない → 同一 LAN・ファイアウォール・サーバ AppHub 起動を確認
- ビルドで Java バージョンエラー → JDK 17 を推奨（`flutter config --jdk-dir=...`）
- 通知が Band に来ない → Mi Fitness の通知ミラー設定を確認
