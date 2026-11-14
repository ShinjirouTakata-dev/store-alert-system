/// ranging（BLEスキャン）の健全性を監視する純粋ロジック（単体テスト対象）。
///
/// flutter_beacon の ranging は、画面消灯・Bluetoothスタックの状態・
/// メーカー独自の省電力などで、エラー終了したり無言で結果が返って
/// こなくなったりすることがある。このクラスは「スキャン中であるべき
/// なのにハートビートが途絶えた／エラーになった」状態を検出し、
/// 呼び出し側に ranging の張り直しを促す。
///
/// ハートビートは ranging の結果コールバック（ビーコン0件の結果を含む）
/// を指す。タグが近くに無くても結果自体は周期的に返るため、
/// 「結果が来ない」ことと「タグが居ない」ことを区別できる。
class ScanWatchdog {
  ScanWatchdog({
    this.staleAfter = const Duration(seconds: 12),
    this.errorCooldown = const Duration(seconds: 3),
  });

  /// 最終ハートビートからこの時間を超えたら無音停止とみなす。
  /// ranging の結果は通常1秒前後ごとに返る前提。
  final Duration staleAfter;

  /// エラー発生後、再開を促すまでのクールダウン（即時再開ループ防止）。
  final Duration errorCooldown;

  bool _active = false;
  DateTime? _lastHeartbeat;
  DateTime? _lastErrorAt;

  bool get isActive => _active;

  void start(DateTime now) {
    _active = true;
    _lastHeartbeat = now;
    _lastErrorAt = null;
  }

  void stop() {
    _active = false;
    _lastErrorAt = null;
  }

  /// ranging の結果が1件返るたびに呼ぶ（ビーコン0件の結果でもよい）。
  /// 結果が届いている＝ストリームは生きているので、エラー状態も解除する。
  void heartbeat(DateTime now) {
    if (!_active) return;
    _lastHeartbeat = now;
    _lastErrorAt = null;
  }

  /// ranging ストリームのエラー／終了時に呼ぶ。
  void error(DateTime now) {
    if (!_active) return;
    _lastErrorAt = now;
  }

  /// ranging を張り直すべきなら true。
  bool shouldRestart(DateTime now) {
    if (!_active) return false;
    final err = _lastErrorAt;
    if (err != null) {
      return now.difference(err) >= errorCooldown;
    }
    final hb = _lastHeartbeat;
    if (hb == null) return false;
    return now.difference(hb) > staleAfter;
  }

  /// 張り直しが完了したら呼ぶ（状態をリセットする）。
  void restarted(DateTime now) {
    _lastHeartbeat = now;
    _lastErrorAt = null;
  }
}
