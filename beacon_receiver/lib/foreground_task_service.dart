import 'package:flutter_foreground_task/flutter_foreground_task.dart';

/// フォアグラウンドサービス（常駐通知）でアプリプロセスを維持し、
/// BLEスキャンが画面オフ／バックグラウンドでも継続しやすくする基盤。
/// store_alert_app（ブロック②）で導入したパターンの流用。
///
/// スキャン自体はメインアイソレートの BeaconScanner が担い、
/// サービス側はプロセス維持と常駐通知の文面更新のみを行う。
/// （実機でのバックグラウンドスキャン挙動はPOCで確認する。DESIGN.md参照）
class ForegroundTaskService {
  ForegroundTaskService._();

  static const int _serviceId = 257;

  static void init() {
    FlutterForegroundTask.init(
      androidNotificationOptions: AndroidNotificationOptions(
        channelId: 'beacon_receiver_fg_service',
        channelName: 'ビーコン受信（常駐）',
        channelDescription: 'BLEスキャンを維持するための常駐通知',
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

  static Future<void> start({required String zoneId}) async {
    try {
      final permission =
          await FlutterForegroundTask.checkNotificationPermission();
      if (permission != NotificationPermission.granted) {
        await FlutterForegroundTask.requestNotificationPermission();
      }
      if (await FlutterForegroundTask.isRunningService) return;
      await FlutterForegroundTask.startService(
        serviceId: _serviceId,
        notificationTitle: 'ビーコン受信中',
        notificationText: 'ゾーン: $zoneId でスキャンしています',
        callback: _startCallback,
      );
    } catch (_) {
      // サービスが起動できなくてもアプリ自体は継続する
    }
  }

  static Future<void> stop() async {
    try {
      if (await FlutterForegroundTask.isRunningService) {
        await FlutterForegroundTask.stopService();
      }
    } catch (_) {}
  }

  static void updateText(String text) {
    try {
      FlutterForegroundTask.updateService(
        notificationTitle: 'ビーコン受信中',
        notificationText: text,
      );
    } catch (_) {}
  }
}

@pragma('vm:entry-point')
void _startCallback() {
  FlutterForegroundTask.setTaskHandler(_BeaconTaskHandler());
}

class _BeaconTaskHandler extends TaskHandler {
  @override
  Future<void> onStart(DateTime timestamp, TaskStarter starter) async {}

  @override
  void onRepeatEvent(DateTime timestamp) {}

  @override
  Future<void> onDestroy(DateTime timestamp) async {}
}
