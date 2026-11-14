import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:store_alert_app/services/scene_scheduler.dart';

void main() {
  group('シーン定義', () {
    test('別シーン総数は100以上', () {
      expect(kSceneCount, greaterThanOrEqualTo(100));
    });

    test('シーン名は全て一意', () {
      final names = kSceneDefs.map((d) => d.name).toSet();
      expect(names.length, kSceneDefs.length);
    });

    test('パターン id は全て一意', () {
      final ids = kScenePatterns.map((p) => p.id).toSet();
      expect(ids.length, kScenePatterns.length);
    });

    test('各シーンのキャプションは2〜8個', () {
      for (final d in kSceneDefs) {
        expect(d.captions.length, inInclusiveRange(2, 8), reason: d.name);
      }
    });

    test('rare パターンは6件（star 3 + music 3）', () {
      expect(kScenePatterns.where((p) => p.rare).length, 6);
    });

    test('special シーンが20件以上ある', () {
      expect(kSceneDefs.where((d) => d.isSpecial).length,
          greaterThanOrEqualTo(20));
    });

    test('全ての時間帯に通常候補が最低1件ある', () {
      for (var h = 0; h < 24; h++) {
        expect(
          kScenePatterns.any(
              (p) => !p.rare && !p.isSpecial && p.bands.contains(h)),
          isTrue,
          reason: '$h時台の通常パターンがない',
        );
      }
    });
  });

  group('special（その日だけ）', () {
    Set<String> scenesOn(DateTime d) =>
        SceneScheduler.specialPatternsFor(d).map((p) => p.scene).toSet();

    test('元日は osechi / kagami_mochi / sunrise のみ', () {
      expect(scenesOn(DateTime(2027, 1, 1)),
          {'osechi', 'kagami_mochi', 'sunrise'});
    });

    test('元日の pick は special のみで、osechi と sunrise が出現する', () {
      final rng = Random(11);
      final seen = <String>{};
      for (var i = 0; i < 300; i++) {
        final p = SceneScheduler.pick(DateTime(2027, 1, 1, 12), rng);
        expect(p.isSpecial, isTrue, reason: p.id);
        seen.add(p.scene);
      }
      expect(seen, containsAll(['osechi', 'sunrise']));
    });

    test('節分は setsubun / ehomaki', () {
      expect(scenesOn(DateTime(2027, 2, 3)), {'setsubun', 'ehomaki'});
    });

    test('大晦日は toshikoshi / joya で、夜の pick に joya が出現する', () {
      expect(scenesOn(DateTime(2026, 12, 31)), {'toshikoshi', 'joya'});
      final rng = Random(31);
      final seen = <String>{};
      for (var i = 0; i < 300; i++) {
        final p = SceneScheduler.pick(DateTime(2026, 12, 31, 22), rng);
        expect(p.isSpecial, isTrue, reason: p.id);
        seen.add(p.scene);
      }
      expect(seen, contains('joya'));
    });

    test('お月見は旧暦8/15（2026年は9/25、2025年は10/6）に tsukimi', () {
      // 旧暦変換（アプリの JapaneseCalendar）で検証済みの日付
      expect(scenesOn(DateTime(2026, 9, 25)), contains('tsukimi'));
      expect(scenesOn(DateTime(2025, 10, 6)), contains('tsukimi'));
      // 前日は旧暦8/14なので tsukimi は出ない
      expect(scenesOn(DateTime(2026, 9, 24)), isNot(contains('tsukimi')));
    });

    test('成人の日は1月第2月曜（2027年は1/11）', () {
      expect(scenesOn(DateTime(2027, 1, 11)), contains('seijin'));
      expect(scenesOn(DateTime(2027, 1, 12)), isNot(contains('seijin')));
    });

    test('母の日は5月第2日曜（2026年は5/10）', () {
      expect(scenesOn(DateTime(2026, 5, 10)), contains('hahanohi'));
    });

    test('盆踊りは8/13〜8/16', () {
      expect(scenesOn(DateTime(2026, 8, 14)), contains('bonodori'));
      expect(scenesOn(DateTime(2026, 8, 17)), isNot(contains('bonodori')));
    });
  });

  group('pick（通常日）', () {
    test('レア出現率は 4% 前後（1%〜9% の範囲）', () {
      final rng = Random(42);
      final noon = DateTime(2026, 11, 14, 12); // special の無い日
      var rareCount = 0;
      const trials = 10000;
      for (var i = 0; i < trials; i++) {
        if (SceneScheduler.pick(noon, rng).rare) rareCount++;
      }
      final rate = rareCount / trials;
      expect(rate, greaterThan(0.01));
      expect(rate, lessThan(0.09));
    });

    test('recent に全候補を入れても例外なく何か返る', () {
      final rng = Random(7);
      final allIds = kScenePatterns.map((p) => p.id).toSet();
      final p = SceneScheduler.pick(
        DateTime(2026, 11, 14, 12),
        rng,
        recentIds: allIds,
      );
      expect(allIds, contains(p.id));
    });

    test('深夜3時: rare でなければ bands に 3 を含むパターンのみ', () {
      for (final seed in [1, 2, 3, 42, 99, 1234]) {
        final rng = Random(seed);
        for (var i = 0; i < 50; i++) {
          final p = SceneScheduler.pick(DateTime(2026, 11, 14, 3), rng);
          expect(
            p.rare || p.bands.contains(3),
            isTrue,
            reason: 'seed=$seed で時間帯外のパターン ${p.id} が返った',
          );
        }
      }
    });

    test('7月の昼は冬シーンが出ない（季節プール）', () {
      final rng = Random(7);
      for (var i = 0; i < 300; i++) {
        final p = SceneScheduler.pick(DateTime(2026, 7, 15, 12), rng);
        if (p.rare) continue;
        expect(p.isSpecial, isFalse);
        expect(p.season == null || p.season == Season.summer, isTrue,
            reason: p.id);
      }
    });

    test('1月の昼は夏シーンが出ない（季節プール）', () {
      final rng = Random(8);
      for (var i = 0; i < 300; i++) {
        final p = SceneScheduler.pick(DateTime(2026, 1, 20, 12), rng);
        if (p.rare) continue;
        expect(p.season == null || p.season == Season.winter, isTrue,
            reason: p.id);
      }
    });
  });
}
