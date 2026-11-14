import 'dart:async';
import 'dart:typed_data';
import 'dart:ui' show Color;

import 'package:flutter_local_notifications/flutter_local_notifications.dart';

import '../models/alert_event.dart';

/// 優先度帯（AlertEvent.priority の帯域）。境界はここに集約する。
enum AlertBand {
  /// 緊急: priority >= 80
  emergency,

  /// 注意: 40 <= priority < 80
  warning,

  /// 通常: priority < 40
  normal,
}

/// 優先度帯の境界値・表示ラベルの定義。
class AlertBands {
  AlertBands._();

  static const int emergencyThreshold = 80;
  static const int warningThreshold = 40;

  static AlertBand of(int priority) {
    if (priority >= emergencyThreshold) return AlertBand.emergency;
    if (priority >= warningThreshold) return AlertBand.warning;
    return AlertBand.normal;
  }

  /// バンド画面でも判別しやすいようタイトル先頭へ付けるラベル。
  /// 通常帯はラベルなし（ノイズ削減）。
  static String? labelFor(AlertBand band) {
    switch (band) {
      case AlertBand.emergency:
        return '【緊急】';
      case AlertBand.warning:
        return '【注意】';
      case AlertBand.normal:
        return null;
    }
  }

  /// 帯ごとのアクセントカラー（スマホ側の通知シェードでアイコンと
  /// アプリ名がこの色で着色される。緊急帯は colorized で通知の
  /// 背景自体も寄せる）。
  /// バンド側の背景色はファームウェア描画のため変更できない。バンドで
  /// 色を伝える手段はラベル文言とアイコンのみ、が前提。
  static Color colorFor(AlertBand band) {
    switch (band) {
      case AlertBand.emergency:
        return const Color(0xFFD32F2F);
      case AlertBand.warning:
        return const Color(0xFFF9A825);
      case AlertBand.normal:
        return const Color(0xFF616161);
    }
  }
}

/// ローカル通知（Mi Fitness → Band 11 ミラー用）
///
/// 優先度帯ごとに Android 通知チャンネルを分け、通知音・バイブレーション
/// パターン・重要度を出し分ける。
///
/// 注意（前提）:
/// - Xiaomi Smart Band 11 にはスピーカーが無いため、「音」の出し分けは
/// あくまでスマホ側チャンネルの役割。バンド側で変わるのは表示テキスト
/// （帯ラベル付きタイトル）と、再通知による再ミラー回数だけ。
/// - バンド側の振動の強さは Mi Fitness / バンド本体設定の一律値であり、
/// アプリのチャンネル別バイブレーションパターンはバンドへ伝わらない
/// 見込み（要実機確認）。
class NotificationService {
  NotificationService._();
  static final instance = NotificationService._();

  final FlutterLocalNotificationsPlugin _plugin =
      FlutterLocalNotificationsPlugin();
  bool _ready = false;

// --- チャンネル定義（帯別） ---
// 音は端末標準のシステム URI を使う。res/raw のカスタム音を参照する
// 構成は、音源ファイルが無いと無音化する恐れがあるため採用しない。
// システム URI は全 Android 端末に存在する:
// 緊急 = アラーム音 / 注意 = 着信音 / 通常 = 標準の通知音
  static const _soundAlarm = 'content://settings/system/alarm_alert';
  static const _soundRingtone = 'content://settings/system/ringtone';

  static const _channelEmergency = 'store_alert_emergency_v1';
  static const _channelWarning = 'store_alert_warning_v1';
  static const _channelNormal = 'store_alert_normal_v1';

// バイブレーションパターン（待ちms, 振動ms, 待ちms, 振動ms,...）
  static const _vibEmergency = <int>[0, 500, 200, 500, 200, 1000];
  static const _vibWarning = <int>[0, 300, 150, 300];
  static const _vibNormal = <int>[0, 200];

// --- 緊急帯の再通知（見逃し対策） ---
  /// 再通知の間隔
  static const Duration emergencyRepeatInterval = Duration(seconds: 30);

  /// 再通知の最大回数（初回通知は含まない）
  static const int emergencyRepeatMax = 3;

  final Map<int, Timer> _repeatTimers = {};

  Future<void> init() async {
    if (_ready) return;
    const android = AndroidInitializationSettings('@mipmap/ic_launcher');
    const ios = DarwinInitializationSettings(
      requestAlertPermission: true,
      requestBadgePermission: true,
      requestSoundPermission: true,
    );
    await _plugin.initialize(
      const InitializationSettings(android: android, iOS: ios),
    );

    final androidPlugin = _plugin.resolvePlatformSpecificImplementation<
        AndroidFlutterLocalNotificationsPlugin>();
    await androidPlugin?.requestNotificationsPermission();

// 帯別チャンネルを明示的に作成する（音・バイブはチャンネル属性のため、
// 通知のたびの指定ではなくチャンネル側で固定するのが確実）。
// 既存の単一チャンネル 'store_alert_channel' は旧版用に残置し、
// 新チャンネルは _v1 サフィックスで分離した。
    await androidPlugin?.createNotificationChannel(
      AndroidNotificationChannel(
        _channelEmergency,
        '店舗報知（緊急）',
        description: '優先度80以上の緊急報知。アラーム音＋再通知あり',
        importance: Importance.max,
        playSound: true,
        sound: UriAndroidNotificationSound(_soundAlarm),
        enableVibration: true,
        vibrationPattern: Int64List.fromList(_vibEmergency),
      ),
    );
    await androidPlugin?.createNotificationChannel(
      AndroidNotificationChannel(
        _channelWarning,
        '店舗報知（注意）',
        description: '優先度40〜79の注意報知',
        importance: Importance.high,
        playSound: true,
        sound: UriAndroidNotificationSound(_soundRingtone),
        enableVibration: true,
        vibrationPattern: Int64List.fromList(_vibWarning),
      ),
    );
    await androidPlugin?.createNotificationChannel(
      AndroidNotificationChannel(
        _channelNormal,
        '店舗報知（通常）',
        description: '優先度40未満の通常報知',
        importance: Importance.high,
        playSound: true,
        enableVibration: true,
        vibrationPattern: Int64List.fromList(_vibNormal),
      ),
    );

    _ready = true;
  }

