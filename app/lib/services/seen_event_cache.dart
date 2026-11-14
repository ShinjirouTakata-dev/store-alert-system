import 'dart:collection';

/// 処理済み event_id のキャッシュ（重複排除用）。
///
/// 中継（AppHub）は再接続時などに同じイベントを再送してくることがある。
/// event_id をキーに「一度処理したら二度目は弾く」ための純粋ロジックで、
/// WsService から分離して単体テスト可能にしてある。
///
/// - 上限 [capacity] を持ち、古い ID から捨てる（FIFO）。捨てられた ID は
///   再び届けば新規として通る（無限に保持しないための割り切り）。
/// - event_id が空（中継が ID を付けていないアラート）は「IDなし」として
///   常に通し、記録もしない。IDなしを落とすと正規の報知を失うため。
class SeenEventCache {
  SeenEventCache({this.capacity = defaultCapacity});

  /// 保持する event_id の上限
  static const int defaultCapacity = 500;

  final int capacity;

  /// 挿入順を保持するキュー（古いものから捨てるため）
  final Queue<String> _order = Queue<String>();

  /// 重複判定用の集合（_order と常に同期させる）
  final Set<String> _ids = <String>{};

  int get length => _ids.length;

  /// [eventId] が未処理なら記録して true、処理済みなら false を返す。
  /// 空文字は常に true（記録しない）。
  bool checkAndMark(String eventId) {
    if (eventId.isEmpty) return true;
    if (_ids.contains(eventId)) return false;
    _ids.add(eventId);
    _order.addLast(eventId);
    while (_ids.length > capacity && _order.isNotEmpty) {
      _ids.remove(_order.removeFirst());
    }
    return true;
  }

  bool contains(String eventId) => _ids.contains(eventId);

  /// 既存 ID をまとめて処理済みとして記録する。
  /// 履歴復元時に使い、再起動後に中継が同じイベントを再送してきても
  /// 二重に通知・履歴追加しないようにする。
  void markAll(Iterable<String> eventIds) {
    for (final id in eventIds) {
      checkAndMark(id);
    }
  }
}
