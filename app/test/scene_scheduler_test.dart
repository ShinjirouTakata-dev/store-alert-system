import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:store_alert_app/services/scene_scheduler.dart';

void main() {
  group('パターン定義', () {
    test('総数はちょうど100件', () {
      expect(kScenePatterns.length, 100);
    });

    test('id は全て一意', () {
      final ids = kScenePatterns.map((p) => p.id).toSet();
      expect(ids.length, kScenePatterns.length);
    });

    test('rare は6件（star 3 + music 3）', () {
      expect(kScenePatterns.where((p) => p.rare).length, 6);
    });

    test('全ての時間帯に通常パターンが最低1件ある', () {
      for (var h = 0; h < 24; h++) {
        expect(
          kScenePatterns.any((p) => !p.rare && p.bands.contains(h)),
          isTrue,
          reason: '$h時台の通常パターンがない',
        );
      }
    });
  });

  group('pick', () {
    test('レア出現率は 4% 前後（1%〜9% の範囲）', () {
      final rng = Random(42);
      final noon = DateTime(2026, 11, 14, 12);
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
      expect(p, isNotNull);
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

    test('昼12時: rare でなければ bands に 12 を含むパターンのみ', () {
      final rng = Random(2026);
      for (var i = 0; i < 200; i++) {
        final p = SceneScheduler.pick(DateTime(2026, 11, 14, 12), rng);
        expect(p.rare || p.bands.contains(12), isTrue);
      }
    });
  });
}