  /// 表示用タイトル（帯ラベル付き）。本文は変更しない。
  String displayTitle(AlertEvent event) {
    final label = AlertBands.labelFor(AlertBands.of(event.priority));
    return label == null ? event.title : '$label${event.title}';
  }

  Future<void> showAlert(AlertEvent event) async {
    if (!_ready) await init();

    final band = AlertBands.of(event.priority);
    final title = displayTitle(event);
    final id = event.eventId.hashCode & 0x7fffffff;

    await _post(id, title, event, band);

// 緊急帯のみ: 見逃し対策として同一通知を一定間隔で再通知する。
// 同一 ID で再投稿すると端末側で再アラート（再ミラー）される。
    if (band == AlertBand.emergency) {
      _startEmergencyRepeat(id, title, event);
    }
  }

  Future<void> _post(
    int id,
    String title,
    AlertEvent event,
    AlertBand band,
  ) async {
    final androidDetails = switch (band) {
      AlertBand.emergency => AndroidNotificationDetails(
          _channelEmergency,
          '店舗報知（緊急）',
          channelDescription: '優先度80以上の緊急報知。アラーム音＋再通知あり',
          icon: '@drawable/ic_stat_muse',
          largeIcon: const DrawableResourceAndroidBitmap('@drawable/ic_app_icon'),
          color: AlertBands.colorFor(AlertBand.emergency),
          colorized: true,
          importance: Importance.max,
          priority: Priority.max,
          category: AndroidNotificationCategory.alarm,
          playSound: true,
          sound: const UriAndroidNotificationSound(_soundAlarm),
          enableVibration: true,
          vibrationPattern: Int64List.fromList(_vibEmergency),
          onlyAlertOnce: false,
          styleInformation: BigTextStyleInformation(
            event.message,
            contentTitle: title,
          ),
        ),
      AlertBand.warning => AndroidNotificationDetails(
          _channelWarning,
          '店舗報知（注意）',
          channelDescription: '優先度40〜79の注意報知',
          icon: '@drawable/ic_stat_muse',
          largeIcon: const DrawableResourceAndroidBitmap('@drawable/ic_app_icon'),
          color: AlertBands.colorFor(AlertBand.warning),
          importance: Importance.high,
          priority: Priority.high,
          playSound: true,
          sound: const UriAndroidNotificationSound(_soundRingtone),
          enableVibration: true,
          vibrationPattern: Int64List.fromList(_vibWarning),
          styleInformation: BigTextStyleInformation(
            event.message,
            contentTitle: title,
          ),
        ),
      AlertBand.normal => AndroidNotificationDetails(
          _channelNormal,
          '店舗報知（通常）',
          channelDescription: '優先度40未満の通常報知',
          icon: '@drawable/ic_stat_muse',
          largeIcon: const DrawableResourceAndroidBitmap('@drawable/ic_app_icon'),
          color: AlertBands.colorFor(AlertBand.normal),
          importance: Importance.high,
          priority: Priority.high,
          playSound: true,
          enableVibration: true,
          vibrationPattern: Int64List.fromList(_vibNormal),
          styleInformation: BigTextStyleInformation(
            event.message,
            contentTitle: title,
          ),
        ),
    };

    await _plugin.show(
      id,
      title,
      event.message,
      NotificationDetails(
        android: androidDetails,
        iOS: const DarwinNotificationDetails(
          presentAlert: true,
          presentSound: true,
        ),
      ),
      payload: event.ruleId,
    );
  }

  void _startEmergencyRepeat(int id, String title, AlertEvent event) {
    _repeatTimers[id]?.cancel();
    var count = 0;
    _repeatTimers[id] = Timer.periodic(emergencyRepeatInterval, (timer) {
      count++;
      if (count > emergencyRepeatMax) {
        timer.cancel();
        _repeatTimers.remove(id);
        return;
      }
// 再通知はベストエフォート（失敗しても本通知には影響しない）
      _post(id, title, event, AlertBand.emergency).catchError((_) {});
    });
  }

  /// 再通知の停止（将来の「確認済み」導線から呼ぶ想定）。
  Future<void> cancelRepeat(String eventId) async {
    final id = eventId.hashCode & 0x7fffffff;
    _repeatTimers[id]?.cancel();
    _repeatTimers.remove(id);
  }
}
