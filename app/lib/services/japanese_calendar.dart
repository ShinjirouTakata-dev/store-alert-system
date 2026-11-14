import 'lunar_table.dart';

/// 旧暦・六曜・二十四節気の純粋ロジック。
///
/// 旧暦は [kLunarTable]（2020〜2040、Python lunardate の変換結果から生成）
/// を使ったテーブル引き。範囲外の日付は null を返す。
class JapaneseCalendar {
  JapaneseCalendar._();

  /// 太陽日から旧暦の (月, 日) を求める。テーブル範囲外は null。
  ///
  /// その年の旧暦元日（[LunarYearData.newYearMonth]/[LunarYearData.newYearDay]）
  /// からの日数差を monthDays で歩く。太陽日がその年の元日より前なら
  /// 前年の旧暦年に属するものとして扱う。
  ///
  /// 閏月は monthDays 内に「閏とする月の直後」へ挿入されている。月番号は
  /// 閏月要素をその月と同番号として数える（六曜計算の慣例どおり）。
  static ({int month, int day})? lunarFromSolar(DateTime date) {
    final d = DateTime(date.year, date.month, date.day);

    var lunarYear = date.year;
    var data = kLunarTable[lunarYear];
    if (data == null) return null;
    var newYear = DateTime(lunarYear, data.newYearMonth, data.newYearDay);
    if (d.isBefore(newYear)) {
      // この太陽日は前年の旧暦年に属する
      lunarYear -= 1;
      data = kLunarTable[lunarYear];
      if (data == null) return null;
      newYear = DateTime(lunarYear, data.newYearMonth, data.newYearDay);
      if (d.isBefore(newYear)) return null;
    }

    var diff = d.difference(newYear).inDays; // 0 = 旧暦1月1日
    var idx = 0;
    while (idx < data.monthDays.length && diff >= data.monthDays[idx]) {
      diff -= data.monthDays[idx];
      idx++;
    }
    if (idx >= data.monthDays.length) return null;

    // 月番号: 閏月要素（index == leapMonth）以降は、閏月ぶん index が
    // そのまま月番号になる（閏月要素自体は leapMonth と同番号）。
    final month =
        (data.leapMonth > 0 && idx >= data.leapMonth) ? idx : idx + 1;
    return (month: month, day: diff + 1);
  }

  static const _rokuyoNames = ['大安', '赤口', '先勝', '友引', '先負', '仏滅'];

  /// 六曜。(旧暦月 + 旧暦日) % 6 → 0:大安 1:赤口 2:先勝 3:友引 4:先負 5:仏滅。
  /// 旧暦が引けない日付は null。
  static String? rokuyo(DateTime date) {
    final lunar = lunarFromSolar(date);
    if (lunar == null) return null;
    return _rokuyoNames[(lunar.month + lunar.day) % 6];
  }

  /// 二十四節気の標準日テーブル（立春から順）。
  /// 日付は暦の目安で、年によって前後1日ずれることがある
  /// （天文計算ではなく固定テーブルで判定しているため）。
  static const _sekkiTable = <(int, int, String)>[
    (2, 4, '立春'), // 1
    (2, 19, '雨水'), // 2
    (3, 6, '啓蟄'), // 3
    (3, 21, '春分'), // 4
    (4, 5, '清明'), // 5
    (4, 20, '穀雨'), // 6
    (5, 6, '立夏'), // 7
    (5, 21, '小満'), // 8
    (6, 6, '芒種'), // 9
    (6, 21, '夏至'), // 10
    (7, 7, '小暑'), // 11
    (7, 23, '大暑'), // 12
    (8, 8, '立秋'), // 13
    (8, 23, '処暑'), // 14
    (9, 8, '白露'), // 15
    (9, 23, '秋分'), // 16
    (10, 8, '寒露'), // 17
    (10, 23, '霜降'), // 18
    (11, 7, '立冬'), // 19
    (11, 22, '小雪'), // 20
    (12, 7, '大雪'), // 21
    (12, 22, '冬至'), // 22
    (1, 6, '小寒'), // 23（年頭）
    (1, 20, '大寒'), // 24（年頭）
  ];

  /// 現在の節気。(index は立春=1 の通し番号 1..24, name は節気名)。
  /// 当日以前で直近に始まった節気を返す。1月6日より前は前年の
  /// 冬至（22）が継続しているものとして扱う。
  static ({int index, String name}) sekki(DateTime date) {
    final y = date.year;
    final d = DateTime(y, date.month, date.day);

    DateTime? bestStart;
    var bestIndex = 22;
    var bestName = '冬至';
    for (var i = 0; i < _sekkiTable.length; i++) {
      final (m, day, name) = _sekkiTable[i];
      final start = DateTime(y, m, day);
      if (!d.isBefore(start) &&
          (bestStart == null || start.isAfter(bestStart))) {
        bestStart = start;
        bestIndex = i + 1;
        bestName = name;
      }
    }
    return (index: bestIndex, name: bestName);
  }
}
