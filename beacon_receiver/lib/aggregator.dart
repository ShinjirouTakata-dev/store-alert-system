/// スキャン結果の集約ロジック（純粋Dart・単体テスト対象）。
///
/// 受信した iBeacon をタグ（uuid/major/minor）ごとに保持し、
/// 送信タイミングで「直近ウィンドウ内の最大RSSI」を1件に集約する。
class TagSighting {
  TagSighting({
    required this.uuid,
    required this.major,
    required this.minor,
    required this.rssi,
    required this.seenAt,
  });

  final String uuid;
  final int major;
  final int minor;
  final int rssi;
  final DateTime seenAt;

  String get key => '${uuid.toLowerCase()}:$major:$minor';

  Map<String, dynamic> toJson() => {
        'uuid': uuid,
        'major': major,
        'minor': minor,
        'rssi': rssi,
        // 独自規格の緊急信号の判別は実機課題（DESIGN.md参照）。
        // 判別できるまでは常に false を送る。
        'emergency': false,
      };
}

class ScanAggregator {
  ScanAggregator({this.retention = const Duration(seconds: 30)});

  /// この期間より古い受信は集約対象から外す。
  final Duration retention;

  final Map<String, List<TagSighting>> _byTag = {};

  void add(TagSighting sighting) {
    final list = _byTag.putIfAbsent(sighting.key, () => []);
    list.add(sighting);
    _prune(sighting.seenAt);
  }

  void _prune(DateTime now) {
    final cutoff = now.subtract(retention);
    _byTag.removeWhere((_, list) {
      list.removeWhere((s) => s.seenAt.isBefore(cutoff));
      return list.isEmpty;
    });
  }

  /// 現在保持しているタグごとの最新状態（表示用）。
  List<TagSighting> latestByTag() {
    final out = <TagSighting>[];
    for (final list in _byTag.values) {
      if (list.isEmpty) continue;
      out.add(list.reduce((a, b) => a.seenAt.isAfter(b.seenAt) ? a : b));
    }
    out.sort((a, b) => a.minor.compareTo(b.minor));
    return out;
  }

  /// 送信バッチ用：タグごとに保持期間内の最大RSSIを1件に集約する。
  List<Map<String, dynamic>> buildBatchReadings() {
    final out = <Map<String, dynamic>>[];
    for (final list in _byTag.values) {
      if (list.isEmpty) continue;
      final strongest =
          list.reduce((a, b) => a.rssi >= b.rssi ? a : b);
      out.add(strongest.toJson());
    }
    out.sort((a, b) => (a['minor'] as int).compareTo(b['minor'] as int));
    return out;
  }

  int get tagCount => _byTag.length;
}
