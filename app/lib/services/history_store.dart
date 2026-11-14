import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import '../models/alert_event.dart';

/// アラート履歴の永続化（SharedPreferences に JSON で保存）。
///
/// 従来はメモリ上のリストのみで、アプリ再起動で履歴が消えていた。
/// encode / decode は純粋関数として分離し、単体テスト可能にしてある。
/// 保存データが破損していても起動を妨げないよう、読み込み失敗時は
/// 空の履歴で開始する（履歴のためにアプリが落ちるのは本末転倒なため）。
class AlertHistoryStore {
  AlertHistoryStore._();

  static const String storageKey = 'alert_history_v1';

  /// 保存する履歴の上限（WsService.maxHistory と一致させる）
  static const int maxStored = 100;

  /// 履歴 → 保存用 JSON 文字列（純粋関数）
  static String encode(List<AlertEvent> events) {
    final trimmed =
        events.length > maxStored ? events.sublist(0, maxStored) : events;
    return jsonEncode(trimmed.map((e) => e.toJson()).toList());
  }

  /// 保存文字列 → 履歴（純粋関数）。
  /// null・空・JSON破損・想定外の型はすべて空リストを返す。
  /// 個別レコードの破損はそのレコードだけスキップする。
  static List<AlertEvent> decode(String? raw) {
    if (raw == null || raw.isEmpty) return [];
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! List) return [];
      final events = <AlertEvent>[];
      for (final item in decoded) {
        if (item is Map<String, dynamic>) {
          try {
            events.add(AlertEvent.fromJson(item));
          } catch (_) {
            // 破損レコードはスキップ（全体を捨てない）
          }
        }
        if (events.length >= maxStored) break;
      }
      return events;
    } catch (_) {
      return [];
    }
  }

  static Future<void> save(List<AlertEvent> events) async {
    final p = await SharedPreferences.getInstance();
    await p.setString(storageKey, encode(events));
  }

  /// 保存済み履歴の読み込み。失敗時は空リスト（起動を妨げない）。
  static Future<List<AlertEvent>> load() async {
    try {
      final p = await SharedPreferences.getInstance();
      return decode(p.getString(storageKey));
    } catch (_) {
      return [];
    }
  }

  static Future<void> clear() async {
    final p = await SharedPreferences.getInstance();
    await p.remove(storageKey);
  }
}
