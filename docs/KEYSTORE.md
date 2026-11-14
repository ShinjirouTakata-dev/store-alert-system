# リリース署名（キーストア）の準備手順 — store_alert_app

対象: ② store_alert_app（Flutter）の正式配布用署名。
実施者: Shinjiro（キーストアとパスワードの管理は人の側で行うため、生成自体は自動化しない）。

## 仕組み（実装済み）

- `app/android/app/build.gradle` は `key.properties` 方式。
  - `app/android/key.properties` が**あれば**本番署名（signingConfigs.release）でビルド。
  - **無ければ**従来どおりデバッグ署名にフォールバックし、ビルド出力に警告を表示する。
- `key.properties` とキーストアファイルは `.gitignore` 対象で、リポジトリには入らない。
- 雛形: `app/android/key.properties.example`。

## 手順

### 1. キーストアを生成する（通常PCで1回だけ）

JDK の `keytool` を使う（Android Studio 付属の JBR でも可）。対話形式でパスワード等を聞かれる。

```bat
keytool -genkey -v -keystore upload-keystore.jks -keyalg RSA -keysize 2048 -validity 10000 -alias upload
```

- `storePassword`（キーストアのパスワード）と `keyPassword`（鍵のパスワード）を決めて安全に保管する。
- エイリアスは `upload` に合わせる（変える場合は key.properties 側も合わせる）。

### 2. 配置する

- 生成した `upload-keystore.jks` を `app/android/app/` フォルダへ置く。
- `app/android/key.properties.example` を `app/android/key.properties` にコピーし、実値を記入する。

```properties
storePassword=<キーストアのパスワード>
keyPassword=<鍵のパスワード>
keyAlias=upload
storeFile=upload-keystore.jks
```

`storeFile` は `app/android/app/` からの相対パス、または絶対パスで指定できる。

### 3. ビルドして確認する

```bat
cd app
flutter build apk --release
```

- 警告「key.properties が無いため…デバッグ署名になります」が出なければ本番署名が使われている。
- 署名の確認（任意）: Android SDK の `apksigner verify --print-certs` で証明書を確認できる。

## 注意

- **キーストアを失うと、そのアプリの更新版を出せなくなる**（別アプリとして再登録になる）。必ずバックアップを別媒体にも保管する。
- パスワードとキーストアは GitHub に絶対に上げない（.gitignore 済みだが、追加時は `git status` で含まれていないことを確認する）。
- 展示会デモ用途の間はデバッグ署名でも動作する。本番配布・正式版の前にこの手順を実施すること。
