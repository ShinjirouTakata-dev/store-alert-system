import 'package:flutter_test/flutter_test.dart';
import 'package:store_alert_app/services/japanese_calendar.dart';

void main() {
  group('旧暦変換', () {
    test('2026-11-14 は旧暦10月6日', () {
      final lunar = JapaneseCalendar.lunarFromSolar(DateTime(2026, 11, 14));
      expect(lunar, isNotNull);
      expect(lunar!.month, 10);
      expect(lunar.day, 6);
    });

    test('旧暦元日ちょうど（2026-02-17 = 1月1日）', () {
      final lunar = JapaneseCalendar.lunarFromSolar(DateTime(2026, 2, 17));
      expect(lunar!.month, 1);
      expect(lunar.day, 1);
    });

    test('元日より前は前年の旧暦年（2026-01-10 は 2025年側）', () {
      // 2025年の旧暦: 元日 1/29、閏6月。2026-01-10 は旧暦11月22日。
      final lunar = JapaneseCalendar.lunarFromSolar(DateTime(2026, 1, 10));
      expect(lunar, isNotNull);
      expect(lunar!.month, 11);
      expect(lunar.day, 22);
    });

    test('テーブル範囲外は null', () {
      expect(JapaneseCalendar.lunarFromSolar(DateTime(2019, 6, 1)), isNull);
      expect(JapaneseCalendar.lunarFromSolar(DateTime(2041, 6, 1)), isNull);
    });
  });

  group('六曜', () {
    test('2026-11-14 → 先負（旧暦10/6: (10+6)%6=4）', () {
      expect(JapaneseCalendar.rokuyo(DateTime(2026, 11, 14)), '先負');
    });

    test('旧暦1月1日 → 先勝（(1+1)%6=2）', () {
      expect(JapaneseCalendar.rokuyo(DateTime(2026, 2, 17)), '先勝');
    });

    test('範囲外は null', () {
      expect(JapaneseCalendar.rokuyo(DateTime(2019, 6, 1)), isNull);
    });
  });

  group('二十四節気', () {
    test('2026-11-14 → 19・立冬', () {
      final s = JapaneseCalendar.sekki(DateTime(2026, 11, 14));
      expect(s.index, 19);
      expect(s.name, '立冬');
    });

    test('2026-02-04 → 1・立春（当日ちょうど）', () {
      final s = JapaneseCalendar.sekki(DateTime(2026, 2, 4));
      expect(s.index, 1);
      expect(s.name, '立春');
    });

    test('2026-01-10 → 23・小寒', () {
      final s = JapaneseCalendar.sekki(DateTime(2026, 1, 10));
      expect(s.index, 23);
      expect(s.name, '小寒');
    });

    test('2026-01-03 → 前年の冬至（22）が継続', () {
      final s = JapaneseCalendar.sekki(DateTime(2026, 1, 3));
      expect(s.index, 22);
      expect(s.name, '冬至');
    });

    test('2026-12-22 → 22・冬至（当日ちょうど）', () {
      final s = JapaneseCalendar.sekki(DateTime(2026, 12, 22));
      expect(s.index, 22);
      expect(s.name, '冬至');
    });
  });
}
