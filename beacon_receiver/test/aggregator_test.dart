import 'package:beacon_receiver_app/aggregator.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('ScanAggregator', () {
    test('タグごとに最大RSSIへ集約される', () {
      final agg = ScanAggregator();
      final t0 = DateTime(2026, 11, 14, 10, 0, 0);
      agg.add(TagSighting(
          uuid: 'UUID-A', major: 1, minor: 1001, rssi: -70, seenAt: t0));
      agg.add(TagSighting(
          uuid: 'UUID-A',
          major: 1,
          minor: 1001,
          rssi: -55,
          seenAt: t0.add(const Duration(seconds: 2))));
      agg.add(TagSighting(
          uuid: 'UUID-A',
          major: 1,
          minor: 1002,
          rssi: -80,
          seenAt: t0.add(const Duration(seconds: 1))));

      final batch = agg.buildBatchReadings();
      expect(batch, hasLength(2));
      expect(batch[0]['minor'], 1001);
      expect(batch[0]['rssi'], -55);
      expect(batch[1]['minor'], 1002);
      expect(batch[0]['emergency'], isFalse);
    });

    test('自分のタグは送信バッチから除外される（表示には残る）', () {
      final agg = ScanAggregator()..ownMinor = 1001;
      final t0 = DateTime(2026, 11, 14, 10, 0, 0);
      // 自分のタグは常時最強で受信される想定
      agg.add(TagSighting(
          uuid: 'UUID-A', major: 1, minor: 1001, rssi: -35, seenAt: t0));
      agg.add(TagSighting(
          uuid: 'UUID-A', major: 1, minor: 1002, rssi: -70, seenAt: t0));

      final batch = agg.buildBatchReadings();
      expect(batch, hasLength(1));
      expect(batch.single['minor'], 1002);
      // 表示用には自分のタグも残る
      expect(agg.latestByTag().map((t) => t.minor), containsAll([1001, 1002]));
      expect(agg.isOwnTag(agg.latestByTag().first), isTrue);
    });

    test('除外OFFなら自分のタグも送信される', () {
      final agg = ScanAggregator()
        ..ownMinor = 1001
        ..excludeOwnTag = false;
      final t0 = DateTime(2026, 11, 14, 10, 0, 0);
      agg.add(TagSighting(
          uuid: 'UUID-A', major: 1, minor: 1001, rssi: -35, seenAt: t0));
      expect(agg.buildBatchReadings(), hasLength(1));
    });

    test('自分のタグ未設定なら何も除外されない', () {
      final agg = ScanAggregator();
      final t0 = DateTime(2026, 11, 14, 10, 0, 0);
      agg.add(TagSighting(
          uuid: 'UUID-A', major: 1, minor: 1001, rssi: -35, seenAt: t0));
      expect(agg.buildBatchReadings(), hasLength(1));
    });

    test('保持期間を過ぎた受信は落ちる', () {
      final agg =
          ScanAggregator(retention: const Duration(seconds: 10));
      final t0 = DateTime(2026, 11, 14, 10, 0, 0);
      agg.add(TagSighting(
          uuid: 'UUID-A', major: 1, minor: 1001, rssi: -60, seenAt: t0));
      agg.add(TagSighting(
          uuid: 'UUID-A',
          major: 1,
          minor: 1002,
          rssi: -60,
          seenAt: t0.add(const Duration(seconds: 20))));
      final batch = agg.buildBatchReadings();
      expect(batch, hasLength(1));
      expect(batch.single['minor'], 1002);
    });
  });
}
