import 'package:beacon_receiver_app/monitor_window.dart';
import 'package:flutter_test/flutter_test.dart';

DateTime at(int h, int m) => DateTime(2026, 11, 16, h, m);

void main() {
  group('MonitorWindow', () {
    test('初期値（24時間）は常に含む', () {
      const w = MonitorWindow(startMin: 0, endMin: 1440);
      expect(w.isFullDay, isTrue);
      expect(w.contains(at(0, 0)), isTrue);
      expect(w.contains(at(3, 33)), isTrue);
      expect(w.contains(at(23, 59)), isTrue);
    });

    test('通常の時間帯（08:00-19:00）', () {
      const w = MonitorWindow(startMin: 480, endMin: 1140);
      expect(w.contains(at(7, 59)), isFalse);
      expect(w.contains(at(8, 0)), isTrue);
      expect(w.contains(at(18, 59)), isTrue);
      expect(w.contains(at(19, 0)), isFalse);
    });

    test('日跨ぎ（22:00-06:00）', () {
      const w = MonitorWindow(startMin: 1320, endMin: 360);
      expect(w.contains(at(21, 59)), isFalse);
      expect(w.contains(at(22, 0)), isTrue);
      expect(w.contains(at(5, 59)), isTrue);
      expect(w.contains(at(6, 0)), isFalse);
      expect(w.contains(at(12, 0)), isFalse);
    });

    test('format', () {
      expect(MonitorWindow.format(0), '00:00');
      expect(MonitorWindow.format(480), '08:00');
      expect(MonitorWindow.format(1440), '24:00');
    });
  });
}
