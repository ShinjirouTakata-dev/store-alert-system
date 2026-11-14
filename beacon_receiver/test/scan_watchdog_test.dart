import 'package:beacon_receiver_app/scan_watchdog.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('ScanWatchdog', () {
    final t0 = DateTime(2026, 11, 14, 10, 0, 0);

    test('start 前は再開を促さない', () {
      final w = ScanWatchdog();
      expect(w.shouldRestart(t0.add(const Duration(minutes: 1))), isFalse);
    });

    test('開始直後は再開不要', () {
      final w = ScanWatchdog();
      w.start(t0);
      expect(w.shouldRestart(t0), isFalse);
      expect(w.shouldRestart(t0.add(const Duration(seconds: 5))), isFalse);
    });

    test('ハートビートが続く限り再開不要', () {
      final w = ScanWatchdog();
      w.start(t0);
      for (var i = 1; i <= 12; i++) {
        w.heartbeat(t0.add(Duration(seconds: i * 5)));
      }
      expect(w.shouldRestart(t0.add(const Duration(seconds: 65))), isFalse);
    });

    test('ハートビート途絶で再開を促す', () {
      final w = ScanWatchdog(staleAfter: const Duration(seconds: 12));
      w.start(t0);
      w.heartbeat(t0.add(const Duration(seconds: 1)));
      expect(w.shouldRestart(t0.add(const Duration(seconds: 10))), isFalse);
      expect(w.shouldRestart(t0.add(const Duration(seconds: 14))), isTrue);
    });

    test('エラー後はクールダウン経過で再開を促す', () {
      final w = ScanWatchdog(errorCooldown: const Duration(seconds: 3));
      w.start(t0);
      w.error(t0.add(const Duration(seconds: 1)));
      expect(w.shouldRestart(t0.add(const Duration(seconds: 2))), isFalse);
      expect(w.shouldRestart(t0.add(const Duration(seconds: 5))), isTrue);
    });

    test('エラー後にハートビートが戻れば再開不要', () {
      final w = ScanWatchdog(errorCooldown: const Duration(seconds: 3));
      w.start(t0);
      w.error(t0.add(const Duration(seconds: 1)));
      w.heartbeat(t0.add(const Duration(seconds: 2)));
      expect(w.shouldRestart(t0.add(const Duration(seconds: 10))), isFalse);
    });

    test('停止中は再開を促さない', () {
      final w = ScanWatchdog();
      w.start(t0);
      w.stop();
      expect(w.shouldRestart(t0.add(const Duration(minutes: 5))), isFalse);
    });

    test('restarted で状態がリセットされる', () {
      final w = ScanWatchdog(staleAfter: const Duration(seconds: 12));
      w.start(t0);
      final t1 = t0.add(const Duration(seconds: 30));
      expect(w.shouldRestart(t1), isTrue);
      w.restarted(t1);
      expect(w.shouldRestart(t1.add(const Duration(seconds: 5))), isFalse);
      // 再び途絶えれば再度促す
      expect(w.shouldRestart(t1.add(const Duration(seconds: 20))), isTrue);
    });
  });
}
