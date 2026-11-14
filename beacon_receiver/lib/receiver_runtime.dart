import 'dart:async';

import 'aggregator.dart';
import 'beacon_scanner.dart';
import 'bridge_client.dart';
import 'foreground_task_service.dart';
import 'scan_watchdog.dart';
import 'settings.dart';

/// 受信機の実行時制御：フォアグラウンドサービス＋ranging＋集約＋送信を
/// ひとまとめに管理し、ライフサイクルをサービスに結びつける。
///
/// - 開始：FGサービス起動 → ranging 開始 → 5秒ごとの送信、を開始する。
/// - ウォッチドッグ：ranging のハートビート（結果コールバック）を監視し、
///   無音停止・エラー終了を検出したら ranging を張り直す。あわせて
///   FGサービスが落ちていたら起動し直す。
/// - 停止：送信キューを破棄せず保持したまま全て止める（手動停止用）。
class ReceiverRuntime {
  ReceiverRuntime({required this.settings, required this.aggregator});

  final ReceiverSettings settings;
  final ScanAggregator aggregator;
  final BeaconScanner scanner = BeaconScanner();
  final BridgeClient bridge = BridgeClient();
  final ScanWatchdog watchdog = ScanWatchdog();

  /// 状態が変わったら UI を再描画するためのコールバック。
  void Function()? onChanged;

  bool isScanning = false;
  String statusText = '停止中';
  DateTime? lastSentAt;

  /// ranging を張り直した回数（ウォッチドッグの発動回数）。
  int restartCount = 0;

  /// 送信に失敗したバッチ（メモリ保持し次回tickで先に再送する簡易キュー）
  final List<List<Map<String, dynamic>>> _pending = [];
  static const int _maxPending = 20;
  int get pendingCount => _pending.length;

  StreamSubscription<TagSighting>? _scanSub;
  Timer? _flushTimer;
  Timer? _watchdogTimer;
  int _tick = 0;

  Future<void> start() async {
    if (isScanning) return;
    await ForegroundTaskService.start(zoneId: settings.zoneId);
    scanner.onRangingResult =
        () => watchdog.heartbeat(DateTime.now());
    watchdog.start(DateTime.now());
    _startRanging();
    _flushTimer =
        Timer.periodic(const Duration(seconds: 5), (_) => _flush());
    _watchdogTimer =
        Timer.periodic(const Duration(seconds: 2), (_) => _onWatchdogTick());
    isScanning = true;
    statusText = 'スキャン開始（ゾーン: ${settings.zoneId}）';
    settings.scanWasActive = true;
    await settings.save();
    _notify();
  }

  /// 停止する。[markInactive] が false のときは scanWasActive を
  /// false にしない（監視スケジュールの時間外停止など、「監視ON
  /// （armed）」のまま待機させる停止に使う）。
  Future<void> stop({bool markInactive = true}) async {
    _watchdogTimer?.cancel();
    _watchdogTimer = null;
    _flushTimer?.cancel();
    _flushTimer = null;
    await _scanSub?.cancel();
    _scanSub = null;
    await scanner.stop();
    watchdog.stop();
    await ForegroundTaskService.stop();
    isScanning = false;
    statusText = '停止中';
    if (markInactive) {
      settings.scanWasActive = false;
    }
    await settings.save();
    _notify();
  }

  void _startRanging() {
    _scanSub = scanner.scan(settings.targetUuid).listen(
      (sighting) {
        aggregator.add(sighting);
        _notify();
      },
      onError: (Object e) {
        watchdog.error(DateTime.now());
        statusText = 'スキャンエラー（自動再開します）: $e';
        _notify();
      },
      onDone: () {
        // ストリームが予期せず閉じた場合も無音停止として扱う。
        watchdog.error(DateTime.now());
      },
    );
  }

  Future<void> _onWatchdogTick() async {
    if (!isScanning) return;
    _tick++;
    final now = DateTime.now();
    if (watchdog.shouldRestart(now)) {
      await _scanSub?.cancel();
      _scanSub = null;
      await scanner.stop();
      watchdog.restarted(now);
      restartCount++;
      _startRanging();
      statusText = 'スキャンを自動再開しました（$restartCount 回目）';
      _notify();
    }
    // 約16秒ごとにサービスの生存も確認し、落ちていたら起動し直す。
    if (_tick % 8 == 0) {
      final running = await ForegroundTaskService.isRunning();
      if (!running && isScanning) {
        await ForegroundTaskService.start(zoneId: settings.zoneId);
      }
    }
  }

  Future<void> _flush() async {
    // 失敗分の再送を先に行う
    while (_pending.isNotEmpty) {
      final ok =
          await bridge.postBatch(settings, _pending.first, DateTime.now());
      if (!ok) {
        statusText = '再送失敗（保持中）';
        _notify();
        return;
      }
      _pending.removeAt(0);
    }
    final readings = aggregator.buildBatchReadings();
    if (readings.isEmpty) return;
    final ok = await bridge.postBatch(settings, readings, DateTime.now());
    if (ok) {
      lastSentAt = DateTime.now();
      statusText = '送信OK ${lastSentAt!.toIso8601String()}';
      ForegroundTaskService.updateText(
          'ゾーン: ${settings.zoneId}／タグ ${aggregator.tagCount} 件受信中');
    } else {
      if (_pending.length < _maxPending) _pending.add(readings);
      statusText = '送信失敗（次回再送します）';
    }
    _notify();
  }

  void _notify() => onChanged?.call();

  void dispose() {
    _watchdogTimer?.cancel();
    _flushTimer?.cancel();
    _scanSub?.cancel();
  }
}
