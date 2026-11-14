import 'dart:async';

import 'package:flutter_foreground_task/flutter_foreground_task.dart';

import 'ws_service.dart';

/// フォアグラウンドサービス（常駐通知）でアプリプロセスを維持し、
/// メインアイソレートの [WsService] の WebSocket 接続が画面オフ／
/// バックグラウンドでも切断されにくくするための基盤。
///
/// 設計方針:
/// - WebSocket 自体は従来どおりメイン側の WsService が担う
///   （購読フィルタ・再接続・ping の既存フローを二重化しない）。
/// - サービス側はプロセス維持と常駐通知の文面更新のみを行う。
/// - 接続状態が変わるたびに [updateConnectionState] で常駐通知へ反映する。
class ForegroundTaskService {
  ForegroundTaskService._();

  static const int _serviceId = 256;
  static String _lastText = '';

  /// サービス初期化（main の runApp 前に1回呼ぶ）。
  static void init() {
    FlutterForegroundTask.init(
      androidNotificationOptions: AndroidNotificationOptions(
        channelId: 'store_alert_fg_service',
        channelName: '店舗報知（常駐）',
        channelDescription: '報知の接続を維持するための常駐通知',
        channelImportance: NotificationChannelImportance.LOW,
        priority: NotificationPriority.LOW,
      ),
      iosNotificationOptions: const IOSNotificationOptions(
        showNotification: false,
        playSound: false,
      ),
      foregroundTaskOptions: ForegroundTaskOptions(
        eventAction: ForegroundTaskEventAction.repeat(30000),
        autoRunOnBoot: false,
        autoRunOnMyPackageReplaced: false,
        allowWakeLock: true,
        allowWifiLock: true,
      ),
    );
  }

  /// サービス開始。通知権限が無い場合は要求する。
  static Future<void> start() async {
    try {
      final permission =
          await FlutterForegroundTask.checkNotificationPermission();
      if (permission != NotificationPermission.granted) {
        await FlutterForegroundTask.requestNotificationPermission();
      }
      if (await FlutterForegroundTask.isRunningService) return;
      await FlutterForegroundTask.startService(
        serviceId: _serviceId,
        notificationTitle: '店舗報知',
        notificationText: '中継サーバへ接続中…',
        callback: _startCallback,
      );
    } catch (_) {
      // サービスが起動できなくてもアプリ自体は継続する（従来動作）
    }
  }

  static Future<void> stop() async {
    try {
      if (await FlutterForegroundTask.isRunningService) {
        await FlutterForegroundTask.stopService();
      }
    } catch (_) {}
  }

  /// WsService の状態変化を常駐通知の文面へ反映する。
  static void updateConnectionState(
    ConnectionState state, {
    String? latestTitle,
  }) {
    final text = switch (state) {
      ConnectionState.connected =>
        latestTitle == null ? '接続中：報知を待機しています' : '接続中：最新「$latestTitle」',
      ConnectionState.connecting => '中継サーバへ接続中…',
      ConnectionState.error => '接続エラー：再接続を試みています',
      ConnectionState.disconnected => '未接続：再接続を試みています',
    };
    if (text == _lastText) return;
    _lastText = text;
    // 常駐通知の更新はベストエフォート（失敗しても接続維持に影響しない）
    unawaited(
      FlutterForegroundTask.updateService(
        notificationTitle: '店舗報知',
        notificationText: text,
      ).then((_) => true).catchError((_) => false),
    );
  }
}

/// フォアグラウンドタスクのエントリポイント（別アイソレートで実行）。
@pragma('vm:entry-point')
void _startCallback() {
  FlutterForegroundTask.setTaskHandler(_KeepAliveTaskHandler());
}

/// プロセス維持専用ハンドラ。実通信はメイン側 WsService が担うため、
/// ここでは定期イベントで生存を確認するだけに留める。
class _KeepAliveTaskHandler extends TaskHandler {
  @override
  Future<void> onStart(DateTime timestamp, TaskStarter starter) async {}

  @override
  void onRepeatEvent(DateTime timestamp) {
    // 生存確認のみ（メイン側が切断していれば WsService が再接続する）
  }

  @override
  Future<void> onDestroy(DateTime timestamp) async {}

  @override
  void onReceiveData(Object data) {}

  @override
  void onNotificationPressed() {
    FlutterForegroundTask.launchApp('/');
  }
}
