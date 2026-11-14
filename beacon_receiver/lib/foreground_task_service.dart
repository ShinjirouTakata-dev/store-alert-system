import 'package:flutter_foreground_task/flutter_foreground_task.dart';

/// フォアグラウンドサービス（常駐通知）でアプリプロセスを維持し、
/// BLEスキャンが画面オフ／バックグラウンドでも継続する基盤。
/// store_alert_app（ブロック②）で導入したパターンの流用。
///
/// 分担：
/// - サービス側（別アイソレート）はプロセス維持と常駐通知のみ。
///   スキャン本体はメインアイソレートの ReceiverRuntime が担い、
///   ウォッチドッグで ranging の無音停止・エラー終了から自動復帰する。
/// - 端末再起動後は autoRunOnBoot でサービスが自動復帰する
///   （TaskStarter.system）。ただしスキャン本体はメイン側のため、
///   再起動後にアプリを開いた時点で「前回スキャン中だった」設定を
///   見て自動再開する（main.dart の自動再開）。電源OFF中は対象外。
/// - サービスが想定外に終了した場合、プラグインの RestartReceiver が
///   自動再起動する（Manifest で stopWithTask="false" のため、
///   最近使ったアプリ一覧から消してもサービスは継続・復帰する）。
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
        // 端末再起動・アプリ更新後にサービスを自動復帰させる。
        autoRunOnBoot: true,
        autoRunOnMyPackageReplaced: true,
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

  static Future<bool> isRunning() async {
    try {
      return await FlutterForegroundTask.isRunningService;
    } catch (_) {
      return false;
    }
  }

  /// 電池最適化の除外状態。除 外されている間は Doze の影響を受けにくい。
  static Future<bool> isIgnoringBatteryOptimizations() async {
    try {
      return await FlutterForegroundTask.isIgnoringBatteryOptimizations;
    } catch (_) {
      return false;
    }
  }

  /// 電池最適化の除外をユーザーに求める（OSのダイアログ／設定画面が開く）。
  static Future<bool> requestIgnoreBatteryOptimization() async {
    try {
      return await FlutterForegroundTask.requestIgnoreBatteryOptimization();
    } catch (_) {
      return false;
    }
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
  Future<void> onStart(DateTime timestamp, TaskStarter starter) async {
    if (starter == TaskStarter.system) {
      // 再起動・想定外終了からの自動復帰。スキャン本体はメイン側のため、
      // アプリを開いた時点で自動再開される旨を通知文面で知らせる。
      try {
        FlutterForegroundTask.updateService(
          notificationTitle: 'ビーコン受信（サービス再開）',
          notificationText: 'アプリを開くとスキャンを自動再開します',
        );
      } catch (_) {}
    }
  }

  @override
  void onRepeatEvent(DateTime timestamp) {}

  @override
  Future<void> onDestroy(DateTime timestamp) async {}
}
